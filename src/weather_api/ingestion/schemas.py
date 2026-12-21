from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from weather_api.ingestion.service import ALL_SOURCES, Source


class IngestionRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{}, {"location_ids": [1, 2], "sources": ["weather"]}]},
    )

    location_ids: list[int] | None = Field(
        default=None, min_length=1, max_length=500, description="Vazio: todas as localizações"
    )
    sources: list[Source] = Field(default_factory=lambda: list(ALL_SOURCES), min_length=1)


class IngestionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    locations_total: int
    stats: dict[str, Any]
    errors: list[dict[str, Any]]
