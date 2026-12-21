from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from weather_api.config import Settings
from weather_api.db.engine import build_engine, build_sessionmaker
from weather_api.ingestion.service import IngestionService
from weather_api.locations.service import LocationService
from weather_api.openweather.client import OpenWeatherClient
from weather_api.openweather.factory import build_http_client, build_openweather_client
from weather_api.readings.service import ReadingsService


@dataclass
class Container:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    http: httpx.AsyncClient
    openweather: OpenWeatherClient
    locations: LocationService
    readings: ReadingsService
    ingestion: IngestionService

    async def aclose(self) -> None:
        await self.http.aclose()
        await self.engine.dispose()


def build_container(
    settings: Settings,
    *,
    http: httpx.AsyncClient | None = None,
    engine: AsyncEngine | None = None,
) -> Container:
    engine = engine or build_engine(settings.database_url, settings.database_pool_size)
    sessionmaker = build_sessionmaker(engine)
    http = http or build_http_client(settings)
    openweather = build_openweather_client(settings, http)
    return Container(
        settings=settings,
        engine=engine,
        sessionmaker=sessionmaker,
        http=http,
        openweather=openweather,
        locations=LocationService(sessionmaker, openweather),
        readings=ReadingsService(sessionmaker, openweather),
        ingestion=IngestionService(
            engine, sessionmaker, openweather, concurrency=settings.ingestion_concurrency
        ),
    )
