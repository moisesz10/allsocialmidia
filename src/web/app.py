import asyncio
import logging
import os
import threading
import uuid
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.audio import AVAILABLE_VOICES, EdgeTTSAudioGenerator
from src.config import AppSettings
from src.content import NICHE_PROMPTS, GeminiScriptGenerator
from src.logging_config import configure_logging
from src.media_fetcher import SmartMediaFetcher
from src.models import ScriptResult, VideoConfig, YouTubeContentPackage
from src.orchestrator import SocialMediaVideoStudio
from src.video import MoviePyVideoComposer

logger = logging.getLogger(__name__)

_settings = AppSettings.from_env()
configure_logging(
    level=_settings.log_level,
    json_format=_settings.log_json,
    secrets=[s for s in (_settings.gemini_api_key, _settings.pexels_api_key) if s],
)

app = FastAPI(title="AllSocialMidia Web Studio")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.web_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

os.makedirs(_settings.output_dir, exist_ok=True)
os.makedirs(os.path.join(_settings.assets_dir, "music"), exist_ok=True)
os.makedirs(os.path.join(_settings.assets_dir, "backgrounds"), exist_ok=True)

app.mount("/output", StaticFiles(directory=_settings.output_dir), name="output")
app.mount("/assets", StaticFiles(directory=_settings.assets_dir), name="assets")

# In-memory storage for async job tracking and cancellation events
JOBS: Dict[str, Dict[str, Any]] = {}
JOB_CANCEL_EVENTS: Dict[str, threading.Event] = {}


class GenerateScriptRequest(BaseModel):
    niche: str = "stoic_philosophy"
    topic: Optional[str] = None
    language: str = "pt-BR"


class PreviewAudioRequest(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
    voice: str = "pt-BR-AntonioNeural"
    rate: str = "+5%"


class ProduceVideoRequest(BaseModel):
    niche: str = "stoic_philosophy"
    topic: Optional[str] = None
    hook: Optional[str] = None
    body: Optional[str] = None
    cta: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    hashtags: Optional[List[str]] = None
    b_roll_keywords: Optional[List[str]] = None
    voice: str = "pt-BR-AntonioNeural"
    voice_rate: str = "+5%"
    aspect_ratio: str = "9:16"
    highlight_color: str = "#FFE600"
    bgm_track: Optional[str] = "dark_stoic"
    bgm_volume: float = Field(default=0.15, ge=0.0, le=1.0)
    progress_bar: bool = True


class BatchProduceRequest(BaseModel):
    count: int = Field(default=3, ge=1, le=50)
    niche: str = "stoic_philosophy"
    voice: str = "pt-BR-AntonioNeural"
    aspect_ratio: str = "9:16"
    bgm_track: Optional[str] = "dark_stoic"
    highlight_color: str = "#FFE600"


def get_studio() -> SocialMediaVideoStudio:
    settings = AppSettings.from_env()
    script_gen = GeminiScriptGenerator(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        max_retries=settings.max_retries,
        retry_backoff_seconds=settings.retry_backoff_seconds,
    )
    audio_gen = EdgeTTSAudioGenerator(
        default_voice=settings.default_voice,
        max_retries=settings.max_retries,
    )
    media_fetcher = SmartMediaFetcher(
        pexels_api_key=settings.pexels_api_key,
        request_timeout=settings.request_timeout_seconds,
        max_download_bytes=settings.max_download_bytes,
    )
    video_comp = MoviePyVideoComposer()

    return SocialMediaVideoStudio(
        script_gen=script_gen,
        audio_gen=audio_gen,
        media_fetcher=media_fetcher,
        video_comp=video_comp,
    )


@app.get("/api/meta")
def get_meta():
    """Retorna nichos, vozes, músicas e formatos disponíveis."""
    music_files = []
    music_dir = os.path.join(_settings.assets_dir, "music")
    if os.path.exists(music_dir):
        for f in sorted(os.listdir(music_dir)):
            if f.endswith((".wav", ".mp3")):
                name = os.path.splitext(f)[0]
                if name not in music_files:
                    music_files.append(name)

    return {
        "niches": [{"id": k, "name": v["name"], "default_topic": v["default_topic"]} for k, v in NICHE_PROMPTS.items()],
        "voices": [{"id": k, "name": v} for k, v in AVAILABLE_VOICES.items()],
        "bgm_tracks": music_files,
        "aspect_ratios": [
            {"id": "9:16", "name": "9:16 (TikTok, Reels, Shorts)", "width": 1080, "height": 1920},
            {"id": "16:9", "name": "16:9 (YouTube Widescreen)", "width": 1920, "height": 1080},
            {"id": "1:1", "name": "1:1 (Feed Instagram, LinkedIn)", "width": 1080, "height": 1080},
        ],
        "colors": [
            {"name": "Amarelo Neon", "hex": "#FFE600"},
            {"name": "Verde Neon", "hex": "#00FF66"},
            {"name": "Ciano Elétrico", "hex": "#00F0FF"},
            {"name": "Rosa Magenta", "hex": "#FF0055"},
            {"name": "Branco Puro", "hex": "#FFFFFF"},
        ],
    }


@app.post("/api/generate-script")
def generate_script(req: GenerateScriptRequest):
    settings = AppSettings.from_env()
    generator = GeminiScriptGenerator(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        max_retries=settings.max_retries,
    )
    package = generator.generate(niche=req.niche, topic=req.topic, language=req.language)
    short = package.short_script
    long = package.long_script

    return {
        "niche": short.niche,
        "topic": short.topic,
        "hook": short.hook,
        "body": short.body,
        "cta": short.cta,
        "full_text": short.full_text,
        "title": short.title,
        "description": short.description,
        "hashtags": short.hashtags,
        "b_roll_keywords": short.b_roll_keywords,
        "long": {
            "hook": long.hook,
            "body": long.body,
            "cta": long.cta,
            "full_text": long.full_text,
            "title": long.title,
            "description": long.description,
            "hashtags": long.hashtags,
            "b_roll_keywords": long.b_roll_keywords,
        },
    }


@app.post("/api/preview-audio")
def preview_audio(req: PreviewAudioRequest):
    audio_gen = EdgeTTSAudioGenerator()
    token = uuid.uuid4().hex[:8]
    preview_file = os.path.join(_settings.output_dir, f"preview_{token}.mp3")
    subs_file = os.path.join(_settings.output_dir, f"preview_{token}.srt")

    result = audio_gen.generate(
        text=req.text,
        voice=req.voice,
        rate=req.rate,
        output_audio=preview_file,
        output_subs=subs_file,
    )
    return {
        "audio_url": f"/{preview_file}",
        "duration": round(result.duration, 2),
    }


@app.post("/api/produce-video")
async def produce_video(req: ProduceVideoRequest):
    job_id = uuid.uuid4().hex[:12]
    cancel_event = threading.Event()
    JOB_CANCEL_EVENTS[job_id] = cancel_event
    JOBS[job_id] = {
        "id": job_id,
        "status": "processing",
        "progress": 5,
        "stage": "Iniciando produção...",
        "result": None,
    }

    asyncio.create_task(_run_produce_task(job_id, req, cancel_event))
    return {"job_id": job_id}


async def _run_produce_task(job_id: str, req: ProduceVideoRequest, cancel_event: threading.Event):
    def update_progress(stage: str, percent: int):
        if job_id in JOBS:
            JOBS[job_id]["stage"] = stage
            JOBS[job_id]["progress"] = percent

    try:
        studio = get_studio()

        ratio_map = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
        w, h = ratio_map.get(req.aspect_ratio, (1080, 1920))

        config = VideoConfig(
            aspect_ratio=req.aspect_ratio if req.aspect_ratio in ratio_map else "9:16",
            width=w,
            height=h,
            highlight_color=req.highlight_color,
            bgm_track=os.path.basename(req.bgm_track) if req.bgm_track else None,
            bgm_volume=req.bgm_volume,
            progress_bar=req.progress_bar,
        )

        if req.hook and req.body:
            full = f"{req.hook} {req.body} {req.cta or ''}".strip()
            custom_script = ScriptResult(
                niche=req.niche,
                topic=req.topic or "personalizado",
                hook=req.hook,
                body=req.body,
                cta=req.cta or "",
                full_text=full,
                title=req.title or "Vídeo Viral",
                description=req.description or full,
                video_type="long" if config.aspect_ratio == "16:9" else "short",
                hashtags=req.hashtags or ["#shorts", "#reels"],
                b_roll_keywords=req.b_roll_keywords or ["dark aesthetic cinema", "motion dynamic"],
            )
            custom_package = YouTubeContentPackage(short_script=custom_script, long_script=custom_script)
            studio.script_gen.generate = lambda **kwargs: custom_package

        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None,
            lambda: studio.produce_single_video(
                niche=req.niche,
                topic=req.topic,
                voice=req.voice,
                voice_rate=req.voice_rate,
                config=config,
                output_dir=_settings.output_dir,
                progress_callback=update_progress,
                cancel_event=cancel_event,
            ),
        )

        JOBS[job_id]["status"] = "completed"
        JOBS[job_id]["progress"] = 100
        JOBS[job_id]["stage"] = "Vídeo finalizado!"
        JOBS[job_id]["result"] = {
            "video_url": "/" + result.video_path,
            "metadata_url": "/" + result.metadata_path,
            "title": result.script.title,
            "description": result.script.description,
            "hashtags": result.script.hashtags,
            "duration": round(result.duration, 1),
            "full_text": result.script.full_text,
        }
    except InterruptedError:
        JOBS[job_id]["status"] = "cancelled"
        JOBS[job_id]["stage"] = "Produção cancelada pelo usuário."
    except Exception as e:
        logger.exception("Erro no job %s", job_id)
        JOBS[job_id]["status"] = "failed"
        JOBS[job_id]["stage"] = f"Erro: {str(e)}"


@app.post("/api/produce-batch")
async def produce_batch(req: BatchProduceRequest):
    batch_job_id = "batch_" + uuid.uuid4().hex[:8]
    cancel_event = threading.Event()
    JOB_CANCEL_EVENTS[batch_job_id] = cancel_event
    JOBS[batch_job_id] = {
        "id": batch_job_id,
        "status": "processing",
        "progress": 5,
        "stage": f"Iniciando esteira em lote de {req.count} vídeos...",
        "items": [],
        "completed_count": 0,
        "total_count": req.count,
    }

    asyncio.create_task(_run_batch_task(batch_job_id, req, cancel_event))
    return {"job_id": batch_job_id}


async def _run_batch_task(job_id: str, req: BatchProduceRequest, cancel_event: threading.Event):
    try:
        studio = get_studio()
        ratio_map = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
        w, h = ratio_map.get(req.aspect_ratio, (1080, 1920))

        config = VideoConfig(
            aspect_ratio=req.aspect_ratio if req.aspect_ratio in ratio_map else "9:16",
            width=w,
            height=h,
            highlight_color=req.highlight_color,
            bgm_track=os.path.basename(req.bgm_track) if req.bgm_track else None,
        )

        def batch_progress(current: int, total: int, msg: str):
            if job_id in JOBS:
                percent = int((current - 1) / total * 100) + 10
                JOBS[job_id]["progress"] = percent
                JOBS[job_id]["stage"] = msg
                JOBS[job_id]["completed_count"] = current - 1

        loop = asyncio.get_running_loop()
        results = await loop.run_in_executor(
            None,
            lambda: studio.produce_batch(
                count=req.count,
                niche=req.niche,
                voice=req.voice,
                config=config,
                output_dir=_settings.output_dir,
                progress_callback=batch_progress,
                cancel_event=cancel_event,
            ),
        )

        items = [
            {
                "video_url": "/" + r.video_path,
                "title": r.script.title,
                "duration": round(r.duration, 1),
                "description": r.script.description,
                "hashtags": r.script.hashtags,
            }
            for r in results
        ]

        JOBS[job_id]["status"] = "cancelled" if cancel_event.is_set() else "completed"
        JOBS[job_id]["progress"] = 100 if not cancel_event.is_set() else JOBS[job_id]["progress"]
        JOBS[job_id]["stage"] = (
            "Lote cancelado pelo usuário." if cancel_event.is_set() else f"Lote de {req.count} vídeos concluído!"
        )
        JOBS[job_id]["items"] = items
    except Exception as e:
        logger.exception("Erro no lote %s", job_id)
        JOBS[job_id]["status"] = "failed"
        JOBS[job_id]["stage"] = f"Erro no lote: {str(e)}"


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    event = JOB_CANCEL_EVENTS.get(job_id)
    if event:
        event.set()
    JOBS[job_id]["status"] = "cancelling"
    JOBS[job_id]["stage"] = "Cancelamento solicitado..."
    return {"job_id": job_id, "status": "cancelling"}


@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return JOBS[job_id]


@app.get("/", response_class=HTMLResponse)
def index_page():
    html_file = os.path.join(os.path.dirname(__file__), "index.html")
    if os.path.exists(html_file):
        with open(html_file, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>AllSocialMidia Web Studio</h1>"


def start_web_studio(port: int = 8000):
    logger.info("Iniciando AllSocialMidia Web Studio em http://127.0.0.1:%d", port)
    uvicorn.run(app, host="127.0.0.1", port=port)
