"""Limit multipart request bodies before the framework spools uploaded files."""
from starlette.responses import JSONResponse
from starlette.formparsers import MultiPartException


class BodyTooLarge(MultiPartException):
    pass


class UploadLimitMiddleware:
    def __init__(self, app, max_body_bytes):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or not scope["path"].startswith("/api/sessions/") or not scope["path"].endswith("/segments"):
            return await self.app(scope, receive, send)

        async def reject():
            response = JSONResponse(status_code=413, content={"error_code": "AUDIO_TOO_LARGE", "message": "Audio exceeds the upload limit."})
            await response(scope, receive, send)

        headers = dict(scope.get("headers", []))
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            length = 0
        if length > self.max_body_bytes:
            return await reject()

        count = 0
        exceeded = False
        rejected = False

        async def limited_receive():
            nonlocal count, exceeded
            message = await receive()
            count += len(message.get("body", b""))
            if count > self.max_body_bytes:
                exceeded = True
                raise BodyTooLarge()
            return message

        async def limited_send(message):
            nonlocal rejected
            if exceeded:
                if not rejected:
                    rejected = True
                    await reject()
                return
            await send(message)

        try:
            await self.app(scope, limited_receive, limited_send)
        except BodyTooLarge:
            if not rejected:
                await reject()
