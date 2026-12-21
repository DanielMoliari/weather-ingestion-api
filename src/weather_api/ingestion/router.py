from typing import Annotated

from fastapi import APIRouter, Query, status

from weather_api.errors import IngestionRunNotFoundError
from weather_api.http.deps import AdminDep, ContainerDep
from weather_api.ingestion.repository import IngestionRunRepository
from weather_api.ingestion.schemas import IngestionRequest, IngestionRunOut

router = APIRouter(prefix="/ingestions", tags=["Ingestão"])


@router.post(
    "",
    response_model=IngestionRunOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminDep],
    summary="Rodar uma ingestão agora (todas as localizações ou as escolhidas)",
    responses={409: {"description": "Outra ingestão está em andamento"}},
)
async def run_ingestion(
    container: ContainerDep, body: IngestionRequest | None = None
) -> IngestionRunOut:
    request = body or IngestionRequest()
    run = await container.ingestion.run(
        "api", location_ids=request.location_ids, sources=request.sources
    )
    return IngestionRunOut.model_validate(run)


@router.get("", response_model=list[IngestionRunOut], summary="Execuções mais recentes")
async def list_ingestions(
    container: ContainerDep, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[IngestionRunOut]:
    async with container.sessionmaker() as session:
        runs = await IngestionRunRepository(session).list_recent(limit)
    return [IngestionRunOut.model_validate(r) for r in runs]


@router.get("/{run_id}", response_model=IngestionRunOut, summary="Detalhe de uma execução")
async def get_ingestion(run_id: int, container: ContainerDep) -> IngestionRunOut:
    async with container.sessionmaker() as session:
        run = await IngestionRunRepository(session).get(run_id)
    if run is None:
        raise IngestionRunNotFoundError(run_id)
    return IngestionRunOut.model_validate(run)
