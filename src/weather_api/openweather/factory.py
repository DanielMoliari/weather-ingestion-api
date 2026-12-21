import logging

import httpx

from weather_api.config import Settings
from weather_api.openweather.client import OpenWeatherClient, RetryPolicy
from weather_api.openweather.fake import FAKE_API_KEY, build_fake_transport
from weather_api.openweather.rate_limit import TokenBucket

logger = logging.getLogger(__name__)


def build_http_client(settings: Settings) -> httpx.AsyncClient:
    timeout = httpx.Timeout(settings.openweather_timeout_seconds, connect=5.0)
    limits = httpx.Limits(max_connections=settings.ingestion_concurrency * 2)
    headers = {"User-Agent": "weather-ingestion-api/1.0"}
    if settings.uses_fake_openweather:
        return httpx.AsyncClient(
            base_url=settings.openweather_base_url,
            transport=build_fake_transport(),
            timeout=timeout,
            headers=headers,
        )
    return httpx.AsyncClient(
        base_url=settings.openweather_base_url, timeout=timeout, limits=limits, headers=headers
    )


def build_openweather_client(settings: Settings, http: httpx.AsyncClient) -> OpenWeatherClient:
    fake = settings.uses_fake_openweather
    if fake:
        logger.warning(
            "openweather_fake_mode",
            extra={"detail": "sem OPENWEATHER_API_KEY: respostas simuladas no formato da API real"},
        )
    return OpenWeatherClient(
        http,
        api_key=FAKE_API_KEY if fake else settings.api_key_value,
        limiter=TokenBucket(settings.openweather_calls_per_minute),
        retry=RetryPolicy(settings.openweather_max_retries),
        lang=settings.openweather_lang,
    )
