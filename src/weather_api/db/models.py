from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(constraint_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
    }


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("latitude", "longitude", name="coordinates"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("char_length(country) = 2", name="country_iso2"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    state: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(2))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    timezone_offset_seconds: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class _Reading:
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    location_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("locations.id", ondelete="CASCADE")
    )
    fetched_at: Mapped[datetime]
    raw: Mapped[dict[str, Any]]


class _WeatherMetrics:
    temperature_c: Mapped[float] = mapped_column(Float)
    feels_like_c: Mapped[float] = mapped_column(Float)
    temp_min_c: Mapped[float] = mapped_column(Float)
    temp_max_c: Mapped[float] = mapped_column(Float)
    pressure_hpa: Mapped[int] = mapped_column(SmallInteger)
    humidity_pct: Mapped[int] = mapped_column(SmallInteger)
    wind_speed_ms: Mapped[float] = mapped_column(Float)
    wind_direction_deg: Mapped[int] = mapped_column(SmallInteger)
    wind_gust_ms: Mapped[float | None] = mapped_column(Float)
    cloudiness_pct: Mapped[int] = mapped_column(SmallInteger)
    visibility_m: Mapped[int | None] = mapped_column(Integer)
    condition_id: Mapped[int] = mapped_column(SmallInteger)
    condition_main: Mapped[str] = mapped_column(Text)
    condition_description: Mapped[str] = mapped_column(Text)
    condition_icon: Mapped[str] = mapped_column(String(4))


class WeatherObservation(_Reading, _WeatherMetrics, Base):
    __tablename__ = "weather_observations"
    __table_args__ = (
        UniqueConstraint("location_id", "observed_at", name="location_time"),
        CheckConstraint("humidity_pct BETWEEN 0 AND 100", name="humidity_range"),
        CheckConstraint("cloudiness_pct BETWEEN 0 AND 100", name="cloudiness_range"),
    )

    observed_at: Mapped[datetime]
    rain_1h_mm: Mapped[float | None] = mapped_column(Float)
    snow_1h_mm: Mapped[float | None] = mapped_column(Float)
    sunrise_at: Mapped[datetime | None]
    sunset_at: Mapped[datetime | None]


class ForecastEntry(_Reading, _WeatherMetrics, Base):
    __tablename__ = "forecast_entries"
    __table_args__ = (
        UniqueConstraint("location_id", "forecast_for", name="location_time"),
        CheckConstraint(
            "precipitation_probability BETWEEN 0 AND 1", name="precipitation_probability_range"
        ),
    )

    forecast_for: Mapped[datetime]
    precipitation_probability: Mapped[float] = mapped_column(Float)
    rain_3h_mm: Mapped[float | None] = mapped_column(Float)
    snow_3h_mm: Mapped[float | None] = mapped_column(Float)
    part_of_day: Mapped[str] = mapped_column(String(1))


class AirQualityReading(_Reading, Base):
    __tablename__ = "air_quality_readings"
    __table_args__ = (
        UniqueConstraint("location_id", "observed_at", name="location_time"),
        CheckConstraint("aqi BETWEEN 1 AND 5", name="aqi_range"),
    )

    observed_at: Mapped[datetime]
    aqi: Mapped[int] = mapped_column(SmallInteger)
    co: Mapped[float] = mapped_column(Float)
    no: Mapped[float] = mapped_column(Float)
    no2: Mapped[float] = mapped_column(Float)
    o3: Mapped[float] = mapped_column(Float)
    so2: Mapped[float] = mapped_column(Float)
    pm2_5: Mapped[float] = mapped_column(Float)
    pm10: Mapped[float] = mapped_column(Float)
    nh3: Mapped[float] = mapped_column(Float)


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint("trigger IN ('api', 'scheduler', 'cli')", name="trigger_values"),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')", name="status_values"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    trigger: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    locations_total: Mapped[int] = mapped_column(Integer, server_default="0")
    stats: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
