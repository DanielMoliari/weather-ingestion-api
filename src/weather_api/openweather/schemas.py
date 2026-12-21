from pydantic import BaseModel, ConfigDict, Field


class _Payload(BaseModel):
    model_config = ConfigDict(extra="allow", frozen=True)


class Coord(_Payload):
    lat: float
    lon: float


class Condition(_Payload):
    id: int
    main: str
    description: str
    icon: str


class MainMetrics(_Payload):
    temp: float
    feels_like: float
    temp_min: float
    temp_max: float
    pressure: int
    humidity: int
    sea_level: int | None = None
    grnd_level: int | None = None


class Wind(_Payload):
    speed: float
    deg: int
    gust: float | None = None


class Clouds(_Payload):
    all: int


class Precipitation1h(_Payload):
    one_hour: float = Field(alias="1h")


class Precipitation3h(_Payload):
    three_hours: float = Field(alias="3h")


class CurrentSys(_Payload):
    country: str | None = None
    sunrise: int | None = None
    sunset: int | None = None


class CurrentWeather(_Payload):
    coord: Coord
    weather: list[Condition] = Field(min_length=1)
    main: MainMetrics
    visibility: int | None = None
    wind: Wind
    clouds: Clouds
    rain: Precipitation1h | None = None
    snow: Precipitation1h | None = None
    dt: int
    sys: CurrentSys
    timezone: int
    id: int
    name: str
    cod: int | str


class ForecastMain(MainMetrics):
    temp_kf: float | None = None


class ForecastSys(_Payload):
    pod: str


class ForecastItem(_Payload):
    dt: int
    main: ForecastMain
    weather: list[Condition] = Field(min_length=1)
    clouds: Clouds
    wind: Wind
    visibility: int | None = None
    pop: float = Field(ge=0, le=1)
    rain: Precipitation3h | None = None
    snow: Precipitation3h | None = None
    sys: ForecastSys
    dt_txt: str


class ForecastCity(_Payload):
    id: int
    name: str
    coord: Coord
    country: str
    population: int | None = None
    timezone: int
    sunrise: int
    sunset: int


class Forecast(_Payload):
    cod: int | str
    cnt: int
    list: list[ForecastItem]
    city: ForecastCity


class GeoLocation(_Payload):
    name: str
    local_names: dict[str, str] | None = None
    lat: float
    lon: float
    country: str
    state: str | None = None

    def name_in(self, lang: str) -> str:
        names = self.local_names or {}
        return names.get(lang.split("_", maxsplit=1)[0].lower()) or self.name


class ZipLocation(_Payload):
    zip: str
    name: str
    lat: float
    lon: float
    country: str


class AirMain(_Payload):
    aqi: int = Field(ge=1, le=5)


class AirComponents(_Payload):
    co: float
    no: float
    no2: float
    o3: float
    so2: float
    pm2_5: float
    pm10: float
    nh3: float


class AirItem(_Payload):
    dt: int
    main: AirMain
    components: AirComponents


class AirPollution(_Payload):
    coord: list[float] | Coord
    list: list[AirItem]


class ErrorBody(_Payload):
    cod: int | str | None = None
    message: str | None = None
