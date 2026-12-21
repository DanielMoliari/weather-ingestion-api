from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.integration.conftest import AppFactory, make_settings, wrap_fake
from weather_api.app import create_app
from weather_api.db.models import Location
from weather_api.readings.repository import ReadingsRepository

pytestmark = pytest.mark.integration

PROBLEM = "application/problem+json"


async def create(client: httpx.AsyncClient, body: dict[str, Any], **params: Any) -> dict[str, Any]:
    response = await client.post("/api/v1/locations", json=body, params=params)
    assert response.status_code in (200, 201), response.text
    data: dict[str, Any] = response.json()
    return data


def observation(
    location_id: int, observed_at: datetime, temp: float, **extra: Any
) -> dict[str, Any]:
    return {
        "location_id": location_id,
        "observed_at": observed_at,
        "fetched_at": observed_at,
        "temperature_c": temp,
        "feels_like_c": temp,
        "temp_min_c": temp,
        "temp_max_c": temp,
        "pressure_hpa": 1012,
        "humidity_pct": extra.pop("humidity", 70),
        "wind_speed_ms": 2.0,
        "wind_direction_deg": 90,
        "wind_gust_ms": None,
        "cloudiness_pct": 20,
        "visibility_m": 10000,
        "condition_id": 800,
        "condition_main": extra.pop("main", "Clear"),
        "condition_description": "céu limpo",
        "condition_icon": "01d",
        "rain_1h_mm": extra.pop("rain", None),
        "snow_1h_mm": None,
        "sunrise_at": None,
        "sunset_at": None,
        "raw": {},
    }


async def seed_location(
    sessionmaker: async_sessionmaker[AsyncSession], offset: int | None = -10800
) -> int:
    async with sessionmaker() as session, session.begin():
        location = Location(
            name="Teste",
            country="BR",
            latitude=-10.0,
            longitude=-50.0,
            timezone_offset_seconds=offset,
        )
        session.add(location)
        await session.flush()
        return location.id


async def test_create_location_by_city_ingests_immediately(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/locations", json={"city": "São Paulo,BR"})

    assert response.status_code == 201
    body = response.json()
    assert response.headers["location"] == f"/api/v1/locations/{body['id']}"
    assert body["name"] == "São Paulo"
    assert body["timezone_offset_seconds"] == -10800
    latest = await client.get(f"/api/v1/locations/{body['id']}/weather/latest")
    assert latest.status_code == 200
    assert latest.json()["condition_description"]


async def test_creating_the_same_place_again_returns_200(client: httpx.AsyncClient) -> None:
    first = await client.post("/api/v1/locations", json={"city": "Recife,BR"})
    again = await client.post("/api/v1/locations", json={"city": "Recife,BR"})

    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]


async def test_create_by_coordinates_and_by_zip(client: httpx.AsyncClient) -> None:
    by_coords = await create(client, {"latitude": -22.9068, "longitude": -43.1729}, ingest=False)
    by_zip = await create(client, {"zip_code": "01310", "country": "br"}, ingest=False)

    assert by_coords["name"] == "Rio de Janeiro"
    assert (by_coords["latitude"], by_coords["longitude"]) == (-22.9068, -43.1729)
    assert by_coords["timezone_offset_seconds"] is None
    assert by_zip["name"] == "São Paulo"
    assert by_zip["country"] == "BR"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"city": "Atlantida,XX"}, "place_not_found"),
        ({"zip_code": "99999", "country": "BR"}, "place_not_found"),
        ({"latitude": 0.0, "longitude": -160.0}, "place_not_found"),
    ],
)
async def test_unknown_places_are_404(
    client: httpx.AsyncClient, body: dict[str, Any], code: str
) -> None:
    response = await client.post("/api/v1/locations", json=body)

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["code"] == code


async def test_validation_errors_use_problem_details(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/locations", json={"city": "Recife", "latitude": 1, "longitude": 2}
    )

    assert response.status_code == 422
    problem = response.json()
    assert problem["code"] == "validation_error"
    assert problem["errors"][0]["message"].startswith("Value error, informe só um modo")


async def test_list_get_and_delete(client: httpx.AsyncClient) -> None:
    ids = [
        (await create(client, {"city": city}, ingest=False))["id"]
        for city in ("Curitiba,BR", "Manaus,BR", "Salvador,BR")
    ]

    page = (await client.get("/api/v1/locations", params={"limit": 2, "offset": 1})).json()
    deleted = await client.delete(f"/api/v1/locations/{ids[0]}")
    missing = await client.get(f"/api/v1/locations/{ids[0]}")
    deleted_again = await client.delete(f"/api/v1/locations/{ids[0]}")

    assert page["total"] == 3
    assert [i["id"] for i in page["items"]] == ids[1:]
    assert deleted.status_code == 204
    assert missing.status_code == 404
    assert missing.json()["code"] == "location_not_found"
    assert deleted_again.status_code == 404


async def test_weather_history_keyset_pagination(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    location_id = await seed_location(sessionmaker)
    base = datetime(2026, 12, 1, tzinfo=UTC)
    async with sessionmaker() as session, session.begin():
        for i in range(5):
            await ReadingsRepository(session).insert_observation(
                observation(location_id, base + timedelta(hours=i), 20 + i)
            )

    seen: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, Any] = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await client.get(f"/api/v1/locations/{location_id}/weather", params=params)).json()
        seen += [item["observed_at"] for item in page["items"]]
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert pages == 3
    assert seen == sorted(seen, reverse=True)
    assert len(set(seen)) == 5


async def test_weather_history_time_window(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    location_id = await seed_location(sessionmaker)
    base = datetime(2026, 12, 1, tzinfo=UTC)
    async with sessionmaker() as session, session.begin():
        for i in range(6):
            await ReadingsRepository(session).insert_observation(
                observation(location_id, base + timedelta(hours=i), 20)
            )

    response = await client.get(
        f"/api/v1/locations/{location_id}/weather",
        params={"start": "2026-12-01T02:00:00Z", "end": "2026-12-01T01:00:00-03:00"},
    )

    assert [i["observed_at"] for i in response.json()["items"]] == [
        "2026-12-01T03:00:00Z",
        "2026-12-01T02:00:00Z",
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"start": "2026-12-01T02:00:00"},
        {"start": "2026-12-02T00:00:00Z", "end": "2026-12-01T00:00:00Z"},
        {"limit": 0},
        {"limit": 1001},
    ],
)
async def test_invalid_query_parameters(
    client: httpx.AsyncClient,
    sessionmaker: async_sessionmaker[AsyncSession],
    params: dict[str, Any],
) -> None:
    location_id = await seed_location(sessionmaker)

    response = await client.get(f"/api/v1/locations/{location_id}/weather", params=params)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM


async def test_daily_summary_groups_by_local_day(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    location_id = await seed_location(sessionmaker, offset=-10800)
    rows = [
        (datetime(2026, 12, 20, 2, 30, tzinfo=UTC), 18.0, "Rain", 1.5),
        (datetime(2026, 12, 20, 12, 0, tzinfo=UTC), 25.0, "Clear", None),
        (datetime(2026, 12, 20, 15, 0, tzinfo=UTC), 29.0, "Clear", None),
        (datetime(2026, 12, 20, 18, 0, tzinfo=UTC), 27.0, "Clouds", 0.4),
    ]
    async with sessionmaker() as session, session.begin():
        for moment, temp, main, rain in rows:
            await ReadingsRepository(session).insert_observation(
                observation(location_id, moment, temp, main=main, rain=rain)
            )

    response = await client.get(
        f"/api/v1/locations/{location_id}/weather/daily",
        params={"start_date": "2026-12-19", "end_date": "2026-12-20"},
    )

    body = response.json()
    assert body["timezone_offset_seconds"] == -10800
    assert body["days"] == [
        {
            "day": "2026-12-19",
            "observations": 1,
            "temperature_min_c": 18.0,
            "temperature_max_c": 18.0,
            "temperature_avg_c": 18.0,
            "humidity_avg_pct": 70.0,
            "rain_1h_max_mm": 1.5,
            "predominant_condition": "Rain",
        },
        {
            "day": "2026-12-20",
            "observations": 3,
            "temperature_min_c": 25.0,
            "temperature_max_c": 29.0,
            "temperature_avg_c": 27.0,
            "humidity_avg_pct": 70.0,
            "rain_1h_max_mm": 0.4,
            "predominant_condition": "Clear",
        },
    ]


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-12-20", "end_date": "2026-12-19"},
        {"start_date": "2026-01-01", "end_date": "2026-12-31"},
    ],
)
async def test_daily_summary_rejects_bad_ranges(
    client: httpx.AsyncClient,
    sessionmaker: async_sessionmaker[AsyncSession],
    params: dict[str, str],
) -> None:
    location_id = await seed_location(sessionmaker)

    response = await client.get(f"/api/v1/locations/{location_id}/weather/daily", params=params)

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_range"


async def test_forecast_and_air_quality_endpoints(client: httpx.AsyncClient) -> None:
    location = await create(client, {"city": "Porto Alegre,BR"})
    base = f"/api/v1/locations/{location['id']}"

    forecast = (
        await client.get(f"{base}/forecast", params={"start": "2000-01-01T00:00:00Z"})
    ).json()
    air_latest = await client.get(f"{base}/air-quality/latest")
    air_forecast = (await client.get(f"{base}/air-quality/forecast")).json()
    backfill = await client.post(f"{base}/air-quality/backfill", json={"days": 1})
    history = (await client.get(f"{base}/air-quality", params={"limit": 1000})).json()

    times = [i["forecast_for"] for i in forecast["items"]]
    assert len(times) == 40
    assert times == sorted(times)
    assert 1 <= air_latest.json()["aqi"] <= 5
    assert len(air_forecast["items"]) == 96
    assert backfill.status_code == 200
    assert len(history["items"]) == 1 + backfill.json()["inserted"]


async def test_no_data_yet_is_a_clear_404(client: httpx.AsyncClient) -> None:
    location = await create(client, {"city": "Tokyo,JP"}, ingest=False)

    response = await client.get(f"/api/v1/locations/{location['id']}/weather/latest")

    assert response.status_code == 404
    assert response.json()["code"] == "no_data"


async def test_ingestion_endpoints(client: httpx.AsyncClient) -> None:
    location = await create(client, {"city": "Florianópolis,BR"}, ingest=False)

    run = await client.post(
        "/api/v1/ingestions", json={"location_ids": [location["id"]], "sources": ["weather"]}
    )
    listed = (await client.get("/api/v1/ingestions")).json()
    detail = await client.get(f"/api/v1/ingestions/{run.json()['id']}")
    missing = await client.get("/api/v1/ingestions/999")

    assert run.status_code == 201
    assert run.json()["status"] == "succeeded"
    assert set(run.json()["stats"]) == {"weather"}
    assert listed[0]["id"] == run.json()["id"]
    assert detail.status_code == 200
    assert missing.json()["code"] == "ingestion_run_not_found"


async def test_ingestion_rejects_unknown_source(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/ingestions", json={"sources": ["uv_index"]})

    assert response.status_code == 422


async def test_admin_token_protects_only_writes(make_client: AppFactory) -> None:
    client = await make_client(admin_token="segredo")

    anonymous = await client.post("/api/v1/locations", json={"city": "Recife,BR"})
    wrong = await client.post(
        "/api/v1/locations",
        json={"city": "Recife,BR"},
        headers={"Authorization": "Bearer outro"},
    )
    right = await client.post(
        "/api/v1/locations",
        json={"city": "Recife,BR"},
        params={"ingest": False},
        headers={"Authorization": "Bearer segredo"},
    )
    reading = await client.get("/api/v1/locations")

    assert anonymous.status_code == 401
    assert anonymous.headers["www-authenticate"] == "Bearer"
    assert wrong.status_code == 401
    assert right.status_code == 201
    assert reading.status_code == 200


async def test_upstream_auth_failure_becomes_502(make_client: AppFactory) -> None:
    def invalid_key(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"cod": 401, "message": "Invalid API key."})

    client = await make_client(invalid_key)

    response = await client.get("/api/v1/geocoding/direct", params={"q": "Recife"})

    assert response.status_code == 502
    assert response.json()["code"] == "openweather_auth"
    assert response.json()["detail"] == "Invalid API key."


async def test_upstream_rate_limit_becomes_503_with_retry_after(make_client: AppFactory) -> None:
    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "42"}, json={"cod": 429, "message": "x"})

    client = await make_client(limited)

    response = await client.get("/api/v1/geocoding/reverse", params={"lat": 1, "lon": 1})

    assert response.status_code == 503
    assert response.headers["retry-after"] == "42"
    assert response.json()["code"] == "openweather_rate_limited"


async def test_geocoding_passthrough(make_client: AppFactory) -> None:
    calls: list[str] = []

    def spy(request: httpx.Request) -> httpx.Response | None:
        calls.append(request.url.path)
        return None

    client = await make_client(wrap_fake(spy))

    direct = await client.get("/api/v1/geocoding/direct", params={"q": "curitiba", "limit": 1})
    zip_code = await client.get(
        "/api/v1/geocoding/zip", params={"zip_code": "E14", "country": "gb"}
    )

    assert direct.json()[0]["state"] == "Paraná"
    assert zip_code.json()["name"] == "London"
    assert calls == ["/geo/1.0/direct", "/geo/1.0/zip"]


async def test_request_id_is_echoed(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/locations/123", headers={"X-Request-ID": "abc-123"})

    assert response.headers["x-request-id"] == "abc-123"
    assert response.json()["request_id"] == "abc-123"


async def test_unsafe_request_id_is_replaced(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": "<script>"})

    assert response.headers["x-request-id"] != "<script>"
    assert len(response.headers["x-request-id"]) == 32


async def test_health_endpoints(client: httpx.AsyncClient) -> None:
    live = await client.get("/health/live")
    ready = await client.get("/health/ready")

    assert live.json() == {"status": "ok"}
    assert ready.json() == {"status": "ok", "database": "up", "openweather_mode": "fake"}


async def test_openapi_documents_every_route(client: httpx.AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()

    assert len(spec["paths"]) == 18
    assert "Problem" in spec["components"]["schemas"]


async def test_database_down_is_503_not_500() -> None:
    settings = make_settings(database_url="postgresql+asyncpg://weather:weather@127.0.0.1:1/nada")
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://testserver") as client,
    ):
        ready = await client.get("/health/ready")
        listing = await client.get("/api/v1/locations")

    assert ready.status_code == 503
    assert ready.json()["database"] == "down"
    assert listing.status_code == 503
    assert listing.headers["retry-after"] == "5"
    assert listing.json()["code"] == "database_unavailable"


async def test_coordinates_are_rounded_so_near_duplicates_collapse(
    client: httpx.AsyncClient,
) -> None:
    first = await client.post(
        "/api/v1/locations",
        json={"latitude": -22.906812, "longitude": -43.172934},
        params={"ingest": False},
    )
    second = await client.post(
        "/api/v1/locations",
        json={"latitude": -22.906849, "longitude": -43.172901},
        params={"ingest": False},
    )

    assert (first.json()["latitude"], first.json()["longitude"]) == (-22.9068, -43.1729)
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]


async def test_overview_lists_every_location_with_its_latest_readings(
    client: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    with_data = await create(client, {"city": "Recife,BR"})
    without_data = await create(client, {"city": "Lisboa,PT"}, ingest=False)
    async with sessionmaker() as session, session.begin():
        await ReadingsRepository(session).insert_observation(
            observation(with_data["id"], datetime(2000, 1, 1, tzinfo=UTC), -5.0)
        )

    response = await client.get("/api/v1/overview")

    items = {item["location"]["id"]: item for item in response.json()["items"]}
    assert [item["location"]["name"] for item in response.json()["items"]] == ["Lisboa", "Recife"]
    assert items[with_data["id"]]["weather"]["temperature_c"] != -5.0
    assert 1 <= items[with_data["id"]]["air_quality"]["aqi"] <= 5
    assert items[without_data["id"]]["weather"] is None
    assert items[without_data["id"]]["air_quality"] is None
