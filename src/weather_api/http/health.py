import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from weather_api.http.deps import ContainerDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["Saúde"])


@router.get("/live", summary="O processo está de pé")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="Pronto para atender: banco acessível")
async def ready(container: ContainerDep) -> JSONResponse:
    mode = "fake" if container.settings.uses_fake_openweather else "live"
    try:
        async with asyncio.timeout(2):
            async with container.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except (TimeoutError, SQLAlchemyError, OSError) as exc:
        logger.warning("readiness_failed", extra={"error": type(exc).__name__})
        return JSONResponse(
            {"status": "unavailable", "database": "down", "openweather_mode": mode},
            status_code=503,
        )
    return JSONResponse({"status": "ok", "database": "up", "openweather_mode": mode})
