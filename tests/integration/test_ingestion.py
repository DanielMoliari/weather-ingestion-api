import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.integration.conftest import FIXED_NOW, ContainerFactory, wrap_fake
from weather_api.container import Container
from weather_api.db.models import (
    AirQualityReading,
    ForecastEntry,
    IngestionRun,
    Location,
    WeatherObservation,
)
from weather_api.errors import IngestionInProgressError, LocationNotFoundError
from weather_api.locations.schemas import LocationCreate
from weather_api.openweather.fake import build_fake_transport

pytestmark = pytest.mark.integration


async def count(sm: async_sessionmaker[AsyncSession], model: type[object]) -> int:
    async with sm() as session:
        return await session.scalar(select(func.count()).select_from(model)) or 0


async def add(container: Container, city: str) -> Location:
    location, _ = await container.locations.create(LocationCreate(city=city))
    return location


async def test_full_ingestion_stores_every_source(
    container: Container, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sp = await add(container, "São Paulo,BR")
    await add(container, "Recife,BR")

    run = await container.ingestion.run("cli")

    assert run.status == "succeeded"
    assert run.locations_total == 2
    assert run.stats["weather"]["inserted"] == 2
    assert run.stats["forecast"]["inserted"] == 80
    assert run.stats["air_quality"]["inserted"] == 2
    assert await count(sessionmaker, WeatherObservation) == 2
    assert await count(sessionmaker, ForecastEntry) == 80
    assert await count(sessionmaker, AirQualityReading) == 2
    refreshed = await container.locations.get(sp.id)
    assert refreshed.timezone_offset_seconds == -10800


async def test_ingestion_is_idempotent(
    container: Container, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await add(container, "Curitiba,BR")
    await container.ingestion.run("cli")

    second = await container.ingestion.run("cli")

    assert second.stats["weather"] == {"inserted": 0, "updated": 0, "unchanged": 1, "failed": 0}
    assert second.stats["forecast"]["updated"] == 40
    assert second.stats["air_quality"]["unchanged"] == 1
    assert await count(sessionmaker, WeatherObservation) == 1
    assert await count(sessionmaker, ForecastEntry) == 40


async def test_one_failing_source_does_not_abort_the_run(
    make_container: ContainerFactory, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    def broken_forecast_for_recife(request: httpx.Request) -> httpx.Response | None:
        lat = float(request.url.params.get("lat", 0))
        if request.url.path == "/data/2.5/forecast" and lat > -9:
            return httpx.Response(500, json={"cod": 500, "message": "Internal error"})
        return None

    container = make_container(wrap_fake(broken_forecast_for_recife))
    await add(container, "São Paulo,BR")
    recife = await add(container, "Recife,BR")

    run = await container.ingestion.run("api")

    assert run.status == "partial"
    assert run.stats["forecast"]["failed"] == 1
    assert run.stats["weather"]["inserted"] == 2
    assert len(run.errors) == 1
    assert run.errors[0]["location_id"] == recife.id
    assert run.errors[0]["source"] == "forecast"
    assert "OpenWeatherUnavailableError" in run.errors[0]["error"]
    assert await count(sessionmaker, ForecastEntry) == 40


async def test_everything_failing_marks_the_run_failed(make_container: ContainerFactory) -> None:
    def invalid_key(request: httpx.Request) -> httpx.Response | None:
        if request.url.path.startswith("/data/"):
            return httpx.Response(401, json={"cod": 401, "message": "Invalid API key."})
        return None

    container = make_container(wrap_fake(invalid_key))
    await add(container, "Manaus,BR")

    run = await container.ingestion.run("scheduler")

    assert run.status == "failed"
    assert {e["source"] for e in run.errors} == {"weather", "forecast", "air_quality"}
    assert all("OpenWeatherAuthError" in e["error"] for e in run.errors)


async def test_only_one_ingestion_runs_at_a_time(make_container: ContainerFactory) -> None:
    fake = build_fake_transport(clock=lambda: FIXED_NOW)

    async def slow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/data/2.5/weather":
            await asyncio.sleep(0.3)
        return fake.handle_request(request)

    first = make_container(slow)
    second = make_container(slow)
    await add(first, "Salvador,BR")

    results = await asyncio.gather(
        first.ingestion.run("scheduler"), second.ingestion.run("api"), return_exceptions=True
    )

    assert sum(isinstance(r, IngestionRun) for r in results) == 1
    assert sum(isinstance(r, IngestionInProgressError) for r in results) == 1


async def test_crash_marks_the_run_failed_and_releases_the_lock(
    make_container: ContainerFactory, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    def explode(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("bug")

    broken = make_container(explode)
    healthy = make_container()
    await add(healthy, "Fortaleza,BR")

    with pytest.raises(RuntimeError):
        await broken.ingestion.run("cli")

    async with sessionmaker() as session:
        crashed = await session.get(IngestionRun, 1)
    assert crashed is not None
    assert crashed.status == "failed"
    assert crashed.errors == [{"source": "process", "error": "RuntimeError: bug"}]
    run = await healthy.ingestion.run("cli")
    assert run.status == "succeeded"


async def test_runs_left_running_by_a_dead_process_are_closed(
    container: Container, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with sessionmaker() as session, session.begin():
        session.add(IngestionRun(trigger="scheduler", status="running", locations_total=3))

    await container.ingestion.run("cli")

    async with sessionmaker() as session:
        orphan = await session.get(IngestionRun, 1)
    assert orphan is not None
    assert orphan.status == "failed"
    assert orphan.finished_at is not None


async def test_air_quality_backfill_is_idempotent(container: Container) -> None:
    location = await add(container, "Brasília,BR")

    first = await container.ingestion.backfill_air_quality(location.id, days=2)
    second = await container.ingestion.backfill_air_quality(location.id, days=2)

    assert first.inserted >= 47
    assert second.inserted == 0
    assert second.unchanged == first.inserted


async def test_backfill_unknown_location(container: Container) -> None:
    with pytest.raises(LocationNotFoundError):
        await container.ingestion.backfill_air_quality(404, days=1)


async def test_deleting_a_location_cascades(
    container: Container, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    location = await add(container, "Teresina,BR")
    await container.ingestion.run("cli")

    await container.locations.delete(location.id)

    assert await count(sessionmaker, WeatherObservation) == 0
    assert await count(sessionmaker, ForecastEntry) == 0
    assert await count(sessionmaker, AirQualityReading) == 0


async def test_same_place_twice_returns_the_existing_row(container: Container) -> None:
    first, created_first = await container.locations.create(LocationCreate(city="Lisbon,PT"))
    second, created_second = await container.locations.create(LocationCreate(city="lisbon,pt"))

    assert (created_first, created_second) == (True, False)
    assert first.id == second.id


async def test_database_enforces_value_ranges(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session, session.begin():
        session.add(Location(name="X", country="BR", latitude=0, longitude=0))
    with pytest.raises(Exception, match="aqi_range"):
        async with sessionmaker() as session, session.begin():
            await session.execute(
                text(
                    "INSERT INTO air_quality_readings (location_id, observed_at, fetched_at, aqi, "
                    "co, no, no2, o3, so2, pm2_5, pm10, nh3, raw) VALUES "
                    "(1, :t, :t, 9, 0, 0, 0, 0, 0, 0, 0, 0, '{}')"
                ),
                {"t": datetime(2026, 1, 1, tzinfo=UTC)},
            )
