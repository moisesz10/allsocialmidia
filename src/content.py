import json
import logging
import time
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError, field_validator

from src.config import is_valid_api_key
from src.interfaces import IScriptGenerator
from src.models import CommunityPost, ScriptResult, YouTubeContentPackage

logger = logging.getLogger(__name__)


class _ScriptPayloadSchema(BaseModel):
    """Schema de validação para roteiros retornados pela IA."""

    hook: str = Field(min_length=3, max_length=500)
    body: str = Field(min_length=10, max_length=6000)
    cta: str = Field(default="", max_length=500)
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=5000)
    hashtags: List[str] = Field(default_factory=list)
    b_roll_keywords: List[str] = Field(default_factory=list)

    @field_validator("hook", "body", "cta", "title", "description", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v).strip()

    @field_validator("hashtags", "b_roll_keywords", mode="before")
    @classmethod
    def clean_list(cls, v: Any) -> List[str]:
        if not isinstance(v, list):
            return []
        return [str(item).strip() for item in v if str(item).strip()]


class _CommunityPayloadSchema(BaseModel):
    """Schema de validação para postagens da aba Comunidade."""

    content: str = Field(min_length=5, max_length=3000)
    poll_options: Optional[List[str]] = None
    image_prompt: Optional[str] = None

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, v: Any) -> str:
        return str(v or "").strip()


class _PackagePayloadSchema(BaseModel):
    """Schema de validação completo da resposta JSON do Gemini."""

    short: _ScriptPayloadSchema
    long: _ScriptPayloadSchema
    community: Optional[_CommunityPayloadSchema] = None


def extract_json_text(raw_text: str) -> str:
    """Extrai conteúdo JSON limpo mesmo quando envolto em blocos markdown."""
    cleaned = raw_text.strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in cleaned:
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0]
    return cleaned.strip()


NICHE_PROMPTS: Dict[str, Any] = {
    "stoic_philosophy": {
        "name": "Filosofia Estóica & Sabedoria",
        "system": (
            "Você é um criador de conteúdo especialista no YouTube (Shorts e Vídeos Longos) "
            "sobre Filosofia Estóica, Marco Aurélio e reflexões profundas."
        ),
        "default_topic": "o poder do silêncio e o controle das emoções",
        "b_roll_fallback": ["ancient statue", "dark storm clouds", "lone mountain fog", "ocean waves crashing"],
    },
    "curiosities": {
        "name": "Curiosidades & Fatos Inacreditáveis",
        "system": (
            "Você é um criador de vídeos de curiosidades para o YouTube. "
            "Comece com uma pergunta que quebre o padrão cognitivo do espectador."
        ),
        "default_topic": "um fato bizarro sobre o oceano profundo que quase ninguém conhece",
        "b_roll_fallback": ["deep ocean bioluminescence", "mysterious underwater abyss", "galaxy stars space"],
    },
    "stories_mystery": {
        "name": "Micro-Histórias & Mistério",
        "system": (
            "Você é um narrador de histórias de mistério e suspense no YouTube com reviravoltas finais. "
            "Prenda a atenção desde a primeira sílaba com atmosfera sombria."
        ),
        "default_topic": "um enigma não resolvido do século passado",
        "b_roll_fallback": ["dark foggy forest", "old vintage room shadow", "abandoned hallway night"],
    },
    "motivation": {
        "name": "Motivação & Disciplina Brutal",
        "system": (
            "Você é um mentor de alta performance no YouTube. "
            "Use uma linguagem direta, sem filtros, focada em foco e superação."
        ),
        "default_topic": "porque a consistência silenciosa vence o talento barulhento",
        "b_roll_fallback": ["intense workout gym dark", "running at sunrise road", "city skyscraper top view"],
    },
    "tech_future": {
        "name": "Tecnologia & Futuro",
        "system": (
            "Você é um especialista em inovação tecnológica, IA e tendências futuras no YouTube. "
            "Explique de forma visual e instigante como o mundo está mudando."
        ),
        "default_topic": "como a inteligência artificial vai transformar o trabalho em 2 anos",
        "b_roll_fallback": ["futuristic server room glowing", "cyberpunk city neon", "digital network particles"],
    },
    "finance_wealth": {
        "name": "Finanças & Mentalidade de Riqueza",
        "system": (
            "Você é um estrategista de finanças e investimentos no YouTube. "
            "Ensine uma lição prática sobre dinheiro e liberdade financeira."
        ),
        "default_topic": "a regra dos 3 passos que os ricos seguem para nunca perder dinheiro",
        "b_roll_fallback": ["luxury penthouse night view", "gold vault counting money", "modern architecture minimal"],
    },
}

FALLBACK_PACKAGES: Dict[str, YouTubeContentPackage] = {
    "stoic_philosophy": YouTubeContentPackage(
        short_script=ScriptResult(
            niche="stoic_philosophy",
            topic="controle emocional",
            hook="Você não pode controlar o que acontece ao seu redor.",
            body="Mas tem poder absoluto sobre como reage. A sua paz interior é o seu maior superpoder.",
            cta="Assista ao vídeo completo no canal para entender.",
            full_text=(
                "Você não pode controlar o que acontece ao seu redor. "
                "Mas tem poder absoluto sobre como reage. A sua paz interior é o seu maior superpoder. "
                "Assista ao vídeo completo no canal para entender."
            ),
            title="O Poder do Autocontrole Estoico",
            description=(
                "A sua mente é a sua única fortaleza inabalável. "
                "Assista ao vídeo completo! #estoicismo #filosofia #sabedoria #youtube"
            ),
            video_type="short",
            hashtags=["#estoicismo", "#filosofia", "#sabedoria", "#youtube"],
            b_roll_keywords=["ancient roman statue", "dramatic storm clouds"],
        ),
        long_script=ScriptResult(
            niche="stoic_philosophy",
            topic="controle emocional",
            hook="Hoje vamos explorar o verdadeiro significado do poder sobre si mesmo.",
            body=(
                "A filosofia estoica nos ensina que não somos perturbados pelas coisas, mas pela visão que temos delas. "
                "Epicteto, um ex-escravo que se tornou um dos maiores filósofos de Roma, disse que apenas os tolos "
                "se enfurecem com as circunstâncias externas. O vídeo de hoje mergulha na prática da dicotomia do controle..."
            ),
            cta="Se inscreva no canal para mais reflexões profundas.",
            full_text=(
                "Hoje vamos explorar o verdadeiro significado do poder sobre si mesmo. "
                "A filosofia estoica nos ensina que não somos perturbados pelas coisas, mas pela visão que temos delas. "
                "Epicteto, um ex-escravo que se tornou um dos maiores filósofos de Roma, disse que apenas os tolos "
                "se enfurecem com as circunstâncias externas. O vídeo de hoje mergulha na prática da dicotomia do controle... "
                "Se inscreva no canal para mais reflexões profundas."
            ),
            title="Como ter Controle Emocional - Filosofia Estoica",
            description="Descubra o segredo do controle emocional com a filosofia estoica. Inscreva-se! #estoicismo #foco",
            video_type="long",
            hashtags=["#estoicismo", "#filosofia", "#desenvolvimentopessoal"],
            b_roll_keywords=["ancient roman statue", "ocean waves dark", "lone figure walking"],
        ),
        community_post=CommunityPost(
            content=(
                "O que te tira do sério com mais frequência hoje em dia? Epicteto nos lembra que não somos afetados "
                "pelas coisas, mas pela forma como as enxergamos. Reflita sobre isso."
            ),
            poll_options=[
                "O trânsito/imprevistos",
                "Comentários dos outros",
                "Pressão no trabalho",
                "Minha própria mente",
            ],
            image_prompt="A calm, dark marble statue of Epictetus looking down thoughtfully, subtle golden lighting.",
        ),
    ),
}


class GeminiScriptGenerator(IScriptGenerator):
    """Gerador de pacotes de conteúdo para YouTube (Shorts e Vídeos Longos) com Gemini API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: str = "gemini-2.5-flash",
        max_retries: int = 3,
        retry_backoff_seconds: float = 1.5,
        max_output_tokens: int = 2048,
    ):
        self.api_key = api_key
        self.model_name = model_name
        self.max_retries = max(1, max_retries)
        self.retry_backoff_seconds = max(0.1, retry_backoff_seconds)
        self.max_output_tokens = max_output_tokens
        self.client = genai.Client(api_key=api_key) if is_valid_api_key(api_key) else None

    def generate(
        self,
        niche: str = "stoic_philosophy",
        topic: Optional[str] = None,
        language: str = "pt-BR",
    ) -> YouTubeContentPackage:
        """Gera um pacote com roteiro de Short e roteiro de Vídeo Longo interligados."""
        niche_info = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["stoic_philosophy"])
        chosen_topic = (topic or "").strip() or niche_info["default_topic"]

        if not self.client:
            logger.warning("Gemini Client não inicializado (chave ausente ou inválida). Usando pacote de backup.")
            return self._get_fallback_package(niche, chosen_topic)

        prompt = self._build_prompt(niche_info=niche_info, topic=chosen_topic, language=language)

        last_err: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.75,
                        max_output_tokens=self.max_output_tokens,
                    ),
                )
                text_response = getattr(response, "text", None)
                if not text_response or not text_response.strip():
                    raise ValueError("Resposta da IA vazia ou bloqueada por filtro de segurança.")

                cleaned_json = extract_json_text(text_response)
                raw_data = json.loads(cleaned_json)
                validated = _PackagePayloadSchema.model_validate(raw_data)
                return self._build_package_from_schema(
                    validated=validated,
                    niche=niche,
                    topic=chosen_topic,
                    niche_info=niche_info,
                )
            except (json.JSONDecodeError, ValidationError, ValueError) as err:
                last_err = err
                logger.warning(
                    "Tentativa %d/%d falhou na validação do roteiro Gemini: %s",
                    attempt,
                    self.max_retries,
                    err,
                )
            except Exception as err:
                last_err = err
                logger.warning(
                    "Tentativa %d/%d falhou ao chamar Gemini API: %s",
                    attempt,
                    self.max_retries,
                    err,
                )

            if attempt < self.max_retries:
                sleep_s = self.retry_backoff_seconds * (2 ** (attempt - 1))
                time.sleep(sleep_s)

        logger.error("Todas as tentativas com Gemini falharam (%s). Usando pacote de backup.", last_err)
        return self._get_fallback_package(niche, chosen_topic)

    def _build_prompt(self, niche_info: Dict[str, Any], topic: str, language: str) -> str:
        return (
            f"Você é o diretor de criação de um canal de sucesso exclusivo no YouTube.\n"
            f"O objetivo é gerar um pacote de conteúdo contendo 1 YouTube Short (Teaser) e 1 Vídeo Longo para o canal.\n"
            f"Nicho: '{niche_info['name']}'.\n"
            f"Tema: '{topic}'.\n"
            f"Idioma: {language}.\n\n"
            f"DIRETRIZES:\n"
            f"- O Short deve ser curto, magnético e terminar com uma chamada forte convidando o público a assistir o vídeo longo no canal.\n"
            f"- O Vídeo Longo deve aprofundar o tema com introdução envolvente, desenvolvimento e conclusão.\n\n"
            f"ESTRUTURA OBRIGATÓRIA (responda estritamente em formato JSON válido):\n"
            f"{{\n"
            f'  "short": {{\n'
            f'    "hook": "Frase magnética do short (até 10 palavras)",\n'
            f'    "body": "Corpo do short com 30 a 50 palavras",\n'
            f'    "cta": "Chamada convidando pro vídeo longo no canal (máx 10 palavras)",\n'
            f'    "title": "Título viral do short",\n'
            f'    "description": "Legenda curta do short",\n'
            f'    "hashtags": ["#tag1", "#shorts"],\n'
            f'    "b_roll_keywords": ["keyword 1", "keyword 2"]\n'
            f'  }},\n'
            f'  "long": {{\n'
            f'    "hook": "Introdução forte do vídeo longo (até 20 palavras)",\n'
            f'    "body": "Desenvolvimento aprofundado do tema com 150 a 250 palavras",\n'
            f'    "cta": "Chamada para inscrição e like no canal",\n'
            f'    "title": "Título pesquisável do vídeo longo",\n'
            f'    "description": "Legenda/descrição completa para o vídeo longo do YouTube",\n'
            f'    "hashtags": ["#tag1", "#tag2"],\n'
            f'    "b_roll_keywords": ["keyword 1", "keyword 2"]\n'
            f'  }},\n'
            f'  "community": {{\n'
            f'    "content": "Texto envolvente para aba Comunidade fazendo uma pergunta sobre o tema",\n'
            f'    "poll_options": ["Opção A", "Opção B", "Opção C", "Opção D"],\n'
            f'    "image_prompt": "Prompt em inglês para gerar uma imagem complementar (opcional)"\n'
            f'  }}\n'
            f"}}\n"
        )

    def _build_package_from_schema(
        self,
        validated: _PackagePayloadSchema,
        niche: str,
        topic: str,
        niche_info: Dict[str, Any],
    ) -> YouTubeContentPackage:
        s = validated.short
        s_full = f"{s.hook} {s.body} {s.cta}".strip()
        short_script = ScriptResult(
            niche=niche,
            topic=topic,
            hook=s.hook,
            body=s.body,
            cta=s.cta,
            full_text=s_full,
            title=s.title,
            description=s.description or s_full,
            video_type="short",
            hashtags=s.hashtags or ["#shorts", "#youtube"],
            b_roll_keywords=s.b_roll_keywords or niche_info["b_roll_fallback"],
        )

        lng = validated.long
        l_full = f"{lng.hook} {lng.body} {lng.cta}".strip()
        long_script = ScriptResult(
            niche=niche,
            topic=topic,
            hook=lng.hook,
            body=lng.body,
            cta=lng.cta,
            full_text=l_full,
            title=lng.title,
            description=lng.description or l_full,
            video_type="long",
            hashtags=lng.hashtags or ["#youtube"],
            b_roll_keywords=lng.b_roll_keywords or niche_info["b_roll_fallback"],
        )

        community_post = None
        if validated.community:
            community_post = CommunityPost(
                content=validated.community.content,
                poll_options=validated.community.poll_options,
                image_prompt=validated.community.image_prompt,
            )

        return YouTubeContentPackage(
            short_script=short_script,
            long_script=long_script,
            community_post=community_post,
        )

    def _get_fallback_package(self, niche: str, topic: str) -> YouTubeContentPackage:
        if niche in FALLBACK_PACKAGES and topic == NICHE_PROMPTS.get(niche, {}).get("default_topic"):
            return FALLBACK_PACKAGES[niche]

        niche_info = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["stoic_philosophy"])
        b_roll = niche_info.get("b_roll_fallback", ["dark aesthetic", "cinematic clouds"])

        short_script = ScriptResult(
            niche=niche,
            topic=topic,
            hook=f"Você já parou para pensar sobre {topic}?",
            body="A maioria das pessoas ignora esse princípio simples, mas aplicá-lo todos os dias muda completamente seus resultados.",
            cta="Veja o vídeo completo no canal.",
            full_text=(
                f"Você já parou para pensar sobre {topic}? "
                "A maioria das pessoas ignora esse princípio simples, mas aplicá-lo todos os dias muda completamente seus resultados. "
                "Veja o vídeo completo no canal."
            ),
            title=f"{topic.capitalize()} | Guia Rápido",
            description=f"Reflexão rápida sobre {topic}. Assista ao vídeo completo! #shorts #youtube",
            video_type="short",
            hashtags=["#shorts", "#youtube"],
            b_roll_keywords=b_roll[:2],
        )
        long_script = ScriptResult(
            niche=niche,
            topic=topic,
            hook=f"Hoje vamos aprofundar um tema essencial: {topic}.",
            body=(
                f"Quando analisamos {topic} com calma, percebemos que a consistência e a clareza mental são os maiores diferenciais. "
                "Pequenas decisões diárias constroem resultados extraordinários ao longo do tempo."
            ),
            cta="Inscreva-se no canal para mais conteúdos.",
            full_text=(
                f"Hoje vamos aprofundar um tema essencial: {topic}. "
                f"Quando analisamos {topic} com calma, percebemos que a consistência e a clareza mental são os maiores diferenciais. "
                "Pequenas decisões diárias constroem resultados extraordinários ao longo do tempo. "
                "Inscreva-se no canal para mais conteúdos."
            ),
            title=f"{topic.capitalize()} - Análise Completa",
            description=f"Tudo o que você precisa saber sobre {topic}. Inscreva-se! #foco #desenvolvimento",
            video_type="long",
            hashtags=["#youtube", "#foco"],
            b_roll_keywords=b_roll[:3],
        )
        community_post = CommunityPost(
            content=f"Qual é a sua maior dificuldade quando o assunto é {topic}? Comente abaixo!",
            poll_options=["Falta de tempo", "Falta de foco", "Não sei por onde começar", "Manter a consistência"],
            image_prompt="A focused person working in a dark room with a single desk lamp.",
        )
        return YouTubeContentPackage(short_script=short_script, long_script=long_script, community_post=community_post)
