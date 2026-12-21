import secrets
from datetime import datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from weather_api.config import Settings
from weather_api.container import Container

_bearer = HTTPBearer(auto_error=False, description="Obrigatório só se ADMIN_TOKEN estiver definido")


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


def get_settings_dep(container: ContainerDep) -> Settings:
    return container.settings


async def require_admin(
    container: ContainerDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    expected = container.settings.admin_token
    if expected is None or not expected.get_secret_value():
        return
    provided = credentials.credentials if credentials else ""
    if not secrets.compare_digest(provided.encode(), expected.get_secret_value().encode()):
        raise HTTPException(
            status_code=401,
            detail="Token de administração ausente ou inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )


AdminDep = Depends(require_admin)


def time_range(
    start: Annotated[
        datetime | None, Query(description="Início inclusivo, ISO 8601 com fuso")
    ] = None,
    end: Annotated[datetime | None, Query(description="Fim exclusivo, ISO 8601 com fuso")] = None,
) -> tuple[datetime | None, datetime | None]:
    for name, value in (("start", start), ("end", end)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(
                status_code=422, detail=f"{name} precisa ter fuso (ex.: Z ou -03:00)"
            )
    if start is not None and end is not None and end <= start:
        raise HTTPException(status_code=422, detail="end precisa ser depois de start")
    return start, end


TimeRange = Annotated[tuple[datetime | None, datetime | None], Depends(time_range)]
