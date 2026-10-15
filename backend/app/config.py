from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    cors_origins: str = "http://localhost:5173"
    contifico_base_url: str = "https://api.contifico.com"
    contifico_api_key: str = ""
    contifico_invoices_path: str = ""
    cron_secret: str = ""
    enable_internal_scheduler: bool = True

@lru_cache
def settings() -> Settings:
    return Settings()