# AllSocialMidia — Automação Modular de Produção e Publicação de Conteúdo

[![CI](https://github.com/moisesz10/allsocialmidia/actions/workflows/ci.yml/badge.svg)](https://github.com/moisesz10/allsocialmidia/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Node.js 22+](https://img.shields.io/badge/node-22+-green.svg)](https://nodejs.org/)

Sistema modular para geração de roteiros com IA (Google Gemini), narração neural (Edge-TTS), busca de B-Roll (Pexels + fallback local/procedural), renderização de vídeos com legendas dinâmicas estilo Hormozi e audio ducking (MoviePy), além de bots de apoio para agendamento e publicação em redes sociais.

---

## 1. Arquitetura

O projeto separa claramente o núcleo de produção de mídia (Python) dos conectores de automação de navegador (Node.js/Puppeteer e Python/Playwright):

```
allsocialmidia/
├── main.py                     # Ponto de entrada principal (CLI / Web Studio)
├── src/
│   ├── config.py               # Configurações centralizadas (AppSettings / .env)
│   ├── logging_config.py       # Logging estruturado + filtro de mascaramento de segredos
│   ├── models.py               # Dataclasses de domínio, JobStatus e BatchReport
│   ├── interfaces.py           # Contratos (IScriptGenerator, IAudioGenerator, IMediaFetcher, IVideoComposer)
│   ├── content.py              # Integração Gemini com validação Pydantic, retries e fallback
│   ├── audio.py                # Síntese Edge-TTS com retries, timeout e WordTiming
│   ├── subtitles.py            # Renderizador de legendas dinâmicas Hormozi
│   ├── media_fetcher.py        # B-Roll Pexels (HTTPS validado + cache atômico) e fallback procedural
│   ├── video.py                # Compositor MoviePy com audio ducking e liberação de recursos
│   ├── orchestrator.py         # Orquestrador (single, pacote YouTube, lote com retomada/cancelamento)
│   ├── cli.py                  # Interface de linha de comando (interativa e por flags)
│   └── web/app.py              # FastAPI Web Studio com rastreamento e cancelamento de jobs
├── bots/
│   ├── shared/bot_utils.js     # Validação de CSV, dry-run, logs estruturados e confirmação explícita
│   ├── instagram/              # Bots Meta Business Suite e mass_action (com --confirm e rate limits)
│   ├── youtube/                # Uploader compartilhado (studio_uploader.py) e geradores
│   └── kwai/                   # Bot Kwai Creator e exportador local (serve_to_phone.py)
├── scripts/                    # Scripts de produção em lote
├── tests/                      # Testes automatizados Python (pytest) e Node.js (node --test)
└── .github/workflows/ci.yml    # Pipeline CI (Ruff, pytest, pip check, Node checks)
```

---

## 2. Pré-requisitos

- **Python** 3.10+ (recomendado 3.12)
- **Node.js** 18+ (para os bots Puppeteer)
- **FFmpeg** instalado no sistema (utilizado pelo MoviePy)
- **Google Chrome / Chromium** com `--remote-debugging-port=9222` (apenas para uso dos bots de navegador)

---

## 3. Instalação

```bash
# 1. Clonar e entrar no repositório
git clone https://github.com/moisesz10/allsocialmidia.git
cd allsocialmidia

# 2. Criar ambiente virtual Python e instalar dependências
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Opcional: dependências de desenvolvimento e testes
pip install -r requirements-dev.txt

# 3. Instalar dependências Node.js (para bots)
npm install
```

---

## 4. Configuração

Copie `.env.example` para `.env` e preencha suas chaves:

```bash
cp .env.example .env
```

Variáveis suportadas:

| Variável | Descrição | Padrão |
|---|---|---|
| `GEMINI_API_KEY` | Chave da API Google Gemini (opcional; sem ela usa fallback) | — |
| `GEMINI_MODEL` | Modelo Gemini utilizado | `gemini-2.5-flash` |
| `PEXELS_API_KEY` | Chave da API Pexels para B-Roll (opcional) | — |
| `DEFAULT_VOICE` | Voz padrão do Edge-TTS | `pt-BR-AntonioNeural` |
| `LOG_LEVEL` | Nível de log (`DEBUG`, `INFO`, `WARNING`, `ERROR`) | `INFO` |
| `LOG_JSON` | Ativa logs em formato JSON estruturado (`true`/`false`) | `false` |
| `MAX_RETRIES` | Tentativas máximas em chamadas externas | `3` |
| `REQUEST_TIMEOUT_SECONDS` | Timeout de requisições HTTP | `30` |
| `WEB_CORS_ORIGINS` | Origens permitidas no Web Studio (separadas por vírgula) | `http://localhost:8000,http://127.0.0.1:8000` |

---

## 5. Exemplos de Uso

### Modo Interativo (CLI)
```bash
.venv/bin/python main.py
```

### Modo CLI Direto (Flags)
```bash
.venv/bin/python main.py --niche stoic_philosophy --topic "o poder do silêncio" --aspect-ratio 9:16 --count 1
```

### Produção em Lote com Retomada
```bash
.venv/bin/python main.py --niche motivation --count 5
# Para retomar um lote interrompido sem duplicar itens já concluídos:
.venv/bin/python main.py --niche motivation --count 5 --resume-dir output/batch_YYYYMMDD_HHMMSS
```

### Web Studio (Interface Gráfica Local)
```bash
.venv/bin/python main.py --web --port 8000
```

### Bots (sempre valide com `--dry-run` antes)
```bash
node bots/instagram/publish.js data/cronograma_instagram.csv --dry-run
node bots/kwai/publish.js data/cronograma_kwai.csv --dry-run
.venv/bin/python bots/youtube/publish_shorts.py data/cronograma_21_posts.csv --dry-run
```

---

## 6. Comandos Disponíveis

### Makefile
- `make lint` — Executa análise estática com Ruff.
- `make format-check` — Verifica formatação Python.
- `make format` — Formata e corrige imports/lint Python.
- `make test` — Executa todos os testes Python (`pytest`).
- `make test-node` — Executa testes Node.js (`node --test`).
- `make check` — Executa lint, formatação, testes Python e testes Node.js.

### NPM (`package.json`)
- `npm test` — Executa testes dos bots em Node.js.
- `npm run check:js` — Verifica sintaxe dos arquivos JS dos bots.
- `npm run bot:instagram` / `npm run bot:kwai:shorts` — Executa bots de publicação.
- `npm run bot:instagram:delete` / `npm run bot:instagram:follow` — Ações em massa (exigem `--confirm` explícito).

---

## 7. Limitações Conhecidas

- **Automação via navegador (DOM):** Bots baseados em Puppeteer/Playwright dependem de seletores das interfaces web (Meta Business Suite, YouTube Studio, Kwai Creator), que podem mudar sem aviso prévio. Sempre utilize APIs oficiais quando disponíveis para sua conta.
- **Jobs no Web Studio:** O estado dos jobs em `src/web/app.py` é mantido em memória (não persiste após reinicialização do servidor), embora os lotes gravem `batch_manifest.json` e `batch_report.json` em disco.
- **Renderização local:** A renderização de múltiplos vídeos longos em lote consome CPU/disco proporcionais à duração dos vídeos.

---

## 8. Segurança

- **Nunca** versione `.env`, cookies, tokens OAuth (`token*.json`, `client_secrets*.json`) ou `chrome_profile/`. Todos estão protegidos no `.gitignore`.
- **Mascaramento de logs:** `SecretRedactingFilter` remove chaves de API, tokens Bearer e cookies antes da emissão de logs.
- **Downloads externos:** O `SmartMediaFetcher` valida URLs HTTPS de hosts confiáveis (`pexels.com`), impõe limite máximo de bytes e grava em `.part` antes de mover para o cache.
- **Ações sensíveis protegidas:** Operações destrutivas ou em massa (`mass_action.js`) bloqueiam execução sem confirmação explícita (`--confirm` ou prompt `CONFIRMAR`) e aplicam limites conservadores para respeitar os termos das plataformas.
- **CORS restrito:** O Web Studio aceita por padrão apenas origens `localhost`/`127.0.0.1` na porta `8000` e faz bind em `127.0.0.1`.

---

## 9. Solução de Problemas

- **`ffmpeg` não encontrado ou erro no MoviePy:** Instale o `ffmpeg` pelo gerenciador de pacotes do sistema (`sudo apt install ffmpeg`).
- **Erro `GEMINI_API_KEY` ausente:** Sem chave válida, o sistema entra automaticamente em modo fallback local sem interromper o pipeline de vídeo.
- **Erro ao conectar na porta `9222` nos bots:** Inicie o Chrome/Chromium manualmente com `--remote-debugging-port=9222 --user-data-dir=./chrome_profile` e faça login na plataforma antes de rodar o bot.
- **Erro em `ruff` ou `pytest`:** Certifique-se de usar o ambiente virtual (`.venv/bin/...`) com `requirements-dev.txt` instalado.
