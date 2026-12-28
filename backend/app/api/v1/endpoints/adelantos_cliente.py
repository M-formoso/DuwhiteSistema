"""
Endpoints de Adelantos / Precompra de Clientes.

Operan sobre `AdelantoCliente`: hoteles que pagan por adelantado un monto
grande y lo consumen contra remitos a medida que se emiten.
"""

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.models.usuario import Usuario
from app.schemas.adelanto_cliente import (
    AdelantoCreate,
    AdelantoAnular,
    AdelantoResponse,
    AdelantoDetailResponse,
    ClienteAdelantosResumen,
)
from app.services.adelanto_cliente_service import (
    AdelantoClienteService,
    to_response,
    to_detail_response,
)


router = APIRouter()


@router.get("/clientes/{cliente_id}/adelantos", response_model=List[AdelantoResponse])
def listar_adelantos_cliente(
    cliente_id: UUID,
    solo_activos: bool = False,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Todos los adelantos del cliente (activos + agotados + anulados)."""
    service = AdelantoClienteService(db)
    adelantos = service.listar_por_cliente(cliente_id, solo_activos=solo_activos)
    return [to_response(a) for a in adelantos]


@router.get(
    "/clientes/{cliente_id}/adelantos/resumen",
    response_model=ClienteAdelantosResumen,
)
def resumen_adelantos_cliente(
    cliente_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Resumen agregado (saldo total + semáforo) para badge y cabecera."""
    service = AdelantoClienteService(db)
    return service.resumen_cliente(cliente_id)


@router.get("/adelantos/{adelanto_id}", response_model=AdelantoDetailResponse)
def obtener_adelanto(
    adelanto_id: UUID,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Detalle del adelanto con la lista de consumos imputados."""
    service = AdelantoClienteService(db)
    adelanto = service.obtener_detalle(adelanto_id)
    if not adelanto:
        raise HTTPException(status_code=404, detail="Adelanto no encontrado")
    return to_detail_response(adelanto)


@router.post(
    "/adelantos",
    response_model=AdelantoResponse,
    status_code=status.HTTP_201_CREATED,
)
def crear_adelanto(
    data: AdelantoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """
    Carga un adelanto (precompra). Genera automáticamente:
    - Movimiento de tesorería (ingreso en la cuenta seleccionada).
    - Movimiento en cuenta corriente como pago a cuenta (saldo a favor).
    """
    service = AdelantoClienteService(db)
    try:
        adelanto = service.crear_adelanto(data, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return to_response(adelanto)


@router.post("/adelantos/{adelanto_id}/anular", response_model=AdelantoResponse)
def anular_adelanto(
    adelanto_id: UUID,
    data: AdelantoAnular,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Anula un adelanto (solo si no tuvo consumos). Revierte CC y tesorería."""
    if current_user.rol not in ("superadmin", "administrador"):
        raise HTTPException(
            status_code=403,
            detail="Solo administrador o superadmin pueden anular adelantos",
        )
    service = AdelantoClienteService(db)
    try:
        adelanto = service.anular(adelanto_id, data.motivo, current_user.id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return to_response(adelanto)
