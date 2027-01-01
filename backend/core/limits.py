from starlette.exceptions import HTTPException

from core.errors import error_response

MAX_BODY_BYTES = 1_000_000  # far more than any request needs. photos won't go through the API


class BodyLimit:
    """Refuse huge requests before reading them, so they can't fill up the memory."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        announced = dict(scope["headers"]).get(b"content-length", b"0")
        if announced.isdigit() and int(announced) > MAX_BODY_BYTES:
            return await error_response(413, "The request is too large")(scope, receive, send)

        # the size isn't always announced, so count what really arrives too
        received = 0

        async def counted_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(413, "The request is too large")
            return message

        await self.app(scope, counted_receive, send)
