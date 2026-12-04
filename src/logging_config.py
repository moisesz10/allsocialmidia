import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Iterable, Optional

_SECRET_PATTERNS = [
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(Bearer\s+[0-9A-Za-z\-_.=]+)", re.IGNORECASE),
    re.compile(r"(api[_-]?key\s*[=:]\s*)([^\s,;\"']+)", re.IGNORECASE),
    re.compile(r"(token\s*[=:]\s*)([^\s,;\"']+)", re.IGNORECASE),
    re.compile(r"(cookie\s*[=:]\s*)([^\s;]+)", re.IGNORECASE),
]


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Remove ou mascara tokens, chaves de API e cookies de mensagens de log."""
    if not text:
        return text
    masked = text
    for secret in extra_secrets:
        if secret and len(secret) > 4:
            masked = masked.replace(secret, "***REDACTED***")
    for pattern in _SECRET_PATTERNS:
        if pattern.groups == 2:
            masked = pattern.sub(r"\1***REDACTED***", masked)
        else:
            masked = pattern.sub("***REDACTED***", masked)
    return masked


class SecretRedactingFilter(logging.Filter):
    """Filtro de logging que impede vazamento de segredos em logs."""

    def __init__(self, secrets: Optional[Iterable[str]] = None):
        super().__init__()
        self.secrets = [s for s in (secrets or []) if s and len(s) > 4]

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg, self.secrets)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(redact_secrets(a, self.secrets) if isinstance(a, str) else a for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v, self.secrets) if isinstance(v, str) else v for k, v in record.args.items()
                }
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Formatador JSON estruturado para observabilidade de pipelines e lotes."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        task_id = getattr(record, "task_id", None)
        if task_id:
            payload["task_id"] = task_id
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(
    level: str = "INFO",
    json_format: bool = False,
    secrets: Optional[Iterable[str]] = None,
    log_file: Optional[str] = None,
) -> logging.Logger:
    """Configura o logging raiz com filtro de segredos e formato estruturado."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    secret_filter = SecretRedactingFilter(secrets=secrets)

    if json_format:
        formatter: logging.Formatter = StructuredJsonFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    # Limpa handlers anteriores para evitar duplicação
    root.handlers.clear()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(secret_filter)
    root.addHandler(stream_handler)

    if log_file:
        os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.addFilter(secret_filter)
        root.addHandler(file_handler)

    return root
