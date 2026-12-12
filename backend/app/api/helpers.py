from __future__ import annotations

from typing import Type, TypeVar
from uuid import UUID

from flask import jsonify, request
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def parse_json_payload(schema_cls: Type[T]) -> tuple[T | None, tuple | None]:
    raw = request.get_json(silent=True)
    if raw is None or not isinstance(raw, dict):
        return None, (
            jsonify(
                {
                    "error": {
                        "code": "INVALID_JSON",
                        "message": "Request body must be a valid JSON object.",
                    }
                }
            ),
            400,
        )
    try:
        return schema_cls.model_validate(raw), None
    except ValidationError as exc:
        errors = []
        for err in exc.errors():
            field = ".".join(str(p) for p in err.get("loc", []))
            raw_msg = str(err.get("msg", "Invalid value"))
            if raw_msg.startswith("Value error, "):
                raw_msg = raw_msg[len("Value error, "):]
            errors.append({"field": field, "message": raw_msg})
        summary = "; ".join(
            f"{e['field']}: {e['message']}" if e["field"] else e["message"]
            for e in errors
        )
        return None, (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": summary or "Request payload validation failed.",
                        "details": errors,
                    }
                }
            ),
            422,
        )


def api_error(code: str, message: str, status_code: int = 400, details=None):
    body: dict = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return jsonify(body), status_code


def parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(str(value))
    except ValueError:
        return None
