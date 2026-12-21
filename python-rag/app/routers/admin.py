from fastapi import APIRouter, Depends

from app.config import settings
from app.dependencies import get_rag_service
from app.models.responses import CacheInvalidateResponse, StatusResponse
from app.services.rag_service import RagService
from app.validators import load_enabled_tenant

router = APIRouter(prefix="/rag", tags=["Admin"])


@router.get("/status/{tenant_id}", response_model=StatusResponse)
async def get_status(tenant_id: str, service: RagService = Depends(get_rag_service)) -> StatusResponse:
    load_enabled_tenant(tenant_id, settings.tenant_data_dir)
    return await service.get_index_status(tenant_id)


@router.post("/cache/{tenant_id}/invalidate", response_model=CacheInvalidateResponse)
async def invalidate_cache(tenant_id: str, service: RagService = Depends(get_rag_service)) -> CacheInvalidateResponse:
    load_enabled_tenant(tenant_id, settings.tenant_data_dir)
    await service.invalidate_cache(tenant_id)
    return CacheInvalidateResponse(tenant_id=tenant_id, message="Cache invalidated")
