import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request

from app.capacity import capacity
from app.config import settings
from app.dependencies import get_rag_service
from app.errors import is_provider_timeout
from app.models.generations import GenerationError
from app.models.requests import QueryRequest
from app.models.responses import QueryResponse
from app.models.retrieval import RetrievalError
from app.services.rag_service import RagService
from app.validators import load_enabled_tenant

router = APIRouter(prefix="/rag", tags=["RAG"])


@router.post("/query", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    http_request: Request,
    service: RagService = Depends(get_rag_service),
) -> QueryResponse:
    load_enabled_tenant(request.tenant_id, settings.tenant_data_dir)
    http_request.state.tenant_id = request.tenant_id
    capacity.acquire()
    task = asyncio.create_task(service.process_query(request))

    async def cancel_on_disconnect():
        while not task.done():
            if await http_request.is_disconnected():
                task.cancel()
                return
            await asyncio.sleep(0.1)

    disconnect = asyncio.create_task(cancel_on_disconnect())
    try:
        async with asyncio.timeout(settings.query_timeout_s):
            return await asyncio.shield(task)
    except TimeoutError:
        raise HTTPException(status_code=504, detail={"code": "UPSTREAM_TIMEOUT", "message": "RAG query timed out"}) from None
    except asyncio.CancelledError:
        raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE", "message": "Query cancelled"}) from None
    except HTTPException:
        raise
    except GenerationError as error:
        raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE", "message": str(error)}) from None
    except RetrievalError as error:
        raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE", "message": str(error)}) from None
    except Exception as error:
        if is_provider_timeout(error):
            raise HTTPException(status_code=504, detail={"code": "UPSTREAM_TIMEOUT", "message": "Provider timed out"}) from None
        raise HTTPException(status_code=502, detail={"code": "LLM_API_ERROR", "message": "RAG provider failed"}) from None
    finally:
        if not task.cancelling():
            task.cancel()
        disconnect.cancel()
        cleanup = asyncio.gather(task, disconnect, return_exceptions=True)
        # A second cancellation must not release the slot before provider work ends.
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                continue
        capacity.release()
