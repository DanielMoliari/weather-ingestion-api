import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from weather_api.app import create_app
from weather_api.config import Settings
from weather_api.container import Container, build_container
from weather_api.db.engine import build_engine, build_sessionmaker
from weather_api.openweather.fake import build_fake_transport

ROOT = Path(__file__).resolve().parents[2]
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://weather:weather@localhost:5432/weather_test"
)
FIXED_NOW = float(int(time.time()))

Handler = (
    Callable[[httpx.Request], httpx.Response]
    | Callable[[httpx.Request], Coroutine[None, None, httpx.Response]]
)


def alembic_config() -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    return config


@pytest.fixture(scope="session")
def migrated() -> None:
    config = alembic_config()
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(scope="session")
async def engine(migrated: None) -> AsyncIterator[AsyncEngine]:
    engine = build_engine(TEST_DATABASE_URL, pool_size=5)
    yield engine
    await engine.dispose()


@pytest.fixture
async def sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE locations, ingestion_runs RESTART IDENTITY CASCADE"))
    return build_sessionmaker(engine)


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "database_url": TEST_DATABASE_URL,
        "openweather_mode": "fake",
        "openweather_api_key": None,
        "openweather_max_retries": 0,
        "admin_token": None,
        "log_format": "text",
        "log_level": "WARNING",
    }
    return Settings(**{**base, **overrides})


def fake_http(handler: Handler | None = None) -> httpx.AsyncClient:
    transport: httpx.AsyncBaseTransport = build_fake_transport(clock=lambda: FIXED_NOW)
    if handler is not None:
        transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(base_url="https://api.openweathermap.org", transport=transport)


def wrap_fake(override: Callable[[httpx.Request], httpx.Response | None]) -> Handler:
    fake = build_fake_transport(clock=lambda: FIXED_NOW)

    def handler(request: httpx.Request) -> httpx.Response:
        return override(request) or fake.handle_request(request)

    return handler


ContainerFactory = Callable[..., Container]


@pytest.fixture
def make_container(
    engine: AsyncEngine, sessionmaker: async_sessionmaker[AsyncSession]
) -> ContainerFactory:
    def factory(handler: Handler | None = None, **overrides: Any) -> Container:
        return build_container(make_settings(**overrides), http=fake_http(handler), engine=engine)

    return factory


@pytest.fixture
def container(make_container: ContainerFactory) -> Container:
    return make_container()


AppFactory = Callable[..., Awaitable[httpx.AsyncClient]]


@pytest.fixture
async def make_client(make_container: ContainerFactory) -> AsyncIterator[AppFactory]:
    async with AsyncExitStack() as stack:

        async def factory(handler: Handler | None = None, **overrides: Any) -> httpx.AsyncClient:
            built = make_container(handler, **overrides)
            app = create_app(make_settings(**overrides), container_factory=lambda _s: built)
            await stack.enter_async_context(app.router.lifespan_context(app))
            return await stack.enter_async_context(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://testserver"
                )
            )

        yield factory


@pytest.fixture
async def client(make_client: AppFactory) -> httpx.AsyncClient:
    return await make_client()
