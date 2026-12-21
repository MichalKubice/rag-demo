import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.access import AccessBoundary, error_response
from app.config import settings
from app.dependencies import init_embedding_model, init_llm, init_pinecone
from app.routers import admin_router, chat_router, sources_router
from app.runtime import SafeApplication, configure_logging, local_ready, prepare_tokenizers, provider_configured
from app.services.rag_service import RagService

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.rag_service = None
    app.state.tokenizers_ready = False
    try:
        prepare_tokenizers()
        app.state.tokenizers_ready = True
        if provider_configured():
            # Explicit host avoids startup discovery or any provider request.
            app.state.pinecone_index = await init_pinecone()
            app.state.embedding_model = init_embedding_model()
            app.state.llm = init_llm()
            app.state.rag_service = RagService(
                index=app.state.pinecone_index, embeddings=app.state.embedding_model, llm=app.state.llm,
                data_dir=settings.tenant_data_dir, chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap,
            )
    except Exception:
        logger.error("runtime code=STARTUP_UNAVAILABLE")
    logger.info("runtime initialized; readiness is local only")
    yield
    logger.info("Python RAG service shutting down")


app = FastAPI(
    title="Python RAG Service",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(AccessBoundary)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
    return error_response(exc.status_code, detail.get("code", "NOT_FOUND"),
                          detail.get("message", "Request failed"), request.state.request_id, exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    response = error_response(400, "VALIDATION_ERROR", "Invalid request", request.state.request_id)
    # Do not serialize input values or Pydantic ctx, which can contain secrets or non-JSON exceptions.
    content = json.loads(response.body)
    content["error"]["details"] = [{"field": ".".join(map(str, error["loc"])),
                                   "message": error["msg"], "code": error["type"]} for error in exc.errors()]
    return JSONResponse(status_code=400, content=content)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled exception", extra={"code": "INTERNAL_ERROR", "request_id": request.state.request_id})
    return error_response(500, "INTERNAL_ERROR", "Internal server error", request.state.request_id)


@app.get("/health", status_code=200)
async def health() -> dict:
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "0.1.0",
    }


@app.get("/rag/ready", status_code=200)
async def ready(request: Request) -> JSONResponse:
    if not local_ready(request.app):
        return error_response(503, "SERVICE_UNAVAILABLE", "Service is not ready", request.state.request_id,
                              {"Cache-Control": "no-store"})
    return JSONResponse({"status": "ready", "timestamp": datetime.now(timezone.utc).isoformat()},
                        headers={"Cache-Control": "no-store"})


app.include_router(chat_router)
app.include_router(admin_router)
app.include_router(sources_router)


application = SafeApplication(app)


def main() -> None:
    uvicorn.run("app.main:application", host="0.0.0.0", port=settings.port,
                access_log=False, proxy_headers=False, log_config=None)


if __name__ == "__main__":
    main()
