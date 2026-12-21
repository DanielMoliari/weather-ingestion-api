from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from weather_api.db.models import IngestionRun


class IngestionRunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def start(self, trigger: str, locations_total: int) -> IngestionRun:
        run = IngestionRun(trigger=trigger, status="running", locations_total=locations_total)
        self._session.add(run)
        await self._session.flush()
        await self._session.refresh(run)
        return run

    async def finish(
        self, run_id: int, *, status: str, stats: dict[str, Any], errors: list[dict[str, Any]]
    ) -> IngestionRun:
        stmt = (
            update(IngestionRun)
            .where(IngestionRun.id == run_id)
            .values(status=status, stats=stats, errors=errors, finished_at=datetime.now(UTC))
            .returning(IngestionRun)
        )
        return (await self._session.scalars(stmt)).one()

    async def get(self, run_id: int) -> IngestionRun | None:
        return await self._session.get(IngestionRun, run_id)

    async def list_recent(self, limit: int) -> list[IngestionRun]:
        stmt = select(IngestionRun).order_by(IngestionRun.id.desc()).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def fail_interrupted(self) -> int:
        stmt = (
            update(IngestionRun)
            .where(IngestionRun.status == "running")
            .values(
                status="failed",
                finished_at=datetime.now(UTC),
                errors=[{"source": "process", "error": "interrompida antes de terminar"}],
            )
            .returning(IngestionRun.id)
        )
        return len((await self._session.scalars(stmt)).all())
