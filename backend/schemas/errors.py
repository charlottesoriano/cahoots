from pydantic import BaseModel


class FieldError(BaseModel):
    field: str  # where the problem is, e.g. "amount" or "shares.0.user_id"
    message: str


class ErrorDetail(BaseModel):
    code: str  # for the app to check, e.g. "not_found"
    message: str  # for people to read
    fields: list[FieldError] = []  # only filled in when the input is invalid


class ErrorResponse(BaseModel):
    error: ErrorDetail
