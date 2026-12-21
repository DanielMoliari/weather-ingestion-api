import argparse
import asyncio
import json
import logging
import signal
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from weather_api.config import Settings, get_settings
from weather_api.container import Container, build_container
from weather_api.errors import DomainError, IngestionInProgressError
from weather_api.ingestion.service import Source
from weather_api.locations.schemas import LocationCreate
from weather_api.logging import configure_logging
from weather_api.openweather import client as ow
from weather_api.openweather.errors import OpenWeatherError
from weather_api.openweather.schemas import (
    AirPollution,
    CurrentWeather,
    Forecast,
    GeoLocation,
    ZipLocation,
)

logger = logging.getLogger("weather_api.cli")

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "openweather"
SAMPLE_LAT, SAMPLE_LON = -23.5505, -46.6333


async def _worker(container: Container, interval: int, once: bool) -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    logger.info("worker_started", extra={"interval_s": interval})
    while not stop.is_set():
        started = time.monotonic()
        try:
            await container.ingestion.run("scheduler")
        except IngestionInProgressError:
            logger.info("worker_skipped_ingestion_in_progress")
        except (SQLAlchemyError, OSError):
            logger.exception("worker_cycle_failed")
        if once:
            break
        wait = max(0.0, interval - (time.monotonic() - started))
        try:
            await asyncio.wait_for(stop.wait(), timeout=wait)
        except TimeoutError:
            continue
    logger.info("worker_stopped")
    return 0


async def _ingest(container: Container, ids: list[int] | None, sources: list[Source]) -> int:
    run = await container.ingestion.run("cli", location_ids=ids, sources=sources)
    print(
        json.dumps(
            {"id": run.id, "status": run.status, "stats": run.stats, "errors": run.errors},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if run.status == "succeeded" else 1


async def _add_location(container: Container, data: LocationCreate) -> int:
    location, created = await container.locations.create(data)
    state = "criada" if created else "já existia"
    print(
        f"{location.id}\t{location.name}\t{location.country}\t{location.latitude},{location.longitude}\t{state}"
    )
    return 0


@dataclass(frozen=True)
class _Check:
    name: str
    path: str
    params: dict[str, Any]
    adapter: TypeAdapter[Any]


def _checks(now: int) -> list[_Check]:
    point = {"lat": SAMPLE_LAT, "lon": SAMPLE_LON}
    units = {"units": "metric", "lang": "pt_br"}
    return [
        _Check(
            "current_weather", ow.CURRENT_WEATHER, {**point, **units}, TypeAdapter(CurrentWeather)
        ),
        _Check("forecast", ow.FORECAST, {**point, **units}, TypeAdapter(Forecast)),
        _Check(
            "geo_direct",
            ow.GEO_DIRECT,
            {"q": "São Paulo,BR", "limit": 5},
            TypeAdapter(list[GeoLocation]),
        ),
        _Check(
            "geo_reverse", ow.GEO_REVERSE, {**point, "limit": 1}, TypeAdapter(list[GeoLocation])
        ),
        _Check("geo_zip", ow.GEO_ZIP, {"zip": "E14,GB"}, TypeAdapter(ZipLocation)),
        _Check("air_pollution", ow.AIR_POLLUTION, point, TypeAdapter(AirPollution)),
        _Check(
            "air_pollution_forecast", ow.AIR_POLLUTION_FORECAST, point, TypeAdapter(AirPollution)
        ),
        _Check(
            "air_pollution_history",
            ow.AIR_POLLUTION_HISTORY,
            {**point, "start": now - 86400, "end": now - 82800},
            TypeAdapter(AirPollution),
        ),
    ]


async def _check_openweather(container: Container, record: bool) -> int:
    fake = container.settings.uses_fake_openweather
    print(f"modo: {'SIMULADO (sem chave)' if fake else 'REAL'}\n")
    if record and fake:
        print("--record só faz sentido com OPENWEATHER_API_KEY real", file=sys.stderr)
        return 2
    failures = 0
    for check in _checks(int(time.time())):
        started = time.perf_counter()
        try:
            payload = await container.openweather.raw(check.path, check.params)
            check.adapter.validate_python(payload)
        except OpenWeatherError as exc:
            failures += 1
            print(f"FALHOU  {check.name:<24} HTTP {exc.status_code}: {exc.message}")
            continue
        except ValidationError as exc:
            failures += 1
            print(f"FALHOU  {check.name:<24} fora do contrato: {exc.error_count()} erro(s)\n{exc}")
            continue
        ms = (time.perf_counter() - started) * 1000
        print(f"ok      {check.name:<24} {ms:7.0f} ms  {check.path}")
        if record:
            FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
            target = FIXTURES_DIR / f"{check.name}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(f"\n{len(_checks(0)) - failures} de {len(_checks(0))} endpoints ok")
    return 1 if failures else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="weather-api", description="Ferramentas de linha de comando"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    worker = sub.add_parser("worker", help="Ingestão periódica até receber SIGTERM")
    worker.add_argument(
        "--interval", type=int, help="Segundos entre ciclos (padrão: INGESTION_INTERVAL_SECONDS)"
    )
    worker.add_argument("--once", action="store_true", help="Roda um ciclo e sai")

    ingest = sub.add_parser("ingest", help="Uma ingestão agora")
    ingest.add_argument("--location-id", type=int, action="append", dest="location_ids")
    ingest.add_argument("--source", choices=get_args(Source), action="append", dest="sources")

    add = sub.add_parser("add-location", help="Cadastra uma localização")
    group = add.add_mutually_exclusive_group(required=True)
    group.add_argument("--city", help='Ex.: "São Paulo,BR"')
    group.add_argument("--coords", nargs=2, type=float, metavar=("LAT", "LON"))
    group.add_argument("--zip", nargs=2, metavar=("CEP", "PAIS"))

    check = sub.add_parser("check-openweather", help="Chama os 8 endpoints e valida o contrato")
    check.add_argument(
        "--record", action="store_true", help="Grava as respostas reais como fixtures"
    )
    return parser


def _location_from(args: argparse.Namespace) -> LocationCreate:
    if args.city:
        return LocationCreate(city=args.city)
    if args.coords:
        return LocationCreate(latitude=args.coords[0], longitude=args.coords[1])
    return LocationCreate(zip_code=args.zip[0], country=args.zip[1])


async def _dispatch(args: argparse.Namespace, settings: Settings) -> int:
    container = build_container(settings)
    try:
        if args.command == "worker":
            return await _worker(
                container, args.interval or settings.ingestion_interval_seconds, args.once
            )
        if args.command == "ingest":
            sources = args.sources or list(get_args(Source))
            return await _ingest(container, args.location_ids, sources)
        if args.command == "add-location":
            return await _add_location(container, _location_from(args))
        return await _check_openweather(container, args.record)
    finally:
        await container.aclose()


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    try:
        return asyncio.run(_dispatch(args, settings))
    except (DomainError, OpenWeatherError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
