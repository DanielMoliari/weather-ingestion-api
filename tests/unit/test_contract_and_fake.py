from typing import Any

import httpx
import pytest
from pydantic import TypeAdapter

from tests.support import ENDPOINTS, RECORDED, load_recorded, load_sample
from weather_api.openweather import client as ow
from weather_api.openweather.fake import FAKE_API_KEY, build_fake_transport
from weather_api.openweather.schemas import (
    AirPollution,
    CurrentWeather,
    Forecast,
    GeoLocation,
    ZipLocation,
)

ADAPTERS: dict[str, TypeAdapter[Any]] = {
    "current_weather": TypeAdapter(CurrentWeather),
    "forecast": TypeAdapter(Forecast),
    "geo_direct": TypeAdapter(list[GeoLocation]),
    "geo_reverse": TypeAdapter(list[GeoLocation]),
    "geo_zip": TypeAdapter(ZipLocation),
    "air_pollution": TypeAdapter(AirPollution),
    "air_pollution_forecast": TypeAdapter(AirPollution),
    "air_pollution_history": TypeAdapter(AirPollution),
}

FAKE_REQUESTS: dict[str, tuple[str, dict[str, Any]]] = {
    "current_weather": (ow.CURRENT_WEATHER, {"lat": -23.55, "lon": -46.63, "units": "metric"}),
    "forecast": (ow.FORECAST, {"lat": -23.55, "lon": -46.63, "units": "metric"}),
    "geo_direct": (ow.GEO_DIRECT, {"q": "Sao Paulo,BR", "limit": 5}),
    "geo_reverse": (ow.GEO_REVERSE, {"lat": -22.91, "lon": -43.2, "limit": 1}),
    "geo_zip": (ow.GEO_ZIP, {"zip": "01310,BR"}),
    "air_pollution": (ow.AIR_POLLUTION, {"lat": -23.55, "lon": -46.63}),
    "air_pollution_forecast": (ow.AIR_POLLUTION_FORECAST, {"lat": -23.55, "lon": -46.63}),
    "air_pollution_history": (
        ow.AIR_POLLUTION_HISTORY,
        {"lat": -23.55, "lon": -46.63, "start": 1_766_000_000, "end": 1_766_036_000},
    ),
}

NOW = 1_766_270_000.0


def fake_get(path: str, params: dict[str, Any], *, key: str = FAKE_API_KEY) -> httpx.Response:
    transport = build_fake_transport(clock=lambda: NOW)
    request = httpx.Request(
        "GET", "https://api.openweathermap.org" + path, params={**params, "appid": key}
    )
    return transport.handle_request(request)


def test_every_endpoint_has_a_sample_and_a_recording() -> None:
    assert set(ENDPOINTS) == set(ADAPTERS)
    assert {p.stem for p in RECORDED.glob("*.json")} == set(ADAPTERS)


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_documentation_samples_respect_the_contract(name: str) -> None:
    ADAPTERS[name].validate_python(load_sample(name))


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_recorded_responses_respect_the_contract(name: str) -> None:
    ADAPTERS[name].validate_python(load_recorded(name))


@pytest.mark.parametrize("name", sorted(FAKE_REQUESTS))
def test_fake_responses_respect_the_same_contract(name: str) -> None:
    path, params = FAKE_REQUESTS[name]

    response = fake_get(path, params)

    assert response.status_code == 200
    ADAPTERS[name].validate_python(response.json())


def test_fake_is_deterministic_within_the_same_update_window() -> None:
    path, params = FAKE_REQUESTS["current_weather"]

    first, second = fake_get(path, params).json(), fake_get(path, params).json()

    assert first == second
    assert first["dt"] % 600 == 0
    assert first["timezone"] == -10800
    assert first["name"] == "São Paulo"


def test_fake_forecast_has_forty_three_hour_steps() -> None:
    body = fake_get(*FAKE_REQUESTS["forecast"]).json()

    steps = [b["dt"] - a["dt"] for a, b in zip(body["list"], body["list"][1:], strict=False)]
    assert body["cnt"] == 40
    assert set(steps) == {10800}
    assert body["cod"] == "200"


def test_fake_history_is_hourly_inside_the_window() -> None:
    _, params = FAKE_REQUESTS["air_pollution_history"]

    items = fake_get(ow.AIR_POLLUTION_HISTORY, params).json()["list"]

    assert len(items) == 10
    assert all(params["start"] <= i["dt"] <= params["end"] for i in items)


def test_fake_rejects_wrong_key_like_the_real_api() -> None:
    response = fake_get(*FAKE_REQUESTS["current_weather"], key="outra")

    assert response.status_code == 401
    assert response.json()["cod"] == 401


@pytest.mark.parametrize(
    ("path", "params", "status", "body"),
    [
        (ow.GEO_DIRECT, {"q": "Atlantida"}, 200, []),
        (ow.GEO_ZIP, {"zip": "99999,BR"}, 404, {"cod": "404", "message": "not found"}),
        (
            ow.CURRENT_WEATHER,
            {"lat": 95, "lon": 0},
            400,
            {"cod": "400", "message": "wrong latitude"},
        ),
        (
            ow.CURRENT_WEATHER,
            {"lat": "x", "lon": 0},
            400,
            {"cod": "400", "message": "Nothing to geocode"},
        ),
        (ow.GEO_REVERSE, {"lat": 0, "lon": -160}, 200, []),
    ],
)
def test_fake_edge_cases(path: str, params: dict[str, Any], status: int, body: Any) -> None:
    response = fake_get(path, params)

    assert response.status_code == status
    assert response.json() == body


def test_aqi_as_float_is_accepted_as_integer() -> None:
    payload = load_sample("air_pollution_forecast")

    parsed = AirPollution.model_validate(payload)

    assert parsed.list[0].main.aqi == 1
    assert isinstance(parsed.list[0].main.aqi, int)


def test_unknown_fields_are_kept_for_the_raw_column() -> None:
    payload = {**load_sample("current_weather"), "novo_campo": {"x": 1}}

    dumped = CurrentWeather.model_validate(payload).model_dump(by_alias=True, exclude_none=True)

    assert dumped["novo_campo"] == {"x": 1}
    assert dumped["rain"] == {"1h": 2.73}


def test_place_name_follows_the_configured_language() -> None:
    places = ADAPTERS["geo_direct"].validate_python(load_sample("geo_direct"))

    assert places[0].name_in("pt_br") == "Londres"
    assert places[0].name_in("en") == "London"
    assert places[1].name_in("pt_br") == "London"
