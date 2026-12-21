from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from weather_api import __version__
from weather_api.config import Settings, get_settings
from weather_api.container import Container, build_container
from weather_api.http import geocoding, health
from weather_api.http.middleware import RequestContextMiddleware
from weather_api.http.problems import Problem, install_problem_handlers
from weather_api.ingestion import router as ingestion_router
from weather_api.locations import router as locations_router
from weather_api.logging import configure_logging
from weather_api.readings import overview
from weather_api.readings import router as readings_router

DESCRIPTION = """
Ingere dados da **OpenWeather** (clima atual, previsão de 5 dias e qualidade do ar)
em PostgreSQL e expõe uma API REST para consultá-los.

* Rotas de escrita pedem `Authorization: Bearer <ADMIN_TOKEN>` quando `ADMIN_TOKEN` está definido.
* Erros seguem o formato *problem details* (RFC 9457), com `code` estável e `request_id`.
* Sem `OPENWEATHER_API_KEY`, a API roda com respostas simuladas no formato da API real.
"""

_ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    status: {"model": Problem, "description": description}
    for status, description in (
        (401, "Token de administração ausente ou inválido"),
        (404, "Recurso não encontrado"),
        (422, "Dados inválidos"),
        (502, "Falha na OpenWeather"),
        (503, "Dependência indisponível"),
    )
}


def create_app(
    settings: Settings | None = None,
    container_factory: Callable[[Settings], Container] = build_container,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = container_factory(settings)
        app.state.container = container
        try:
            yield
        finally:
            await container.aclose()

    app = FastAPI(
        title="Weather Ingestion API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.add_middleware(RequestContextMiddleware)
    install_problem_handlers(app)

    api = APIRouter(prefix="/api/v1", responses=_ERROR_RESPONSES)
    api.include_router(locations_router.router)
    api.include_router(readings_router.router)
    api.include_router(overview.router)
    api.include_router(ingestion_router.router)
    api.include_router(geocoding.router)
    app.include_router(api)
    app.include_router(health.router)
    return app
