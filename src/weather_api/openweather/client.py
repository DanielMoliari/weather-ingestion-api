import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar

import httpx
from pydantic import TypeAdapter, ValidationError

from weather_api.openweather.errors import (
    OpenWeatherAuthError,
    OpenWeatherBadRequestError,
    OpenWeatherContractError,
    OpenWeatherError,
    OpenWeatherNotFoundError,
    OpenWeatherRateLimitError,
    OpenWeatherUnavailableError,
)
from weather_api.openweather.rate_limit import TokenBucket
from weather_api.openweather.schemas import (
    AirPollution,
    CurrentWeather,
    ErrorBody,
    Forecast,
    GeoLocation,
    ZipLocation,
)

T = TypeVar("T")

logger = logging.getLogger(__name__)

CURRENT_WEATHER = "/data/2.5/weather"
FORECAST = "/data/2.5/forecast"
AIR_POLLUTION = "/data/2.5/air_pollution"
AIR_POLLUTION_FORECAST = "/data/2.5/air_pollution/forecast"
AIR_POLLUTION_HISTORY = "/data/2.5/air_pollution/history"
GEO_DIRECT = "/geo/1.0/direct"
GEO_REVERSE = "/geo/1.0/reverse"
GEO_ZIP = "/geo/1.0/zip"

_GEO_LIST = TypeAdapter(list[GeoLocation])
_RAW: TypeAdapter[Any] = TypeAdapter(Any)
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class RetryPolicy:
    def __init__(
        self,
        max_retries: int,
        *,
        base_delay: float = 0.5,
        max_delay: float = 8.0,
        rng: random.Random | None = None,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._rng = rng or random.Random()

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return min(retry_after, self.max_delay * 4)
        ceiling = min(self.max_delay, self.base_delay * (2**attempt))
        return self._rng.uniform(0, ceiling)


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _error_message(response: httpx.Response) -> str:
    try:
        body = ErrorBody.model_validate(response.json())
    except (ValueError, ValidationError):
        return response.reason_phrase or f"HTTP {response.status_code}"
    return body.message or response.reason_phrase or f"HTTP {response.status_code}"


class OpenWeatherClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        api_key: str,
        limiter: TokenBucket,
        retry: RetryPolicy,
        lang: str = "pt_br",
        units: str = "metric",
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not api_key:
            raise ValueError("api_key vazia")
        self._http = http
        self._api_key = api_key
        self._limiter = limiter
        self._retry = retry
        self._lang = lang
        self._units = units
        self._sleep = sleep

    @property
    def lang(self) -> str:
        return self._lang

    async def current_weather(self, lat: float, lon: float) -> CurrentWeather:
        params = {"lat": lat, "lon": lon, "units": self._units, "lang": self._lang}
        return await self._get(CURRENT_WEATHER, params, TypeAdapter(CurrentWeather))

    async def forecast(self, lat: float, lon: float, count: int | None = None) -> Forecast:
        params: dict[str, Any] = {"lat": lat, "lon": lon, "units": self._units, "lang": self._lang}
        if count is not None:
            params["cnt"] = count
        return await self._get(FORECAST, params, TypeAdapter(Forecast))

    async def air_pollution(self, lat: float, lon: float) -> AirPollution:
        return await self._get(AIR_POLLUTION, {"lat": lat, "lon": lon}, TypeAdapter(AirPollution))

    async def air_pollution_forecast(self, lat: float, lon: float) -> AirPollution:
        params = {"lat": lat, "lon": lon}
        return await self._get(AIR_POLLUTION_FORECAST, params, TypeAdapter(AirPollution))

    async def air_pollution_history(
        self, lat: float, lon: float, start: int, end: int
    ) -> AirPollution:
        if end <= start:
            raise ValueError("end precisa ser maior que start")
        params = {"lat": lat, "lon": lon, "start": start, "end": end}
        return await self._get(AIR_POLLUTION_HISTORY, params, TypeAdapter(AirPollution))

    async def geocode(self, query: str, limit: int = 5) -> list[GeoLocation]:
        return await self._get(GEO_DIRECT, {"q": query, "limit": limit}, _GEO_LIST)

    async def reverse_geocode(self, lat: float, lon: float, limit: int = 1) -> list[GeoLocation]:
        return await self._get(GEO_REVERSE, {"lat": lat, "lon": lon, "limit": limit}, _GEO_LIST)

    async def geocode_zip(self, zip_code: str, country: str) -> ZipLocation:
        params = {"zip": f"{zip_code},{country}"}
        return await self._get(GEO_ZIP, params, TypeAdapter(ZipLocation))

    async def raw(self, path: str, params: Mapping[str, Any]) -> Any:
        return await self._get(path, params, _RAW)

    async def _get(self, path: str, params: Mapping[str, Any], adapter: TypeAdapter[T]) -> T:
        query = {**params, "appid": self._api_key}
        attempt = 0
        while True:
            try:
                return await self._attempt(path, query, adapter)
            except (OpenWeatherRateLimitError, OpenWeatherUnavailableError) as exc:
                if attempt >= self._retry.max_retries:
                    raise
                retry_after = (
                    exc.retry_after if isinstance(exc, OpenWeatherRateLimitError) else None
                )
                delay = self._retry.delay(attempt, retry_after)
                logger.warning(
                    "openweather_retry",
                    extra={
                        "endpoint": path,
                        "attempt": attempt + 1,
                        "delay_s": round(delay, 3),
                        "reason": exc.message,
                    },
                )
                await self._sleep(delay)
                attempt += 1

    async def _attempt(self, path: str, query: Mapping[str, Any], adapter: TypeAdapter[T]) -> T:
        await self._limiter.acquire()
        try:
            response = await self._http.get(path, params=query)
        except httpx.TimeoutException as exc:
            raise OpenWeatherUnavailableError("timeout", endpoint=path) from exc
        except httpx.TransportError as exc:
            raise OpenWeatherUnavailableError(type(exc).__name__, endpoint=path) from exc

        status = response.status_code
        if status == 200:
            try:
                return adapter.validate_python(response.json())
            except (ValueError, ValidationError) as exc:
                raise OpenWeatherContractError(
                    f"resposta fora do contrato: {exc}", status_code=status, endpoint=path
                ) from exc

        message = _error_message(response)
        if status == 401:
            raise OpenWeatherAuthError(message, status_code=status, endpoint=path)
        if status == 404:
            raise OpenWeatherNotFoundError(message, status_code=status, endpoint=path)
        if status == 429:
            retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            raise OpenWeatherRateLimitError(message, retry_after=retry_after, endpoint=path)
        if status in _RETRYABLE_STATUS:
            raise OpenWeatherUnavailableError(message, status_code=status, endpoint=path)
        if 400 <= status < 500:
            raise OpenWeatherBadRequestError(message, status_code=status, endpoint=path)
        raise OpenWeatherError(message, status_code=status, endpoint=path)
