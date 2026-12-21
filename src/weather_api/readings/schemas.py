from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from weather_api.locations.schemas import LocationOut


class _FromOrm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Condition(BaseModel):
    id: int
    main: str
    description: str
    icon: str


class WeatherMetricsOut(_FromOrm):
    temperature_c: float
    feels_like_c: float
    temp_min_c: float
    temp_max_c: float
    pressure_hpa: int
    humidity_pct: int
    wind_speed_ms: float
    wind_direction_deg: int
    wind_gust_ms: float | None
    cloudiness_pct: int
    visibility_m: int | None
    condition_id: int
    condition_main: str
    condition_description: str
    condition_icon: str


class ObservationOut(WeatherMetricsOut):
    observed_at: datetime
    fetched_at: datetime
    rain_1h_mm: float | None
    snow_1h_mm: float | None
    sunrise_at: datetime | None
    sunset_at: datetime | None


class ObservationPage(BaseModel):
    items: list[ObservationOut]
    next_cursor: str | None = Field(description="Passe em `cursor` para a próxima página")


class DailySummaryOut(_FromOrm):
    day: date
    observations: int
    temperature_min_c: float
    temperature_max_c: float
    temperature_avg_c: float
    humidity_avg_pct: float
    rain_1h_max_mm: float | None
    predominant_condition: str


class DailySummaryResponse(BaseModel):
    location_id: int
    timezone_offset_seconds: int
    days: list[DailySummaryOut]


class ForecastOut(WeatherMetricsOut):
    forecast_for: datetime
    fetched_at: datetime
    precipitation_probability: float
    rain_3h_mm: float | None
    snow_3h_mm: float | None
    part_of_day: str


class ForecastResponse(BaseModel):
    location_id: int
    items: list[ForecastOut]


class AirQualityOut(_FromOrm):
    observed_at: datetime
    fetched_at: datetime
    aqi: int = Field(description="1 boa, 2 razoável, 3 moderada, 4 ruim, 5 muito ruim")
    co: float
    no: float
    no2: float
    o3: float
    so2: float
    pm2_5: float
    pm10: float
    nh3: float


class AirQualityPage(BaseModel):
    items: list[AirQualityOut]
    next_cursor: str | None


class AirQualityForecastItem(BaseModel):
    observed_at: datetime
    aqi: int
    pm2_5: float
    pm10: float
    o3: float
    no2: float


class AirQualityForecastResponse(BaseModel):
    location_id: int
    source: str = "openweather_live"
    items: list[AirQualityForecastItem]


class BackfillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: int = Field(default=7, ge=1, le=30)


class BackfillResponse(BaseModel):
    location_id: int
    days: int
    inserted: int
    unchanged: int


class OverviewItem(BaseModel):
    location: LocationOut
    weather: ObservationOut | None = Field(description="Última observação; vazio até a 1a coleta")
    air_quality: AirQualityOut | None = Field(description="Última medição de qualidade do ar")


class OverviewResponse(BaseModel):
    items: list[OverviewItem]
