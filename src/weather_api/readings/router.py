from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from weather_api.http.deps import AdminDep, ContainerDep, TimeRange
from weather_api.http.pagination import DEFAULT_LIMIT, MAX_LIMIT, decode_cursor, next_cursor
from weather_api.readings.schemas import (
    AirQualityForecastResponse,
    AirQualityOut,
    AirQualityPage,
    BackfillRequest,
    BackfillResponse,
    DailySummaryOut,
    DailySummaryResponse,
    ForecastOut,
    ForecastResponse,
    ObservationOut,
    ObservationPage,
)

router = APIRouter(prefix="/locations/{location_id}", tags=["Dados climáticos"])

Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
Cursor = Annotated[
    str | None, Query(max_length=200, description="`next_cursor` da página anterior")
]


@router.get(
    "/weather",
    response_model=ObservationPage,
    summary="Histórico de observações, da mais recente para a mais antiga",
)
async def list_weather(
    location_id: int,
    container: ContainerDep,
    window: TimeRange,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> ObservationPage:
    start, end = window
    rows = await container.readings.observations(
        location_id, start=start, end=end, before=decode_cursor(cursor), limit=limit
    )
    return ObservationPage(
        items=[ObservationOut.model_validate(r) for r in rows],
        next_cursor=next_cursor([r.observed_at for r in rows], limit),
    )


@router.get("/weather/latest", response_model=ObservationOut, summary="Última observação")
async def latest_weather(location_id: int, container: ContainerDep) -> ObservationOut:
    return ObservationOut.model_validate(await container.readings.latest_observation(location_id))


@router.get(
    "/weather/daily",
    response_model=DailySummaryResponse,
    summary="Resumo por dia no fuso da cidade (mín., máx., média, condição predominante)",
)
async def daily_weather(
    location_id: int,
    container: ContainerDep,
    start_date: Annotated[
        date | None, Query(description="Padrão: 6 dias antes de end_date")
    ] = None,
    end_date: Annotated[date | None, Query(description="Padrão: hoje no fuso da cidade")] = None,
) -> DailySummaryResponse:
    offset, days = await container.readings.daily(location_id, start_date, end_date)
    return DailySummaryResponse(
        location_id=location_id,
        timezone_offset_seconds=offset,
        days=[DailySummaryOut.model_validate(d) for d in days],
    )


@router.get(
    "/forecast",
    response_model=ForecastResponse,
    summary="Previsão de 5 dias em passos de 3 h (a mais recente para cada horário)",
)
async def forecast(
    location_id: int, container: ContainerDep, window: TimeRange
) -> ForecastResponse:
    start, end = window
    rows = await container.readings.forecast(location_id, start, end)
    return ForecastResponse(
        location_id=location_id, items=[ForecastOut.model_validate(r) for r in rows]
    )


@router.get("/air-quality", response_model=AirQualityPage, summary="Histórico de qualidade do ar")
async def list_air_quality(
    location_id: int,
    container: ContainerDep,
    window: TimeRange,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> AirQualityPage:
    start, end = window
    rows = await container.readings.air_quality(
        location_id, start=start, end=end, before=decode_cursor(cursor), limit=limit
    )
    return AirQualityPage(
        items=[AirQualityOut.model_validate(r) for r in rows],
        next_cursor=next_cursor([r.observed_at for r in rows], limit),
    )


@router.get(
    "/air-quality/latest", response_model=AirQualityOut, summary="Última medição de qualidade do ar"
)
async def latest_air_quality(location_id: int, container: ContainerDep) -> AirQualityOut:
    return AirQualityOut.model_validate(await container.readings.latest_air_quality(location_id))


@router.get(
    "/air-quality/forecast",
    response_model=AirQualityForecastResponse,
    summary="Previsão horária de qualidade do ar (consulta direta, não armazenada)",
)
async def air_quality_forecast(
    location_id: int, container: ContainerDep
) -> AirQualityForecastResponse:
    items = await container.readings.air_quality_forecast(location_id)
    return AirQualityForecastResponse(location_id=location_id, items=items)


@router.post(
    "/air-quality/backfill",
    response_model=BackfillResponse,
    dependencies=[AdminDep],
    summary="Importar o histórico horário de qualidade do ar dos últimos N dias",
)
async def backfill_air_quality(
    location_id: int, body: BackfillRequest, container: ContainerDep
) -> BackfillResponse:
    result = await container.ingestion.backfill_air_quality(location_id, body.days)
    return BackfillResponse(
        location_id=location_id,
        days=body.days,
        inserted=result.inserted,
        unchanged=result.unchanged,
    )
