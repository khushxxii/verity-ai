from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from verity.errors import AppError
from verity.logs import get_logger

logger = get_logger(__name__)


def _body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(_request: Request, error: AppError) -> JSONResponse:
        if error.status_code >= 500:
            logger.error("service_error", code=error.code, reason=error.message)
        headers = {}
        if "retry_after" in error.details:
            headers["Retry-After"] = str(error.details["retry_after"])
        return JSONResponse(
            _body(error.code, error.message, error.details),
            status_code=error.status_code,
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    def handle_validation(_request: Request, error: RequestValidationError) -> JSONResponse:
        # Pydantic's own output repeats the input, which could be a password.
        fields = {
            ".".join(str(part) for part in item["loc"][1:]) or "body": _readable(item["msg"])
            for item in error.errors()
        }
        message = next(iter(fields.values()), "The request is not valid.")
        return JSONResponse(_body("invalid_input", message, {"fields": fields}), status_code=422)

    @app.exception_handler(HTTPException)
    def handle_http(_request: Request, error: HTTPException) -> JSONResponse:
        return JSONResponse(
            _body("http_error", str(error.detail)),
            status_code=error.status_code,
            headers=error.headers,
        )

    @app.exception_handler(Exception)
    def handle_unexpected(_request: Request, error: Exception) -> JSONResponse:
        logger.exception("unhandled_error", error_type=type(error).__name__)
        return JSONResponse(
            _body("internal_error", "Something went wrong. Try again."), status_code=500
        )


def _readable(message: str) -> str:
    return message.removeprefix("Value error, ")
