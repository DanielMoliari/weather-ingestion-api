from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from weather_api.db.models import Location
from weather_api.errors import LocationNotFoundError, PlaceNotFoundError
from weather_api.locations.repository import LocationRepository
from weather_api.locations.schemas import LocationCreate
from weather_api.openweather.client import OpenWeatherClient
from weather_api.openweather.errors import OpenWeatherNotFoundError

COORDINATE_DECIMALS = 4


class LocationService:
    def __init__(
        self, sessionmaker: async_sessionmaker[AsyncSession], client: OpenWeatherClient
    ) -> None:
        self._sessionmaker = sessionmaker
        self._client = client

    async def create(self, data: LocationCreate) -> tuple[Location, bool]:
        if data.city is not None:
            matches = await self._client.geocode(data.city, limit=1)
            if not matches:
                raise PlaceNotFoundError(f"A OpenWeather não encontrou '{data.city}'")
            place = matches[0]
            name, state, country = place.name_in(self._client.lang), place.state, place.country
            latitude, longitude = place.lat, place.lon
        elif data.zip_code is not None and data.country is not None:
            try:
                zip_place = await self._client.geocode_zip(data.zip_code, data.country)
            except OpenWeatherNotFoundError as exc:
                raise PlaceNotFoundError(
                    f"A OpenWeather não encontrou o CEP {data.zip_code} ({data.country})"
                ) from exc
            name, state, country = zip_place.name, None, zip_place.country
            latitude, longitude = zip_place.lat, zip_place.lon
        elif data.latitude is not None and data.longitude is not None:
            matches = await self._client.reverse_geocode(data.latitude, data.longitude, limit=1)
            if not matches:
                raise PlaceNotFoundError("Nenhum lugar conhecido perto dessas coordenadas")
            place = matches[0]
            name, state, country = place.name_in(self._client.lang), place.state, place.country
            latitude, longitude = data.latitude, data.longitude
        else:
            raise ValueError("LocationCreate sem cidade, CEP ou coordenadas")

        async with self._sessionmaker() as session, session.begin():
            return await self._create(
                session,
                name=name,
                state=state,
                country=country,
                latitude=latitude,
                longitude=longitude,
            )

    async def _create(
        self,
        session: AsyncSession,
        *,
        name: str,
        state: str | None,
        country: str,
        latitude: float,
        longitude: float,
    ) -> tuple[Location, bool]:
        return await LocationRepository(session).create_if_absent(
            name=name,
            state=state,
            country=country.upper(),
            latitude=round(latitude, COORDINATE_DECIMALS),
            longitude=round(longitude, COORDINATE_DECIMALS),
        )

    async def get(self, location_id: int) -> Location:
        async with self._sessionmaker() as session:
            location = await LocationRepository(session).get(location_id)
        if location is None:
            raise LocationNotFoundError(location_id)
        return location

    async def page(self, limit: int, offset: int) -> tuple[list[Location], int]:
        async with self._sessionmaker() as session:
            return await LocationRepository(session).page(limit, offset)

    async def delete(self, location_id: int) -> None:
        async with self._sessionmaker() as session, session.begin():
            deleted = await LocationRepository(session).delete(location_id)
        if not deleted:
            raise LocationNotFoundError(location_id)
