import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from tests.support import load_sample
from weather_api.logging import configure_logging
from weather_api.openweather.client import OpenWeatherClient, RetryPolicy
from weather_api.openweather.errors import (
    OpenWeatherAuthError,
    OpenWeatherBadRequestError,
    OpenWeatherContractError,
    OpenWeatherNotFoundError,
    OpenWeatherRateLimitError,
    OpenWeatherUnavailableError,
)
from weather_api.openweather.rate_limit import TokenBucket

API_KEY = "chave-secreta-de-teste"

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    def __init__(self, responses: list[httpx.Response | Exception]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses[min(len(self.requests) - 1, len(self.responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def make_client(handler: Handler, *, max_retries: int = 2) -> tuple[OpenWeatherClient, list[float]]:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    http = httpx.AsyncClient(
        base_url="https://api.openweathermap.org", transport=httpx.MockTransport(handler)
    )
    client = OpenWeatherClient(
        http,
        api_key=API_KEY,
        limiter=TokenBucket(60, sleep=fake_sleep),
        retry=RetryPolicy(max_retries, base_delay=0.5, max_delay=8),
        sleep=fake_sleep,
    )
    return client, sleeps


def ok(body: Any) -> httpx.Response:
    return httpx.Response(200, json=body)


async def test_current_weather_sends_key_units_and_language() -> None:
    recorder = Recorder([ok(load_sample("current_weather"))])
    client, _ = make_client(recorder)

    weather = await client.current_weather(-23.55, -46.63)

    params = recorder.requests[0].url.params
    assert recorder.requests[0].url.path == "/data/2.5/weather"
    assert params["appid"] == API_KEY
    assert params["units"] == "metric"
    assert params["lang"] == "pt_br"
    assert (params["lat"], params["lon"]) == ("-23.55", "-46.63")
    assert weather.rain is not None
    assert weather.rain.one_hour == 2.73


async def test_forecast_passes_count_only_when_given() -> None:
    recorder = Recorder([ok(load_sample("forecast"))])
    client, _ = make_client(recorder)

    await client.forecast(1, 2)
    await client.forecast(1, 2, count=8)

    assert "cnt" not in recorder.requests[0].url.params
    assert recorder.requests[1].url.params["cnt"] == "8"


async def test_retries_transient_5xx_then_succeeds() -> None:
    recorder = Recorder(
        [httpx.Response(503), httpx.Response(502), ok(load_sample("air_pollution"))]
    )
    client, sleeps = make_client(recorder, max_retries=2)

    result = await client.air_pollution(50, 50)

    assert len(recorder.requests) == 3
    assert len(sleeps) == 2
    assert all(0 <= s <= 8 for s in sleeps)
    assert result.list[0].main.aqi == 1


async def test_rate_limit_honours_retry_after() -> None:
    recorder = Recorder(
        [
            httpx.Response(429, headers={"Retry-After": "7"}, json={"cod": 429, "message": "x"}),
            ok(load_sample("geo_zip")),
        ]
    )
    client, sleeps = make_client(recorder)

    await client.geocode_zip("90210", "US")

    assert sleeps == [7.0]
    assert recorder.requests[0].url.params["zip"] == "90210,US"


async def test_gives_up_after_max_retries() -> None:
    recorder = Recorder([httpx.Response(429, json={"cod": 429, "message": "too many"})])
    client, sleeps = make_client(recorder, max_retries=2)

    with pytest.raises(OpenWeatherRateLimitError):
        await client.air_pollution(1, 1)

    assert len(recorder.requests) == 3
    assert len(sleeps) == 2


async def test_timeouts_are_retried_and_reported_as_unavailable() -> None:
    recorder = Recorder([httpx.ReadTimeout("lento")])
    client, _ = make_client(recorder, max_retries=1)

    with pytest.raises(OpenWeatherUnavailableError) as raised:
        await client.current_weather(1, 1)

    assert raised.value.message == "timeout"
    assert len(recorder.requests) == 2


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (401, {"cod": 401, "message": "Invalid API key."}, OpenWeatherAuthError),
        (404, {"cod": "404", "message": "city not found"}, OpenWeatherNotFoundError),
        (400, {"cod": "400", "message": "wrong latitude"}, OpenWeatherBadRequestError),
    ],
)
async def test_client_errors_are_not_retried(
    status: int, body: dict[str, Any], error: type[Exception]
) -> None:
    recorder = Recorder([httpx.Response(status, json=body)])
    client, sleeps = make_client(recorder)

    with pytest.raises(error) as raised:
        await client.current_weather(1, 1)

    assert len(recorder.requests) == 1
    assert sleeps == []
    assert raised.value.args[0] == body["message"]


async def test_error_without_json_body_uses_reason_phrase() -> None:
    client, _ = make_client(Recorder([httpx.Response(404, text="<html>")]))

    with pytest.raises(OpenWeatherNotFoundError, match="Not Found"):
        await client.current_weather(1, 1)


async def test_payload_outside_contract_is_not_retried() -> None:
    broken = load_sample("current_weather")
    del broken["main"]
    recorder = Recorder([ok(broken)])
    client, sleeps = make_client(recorder)

    with pytest.raises(OpenWeatherContractError):
        await client.current_weather(1, 1)

    assert len(recorder.requests) == 1
    assert sleeps == []


async def test_history_rejects_empty_window() -> None:
    client, _ = make_client(Recorder([ok({})]))

    with pytest.raises(ValueError, match="end"):
        await client.air_pollution_history(1, 1, start=100, end=100)


async def test_api_key_never_reaches_the_logs(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("DEBUG", "json")
    recorder = Recorder([httpx.Response(503), ok(load_sample("current_weather"))])
    client, _ = make_client(recorder)

    await client.current_weather(1, 1)

    output = capsys.readouterr().out
    assert "openweather_retry" in output
    assert API_KEY not in output
    assert API_KEY in str(recorder.requests[0].url)
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_retry_policy_backoff_is_bounded() -> None:
    policy = RetryPolicy(5, base_delay=0.5, max_delay=4)

    delays = [policy.delay(attempt) for attempt in range(10) for _ in range(20)]

    assert max(delays) <= 4
    assert policy.delay(0, retry_after=3) == 3
    assert policy.delay(0, retry_after=1000) == 16


def test_client_requires_a_key() -> None:
    with pytest.raises(ValueError, match="api_key"):
        OpenWeatherClient(
            httpx.AsyncClient(), api_key="", limiter=TokenBucket(1), retry=RetryPolicy(0)
        )
