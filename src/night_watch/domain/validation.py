from typing import Any

from pydantic import ValidationError

from night_watch.domain.events import validate_event
from night_watch.domain.models import EventType


class RequestValidationError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def validate_request(data: Any):
    if not isinstance(data, dict):
        raise RequestValidationError("MALFORMED_JSON")

    event_type = data.get("type")

    if event_type is None:
        raise RequestValidationError("MISSING_FIELD")

    if not isinstance(event_type, str):
        raise RequestValidationError("INVALID_FIELD")

    if event_type not in EventType._value2member_map_:
        raise RequestValidationError("UNKNOWN_TYPE")

    try:
        return validate_event(data)
    except ValidationError as exc:
        errors = exc.errors()

        # A required field that is absent or explicitly null is MISSING_FIELD.
        if any(
            error["type"] == "missing"
            or (
                error.get("input", object()) is None
                and error["type"] != "extra_forbidden"
            )
            for error in errors
        ):
            raise RequestValidationError("MISSING_FIELD") from exc

        raise RequestValidationError("INVALID_FIELD") from exc
