from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LocationCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {"city": "São Paulo,BR"},
                {"latitude": -22.9068, "longitude": -43.1729},
                {"zip_code": "01310", "country": "BR"},
            ]
        },
    )

    city: str | None = Field(
        default=None,
        min_length=2,
        max_length=120,
        description="Cidade, estado (só EUA) e país ISO 3166, separados por vírgula",
    )
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    zip_code: str | None = Field(default=None, min_length=2, max_length=12, pattern=r"^[\w\- ]+$")
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")

    @model_validator(mode="after")
    def _exactly_one_mode(self) -> "LocationCreate":
        modes = [
            self.city is not None,
            self.latitude is not None or self.longitude is not None,
            self.zip_code is not None or self.country is not None,
        ]
        if sum(modes) != 1:
            raise ValueError("informe só um modo: city, latitude+longitude ou zip_code+country")
        if modes[1] and (self.latitude is None or self.longitude is None):
            raise ValueError("latitude e longitude vão juntas")
        if modes[2] and (self.zip_code is None or self.country is None):
            raise ValueError("zip_code e country vão juntos")
        return self


class LocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    state: str | None
    country: str
    latitude: float
    longitude: float
    timezone_offset_seconds: int | None
    created_at: datetime


class LocationPage(BaseModel):
    items: list[LocationOut]
    total: int
    limit: int
    offset: int
