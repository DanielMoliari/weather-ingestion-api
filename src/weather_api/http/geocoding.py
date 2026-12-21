from typing import Annotated

from fastapi import APIRouter, Query

from weather_api.http.deps import ContainerDep
from weather_api.openweather.schemas import GeoLocation, ZipLocation

router = APIRouter(prefix="/geocoding", tags=["Geocodificação"])


@router.get(
    "/direct",
    response_model=list[GeoLocation],
    summary="Buscar coordenadas pelo nome da cidade (consulta direta à OpenWeather)",
)
async def direct(
    container: ContainerDep,
    q: Annotated[str, Query(min_length=2, max_length=120, examples=["Curitiba,BR"])],
    limit: Annotated[int, Query(ge=1, le=5)] = 5,
) -> list[GeoLocation]:
    return await container.openweather.geocode(q, limit)


@router.get("/reverse", response_model=list[GeoLocation], summary="Nome do lugar por coordenadas")
async def reverse(
    container: ContainerDep,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    limit: Annotated[int, Query(ge=1, le=5)] = 1,
) -> list[GeoLocation]:
    return await container.openweather.reverse_geocode(lat, lon, limit)


@router.get("/zip", response_model=ZipLocation, summary="Coordenadas por CEP / código postal")
async def by_zip(
    container: ContainerDep,
    zip_code: Annotated[str, Query(min_length=2, max_length=12, pattern=r"^[\w\- ]+$")],
    country: Annotated[str, Query(pattern=r"^[A-Za-z]{2}$")],
) -> ZipLocation:
    return await container.openweather.geocode_zip(zip_code, country.upper())
