class DomainError(Exception):
    code = "domain_error"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    code = "not_found"


class LocationNotFoundError(NotFoundError):
    code = "location_not_found"

    def __init__(self, location_id: int) -> None:
        super().__init__(f"Localização {location_id} não existe")
        self.location_id = location_id


class IngestionRunNotFoundError(NotFoundError):
    code = "ingestion_run_not_found"

    def __init__(self, run_id: int) -> None:
        super().__init__(f"Execução de ingestão {run_id} não existe")


class PlaceNotFoundError(NotFoundError):
    code = "place_not_found"


class ConflictError(DomainError):
    code = "conflict"


class IngestionInProgressError(ConflictError):
    code = "ingestion_in_progress"

    def __init__(self) -> None:
        super().__init__("Já existe uma ingestão em andamento; tente de novo em instantes")


class InvalidCursorError(DomainError):
    code = "invalid_cursor"

    def __init__(self) -> None:
        super().__init__("Cursor de paginação inválido")


class NoDataError(NotFoundError):
    code = "no_data"

    def __init__(self, location_id: int, what: str) -> None:
        super().__init__(f"Ainda não há {what} para a localização {location_id}")


class InvalidRangeError(DomainError):
    code = "invalid_range"
