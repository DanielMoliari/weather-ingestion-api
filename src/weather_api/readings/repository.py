from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Date, Numeric, cast, column, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from weather_api.db.models import AirQualityReading, ForecastEntry, Location, WeatherObservation


@dataclass(frozen=True)
class UpsertResult:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


@dataclass(frozen=True)
class DailySummary:
    day: date
    observations: int
    temperature_min_c: float
    temperature_max_c: float
    temperature_avg_c: float
    humidity_avg_pct: float
    rain_1h_max_mm: float | None
    predominant_condition: str


_FORECAST_MUTABLE = (
    "fetched_at",
    "temperature_c",
    "feels_like_c",
    "temp_min_c",
    "temp_max_c",
    "pressure_hpa",
    "humidity_pct",
    "wind_speed_ms",
    "wind_direction_deg",
    "wind_gust_ms",
    "cloudiness_pct",
    "visibility_m",
    "condition_id",
    "condition_main",
    "condition_description",
    "condition_icon",
    "precipitation_probability",
    "rain_3h_mm",
    "snow_3h_mm",
    "part_of_day",
    "raw",
)


class ReadingsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_observation(self, row: dict[str, Any]) -> UpsertResult:
        stmt = (
            insert(WeatherObservation)
            .values(row)
            .on_conflict_do_nothing(constraint="uq_weather_observations_location_time")
            .returning(WeatherObservation.id)
        )
        inserted = await self._session.scalar(stmt) is not None
        return UpsertResult(inserted=int(inserted), unchanged=int(not inserted))

    async def upsert_forecast(self, rows: Sequence[dict[str, Any]]) -> UpsertResult:
        if not rows:
            return UpsertResult()
        base = insert(ForecastEntry).values(list(rows))
        stmt = base.on_conflict_do_update(
            constraint="uq_forecast_entries_location_time",
            set_={name: base.excluded[name] for name in _FORECAST_MUTABLE},
        ).returning(column("xmax") == 0)
        flags = list((await self._session.scalars(stmt)).all())
        inserted = sum(1 for was_insert in flags if was_insert)
        return UpsertResult(inserted=inserted, updated=len(flags) - inserted)

    async def insert_air_quality(self, rows: Sequence[dict[str, Any]]) -> UpsertResult:
        if not rows:
            return UpsertResult()
        stmt = (
            insert(AirQualityReading)
            .values(list(rows))
            .on_conflict_do_nothing(constraint="uq_air_quality_readings_location_time")
            .returning(AirQualityReading.id)
        )
        inserted = len((await self._session.scalars(stmt)).all())
        return UpsertResult(inserted=inserted, unchanged=len(rows) - inserted)

    async def list_observations(
        self,
        location_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        before: datetime | None,
        limit: int,
    ) -> list[WeatherObservation]:
        stmt = select(WeatherObservation).where(WeatherObservation.location_id == location_id)
        if start is not None:
            stmt = stmt.where(WeatherObservation.observed_at >= start)
        if end is not None:
            stmt = stmt.where(WeatherObservation.observed_at < end)
        if before is not None:
            stmt = stmt.where(WeatherObservation.observed_at < before)
        stmt = stmt.order_by(WeatherObservation.observed_at.desc()).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def latest_observation(self, location_id: int) -> WeatherObservation | None:
        rows = await self.list_observations(location_id, start=None, end=None, before=None, limit=1)
        return rows[0] if rows else None

    async def daily_summary(
        self, location_id: int, *, start: date, end: date, offset_seconds: int
    ) -> list[DailySummary]:
        offset = timedelta(seconds=offset_seconds)
        local_day = cast(WeatherObservation.observed_at + offset, Date).label("day")
        start_utc = datetime.combine(start, time.min, UTC) - offset
        end_utc = datetime.combine(end + timedelta(days=1), time.min, UTC) - offset
        stmt = (
            select(
                local_day,
                func.count().label("observations"),
                func.min(WeatherObservation.temperature_c),
                func.max(WeatherObservation.temperature_c),
                func.round(cast(func.avg(WeatherObservation.temperature_c), Numeric()), 2),
                func.round(cast(func.avg(WeatherObservation.humidity_pct), Numeric()), 1),
                func.max(WeatherObservation.rain_1h_mm),
                func.mode().within_group(WeatherObservation.condition_main),
            )
            .where(
                WeatherObservation.location_id == location_id,
                WeatherObservation.observed_at >= start_utc,
                WeatherObservation.observed_at < end_utc,
            )
            .group_by(local_day)
            .order_by(local_day)
        )
        result = await self._session.execute(stmt)
        return [
            DailySummary(
                day=row[0],
                observations=row[1],
                temperature_min_c=row[2],
                temperature_max_c=row[3],
                temperature_avg_c=float(row[4]),
                humidity_avg_pct=float(row[5]),
                rain_1h_max_mm=row[6],
                predominant_condition=row[7],
            )
            for row in result.all()
        ]

    async def list_forecast(
        self, location_id: int, *, start: datetime | None, end: datetime | None
    ) -> list[ForecastEntry]:
        stmt = select(ForecastEntry).where(ForecastEntry.location_id == location_id)
        if start is not None:
            stmt = stmt.where(ForecastEntry.forecast_for >= start)
        if end is not None:
            stmt = stmt.where(ForecastEntry.forecast_for < end)
        stmt = stmt.order_by(ForecastEntry.forecast_for)
        return list((await self._session.scalars(stmt)).all())

    async def list_air_quality(
        self,
        location_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        before: datetime | None,
        limit: int,
    ) -> list[AirQualityReading]:
        stmt = select(AirQualityReading).where(AirQualityReading.location_id == location_id)
        if start is not None:
            stmt = stmt.where(AirQualityReading.observed_at >= start)
        if end is not None:
            stmt = stmt.where(AirQualityReading.observed_at < end)
        if before is not None:
            stmt = stmt.where(AirQualityReading.observed_at < before)
        stmt = stmt.order_by(AirQualityReading.observed_at.desc()).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def overview(
        self,
    ) -> list[tuple[Location, WeatherObservation | None, AirQualityReading | None]]:
        latest_observation = (
            select(WeatherObservation.id)
            .where(WeatherObservation.location_id == Location.id)
            .order_by(WeatherObservation.observed_at.desc())
            .limit(1)
            .correlate(Location)
            .scalar_subquery()
        )
        latest_air = (
            select(AirQualityReading.id)
            .where(AirQualityReading.location_id == Location.id)
            .order_by(AirQualityReading.observed_at.desc())
            .limit(1)
            .correlate(Location)
            .scalar_subquery()
        )
        stmt = (
            select(Location, WeatherObservation, AirQualityReading)
            .outerjoin(WeatherObservation, WeatherObservation.id == latest_observation)
            .outerjoin(AirQualityReading, AirQualityReading.id == latest_air)
            .order_by(Location.name, Location.id)
        )
        result = await self._session.execute(stmt)
        return [(row[0], row[1], row[2]) for row in result.all()]

    async def latest_air_quality(self, location_id: int) -> AirQualityReading | None:
        rows = await self.list_air_quality(location_id, start=None, end=None, before=None, limit=1)
        return rows[0] if rows else None
