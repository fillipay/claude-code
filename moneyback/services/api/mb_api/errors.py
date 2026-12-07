"""RFC 9457 Problem Details."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mb_core.claims import InvalidTransition
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM = "application/problem+json"


class Problem(Exception):
    def __init__(
        self, status: int, title: str, detail: str | None = None, type_: str = "about:blank", **extra: Any
    ) -> None:
        super().__init__(title)
        self.status, self.title, self.detail, self.type, self.extra = status, title, detail, type_, extra


def _resp(
    status: int, title: str, detail: str | None, type_: str = "about:blank", **extra: Any
) -> JSONResponse:
    body: dict[str, Any] = {"type": type_, "title": title, "status": status}
    if detail:
        body["detail"] = detail
    body.update(extra)
    return JSONResponse(body, status_code=status, media_type=PROBLEM)


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(_: Request, e: Problem) -> JSONResponse:
        return _resp(e.status, e.title, e.detail, e.type, **e.extra)

    @app.exception_handler(InvalidTransition)
    async def _transition(_: Request, e: InvalidTransition) -> JSONResponse:
        return _resp(
            409,
            "Invalid claim transition",
            str(e),
            "https://moneyback.example/problems/invalid-transition",
            from_status=e.from_status,
            to_status=e.to_status,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException) -> JSONResponse:
        return _resp(e.status_code, str(e.detail) if e.detail else "Error", None)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, e: RequestValidationError) -> JSONResponse:
        errors = [{"loc": [str(x) for x in err["loc"]], "msg": err["msg"]} for err in e.errors()]
        return _resp(
            422, "Validation failed", None, "https://moneyback.example/problems/validation", errors=errors
        )


def not_found(what: str = "Resource") -> Problem:
    # Same response for "missing" and "not yours" so IDs cannot be probed (IDOR).
    return Problem(404, f"{what} not found")
