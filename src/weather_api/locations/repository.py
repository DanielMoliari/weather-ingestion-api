from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from weather_api.db.models import Location


class LocationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, location_id: int) -> Location | None:
        return await self._session.get(Location, location_id)

    async def get_by_coordinates(self, latitude: float, longitude: float) -> Location | None:
        stmt = select(Location).where(
            Location.latitude == latitude, Location.longitude == longitude
        )
        return (await self._session.scalars(stmt)).one_or_none()

    async def page(self, limit: int, offset: int) -> tuple[list[Location], int]:
        total = await self._session.scalar(select(func.count()).select_from(Location)) or 0
        stmt = select(Location).order_by(Location.id).limit(limit).offset(offset)
        return list((await self._session.scalars(stmt)).all()), total

    async def list_by_ids(self, ids: list[int] | None) -> list[Location]:
        stmt = select(Location).order_by(Location.id)
        if ids is not None:
            stmt = stmt.where(Location.id.in_(ids))
        return list((await self._session.scalars(stmt)).all())

    async def create_if_absent(
        self,
        *,
        name: str,
        state: str | None,
        country: str,
        latitude: float,
        longitude: float,
    ) -> tuple[Location, bool]:
        stmt = (
            insert(Location)
            .values(name=name, state=state, country=country, latitude=latitude, longitude=longitude)
            .on_conflict_do_nothing(constraint="uq_locations_coordinates")
            .returning(Location)
        )
        created = (await self._session.scalars(stmt)).one_or_none()
        if created is not None:
            return created, True
        existing = await self.get_by_coordinates(latitude, longitude)
        if existing is None:
            raise RuntimeError("localização sumiu entre o conflito e a leitura")
        return existing, False

    async def set_timezone_offset(self, location_id: int, offset_seconds: int) -> None:
        await self._session.execute(
            update(Location)
            .where(
                Location.id == location_id,
                Location.timezone_offset_seconds.is_distinct_from(offset_seconds),
            )
            .values(timezone_offset_seconds=offset_seconds)
        )

    async def delete(self, location_id: int) -> bool:
        result = await self._session.execute(
            delete(Location).where(Location.id == location_id).returning(Location.id)
        )
        return result.scalar_one_or_none() is not None
