"""Schemas Pydantic de Adelantos de Cliente."""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List
from uuid import UUID

from pydantic import BaseModel, Field


class AdelantoCreate(BaseModel):
    """Payload para cargar un adelanto desde el detalle del cliente."""
    cliente_id: UUID
    monto: Decimal = Field(..., gt=0)
    fecha_deposito: date
    medio_pago: str  # efectivo, transferencia, cheque
    cuenta_destino_id: Optional[UUID] = None
    referencia_pago: Optional[str] = None
    notas: Optional[str] = None


class AdelantoAnular(BaseModel):
    """Payload para anular un adelanto."""
    motivo: str = Field(..., min_length=3)


class ConsumoAdelantoResponse(BaseModel):
    id: UUID
    adelanto_id: UUID
    remito_id: UUID
    remito_numero: Optional[str] = None
    monto_consumido: Decimal
    fecha_consumo: datetime
    saldo_adelanto_post: Decimal

    class Config:
        from_attributes = True


class AdelantoResponse(BaseModel):
    """Respuesta de un adelanto, con todo lo que la UI necesita para el semáforo."""
    id: UUID
    cliente_id: UUID
    cliente_nombre: Optional[str] = None

    monto_inicial: Decimal
    saldo_restante: Decimal
    porcentaje_restante: float  # 0-100 para el semáforo

    fecha_deposito: date
    medio_pago: str
    cuenta_destino_id: Optional[UUID] = None
    cuenta_destino_nombre: Optional[str] = None
    referencia_pago: Optional[str] = None

    estado: str  # activo | agotado | anulado
    notas: Optional[str] = None

    registrado_por_id: UUID
    registrado_por_nombre: Optional[str] = None
    created_at: datetime

    fecha_anulacion: Optional[datetime] = None
    motivo_anulacion: Optional[str] = None

    class Config:
        from_attributes = True


class AdelantoDetailResponse(AdelantoResponse):
    """Adelanto con lista de consumos para el modal de detalle."""
    consumos: List[ConsumoAdelantoResponse] = []


class ClienteAdelantosResumen(BaseModel):
    """
    Resumen por cliente: saldo total disponible + semáforo global.
    Lo usa el badge del listado de clientes y la cabecera del detalle.
    """
    cliente_id: UUID
    saldo_total_restante: Decimal
    monto_total_inicial: Decimal
    porcentaje_restante: float
    semaforo: str  # verde | amarillo | rojo | agotado | sin_adelanto
    cantidad_adelantos_activos: int
