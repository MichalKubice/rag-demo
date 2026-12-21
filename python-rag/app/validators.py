import json
import re
from pathlib import Path

from fastapi import HTTPException

_TENANT_ID_RE = re.compile(r"[a-zA-Z0-9_-]{1,64}")


def is_tenant_id(tenant_id: str) -> bool:
    return _TENANT_ID_RE.fullmatch(tenant_id) is not None


def validate_tenant_id(tenant_id: str) -> str:
    if not is_tenant_id(tenant_id):
        raise HTTPException(status_code=400, detail={"code": "VALIDATION_ERROR", "message": "Invalid tenant ID"})
    return tenant_id


def load_enabled_tenant(tenant_id: str, data_dir: str) -> dict:
    validate_tenant_id(tenant_id)
    try:
        tenant = json.loads((Path(data_dir) / f"{tenant_id}.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail={"code": "TENANT_NOT_FOUND", "message": "Tenant not found"}) from None
    if not isinstance(tenant, dict) or tenant.get("id") != tenant_id:
        raise HTTPException(status_code=500, detail={"code": "INTERNAL_ERROR", "message": "Invalid tenant configuration"})
    if tenant.get("enabled") is not True:
        raise HTTPException(status_code=403, detail={"code": "TENANT_DISABLED", "message": "Tenant is disabled"})
    return tenant
