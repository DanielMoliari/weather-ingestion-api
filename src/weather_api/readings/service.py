from datetime import UTC, date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from weather_api.db.models import AirQualityReading, ForecastEntry, Location, WeatherObservation
from weather_api.errors import InvalidRangeError, LocationNotFoundError, NoDataError
from weather_api.ingestion.mappers import from_unix
from weather_api.locations.repository import LocationRepository
from weather_api.openweather.client import OpenWeatherClient
from weather_api.readings.repository import DailySummary, ReadingsRepository
from weather_api.readings.schemas import AirQualityForecastItem

MAX_DAILY_RANGE_DAYS = 92


class ReadingsService:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], client: OpenWeatherClient
    ) -> None:
        self._sessionmaker = sessionmaker
        self._client = client

    async def _location(self, session: AsyncSession, location_id: int) -> Location:
        location = await LocationRepository(session).get(location_id)
        if location is None:
            raise LocationNotFoundError(location_id)
        return location

    async def observations(
        self,
        location_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        before: datetime | None,
        limit: int,
    ) -> list[WeatherObservation]:
        async with self._sessionmaker() as session:
            await self._location(session, location_id)
            return await ReadingsRepository(session).list_observations(
                location_id, start=start, end=end, before=before, limit=limit
            )

    async def overview(
        self,
    ) -> list[tuple[Location, WeatherObservation | None, AirQualityReading | None]]:
        async with self._sessionmaker() as session:
            return await ReadingsRepository(session).overview()

    async def latest_observation(self, location_id: int) -> WeatherObservation:
        async with self._sessionmaker() as session:
            await self._location(session, location_id)
            latest = await ReadingsRepository(session).latest_observation(location_id)
        if latest is None:
            raise NoDataError(location_id, "observações")
        return latest

    async def daily(
        self, location_id: int, start: date | None, end: date | None
    ) -> tuple[int, list[DailySummary]]:
        async with self._sessionmaker() as session:
            location = await self._location(session, location_id)
            offset = location.timezone_offset_seconds or 0
            today = (datetime.now(UTC) + timedelta(seconds=offset)).date()
            end = end or today
            start = start or end - timedelta(days=6)
            if end < start:
                raise InvalidRangeError("end_date precisa ser igual ou depois de start_date")
            if (end - start).days >= MAX_DAILY_RANGE_DAYS:
                raise InvalidRangeError(f"intervalo máximo de {MAX_DAILY_RANGE_DAYS} dias")
            days = await ReadingsRepository(session).daily_summary(
                location_id, start=start, end=end, offset_seconds=offset
            )
        return offset, days

    async def forecast(
        self, location_id: int, start: datetime | None, end: datetime | None
    ) -> list[ForecastEntry]:
        async with self._sessionmaker() as session:
            await self._location(session, location_id)
            return await ReadingsRepository(session).list_forecast(
                location_id, start=start or datetime.now(UTC), end=end
            )

    async def air_quality(
        self,
        location_id: int,
        *,
        start: datetime | None,
        end: datetime | None,
        before: datetime | None,
        limit: int,
    ) -> list[AirQualityReading]:
        async with self._sessionmaker() as session:
            await self._location(session, location_id)
            return await ReadingsRepository(session).list_air_quality(
                location_id, start=start, end=end, before=before, limit=limit
            )

    async def latest_air_quality(self, location_id: int) -> AirQualityReading:
        async with self._sessionmaker() as session:
            await self._location(session, location_id)
            latest = await ReadingsRepository(session).latest_air_quality(location_id)
        if latest is None:
            raise NoDataError(location_id, "medições de qualidade do ar")
        return latest

    async def air_quality_forecast(self, location_id: int) -> list[AirQualityForecastItem]:
        async with self._sessionmaker() as session:
            location = await self._location(session, location_id)
        payload = await self._client.air_pollution_forecast(location.latitude, location.longitude)
        return [
            AirQualityForecastItem(
                observed_at=from_unix(item.dt),
                aqi=item.main.aqi,
                pm2_5=item.components.pm2_5,
                pm10=item.components.pm10,
                o3=item.components.o3,
                no2=item.components.no2,
            )
            for item in sorted(payload.list, key=lambda i: i.dt)
        ]
