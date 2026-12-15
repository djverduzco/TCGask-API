"""Configuración base leída de variables de entorno (o de un archivo .env)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    log_level: str = "INFO"
    # memory:// usa una caché en memoria (útil sin Docker y en pruebas).
    redis_url: str = "memory://"
