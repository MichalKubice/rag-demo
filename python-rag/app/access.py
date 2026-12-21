import asyncio
import re
import secrets
from uuid import uuid4

from starlette.responses import JSONResponse

from app.config import settings


def error_response(status: int, code: str, message: str, request_id: str, headers=None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {
        "code": code, "message": message, "request_id": request_id,
    }}, headers=headers)


class AccessBoundary:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"].startswith("/rag/sources/"):
            original_send = send

            async def source_send(message):
                if message["type"] == "http.response.start":
                    headers = [(key, value) for key, value in message.get("headers", []) if key != b"cache-control"]
                    message = {**message, "headers": [*headers, (b"cache-control", b"no-store")]}
                await original_send(message)

            send = source_send
        headers = dict(scope["headers"])
        supplied_id = headers.get(b"x-request-id", b"").decode("latin1")
        request_id = supplied_id if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", supplied_id) else str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        if scope["path"].startswith("/rag/"):
            if not settings.rag_service_token:
                response = error_response(503, "SERVICE_UNAVAILABLE", "Service is not configured", request_id)
                await response(scope, receive, send)
                return
            auth = headers.get(b"authorization", b"").decode("latin1")
            if not secrets.compare_digest(auth.encode(), f"Bearer {settings.rag_service_token}".encode()):
                response = error_response(401, "UNAUTHORIZED", "Authentication required", request_id,
                                          {"WWW-Authenticate": "Bearer"})
                await response(scope, receive, send)
                return
            if settings.public_mode and (scope["path"].startswith("/rag/index/")
                                         or scope["path"].startswith("/rag/cache/")):
                response = error_response(403, "FORBIDDEN", "Admin mutations are disabled in public mode", request_id)
                await response(scope, receive, send)
                return
        body_deadline = asyncio.get_running_loop().time() + settings.body_timeout_s
        body = bytearray()
        while True:
            try:
                async with asyncio.timeout_at(body_deadline):
                    message = await receive()
            except TimeoutError:
                response = error_response(408, "UPSTREAM_TIMEOUT", "Request body timed out", request_id)
                await response(scope, receive, send)
                return
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > 65536:
                response = error_response(413, "PAYLOAD_TOO_LARGE", "Request body exceeds 64 KiB", request_id)
                await response(scope, receive, send)
                return
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
