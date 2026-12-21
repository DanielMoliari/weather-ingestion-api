import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from weather_api.db.models import IngestionRun, Location
from weather_api.errors import IngestionInProgressError, LocationNotFoundError
from weather_api.ingestion.mappers import air_rows, forecast_rows, observation_row
from weather_api.ingestion.repository import IngestionRunRepository
from weather_api.locations.repository import LocationRepository
from weather_api.openweather.client import OpenWeatherClient
from weather_api.openweather.errors import OpenWeatherError
from weather_api.readings.repository import ReadingsRepository, UpsertResult

logger = logging.getLogger(__name__)

Source = Literal["weather", "forecast", "air_quality"]
Trigger = Literal["api", "scheduler", "cli"]
ALL_SOURCES: tuple[Source, ...] = get_args(Source)
INGESTION_LOCK_KEY = 7_201_626_000


@dataclass(frozen=True)
class SourceOutcome:
    location_id: int
    source: Source
    result: UpsertResult = field(default_factory=UpsertResult)
    error: str | None = None


def _summarize(outcomes: Iterable[SourceOutcome]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    stats: dict[str, dict[str, int]] = {}
    errors: list[dict[str, Any]] = []
    for outcome in outcomes:
        bucket = stats.setdefault(
            outcome.source, {"inserted": 0, "updated": 0, "unchanged": 0, "failed": 0}
        )
        if outcome.error is not None:
            bucket["failed"] += 1
            errors.append(
                {
                    "location_id": outcome.location_id,
                    "source": outcome.source,
                    "error": outcome.error,
                }
            )
            continue
        bucket["inserted"] += outcome.result.inserted
        bucket["updated"] += outcome.result.updated
        bucket["unchanged"] += outcome.result.unchanged
    return dict(stats), errors


def _status(total: int, failed: int) -> str:
    if failed == 0:
        return "succeeded"
    if failed == total:
        return "failed"
    return "partial"


class IngestionService:
    def __init__(
        self,
        engine: AsyncEngine,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: OpenWeatherClient,
        *,
        concurrency: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._engine = engine
        self._sessionmaker = sessionmaker
        self._client = client
        self._concurrency = concurrency
        self._clock = clock

    @asynccontextmanager
    async def _exclusive(self) -> AsyncIterator[None]:
        async with self._engine.connect() as conn:
            acquired = await conn.scalar(select(func.pg_try_advisory_lock(INGESTION_LOCK_KEY)))
            if not acquired:
                raise IngestionInProgressError()
            try:
                yield
            finally:
                await conn.execute(select(func.pg_advisory_unlock(INGESTION_LOCK_KEY)))

    async def run(
        self,
        trigger: Trigger,
        *,
        location_ids: list[int] | None = None,
        sources: Iterable[Source] = ALL_SOURCES,
    ) -> IngestionRun:
        selected = tuple(dict.fromkeys(sources))
        async with self._exclusive():
            async with self._sessionmaker() as session, session.begin():
                runs = IngestionRunRepository(session)
                interrupted = await runs.fail_interrupted()
                if interrupted:
                    logger.warning(
                        "ingestion_interrupted_runs_closed", extra={"count": interrupted}
                    )
                locations = await LocationRepository(session).list_by_ids(location_ids)
                run = await runs.start(trigger, len(locations))

            started = time.perf_counter()
            semaphore = asyncio.Semaphore(self._concurrency)
            try:
                per_location = await asyncio.gather(
                    *(self._ingest_location(loc, selected, semaphore) for loc in locations)
                )
            except Exception as exc:
                async with self._sessionmaker() as session, session.begin():
                    await IngestionRunRepository(session).finish(
                        run.id,
                        status="failed",
                        stats={},
                        errors=[{"source": "process", "error": f"{type(exc).__name__}: {exc}"}],
                    )
                raise
            outcomes = [outcome for group in per_location for outcome in group]
            stats, errors = _summarize(outcomes)
            status = _status(len(outcomes), len(errors))

            async with self._sessionmaker() as session, session.begin():
                finished = await IngestionRunRepository(session).finish(
                    run.id, status=status, stats=stats, errors=errors
                )

        logger.info(
            "ingestion_finished",
            extra={
                "run_id": finished.id,
                "trigger": trigger,
                "status": status,
                "locations": len(locations),
                "errors": len(errors),
                "duration_ms": round((time.perf_counter() - started) * 1000),
            },
        )
        return finished

    async def _ingest_location(
        self, location: Location, sources: tuple[Source, ...], semaphore: asyncio.Semaphore
    ) -> list[SourceOutcome]:
        async with semaphore:
            outcomes = []
            for source in sources:
                try:
                    result = await self._ingest_source(location, source)
                except (OpenWeatherError, SQLAlchemyError) as exc:
                    logger.warning(
                        "ingestion_source_failed",
                        extra={"location_id": location.id, "source": source, "error": str(exc)},
                    )
                    outcomes.append(
                        SourceOutcome(location.id, source, error=f"{type(exc).__name__}: {exc}")
                    )
                else:
                    outcomes.append(SourceOutcome(location.id, source, result=result))
            return outcomes

    async def _ingest_source(self, location: Location, source: Source) -> UpsertResult:
        lat, lon = location.latitude, location.longitude
        fetched_at = self._clock()
        if source == "weather":
            current = await self._client.current_weather(lat, lon)
            async with self._sessionmaker() as session, session.begin():
                result = await ReadingsRepository(session).insert_observation(
                    observation_row(location.id, current, fetched_at)
                )
                await LocationRepository(session).set_timezone_offset(location.id, current.timezone)
            return result
        if source == "forecast":
            forecast = await self._client.forecast(lat, lon)
            async with self._sessionmaker() as session, session.begin():
                return await ReadingsRepository(session).upsert_forecast(
                    forecast_rows(location.id, forecast, fetched_at)
                )
        air = await self._client.air_pollution(lat, lon)
        async with self._sessionmaker() as session, session.begin():
            return await ReadingsRepository(session).insert_air_quality(
                air_rows(location.id, air, fetched_at)
            )

    async def backfill_air_quality(self, location_id: int, days: int) -> UpsertResult:
        async with self._sessionmaker() as session:
            location = await LocationRepository(session).get(location_id)
        if location is None:
            raise LocationNotFoundError(location_id)
        end = self._clock()
        start = end - timedelta(days=days)
        history = await self._client.air_pollution_history(
            location.latitude, location.longitude, int(start.timestamp()), int(end.timestamp())
        )
        async with self._sessionmaker() as session, session.begin():
            return await ReadingsRepository(session).insert_air_quality(
                air_rows(location.id, history, end)
            )
