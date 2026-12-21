import base64
import binascii
from datetime import UTC, datetime

from weather_api.errors import InvalidCursorError

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


def encode_cursor(value: datetime) -> str:
    return base64.urlsafe_b64encode(value.astimezone(UTC).isoformat().encode()).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> datetime | None:
    if cursor is None:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        value = datetime.fromisoformat(base64.urlsafe_b64decode(padded.encode()).decode())
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidCursorError() from exc
    if value.tzinfo is None:
        raise InvalidCursorError()
    return value


def next_cursor(timestamps: list[datetime], limit: int) -> str | None:
    if len(timestamps) < limit or not timestamps:
        return None
    return encode_cursor(timestamps[-1])
