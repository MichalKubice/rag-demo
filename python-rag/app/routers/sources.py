import re

from fastapi import APIRouter, Depends, HTTPException, Request

from app.dependencies import get_rag_service
from app.models.generations import GenerationError
from app.models.published_sources import PublishedSourceDetail, PublishedSourceList
from app.services.published_sources import published_detail, published_list, source_not_found
from app.services.rag_service import RagService

router = APIRouter(prefix="/rag/sources", tags=["Published sources"])


def validate_query(request: Request, fields: dict[str, str]):
    pairs = list(request.query_params.multi_items())
    if (len(pairs) != len({key for key, _ in pairs}) or any(key not in fields for key, _ in pairs)
            or any(re.fullmatch(fields[key], value) is None for key, value in pairs)
            or any(key not in request.query_params for key in ("generationId", "sourceVersion") if fields)):
        raise HTTPException(status_code=400, detail={"code": "VALIDATION_ERROR", "message": "Invalid source query"})


def capture(service, tenant_id):
    if tenant_id not in {"demo", "atelier"}:
        raise source_not_found()
    try:
        return service.capture_source_snapshot(tenant_id)
    except GenerationError:
        raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE",
                                                   "message": "Published knowledge base is not ready"}) from None


@router.get("/{tenant_id}", response_model=PublishedSourceList)
async def list_sources(tenant_id: str, request: Request, service: RagService = Depends(get_rag_service)):
    validate_query(request, {})
    return published_list(capture(service, tenant_id))


@router.get("/{tenant_id}/{source_id}", response_model=PublishedSourceDetail)
async def get_source(tenant_id: str, source_id: str, request: Request, service: RagService = Depends(get_rag_service)):
    if re.fullmatch(r"source-[a-f0-9]{64}", source_id) is None:
        raise HTTPException(status_code=400, detail={"code": "VALIDATION_ERROR", "message": "Invalid source ID"})
    validate_query(request, {"generationId": r"[a-f0-9]{32}", "sourceVersion": r"[a-f0-9]{64}",
                             "chunkId": r"chunk-[a-f0-9]{64}"})
    return published_detail(capture(service, tenant_id), source_id, request.query_params["generationId"],
                            request.query_params["sourceVersion"], request.query_params.get("chunkId"))
