"""Whole-tenant data export/import, independent of Google Sheets sync - see
app/imports/export_import.py for exactly what's included and why."""
import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.imports.export_import import TenantImportError, export_tenant_data, import_tenant_data
from app.security.user_registry import registry

router = APIRouter(prefix="/api/export", tags=["export"])


class ImportIn(BaseModel):
    data: dict


@router.get("")
def export_data(session: Session = Depends(get_session)):
    tenant = registry.get_active() or "export"
    payload = export_tenant_data(session, tenant)
    filename = f"{tenant}_export_{date.today().isoformat()}.json"
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import")
def import_data(payload: ImportIn, session: Session = Depends(get_session)):
    try:
        return import_tenant_data(session, payload.data, registry.get_active())
    except TenantImportError as e:
        raise HTTPException(400, str(e))
