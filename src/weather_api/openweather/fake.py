import hashlib
import math
import random
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

FAKE_API_KEY = "fake-openweather-key"
_INVALID_KEY = {
    "cod": 401,
    "message": "Invalid API key. Please see https://openweathermap.org/faq#error401 for more info.",
}
_NEAR_KM = 50.0


@dataclass(frozen=True)
class Place:
    owm_id: int
    name: str
    pt_name: str
    lat: float
    lon: float
    country: str
    state: str | None
    tz_offset: int
    population: int


GAZETTEER: tuple[Place, ...] = (
    Place(
        3448439,
        "São Paulo",
        "São Paulo",
        -23.5506507,
        -46.6333824,
        "BR",
        "São Paulo",
        -10800,
        10021295,
    ),
    Place(
        3451190,
        "Rio de Janeiro",
        "Rio de Janeiro",
        -22.9110137,
        -43.2093727,
        "BR",
        "Rio de Janeiro",
        -10800,
        6023699,
    ),
    Place(
        3470127,
        "Belo Horizonte",
        "Belo Horizonte",
        -19.9227318,
        -43.9450948,
        "BR",
        "Minas Gerais",
        -10800,
        2373224,
    ),
    Place(
        3469058,
        "Brasília",
        "Brasília",
        -15.7934036,
        -47.8823172,
        "BR",
        "Federal District",
        -10800,
        2207718,
    ),
    Place(
        3464975, "Curitiba", "Curitiba", -25.4295963, -49.2712724, "BR", "Paraná", -10800, 1718421
    ),
    Place(
        3452925,
        "Porto Alegre",
        "Porto Alegre",
        -30.0324999,
        -51.2303767,
        "BR",
        "Rio Grande do Sul",
        -10800,
        1372741,
    ),
    Place(
        3390760, "Recife", "Recife", -8.0584933, -34.8848193, "BR", "Pernambuco", -10800, 1478098
    ),
    Place(
        3450554, "Salvador", "Salvador", -12.9822499, -38.4812772, "BR", "Bahia", -10800, 2711840
    ),
    Place(
        3399415, "Fortaleza", "Fortaleza", -3.7304512, -38.5217989, "BR", "Ceará", -10800, 2400000
    ),
    Place(3663517, "Manaus", "Manaus", -3.1316333, -59.9825041, "BR", "Amazonas", -14400, 1802525),
    Place(
        6323121,
        "Florianópolis",
        "Florianópolis",
        -27.5973002,
        -48.5496098,
        "BR",
        "Santa Catarina",
        -10800,
        421240,
    ),
    Place(3386496, "Teresina", "Teresina", -5.0874608, -42.8049571, "BR", "Piauí", -10800, 814230),
    Place(
        3448636,
        "São José dos Campos",
        "São José dos Campos",
        -23.1867782,
        -45.8854538,
        "BR",
        "São Paulo",
        -10800,
        729737,
    ),
    Place(2643743, "London", "Londres", 51.5073219, -0.1276474, "GB", "England", 0, 7556900),
    Place(2267057, "Lisbon", "Lisboa", 38.7077507, -9.1365919, "PT", None, 0, 517802),
    Place(
        5128581,
        "New York",
        "Nova Iorque",
        40.7127281,
        -74.0060152,
        "US",
        "New York",
        -18000,
        8175133,
    ),
    Place(1850147, "Tokyo", "Tóquio", 35.6828387, 139.7594549, "JP", None, 32400, 8336599),
)

_ZIPS: dict[str, tuple[str, str, float, float]] = {
    "01310,BR": ("01310", "São Paulo", -23.5614, -46.6559),
    "20040,BR": ("20040", "Rio de Janeiro", -22.9035, -43.1766),
    "30130,BR": ("30130", "Belo Horizonte", -19.9245, -43.9352),
    "90210,US": ("90210", "Beverly Hills", 34.0901, -118.4065),
    "E14,GB": ("E14", "London", 51.5079, -0.0177),
}

_CONDITIONS = (
    (800, "Clear", "céu limpo", "01"),
    (801, "Clouds", "algumas nuvens", "02"),
    (803, "Clouds", "nuvens dispersas", "04"),
    (804, "Clouds", "nublado", "04"),
    (500, "Rain", "chuva leve", "10"),
    (501, "Rain", "chuva moderada", "10"),
)


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip().casefold()


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = rlat2 - rlat1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _nearest(lat: float, lon: float) -> Place | None:
    best = min(GAZETTEER, key=lambda p: _haversine_km(lat, lon, p.lat, p.lon))
    return best if _haversine_km(lat, lon, best.lat, best.lon) <= _NEAR_KM else None


def _rng(*parts: object) -> random.Random:
    digest = hashlib.sha256(":".join(str(p) for p in parts).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _tz_offset(lat: float, lon: float) -> int:
    place = _nearest(lat, lon)
    return place.tz_offset if place else round(lon / 15) * 3600


def _sun_times(dt: int, tz_offset: int) -> tuple[int, int]:
    local_midnight = ((dt + tz_offset) // 86400) * 86400 - tz_offset
    return local_midnight + 6 * 3600 + 1200, local_midnight + 18 * 3600 + 900


def _temperature(lat: float, dt: int, tz_offset: int, rng: random.Random) -> float:
    base = 28.0 - abs(lat) * 0.45
    local_hour = ((dt + tz_offset) % 86400) / 3600
    diurnal = 5.0 * math.sin((local_hour - 9) / 24 * 2 * math.pi)
    return round(base + diurnal + rng.uniform(-1.2, 1.2), 2)


def _weather_block(lat: float, lon: float, dt: int, tz_offset: int) -> dict[str, Any]:
    rng = _rng(round(lat, 2), round(lon, 2), dt)
    temp = _temperature(lat, dt, tz_offset, rng)
    clouds = rng.randint(0, 100)
    raining = rng.random() < 0.2
    if raining:
        cond = _CONDITIONS[5] if rng.random() < 0.3 else _CONDITIONS[4]
    elif clouds > 85:
        cond = _CONDITIONS[3]
    elif clouds > 40:
        cond = _CONDITIONS[2]
    elif clouds > 10:
        cond = _CONDITIONS[1]
    else:
        cond = _CONDITIONS[0]
    sunrise, sunset = _sun_times(dt, tz_offset)
    suffix = "d" if sunrise <= dt < sunset else "n"
    humidity = max(20, min(100, int(95 - (temp - 10) * 1.6 + rng.uniform(-6, 6))))
    pressure = rng.randint(1006, 1022)
    block: dict[str, Any] = {
        "weather": [
            {"id": cond[0], "main": cond[1], "description": cond[2], "icon": cond[3] + suffix}
        ],
        "main": {
            "temp": temp,
            "feels_like": round(temp + (humidity - 60) * 0.03, 2),
            "temp_min": round(temp - rng.uniform(0.3, 1.5), 2),
            "temp_max": round(temp + rng.uniform(0.3, 1.5), 2),
            "pressure": pressure,
            "humidity": humidity,
            "sea_level": pressure,
            "grnd_level": pressure - rng.randint(0, 90),
        },
        "visibility": 6000 if raining else 10000,
        "wind": {"speed": round(rng.uniform(0.5, 8.0), 2), "deg": rng.randint(0, 359)},
        "clouds": {"all": max(clouds, 75) if raining else clouds},
        "raining": raining,
        "rain_mm": round(rng.uniform(0.1, 3.5), 2),
        "sunrise": sunrise,
        "sunset": sunset,
        "suffix": suffix,
    }
    if rng.random() < 0.5:
        block["wind"]["gust"] = round(block["wind"]["speed"] * rng.uniform(1.1, 1.8), 2)
    return block


def current_weather_payload(lat: float, lon: float, now: float) -> dict[str, Any]:
    dt = int(now // 600) * 600
    tz_offset = _tz_offset(lat, lon)
    block = _weather_block(lat, lon, dt, tz_offset)
    place = _nearest(lat, lon)
    payload: dict[str, Any] = {
        "coord": {"lon": round(lon, 4), "lat": round(lat, 4)},
        "weather": block["weather"],
        "base": "stations",
        "main": block["main"],
        "visibility": block["visibility"],
        "wind": block["wind"],
        "clouds": block["clouds"],
        "dt": dt,
        "sys": {
            "type": 1,
            "id": 8394,
            "country": place.country if place else None,
            "sunrise": block["sunrise"],
            "sunset": block["sunset"],
        },
        "timezone": tz_offset,
        "id": place.owm_id if place else 0,
        "name": place.name if place else "",
        "cod": 200,
    }
    if block["raining"]:
        payload["rain"] = {"1h": block["rain_mm"]}
    if payload["sys"]["country"] is None:
        del payload["sys"]["country"]
    return payload


def forecast_payload(lat: float, lon: float, now: float, count: int | None) -> dict[str, Any]:
    tz_offset = _tz_offset(lat, lon)
    first = (int(now // 10800) + 1) * 10800
    total = 40 if count is None else max(1, min(40, count))
    items = []
    for i in range(total):
        dt = first + i * 10800
        block = _weather_block(lat, lon, dt, tz_offset)
        rng = _rng("pop", round(lat, 2), round(lon, 2), dt)
        pop = (
            round(rng.uniform(0.55, 1.0), 2) if block["raining"] else round(rng.uniform(0, 0.4), 2)
        )
        item: dict[str, Any] = {
            "dt": dt,
            "main": {**block["main"], "temp_kf": 0},
            "weather": block["weather"],
            "clouds": block["clouds"],
            "wind": block["wind"],
            "visibility": block["visibility"],
            "pop": pop,
            "sys": {"pod": block["suffix"]},
            "dt_txt": datetime.fromtimestamp(dt, UTC).strftime("%Y-%m-%d %H:%M:%S"),
        }
        if block["raining"]:
            item["rain"] = {"3h": round(block["rain_mm"] * 2.2, 2)}
        items.append(item)
    place = _nearest(lat, lon)
    sunrise, sunset = _sun_times(int(now), tz_offset)
    return {
        "cod": "200",
        "message": 0,
        "cnt": total,
        "list": items,
        "city": {
            "id": place.owm_id if place else 0,
            "name": place.name if place else "",
            "coord": {"lat": round(lat, 4), "lon": round(lon, 4)},
            "country": place.country if place else "",
            "population": place.population if place else 0,
            "timezone": tz_offset,
            "sunrise": sunrise,
            "sunset": sunset,
        },
    }


def _aqi_from_pm25(pm2_5: float) -> int:
    for aqi, limit in ((1, 10), (2, 25), (3, 50), (4, 75)):
        if pm2_5 < limit:
            return aqi
    return 5


def _air_item(lat: float, lon: float, dt: int) -> dict[str, Any]:
    rng = _rng("air", round(lat, 2), round(lon, 2), dt)
    pm2_5 = round(rng.uniform(2, 60), 2)
    return {
        "dt": dt,
        "main": {"aqi": _aqi_from_pm25(pm2_5)},
        "components": {
            "co": round(rng.uniform(150, 900), 2),
            "no": round(rng.uniform(0, 25), 2),
            "no2": round(rng.uniform(2, 70), 2),
            "o3": round(rng.uniform(10, 140), 2),
            "so2": round(rng.uniform(0.5, 20), 2),
            "pm2_5": pm2_5,
            "pm10": round(pm2_5 * rng.uniform(1.1, 1.9), 2),
            "nh3": round(rng.uniform(0.1, 8), 2),
        },
    }


def air_payload(lat: float, lon: float, timestamps: list[int]) -> dict[str, Any]:
    return {
        "coord": [round(lon, 4), round(lat, 4)],
        "list": [_air_item(lat, lon, t) for t in timestamps],
    }


def _geo_entry(place: Place) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": place.name,
        "local_names": {"pt": place.pt_name, "en": place.name},
        "lat": place.lat,
        "lon": place.lon,
        "country": place.country,
    }
    if place.state:
        entry["state"] = place.state
    return entry


def _direct(query: str, limit: int) -> list[dict[str, Any]]:
    parts = [p.strip() for p in query.split(",") if p.strip()]
    if not parts:
        return []
    city = _normalize(parts[0])
    country = parts[-1].upper() if len(parts) > 1 and len(parts[-1]) == 2 else None
    found = [
        p
        for p in GAZETTEER
        if city in {_normalize(p.name), _normalize(p.pt_name)}
        and (country is None or p.country == country)
    ]
    return [_geo_entry(p) for p in found[:limit]]


def _json(status: int, body: Any) -> httpx.Response:
    return httpx.Response(status, json=body)


class _Reject(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.response = _json(status, {"cod": str(status), "message": message})


def _point(params: httpx.QueryParams) -> tuple[float, float]:
    try:
        lat, lon = float(params["lat"]), float(params["lon"])
    except (KeyError, ValueError) as exc:
        raise _Reject(400, "Nothing to geocode") from exc
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise _Reject(400, "wrong latitude")
    return lat, lon


def _limit(params: httpx.QueryParams) -> int:
    return int(params.get("limit", "5"))


def _hour(now: float) -> int:
    return int(now // 3600) * 3600


def _route_direct(params: httpx.QueryParams, _now: float) -> Any:
    query = params.get("q", "")
    if not query:
        raise _Reject(400, "Nothing to geocode")
    return _direct(query, _limit(params))


def _route_zip(params: httpx.QueryParams, _now: float) -> Any:
    raw = params.get("zip", "").upper()
    entry = _ZIPS.get(raw)
    if entry is None:
        raise _Reject(404, "not found")
    code, name, lat, lon = entry
    return {"zip": code, "name": name, "lat": lat, "lon": lon, "country": raw.split(",")[-1]}


def _route_reverse(params: httpx.QueryParams, _now: float) -> Any:
    place = _nearest(*_point(params))
    return [_geo_entry(place)][: _limit(params)] if place else []


def _route_weather(params: httpx.QueryParams, now: float) -> Any:
    return current_weather_payload(*_point(params), now)


def _route_forecast(params: httpx.QueryParams, now: float) -> Any:
    cnt = params.get("cnt")
    return forecast_payload(*_point(params), now, int(cnt) if cnt else None)


def _route_air(params: httpx.QueryParams, now: float) -> Any:
    return air_payload(*_point(params), [_hour(now)])


def _route_air_forecast(params: httpx.QueryParams, now: float) -> Any:
    hour = _hour(now)
    return air_payload(*_point(params), [hour + h * 3600 for h in range(1, 97)])


def _route_air_history(params: httpx.QueryParams, now: float) -> Any:
    lat, lon = _point(params)
    start, end = int(params.get("start", "0")), int(params.get("end", "0"))
    first = -(-start // 3600) * 3600
    return air_payload(lat, lon, list(range(first, min(end, _hour(now)) + 1, 3600)))


_ROUTES: dict[str, Callable[[httpx.QueryParams, float], Any]] = {
    "/geo/1.0/direct": _route_direct,
    "/geo/1.0/zip": _route_zip,
    "/geo/1.0/reverse": _route_reverse,
    "/data/2.5/weather": _route_weather,
    "/data/2.5/forecast": _route_forecast,
    "/data/2.5/air_pollution": _route_air,
    "/data/2.5/air_pollution/forecast": _route_air_forecast,
    "/data/2.5/air_pollution/history": _route_air_history,
}


def build_fake_transport(clock: Callable[[], float] = time.time) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("appid") != FAKE_API_KEY:
            return _json(401, _INVALID_KEY)
        route = _ROUTES.get(request.url.path)
        if route is None:
            return _json(404, {"cod": "404", "message": "Internal error"})
        try:
            return _json(200, route(params, clock()))
        except _Reject as rejection:
            return rejection.response

    return httpx.MockTransport(handler)
