class OpenWeatherError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, endpoint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.endpoint = endpoint


class OpenWeatherAuthError(OpenWeatherError):
    pass


class OpenWeatherNotFoundError(OpenWeatherError):
    pass


class OpenWeatherRateLimitError(OpenWeatherError):
    def __init__(
        self, message: str, *, retry_after: float | None, status_code: int = 429, endpoint: str = ""
    ) -> None:
        super().__init__(message, status_code=status_code, endpoint=endpoint)
        self.retry_after = retry_after


class OpenWeatherUnavailableError(OpenWeatherError):
    pass


class OpenWeatherBadRequestError(OpenWeatherError):
    pass


class OpenWeatherContractError(OpenWeatherError):
    pass
