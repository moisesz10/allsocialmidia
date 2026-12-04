import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.content import GeminiScriptGenerator, extract_json_text


def _valid_payload():
    return {
        "short": {
            "hook": "Pare de reagir a tudo.",
            "body": "O controle emocional começa quando você escolhe o silêncio em vez da raiva.",
            "cta": "Veja o vídeo completo no canal.",
            "title": "Domine Suas Emoções",
            "description": "Reflexão estoica diária.",
            "hashtags": ["#estoicismo", "#shorts"],
            "b_roll_keywords": ["statue", "clouds"],
        },
        "long": {
            "hook": "Hoje vamos falar sobre autocontrole.",
            "body": "Na filosofia estoica, Marco Aurélio ensina que a mente é nossa fortaleza interior.",
            "cta": "Inscreva-se no canal.",
            "title": "Autocontrole Estoico Completo",
            "description": "Aula completa sobre estoicismo.",
            "hashtags": ["#filosofia"],
            "b_roll_keywords": ["rome", "ocean"],
        },
        "community": {
            "content": "Qual hábito mais te ajuda a manter a calma?",
            "poll_options": ["Meditação", "Leitura", "Treino"],
            "image_prompt": "Marble statue in dramatic light",
        },
    }


def test_extract_json_text_strips_markdown():
    wrapped = '```json\n{"a": 1}\n```'
    assert extract_json_text(wrapped) == '{"a": 1}'


def test_generate_without_api_key_uses_fallback():
    gen = GeminiScriptGenerator(api_key=None)
    pkg = gen.generate(niche="motivation", topic="disciplina matinal")
    assert pkg.short_script.niche == "motivation"
    assert pkg.short_script.topic == "disciplina matinal"
    assert "disciplina matinal" in pkg.short_script.full_text.lower()


def test_generate_valid_response_mocked():
    gen = GeminiScriptGenerator(api_key="valid_dummy_key")
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(text=json.dumps(_valid_payload()))
    gen.client = mock_client

    pkg = gen.generate(niche="stoic_philosophy", topic="silêncio")
    assert pkg.short_script.title == "Domine Suas Emoções"
    assert pkg.long_script.title == "Autocontrole Estoico Completo"
    assert pkg.community_post is not None
    assert len(pkg.community_post.poll_options) == 3


def test_generate_retries_on_incomplete_json_then_succeeds():
    gen = GeminiScriptGenerator(api_key="valid_dummy_key", max_retries=2, retry_backoff_seconds=0.1)
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        SimpleNamespace(text='{"short": {"hook": "ok"}}'),  # incomplete -> ValidationError
        SimpleNamespace(text=json.dumps(_valid_payload())),
    ]
    gen.client = mock_client

    pkg = gen.generate(niche="stoic_philosophy", topic="foco")
    assert mock_client.models.generate_content.call_count == 2
    assert pkg.short_script.title == "Domine Suas Emoções"


def test_generate_falls_back_after_exhausting_retries():
    gen = GeminiScriptGenerator(api_key="valid_dummy_key", max_retries=2, retry_backoff_seconds=0.1)
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("API timeout")
    gen.client = mock_client

    pkg = gen.generate(niche="tech_future", topic="ia generativa")
    assert mock_client.models.generate_content.call_count == 2
    assert pkg.short_script.niche == "tech_future"
    assert pkg.short_script.topic == "ia generativa"
