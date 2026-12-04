import logging

from src.config import AppSettings, is_valid_api_key, mask_secret
from src.logging_config import SecretRedactingFilter, redact_secrets


def test_mask_secret():
    assert mask_secret(None) == "<unset>"
    assert mask_secret("short") == "***"
    assert mask_secret("AIzaSyDummySecretKey12345") == "AIza...2345"


def test_is_valid_api_key():
    assert is_valid_api_key(None) is False
    assert is_valid_api_key("") is False
    assert is_valid_api_key("sua_chave_gemini_aqui") is False
    assert is_valid_api_key("real_key_123456") is True


def test_app_settings_from_env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test_gemini_123")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("MAX_RETRIES", "4")
    monkeypatch.setenv("WEB_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:8000")

    settings = AppSettings.from_env()
    assert settings.gemini_api_key == "test_gemini_123"
    assert settings.log_level == "DEBUG"
    assert settings.max_retries == 4
    assert settings.web_cors_origins == ["http://localhost:3000", "http://127.0.0.1:8000"]


def test_redact_secrets_and_filter():
    secret = "my_super_secret_token_999"
    text = f"Using api_key=abc12345 and {secret} with AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz12"
    redacted = redact_secrets(text, extra_secrets=[secret])
    assert secret not in redacted
    assert "abc12345" not in redacted
    assert "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz12" not in redacted

    filt = SecretRedactingFilter(secrets=[secret])
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="",
        lineno=1,
        msg="Token: %s",
        args=(secret,),
        exc_info=None,
    )
    assert filt.filter(record) is True
    assert secret not in record.args[0]
