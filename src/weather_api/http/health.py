import asyncio
import logging
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from weather_api.http.deps import ContainerDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["Saúde"])


class Readiness(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["up", "down"]
    openweather_mode: Literal["live", "fake"]


@router.get("/live", summary="O processo está de pé")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Pronto para atender: banco acessível",
    response_model=Readiness,
    responses={503: {"description": "Banco inacessível", "model": Readiness}},
)
async def ready(container: ContainerDep) -> JSONResponse:
    mode: Literal["live", "fake"] = "fake" if container.settings.uses_fake_openweather else "live"
    try:
        async with asyncio.timeout(2):
            async with container.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except (TimeoutError, SQLAlchemyError, OSError) as exc:
        logger.warning("readiness_failed", extra={"error": type(exc).__name__})
        body = Readiness(status="unavailable", database="down", openweather_mode=mode)
        return JSONResponse(body.model_dump(), status_code=503)
    return JSONResponse(Readiness(status="ok", database="up", openweather_mode=mode).model_dump())
