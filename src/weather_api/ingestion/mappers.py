from datetime import UTC, datetime
from typing import Any

from weather_api.openweather.schemas import (
    AirItem,
    AirPollution,
    Condition,
    CurrentWeather,
    Forecast,
    ForecastItem,
    MainMetrics,
    Wind,
)


def from_unix(value: int) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def _metrics(
    main: MainMetrics, wind: Wind, clouds: int, visibility: int | None, condition: Condition
) -> dict[str, Any]:
    return {
        "temperature_c": main.temp,
        "feels_like_c": main.feels_like,
        "temp_min_c": main.temp_min,
        "temp_max_c": main.temp_max,
        "pressure_hpa": main.pressure,
        "humidity_pct": main.humidity,
        "wind_speed_ms": wind.speed,
        "wind_direction_deg": wind.deg,
        "wind_gust_ms": wind.gust,
        "cloudiness_pct": clouds,
        "visibility_m": visibility,
        "condition_id": condition.id,
        "condition_main": condition.main,
        "condition_description": condition.description,
        "condition_icon": condition.icon,
    }


def observation_row(
    location_id: int, payload: CurrentWeather, fetched_at: datetime
) -> dict[str, Any]:
    return {
        "location_id": location_id,
        "observed_at": from_unix(payload.dt),
        "fetched_at": fetched_at,
        **_metrics(
            payload.main, payload.wind, payload.clouds.all, payload.visibility, payload.weather[0]
        ),
        "rain_1h_mm": payload.rain.one_hour if payload.rain else None,
        "snow_1h_mm": payload.snow.one_hour if payload.snow else None,
        "sunrise_at": from_unix(payload.sys.sunrise) if payload.sys.sunrise else None,
        "sunset_at": from_unix(payload.sys.sunset) if payload.sys.sunset else None,
        "raw": payload.model_dump(mode="json", by_alias=True, exclude_none=True),
    }


def _forecast_row(location_id: int, item: ForecastItem, fetched_at: datetime) -> dict[str, Any]:
    return {
        "location_id": location_id,
        "forecast_for": from_unix(item.dt),
        "fetched_at": fetched_at,
        **_metrics(item.main, item.wind, item.clouds.all, item.visibility, item.weather[0]),
        "precipitation_probability": item.pop,
        "rain_3h_mm": item.rain.three_hours if item.rain else None,
        "snow_3h_mm": item.snow.three_hours if item.snow else None,
        "part_of_day": item.sys.pod,
        "raw": item.model_dump(mode="json", by_alias=True, exclude_none=True),
    }


def forecast_rows(
    location_id: int, payload: Forecast, fetched_at: datetime
) -> list[dict[str, Any]]:
    return [_forecast_row(location_id, item, fetched_at) for item in payload.list]


def _air_row(location_id: int, item: AirItem, fetched_at: datetime) -> dict[str, Any]:
    return {
        "location_id": location_id,
        "observed_at": from_unix(item.dt),
        "fetched_at": fetched_at,
        "aqi": item.main.aqi,
        **item.components.model_dump(),
        "raw": item.model_dump(mode="json"),
    }


def air_rows(location_id: int, payload: AirPollution, fetched_at: datetime) -> list[dict[str, Any]]:
    return [_air_row(location_id, item, fetched_at) for item in payload.list]
