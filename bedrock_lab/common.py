"""Shared contracts: validated inputs, stable identities, public errors."""
from __future__ import annotations
import hashlib
import json
import re
from dataclasses import dataclass

class ApiError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code

def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)

def principal(issuer: str, subject: str) -> str:
    if not issuer or not subject:
        raise ApiError(401, "authentication_required")
    return digest(canonical([issuer, subject]))

def obj(value, required=(), optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or not value.keys() <= set(required) | set(optional):
        raise ApiError(400, "invalid_fields")
    return value

def text(value, maxlen=4000, *, minlen=1):
    if not isinstance(value, str) or not minlen <= len(value.strip()) <= maxlen or "\x00" in value:
        raise ApiError(400, "invalid_text")
    return value.strip()

def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ApiError(400, "invalid_integer")
    return value

def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
        raise ApiError(400, "invalid_identifier")
    return value

def parse_json(raw: str):
    def reject_pairs(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("duplicate key")
            result[k] = v
        return result
    try:
        return json.loads(raw, object_pairs_hook=reject_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))
    except (ValueError, TypeError, RecursionError):
        raise ApiError(400, "invalid_json") from None

def model_json(raw):
    try:
        return parse_json(raw)
    except ApiError:
        raise ApiError(502, "invalid_model_output") from None

@dataclass(frozen=True)
class Response:
    status: int
    body: object
    content_type: str = "application/json"
