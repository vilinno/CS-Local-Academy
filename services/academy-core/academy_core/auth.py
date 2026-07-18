from __future__ import annotations

import secrets

from starlette.requests import Request


def bearer_token(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def token_matches(provided: str | None, expected: str) -> bool:
    if provided is None:
        return False
    return secrets.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def request_origin_allowed(request: Request, allowed_origins: tuple[str, ...], *, test_mode: bool) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True
    if test_mode and origin == "http://testserver":
        return True
    return origin in allowed_origins
