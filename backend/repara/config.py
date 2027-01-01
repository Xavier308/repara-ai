from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://repara:repara@localhost:5432/repara"
    static_dir: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"

    # Obligatorio para la API: se valida al arrancar.
    jwt_secret: SecretStr | None = Field(default=None, min_length=32)
    # Cabecera con la IP real detrás del proxy de Railway (X-Real-IP). Vacía en local.
    client_ip_header: str | None = None

    # Sin clave, las cuentas se crean sin verificar el email.
    emailit_api_key: SecretStr | None = None
    email_from: str = "Repara AI <repara@xavierjcruz.dev>"
    # Dirección de la app en los enlaces e imágenes de los emails, sin barra final.
    public_url: str = "https://repara.xavierjcruz.dev"

    # A dónde escribe quien pide quitar una foto suya. Es público.
    report_email: str | None = None

    # Sin clave, los manuales se leen pero no se les hace índice.
    openrouter_api_key: SecretStr | None = None
    llm_model: str = "mistralai/mistral-5-flash"
    llm_fallback_model: str = "deepseek/deepseek-v4.1-flash-1214"
    # Nombre de una evaluación del asistente. Uno nuevo la corre una vez, y gasta créditos.
    evaluation: str = ""
    speech_model: str = "elevenlabs/scribe-v3"
    speech_fallback_model: str = "openai/gpt-transcribe"

    # Modelo de la búsqueda por significado. Si no está, se busca solo por palabras.
    model_dir: Path = Path(__file__).resolve().parents[1] / "models" / "multilingual-e5-small"

    bucket_name: str | None = None
    bucket_endpoint: str | None = None
    bucket_region: str = "auto"
    bucket_access_key_id: str | None = None
    bucket_secret_access_key: SecretStr | None = None
    # Dirección que ve el navegador, si es distinta de la que usa la API (Docker local).
    bucket_public_endpoint: str | None = None
    # Solo en local: crea el bucket al arrancar. En Railway ya existe.
    bucket_create: bool = False
    bucket_url_style: Literal["virtual", "path"] = "virtual"

    max_image_bytes: int = 5 * 1024 * 1024
    max_pdf_bytes: int = 20 * 1024 * 1024
    max_user_bytes: int = 200 * 1024 * 1024

    @field_validator("database_url")
    @classmethod
    def use_asyncpg(cls, url: str) -> str:
        """Railway entrega `postgresql://`; SQLAlchemy async necesita el driver explícito."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+asyncpg://" + url.removeprefix(prefix)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
