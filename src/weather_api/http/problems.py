import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException

from weather_api.errors import (
    ConflictError,
    DomainError,
    InvalidCursorError,
    InvalidRangeError,
    NotFoundError,
)
from weather_api.logging import request_id_var
from weather_api.openweather.errors import (
    OpenWeatherAuthError,
    OpenWeatherContractError,
    OpenWeatherError,
    OpenWeatherNotFoundError,
    OpenWeatherRateLimitError,
)

logger = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE = "application/problem+json"


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    code: str
    detail: str | None = None
    instance: str | None = None
    request_id: str | None = None
    errors: list[dict[str, Any]] | None = None


def problem_response(
    request: Request,
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    *,
    errors: list[dict[str, Any]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = Problem(
        title=title,
        status=status,
        code=code,
        detail=detail,
        instance=request.url.path,
        request_id=request_id_var.get(),
        errors=errors,
    )
    return JSONResponse(
        body.model_dump(exclude_none=True),
        status_code=status,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def _domain_status(exc: DomainError) -> tuple[int, str]:
    if isinstance(exc, NotFoundError):
        return 404, "Recurso não encontrado"
    if isinstance(exc, ConflictError):
        return 409, "Conflito"
    if isinstance(exc, InvalidCursorError | InvalidRangeError):
        return 400, "Parâmetro inválido"
    return 400, "Requisição inválida"


def _upstream(exc: OpenWeatherError) -> tuple[int, str, str, dict[str, str] | None]:
    if isinstance(exc, OpenWeatherRateLimitError):
        retry = str(int(exc.retry_after or 60))
        return (
            503,
            "openweather_rate_limited",
            "Limite da OpenWeather atingido",
            {"Retry-After": retry},
        )
    if isinstance(exc, OpenWeatherAuthError):
        return 502, "openweather_auth", "A OpenWeather recusou a chave de API", None
    if isinstance(exc, OpenWeatherNotFoundError):
        return 404, "openweather_not_found", "A OpenWeather não encontrou o recurso", None
    if isinstance(exc, OpenWeatherContractError):
        return 502, "openweather_contract", "Resposta da OpenWeather fora do contrato", None
    return 502, "openweather_unavailable", "OpenWeather indisponível", {"Retry-After": "30"}


def install_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        status, title = _domain_status(exc)
        return problem_response(request, status, exc.code, title, exc.detail)

    @app.exception_handler(OpenWeatherError)
    async def _openweather(request: Request, exc: OpenWeatherError) -> JSONResponse:
        status, code, title, headers = _upstream(exc)
        logger.warning(
            "openweather_error",
            extra={"code": code, "endpoint": exc.endpoint, "upstream_status": exc.status_code},
        )
        return problem_response(request, status, code, title, exc.message, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(p) for p in err["loc"]),
                "message": err["msg"],
                "type": err["type"],
            }
            for err in exc.errors()
        ]
        return problem_response(request, 422, "validation_error", "Dados inválidos", errors=errors)

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else None
        return problem_response(
            request,
            exc.status_code,
            f"http_{exc.status_code}",
            detail or "Erro",
            detail,
            headers=exc.headers,
        )

    @app.exception_handler(OSError)
    @app.exception_handler(OperationalError)
    async def _database_down(request: Request, exc: Exception) -> JSONResponse:
        logger.error("database_unavailable", exc_info=exc)
        return problem_response(
            request,
            503,
            "database_unavailable",
            "Banco de dados indisponível",
            headers={"Retry-After": "5"},
        )

    @app.exception_handler(SQLAlchemyError)
    async def _database(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.error("database_error", exc_info=exc)
        return problem_response(request, 500, "database_error", "Erro interno")

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_error", exc_info=exc)
        return problem_response(request, 500, "internal_error", "Erro interno")
