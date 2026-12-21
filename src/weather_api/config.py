from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

OpenWeatherMode = Literal["auto", "live", "fake"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://weather:weather@localhost:5432/weather"
    database_pool_size: int = Field(default=5, ge=1, le=50)

    openweather_api_key: SecretStr | None = None
    openweather_mode: OpenWeatherMode = "auto"
    openweather_base_url: str = "https://api.openweathermap.org"
    openweather_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    openweather_max_retries: int = Field(default=3, ge=0, le=10)
    openweather_calls_per_minute: int = Field(default=50, ge=1, le=60)
    openweather_lang: str = "pt_br"

    ingestion_interval_seconds: int = Field(default=600, ge=60)
    ingestion_concurrency: int = Field(default=4, ge=1, le=20)

    admin_token: SecretStr | None = None

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    @model_validator(mode="after")
    def _require_key_in_live_mode(self) -> "Settings":
        if self.openweather_mode == "live" and not self.api_key_value:
            raise ValueError("OPENWEATHER_MODE=live exige OPENWEATHER_API_KEY")
        return self

    @property
    def api_key_value(self) -> str:
        if self.openweather_api_key is None:
            return ""
        return self.openweather_api_key.get_secret_value().strip()

    @property
    def uses_fake_openweather(self) -> bool:
        if self.openweather_mode == "fake":
            return True
        return self.openweather_mode == "auto" and not self.api_key_value


@lru_cache
def get_settings() -> Settings:
    return Settings()
