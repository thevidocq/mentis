"""Answers for malformed requests: a clear 4xx instead of a 500 and a stack trace in the logs.

- Validation errors never echo the submitted values (a mistyped password would come back in the
  response, and a value the JSON encoder cannot write would turn the 422 into a 500).
- Text the database or UTF-8 cannot store (NUL characters, lone surrogates) is refused with 422.
- JSON nested deeper than Python can parse is refused with 400.
- A statement that waited too long for a lock (another request or the worker holds the row) answers
  409 "busy": it never keeps a pooled connection waiting, so a few of them cannot stall the app.
"""

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import logging

from sqlalchemy.exc import DataError, OperationalError

INVALID_TEXT = "The request contains characters that cannot be stored."


def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{k: v for k, v in e.items() if k not in ("input", "ctx", "url")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


def _invalid_text(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": INVALID_TEXT})


def _too_deep(_: Request, __: Exception) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": "The request is nested too deeply."})


BUSY = "This item is being changed by another operation (for example a document being processed). Try again in a moment."
_log = logging.getLogger("mentis.errors")


def _operational(request: Request, exc: OperationalError) -> JSONResponse:
    if getattr(exc.orig, "sqlstate", None) == "55P03":  # lock_not_available (lock_timeout)
        _log.warning("lock timeout on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=409, content={"detail": BUSY})
    _log.error("database error on %s %s: %s", request.method, request.url.path, exc.orig.__class__.__name__)
    return JSONResponse(status_code=503, content={"detail": "The database is not available right now. Try again later."})


def install(app: FastAPI) -> None:
    app.add_exception_handler(OperationalError, _operational)
    app.add_exception_handler(RequestValidationError, _validation)
    app.add_exception_handler(UnicodeEncodeError, _invalid_text)
    app.add_exception_handler(DataError, _invalid_text)
    app.add_exception_handler(RecursionError, _too_deep)
