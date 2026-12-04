import os
from functools import lru_cache
from typing import List, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

PLACEHOLDER_KEYS = {
    "",
    "sua_chave_api_aqui",
    "sua_chave_gemini_aqui",
    "sua_chave_pexels_aqui",
    "your_google_gemini_key",
    "your_pexels_key",
}


def mask_secret(value: Optional[str]) -> str:
    """Mascaramento seguro de segredos para logs e diagnósticos."""
    if not value:
        return "<unset>"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def is_valid_api_key(value: Optional[str]) -> bool:
    """Verifica se uma chave de API parece configurada (não vazia e não placeholder)."""
    if not value:
        return False
    return value.strip().lower() not in PLACEHOLDER_KEYS


class AppSettings(BaseModel):
    """Configurações centralizadas da aplicação AllSocialMidia."""

    gemini_api_key: Optional[str] = Field(default=None)
    pexels_api_key: Optional[str] = Field(default=None)
    gemini_model: str = Field(default="gemini-2.5-flash")
    default_voice: str = Field(default="pt-BR-AntonioNeural")
    output_dir: str = Field(default="output")
    assets_dir: str = Field(default="assets")
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=False)
    max_retries: int = Field(default=3, ge=1, le=10)
    retry_backoff_seconds: float = Field(default=1.5, ge=0.1, le=30.0)
    request_timeout_seconds: int = Field(default=30, ge=5, le=300)
    max_download_bytes: int = Field(default=100 * 1024 * 1024, ge=1024 * 1024)
    web_cors_origins: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            return "INFO"
        return upper

    @classmethod
    def from_env(cls, env_file: Optional[str] = None) -> "AppSettings":
        """Carrega configurações a partir de variáveis de ambiente (.env)."""
        if env_file:
            load_dotenv(env_file, override=False)
        else:
            load_dotenv(override=False)

        cors_raw = os.getenv("WEB_CORS_ORIGINS", "")
        cors_origins = (
            [o.strip() for o in cors_raw.split(",") if o.strip()]
            if cors_raw.strip()
            else ["http://localhost:8000", "http://127.0.0.1:8000"]
        )

        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            pexels_api_key=os.getenv("PEXELS_API_KEY") or None,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            default_voice=os.getenv("DEFAULT_VOICE", "pt-BR-AntonioNeural"),
            output_dir=os.getenv("OUTPUT_DIR", "output"),
            assets_dir=os.getenv("ASSETS_DIR", "assets"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            log_json=os.getenv("LOG_JSON", "false").lower() in ("1", "true", "yes"),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_backoff_seconds=float(os.getenv("RETRY_BACKOFF_SECONDS", "1.5")),
            request_timeout_seconds=int(os.getenv("REQUEST_TIMEOUT_SECONDS", "30")),
            max_download_bytes=int(os.getenv("MAX_DOWNLOAD_BYTES", str(100 * 1024 * 1024))),
            web_cors_origins=cors_origins,
        )


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Retorna instância cacheada das configurações."""
    return AppSettings.from_env()
