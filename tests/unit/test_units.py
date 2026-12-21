from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from tests.support import load_sample
from weather_api.config import Settings
from weather_api.errors import InvalidCursorError
from weather_api.http.pagination import decode_cursor, encode_cursor, next_cursor
from weather_api.ingestion.mappers import air_rows, forecast_rows, observation_row
from weather_api.ingestion.service import SourceOutcome, _status, _summarize
from weather_api.locations.schemas import LocationCreate
from weather_api.openweather.rate_limit import TokenBucket
from weather_api.openweather.schemas import AirPollution, CurrentWeather, Forecast
from weather_api.readings.repository import UpsertResult

FETCHED = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


async def test_token_bucket_allows_burst_then_spaces_calls() -> None:
    clock = FakeClock()
    bucket = TokenBucket(2, clock=clock, sleep=clock.sleep)

    waits = [await bucket.acquire() for _ in range(4)]

    assert waits[:2] == [0.0, 0.0]
    assert waits[2] == pytest.approx(30.0)
    assert waits[3] == pytest.approx(30.0)
    assert clock.now == pytest.approx(60.0)


async def test_token_bucket_refills_with_time() -> None:
    clock = FakeClock()
    bucket = TokenBucket(60, clock=clock, sleep=clock.sleep)
    for _ in range(60):
        await bucket.acquire()

    clock.now += 10

    assert [await bucket.acquire() for _ in range(10)] == [0.0] * 10
    assert await bucket.acquire() == pytest.approx(1.0)


def test_token_bucket_rejects_zero_rate() -> None:
    with pytest.raises(ValueError, match="calls_per_minute"):
        TokenBucket(0)


def test_observation_row_maps_units_and_optional_fields() -> None:
    payload = CurrentWeather.model_validate(load_sample("current_weather"))

    row = observation_row(7, payload, FETCHED)

    assert row["location_id"] == 7
    assert row["observed_at"] == datetime(2024, 9, 18, 11, 59, 18, tzinfo=UTC)
    assert row["rain_1h_mm"] == 2.73
    assert row["snow_1h_mm"] is None
    assert row["wind_gust_ms"] == 3.47
    assert row["condition_description"] == "moderate rain"
    assert row["raw"]["rain"] == {"1h": 2.73}


def test_observation_row_without_rain_or_gust() -> None:
    payload = load_sample("current_weather")
    del payload["rain"]
    del payload["wind"]["gust"]

    row = observation_row(1, CurrentWeather.model_validate(payload), FETCHED)

    assert row["rain_1h_mm"] is None
    assert row["wind_gust_ms"] is None


def test_forecast_rows_keep_probability_and_three_hour_rain() -> None:
    rows = forecast_rows(1, Forecast.model_validate(load_sample("forecast")), FETCHED)

    assert [r["precipitation_probability"] for r in rows] == [0.32, 0.33]
    assert rows[0]["rain_3h_mm"] == 0.26
    assert rows[1]["part_of_day"] == "n"


def test_air_rows_flatten_components() -> None:
    rows = air_rows(1, AirPollution.model_validate(load_sample("air_pollution_history")), FETCHED)

    assert [r["aqi"] for r in rows] == [2, 3]
    assert rows[0]["pm2_5"] == 13.448
    assert rows[0]["observed_at"] == datetime(2020, 11, 27, 13, 0, tzinfo=UTC)


def test_summary_counts_and_status() -> None:
    outcomes = [
        SourceOutcome(1, "weather", result=UpsertResult(inserted=1)),
        SourceOutcome(2, "weather", result=UpsertResult(unchanged=1)),
        SourceOutcome(1, "forecast", result=UpsertResult(inserted=30, updated=10)),
        SourceOutcome(2, "forecast", error="OpenWeatherUnavailableError: timeout"),
    ]

    stats, errors = _summarize(outcomes)

    assert stats["weather"] == {"inserted": 1, "updated": 0, "unchanged": 1, "failed": 0}
    assert stats["forecast"] == {"inserted": 30, "updated": 10, "unchanged": 0, "failed": 1}
    assert errors == [
        {"location_id": 2, "source": "forecast", "error": "OpenWeatherUnavailableError: timeout"}
    ]
    assert _status(4, 0) == "succeeded"
    assert _status(4, 1) == "partial"
    assert _status(4, 4) == "failed"
    assert _status(0, 0) == "succeeded"


def test_cursor_round_trip_and_validation() -> None:
    moment = datetime(2026, 12, 20, 15, 30, tzinfo=UTC)

    assert decode_cursor(encode_cursor(moment)) == moment
    assert decode_cursor(None) is None
    for bad in ("lixo!", "bm9uZQ", encode_cursor(moment)[:-3] + "###"):
        with pytest.raises(InvalidCursorError):
            decode_cursor(bad)


def test_next_cursor_only_when_page_is_full() -> None:
    moments = [datetime(2026, 12, 20, h, tzinfo=UTC) for h in (3, 2, 1)]

    assert next_cursor(moments, limit=3) == encode_cursor(moments[-1])
    assert next_cursor(moments, limit=4) is None
    assert next_cursor([], limit=1) is None


@pytest.mark.parametrize(
    "body",
    [
        {"city": "Recife,BR"},
        {"latitude": -8.05, "longitude": -34.9},
        {"zip_code": "01310", "country": "BR"},
    ],
)
def test_location_create_accepts_one_mode(body: dict[str, object]) -> None:
    LocationCreate.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"city": "Recife", "latitude": 1, "longitude": 2},
        {"latitude": 1},
        {"zip_code": "01310"},
        {"latitude": 91, "longitude": 0},
        {"city": "Recife", "extra": 1},
        {"zip_code": "01310", "country": "BRA"},
    ],
)
def test_location_create_rejects_ambiguous_or_invalid(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        LocationCreate.model_validate(body)


def test_settings_pick_fake_mode_only_without_key() -> None:
    assert Settings(openweather_api_key=None).uses_fake_openweather
    assert Settings(openweather_api_key="   ").uses_fake_openweather
    assert not Settings(openweather_api_key="abc").uses_fake_openweather
    assert Settings(openweather_api_key="abc", openweather_mode="fake").uses_fake_openweather


def test_settings_live_mode_requires_key() -> None:
    with pytest.raises(ValidationError, match="OPENWEATHER_API_KEY"):
        Settings(openweather_mode="live", openweather_api_key=None)
