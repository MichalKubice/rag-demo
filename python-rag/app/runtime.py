import hashlib
import json
import logging
import os
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path

import tiktoken

from app.access import error_response
from app.config import settings
from app.validators import load_enabled_tenant

logger = logging.getLogger(__name__)
request_context = ContextVar("request_log_context", default=None)


def provider_configured() -> bool:
    return bool(settings.inference_enabled and settings.openai_api_key and settings.pinecone_api_key
                and settings.index_name and settings.rag_service_token and settings.pinecone_host)


def prepare_tokenizers():
    # These static assets are baked into the runtime image, not fetched at serving time.
    cache = Path(os.environ.get("TIKTOKEN_CACHE_DIR") or os.environ.get("DATA_GYM_CACHE_DIR")
                 or str(Path(tempfile.gettempdir()) / "data-gym-cache"))
    assets = {"cl100k_base": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
              "o200k_base": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"}
    for name, expected in assets.items():
        url = f"https://openaipublic.blob.core.windows.net/encodings/{name}.tiktoken"
        with (cache / hashlib.sha1(url.encode()).hexdigest()).open("rb") as asset:
            content = asset.read(4_000_001)
        if len(content) > 4_000_000 or hashlib.sha256(content).hexdigest() != expected:
            raise ValueError("Tokenizer asset is unavailable or invalid")
    tiktoken.get_encoding("cl100k_base")
    tiktoken.get_encoding("o200k_base")


def local_ready(app) -> bool:
    service = getattr(app.state, "rag_service", None)
    if not provider_configured() or service is None or not getattr(app.state, "tokenizers_ready", False):
        return False
    try:
        enabled = []
        for path in sorted(Path(settings.tenant_data_dir).glob("*.json")):
            tenant = json.loads(path.read_bytes())
            if not isinstance(tenant, dict) or tenant.get("id") != path.stem:
                return False
            if tenant.get("enabled") is True:
                load_enabled_tenant(path.stem, settings.tenant_data_dir)
                enabled.append(path.stem)
        if not enabled:
            return False
        return all(service.store.status(tenant, index_host=service._index.host).status == "READY" for tenant in enabled)
    except Exception:
        return False


class SafeFormatter(logging.Formatter):
    def format(self, record):
        # Never render third-party messages, exception strings or tracebacks.
        payload = {"level": record.levelname, "event": "runtime"}
        for key in ("request_id", "tenant_id", "mode", "duration_ms", "status", "code", "usage"):
            value = getattr(record, key, None)
            if value is None and key in ("request_id", "tenant_id"):
                value = (request_context.get() or {}).get(key)
            if value is not None:
                payload[key] = value
        return json.dumps(payload)


def configure_logging():
    handler = logging.StreamHandler()
    handler.setFormatter(SafeFormatter())
    logging.basicConfig(level=settings.log_level.upper(), handlers=[handler], force=True)


class SafeApplication:
    """Outer boundary also contains Starlette's re-raise after an error response."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        context = request_context.set(scope.setdefault("state", {}))
        started = time.monotonic()
        status = 500
        response_started = False

        async def tracked_send(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            logger.error("request failed", extra={"code": "INTERNAL_ERROR"})
            if not response_started:
                response = error_response(500, "INTERNAL_ERROR", "Internal server error",
                                          scope.get("state", {}).get("request_id", "unknown"))
                await response(scope, receive, tracked_send)
        finally:
            state = scope.get("state", {})
            logger.info("request completed", extra={"request_id": state.get("request_id"),
                        "tenant_id": state.get("tenant_id"), "mode": settings.retrieval_mode,
                        "status": status, "duration_ms": round((time.monotonic() - started) * 1000, 2)})
            request_context.reset(context)
