"""esquema inicial

Revision ID: 0001
Revises:
Create Date: 2026-12-20 22:10:52+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMESTAMPTZ = sa.DateTime(timezone=True)


def _reading_head(time_column: str) -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("location_id", sa.BigInteger(), nullable=False),
        sa.Column(time_column, TIMESTAMPTZ, nullable=False),
        sa.Column("fetched_at", TIMESTAMPTZ, nullable=False),
    ]


def _weather_metrics() -> list[sa.Column[object]]:
    return [
        sa.Column("temperature_c", sa.Float(), nullable=False),
        sa.Column("feels_like_c", sa.Float(), nullable=False),
        sa.Column("temp_min_c", sa.Float(), nullable=False),
        sa.Column("temp_max_c", sa.Float(), nullable=False),
        sa.Column("pressure_hpa", sa.SmallInteger(), nullable=False),
        sa.Column("humidity_pct", sa.SmallInteger(), nullable=False),
        sa.Column("wind_speed_ms", sa.Float(), nullable=False),
        sa.Column("wind_direction_deg", sa.SmallInteger(), nullable=False),
        sa.Column("wind_gust_ms", sa.Float(), nullable=True),
        sa.Column("cloudiness_pct", sa.SmallInteger(), nullable=False),
        sa.Column("visibility_m", sa.Integer(), nullable=True),
        sa.Column("condition_id", sa.SmallInteger(), nullable=False),
        sa.Column("condition_main", sa.Text(), nullable=False),
        sa.Column("condition_description", sa.Text(), nullable=False),
        sa.Column("condition_icon", sa.String(length=4), nullable=False),
    ]


def _reading_tail(table: str, time_column: str) -> list[object]:
    return [
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.ForeignKeyConstraint(
            ["location_id"],
            ["locations.id"],
            name=op.f(f"fk_{table}_location_id_locations"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("location_id", time_column, name=op.f(f"uq_{table}_location_time")),
    ]


def upgrade() -> None:
    op.create_table(
        "locations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("timezone_offset_seconds", sa.Integer(), nullable=True),
        sa.Column("created_at", TIMESTAMPTZ, server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_locations")),
        sa.UniqueConstraint("latitude", "longitude", name=op.f("uq_locations_coordinates")),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name=op.f("ck_locations_latitude_range")),
        sa.CheckConstraint(
            "longitude BETWEEN -180 AND 180", name=op.f("ck_locations_longitude_range")
        ),
        sa.CheckConstraint("char_length(country) = 2", name=op.f("ck_locations_country_iso2")),
    )

    op.create_table(
        "weather_observations",
        *_reading_head("observed_at"),
        *_weather_metrics(),
        sa.Column("rain_1h_mm", sa.Float(), nullable=True),
        sa.Column("snow_1h_mm", sa.Float(), nullable=True),
        sa.Column("sunrise_at", TIMESTAMPTZ, nullable=True),
        sa.Column("sunset_at", TIMESTAMPTZ, nullable=True),
        *_reading_tail("weather_observations", "observed_at"),
        sa.CheckConstraint(
            "humidity_pct BETWEEN 0 AND 100", name=op.f("ck_weather_observations_humidity_range")
        ),
        sa.CheckConstraint(
            "cloudiness_pct BETWEEN 0 AND 100",
            name=op.f("ck_weather_observations_cloudiness_range"),
        ),
    )

    op.create_table(
        "forecast_entries",
        *_reading_head("forecast_for"),
        *_weather_metrics(),
        sa.Column("precipitation_probability", sa.Float(), nullable=False),
        sa.Column("rain_3h_mm", sa.Float(), nullable=True),
        sa.Column("snow_3h_mm", sa.Float(), nullable=True),
        sa.Column("part_of_day", sa.String(length=1), nullable=False),
        *_reading_tail("forecast_entries", "forecast_for"),
        sa.CheckConstraint(
            "precipitation_probability BETWEEN 0 AND 1",
            name=op.f("ck_forecast_entries_precipitation_probability_range"),
        ),
    )

    op.create_table(
        "air_quality_readings",
        *_reading_head("observed_at"),
        sa.Column("aqi", sa.SmallInteger(), nullable=False),
        *(
            sa.Column(name, sa.Float(), nullable=False)
            for name in ("co", "no", "no2", "o3", "so2", "pm2_5", "pm10", "nh3")
        ),
        *_reading_tail("air_quality_readings", "observed_at"),
        sa.CheckConstraint("aqi BETWEEN 1 AND 5", name=op.f("ck_air_quality_readings_aqi_range")),
    )

    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", TIMESTAMPTZ, server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", TIMESTAMPTZ, nullable=True),
        sa.Column("locations_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "stats",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "errors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_runs")),
        sa.CheckConstraint(
            "trigger IN ('api', 'scheduler', 'cli')", name=op.f("ck_ingestion_runs_trigger_values")
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')",
            name=op.f("ck_ingestion_runs_status_values"),
        ),
    )


def downgrade() -> None:
    op.drop_table("ingestion_runs")
    op.drop_table("air_quality_readings")
    op.drop_table("forecast_entries")
    op.drop_table("weather_observations")
    op.drop_table("locations")
