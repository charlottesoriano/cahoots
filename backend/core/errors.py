"""Every error leaves the API in the same shape:

{"error": {"code": "not_found", "message": "Event not found", "fields": []}}
"""
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from schemas.errors import ErrorDetail, ErrorResponse, FieldError

CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    410: "gone",
    413: "too_large",
    422: "validation_error",
    503: "unavailable",
}


def error_response(
    status: int, message: str, fields: list[FieldError] | None = None, headers: dict | None = None
) -> JSONResponse:
    code = CODES.get(status) or ("internal_error" if status >= 500 else "error")
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, fields=fields or []))
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


# every `raise HTTPException(...)`, plus FastAPI's own 404 and 405. keeps the headers,
# because a 401 has to carry WWW-Authenticate
async def handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
    message = error.detail if isinstance(error.detail, str) else HTTPStatus(error.status_code).phrase
    return error_response(error.status_code, message, headers=error.headers)


# the request doesn't match the schema. the values that were sent are left out on
# purpose, so private data isn't echoed back
async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    fields = []
    for problem in error.errors():
        # loc is like ("body", "shares", 0, "user_id"). the first part only says where
        # in the request it was
        path = problem["loc"][1:] or problem["loc"]
        message = problem["msg"].removeprefix("Value error, ")
        fields.append(FieldError(field=".".join(str(part) for part in path), message=message))
    return error_response(422, "The request is not valid", fields)


# anything we didn't expect. the details go to the server log (Starlette logs the
# traceback after this), never to the client
async def handle_unexpected_error(request: Request, error: Exception) -> JSONResponse:
    return error_response(500, "Something went wrong")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, handle_http_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
