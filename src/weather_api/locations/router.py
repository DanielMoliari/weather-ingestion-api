import logging
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from weather_api.errors import IngestionInProgressError
from weather_api.http.deps import AdminDep, ContainerDep
from weather_api.locations.schemas import LocationCreate, LocationOut, LocationPage

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/locations", tags=["Localizações"])


@router.post(
    "",
    response_model=LocationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[AdminDep],
    summary="Cadastrar localização (cidade, coordenadas ou CEP)",
    responses={200: {"description": "A localização já existia", "model": LocationOut}},
)
async def create_location(
    body: LocationCreate,
    container: ContainerDep,
    response: Response,
    ingest: Annotated[bool, Query(description="Já buscar os dados na OpenWeather")] = True,
) -> LocationOut:
    location, created = await container.locations.create(body)
    response.headers["Location"] = f"/api/v1/locations/{location.id}"
    if not created:
        response.status_code = status.HTTP_200_OK
    if created and ingest:
        try:
            await container.ingestion.run("api", location_ids=[location.id])
        except IngestionInProgressError:
            logger.info("ingestion_deferred", extra={"location_id": location.id})
        location = await container.locations.get(location.id)
    return LocationOut.model_validate(location)


@router.get("", response_model=LocationPage, summary="Listar localizações")
async def list_locations(
    container: ContainerDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> LocationPage:
    items, total = await container.locations.page(limit, offset)
    return LocationPage(
        items=[LocationOut.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{location_id}", response_model=LocationOut, summary="Detalhe de uma localização")
async def get_location(location_id: int, container: ContainerDep) -> LocationOut:
    return LocationOut.model_validate(await container.locations.get(location_id))


@router.delete(
    "/{location_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[AdminDep],
    summary="Remover localização e todo o histórico dela",
)
async def delete_location(location_id: int, container: ContainerDep) -> Response:
    await container.locations.delete(location_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
