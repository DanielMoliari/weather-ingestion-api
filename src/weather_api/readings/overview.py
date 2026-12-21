from fastapi import APIRouter

from weather_api.http.deps import ContainerDep
from weather_api.locations.schemas import LocationOut
from weather_api.readings.schemas import (
    AirQualityOut,
    ObservationOut,
    OverviewItem,
    OverviewResponse,
)

router = APIRouter(tags=["Dados climáticos"])


@router.get(
    "/overview",
    response_model=OverviewResponse,
    summary="Todas as localizações com a última observação e a última qualidade do ar",
)
async def overview(container: ContainerDep) -> OverviewResponse:
    rows = await container.readings.overview()
    return OverviewResponse(
        items=[
            OverviewItem(
                location=LocationOut.model_validate(location),
                weather=ObservationOut.model_validate(weather) if weather else None,
                air_quality=AirQualityOut.model_validate(air) if air else None,
            )
            for location, weather, air in rows
        ]
    )
