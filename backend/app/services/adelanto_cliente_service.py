"""
Servicio de Adelantos de Cliente (precompra / acopio de hoteles).

Encapsula la lógica de:
- Cargar un adelanto (impacta tesorería + CC del cliente como "pago a cuenta").
- Listar los adelantos del cliente con saldo + semáforo.
- Resumen por cliente (para badge en listado).
- Anular un adelanto (revierte los impactos si no hubo consumos).
- Consumir adelantos FIFO (lo llama el flujo de emisión de remito, fase 2).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session, joinedload

from app.models.adelanto_cliente import (
    AdelantoCliente,
    ConsumoAdelanto,
    EstadoAdelanto,
)
from app.models.cliente import Cliente
from app.models.cuenta_bancaria import CuentaBancaria
from app.models.cuenta_corriente import MovimientoCuentaCorriente, TipoMovimientoCC
from app.models.tesoreria import MovimientoTesoreria
from app.schemas.adelanto_cliente import (
    AdelantoCreate,
    AdelantoResponse,
    AdelantoDetailResponse,
    ClienteAdelantosResumen,
    ConsumoAdelantoResponse,
)


# Umbrales del semáforo (porcentaje restante sobre el total depositado).
SEMAFORO_VERDE_MIN = 30.0
SEMAFORO_AMARILLO_MIN = 10.0


def _semaforo_desde_porcentaje(porcentaje: float, saldo: Decimal) -> str:
    """verde (>30) | amarillo (10-30) | rojo (<10) | agotado (=0)."""
    if saldo <= 0:
        return "agotado"
    if porcentaje >= SEMAFORO_VERDE_MIN:
        return "verde"
    if porcentaje >= SEMAFORO_AMARILLO_MIN:
        return "amarillo"
    return "rojo"


class AdelantoClienteService:
    def __init__(self, db: Session):
        self.db = db

    # ---------------- Carga / listado ----------------

    def crear_adelanto(
        self,
        data: AdelantoCreate,
        usuario_id: UUID,
    ) -> AdelantoCliente:
        """
        Carga un adelanto. Hace 3 cosas atómicas:
        1) Crea el AdelantoCliente con saldo_restante = monto.
        2) Registra ingreso en tesorería (en la cuenta destino si vino).
        3) Impacta la CC del cliente como PAGO (reduce la deuda / genera
           saldo a favor).

        Decisión: si no vino cuenta_destino_id y el medio no es efectivo,
        aceptamos el adelanto igual (queda sin imputar a cuenta bancaria).
        El operario puede conciliar después desde tesorería.
        """
        cliente = self.db.query(Cliente).filter(Cliente.id == data.cliente_id).first()
        if not cliente:
            raise ValueError("Cliente no encontrado")

        monto = Decimal(str(data.monto))
        if monto <= 0:
            raise ValueError("El monto del adelanto debe ser mayor a 0")

        # 1) Movimiento de tesorería (ingreso)
        tipo_tesoreria = {
            "efectivo": "ingreso_efectivo",
            "transferencia": "ingreso_transferencia",
            "cheque": "ingreso_cheque",
        }.get(data.medio_pago, "ingreso_efectivo")

        mov_tesoreria = MovimientoTesoreria(
            tipo=tipo_tesoreria,
            concepto=f"Adelanto de {cliente.razon_social}",
            monto=monto,
            es_ingreso=True,
            fecha_movimiento=data.fecha_deposito,
            metodo_pago=data.medio_pago,
            cuenta_destino_id=data.cuenta_destino_id,
            cliente_id=cliente.id,
            registrado_por_id=usuario_id,
            notas=data.notas,
            comprobante=data.referencia_pago,
        )
        self.db.add(mov_tesoreria)
        self.db.flush()

        # 2) Movimiento en cuenta corriente (pago anticipado → reduce deuda)
        saldo_anterior = cliente.saldo_cuenta_corriente or Decimal("0")
        saldo_posterior = saldo_anterior - monto

        mov_cc = MovimientoCuentaCorriente(
            cliente_id=cliente.id,
            tipo=TipoMovimientoCC.PAGO.value,
            concepto="Adelanto / acopio",
            monto=monto,
            saldo_anterior=saldo_anterior,
            saldo_posterior=saldo_posterior,
            medio_pago=data.medio_pago,
            referencia_pago=data.referencia_pago,
            fecha_movimiento=data.fecha_deposito,
            registrado_por_id=usuario_id,
            notas=data.notas,
        )
        self.db.add(mov_cc)
        cliente.saldo_cuenta_corriente = saldo_posterior
        self.db.flush()

        # 3) El adelanto propiamente dicho
        adelanto = AdelantoCliente(
            cliente_id=cliente.id,
            monto_inicial=monto,
            saldo_restante=monto,
            fecha_deposito=data.fecha_deposito,
            medio_pago=data.medio_pago,
            cuenta_destino_id=data.cuenta_destino_id,
            referencia_pago=data.referencia_pago,
            movimiento_tesoreria_id=mov_tesoreria.id,
            movimiento_cc_id=mov_cc.id,
            estado=EstadoAdelanto.ACTIVO.value,
            notas=data.notas,
            registrado_por_id=usuario_id,
        )
        self.db.add(adelanto)
        self.db.commit()
        self.db.refresh(adelanto)
        return adelanto

    def listar_por_cliente(
        self,
        cliente_id: UUID,
        solo_activos: bool = False,
    ) -> List[AdelantoCliente]:
        """Lista todos los adelantos del cliente, ordenados por fecha (FIFO visual)."""
        q = (
            self.db.query(AdelantoCliente)
            .options(
                joinedload(AdelantoCliente.cuenta_destino),
                joinedload(AdelantoCliente.registrado_por),
            )
            .filter(
                AdelantoCliente.cliente_id == cliente_id,
                AdelantoCliente.activo == True,
            )
        )
        if solo_activos:
            q = q.filter(AdelantoCliente.estado == EstadoAdelanto.ACTIVO.value)
        return q.order_by(AdelantoCliente.fecha_deposito.asc(), AdelantoCliente.created_at.asc()).all()

    def obtener_detalle(self, adelanto_id: UUID) -> Optional[AdelantoCliente]:
        """Trae el adelanto con sus consumos (para el modal de detalle)."""
        return (
            self.db.query(AdelantoCliente)
            .options(
                joinedload(AdelantoCliente.cuenta_destino),
                joinedload(AdelantoCliente.registrado_por),
                joinedload(AdelantoCliente.consumos).joinedload(ConsumoAdelanto.remito),
            )
            .filter(AdelantoCliente.id == adelanto_id, AdelantoCliente.activo == True)
            .first()
        )

    def resumen_cliente(self, cliente_id: UUID) -> ClienteAdelantosResumen:
        """
        Resumen agregado: suma de saldos activos + semáforo global.
        Si no hay adelantos activos, devuelve `sin_adelanto`.
        """
        activos = self.listar_por_cliente(cliente_id, solo_activos=True)
        if not activos:
            return ClienteAdelantosResumen(
                cliente_id=cliente_id,
                saldo_total_restante=Decimal("0"),
                monto_total_inicial=Decimal("0"),
                porcentaje_restante=0.0,
                semaforo="sin_adelanto",
                cantidad_adelantos_activos=0,
            )

        saldo_total = sum((a.saldo_restante or Decimal("0") for a in activos), Decimal("0"))
        monto_total = sum((a.monto_inicial or Decimal("0") for a in activos), Decimal("0"))
        porcentaje = (
            round(float(saldo_total) / float(monto_total) * 100, 1) if monto_total > 0 else 0.0
        )
        return ClienteAdelantosResumen(
            cliente_id=cliente_id,
            saldo_total_restante=saldo_total,
            monto_total_inicial=monto_total,
            porcentaje_restante=porcentaje,
            semaforo=_semaforo_desde_porcentaje(porcentaje, saldo_total),
            cantidad_adelantos_activos=len(activos),
        )

    def anular(self, adelanto_id: UUID, motivo: str, usuario_id: UUID) -> AdelantoCliente:
        """
        Anula un adelanto. Reglas:
        - No se puede anular si ya tuvo consumos (romperíamos trazabilidad del remito).
        - Revierte el movimiento de CC (si el adelanto tenía uno asociado y existe).
        - Marca el movimiento de tesorería como anulado.
        """
        adelanto = (
            self.db.query(AdelantoCliente)
            .filter(AdelantoCliente.id == adelanto_id, AdelantoCliente.activo == True)
            .first()
        )
        if not adelanto:
            raise ValueError("Adelanto no encontrado")
        if adelanto.estado == EstadoAdelanto.ANULADO.value:
            raise ValueError("El adelanto ya está anulado")

        consumos = (
            self.db.query(ConsumoAdelanto)
            .filter(
                ConsumoAdelanto.adelanto_id == adelanto_id,
                ConsumoAdelanto.activo == True,
            )
            .count()
        )
        if consumos > 0:
            raise ValueError(
                "No se puede anular: el adelanto ya tiene consumos imputados a remitos. "
                "Anulá primero esos remitos o creá un adelanto compensatorio."
            )

        cliente = self.db.query(Cliente).filter(Cliente.id == adelanto.cliente_id).first()
        monto = adelanto.monto_inicial or Decimal("0")

        # Revertir CC: el adelanto original fue un PAGO (bajó deuda). Para
        # revertirlo creamos un CARGO con el mismo monto.
        if cliente and monto > 0:
            saldo_anterior = cliente.saldo_cuenta_corriente or Decimal("0")
            saldo_posterior = saldo_anterior + monto
            self.db.add(MovimientoCuentaCorriente(
                cliente_id=cliente.id,
                tipo=TipoMovimientoCC.CARGO.value,
                concepto="Anulación de adelanto",
                monto=monto,
                saldo_anterior=saldo_anterior,
                saldo_posterior=saldo_posterior,
                fecha_movimiento=date.today(),
                registrado_por_id=usuario_id,
                notas=f"Anulación de adelanto del {adelanto.fecha_deposito}: {motivo}",
            ))
            cliente.saldo_cuenta_corriente = saldo_posterior

        # Marcar movimiento de tesorería como anulado (si existe)
        if adelanto.movimiento_tesoreria_id:
            mov_tes = (
                self.db.query(MovimientoTesoreria)
                .filter(MovimientoTesoreria.id == adelanto.movimiento_tesoreria_id)
                .first()
            )
            if mov_tes and not mov_tes.anulado:
                mov_tes.anulado = True
                mov_tes.motivo_anulacion = f"Adelanto anulado: {motivo}"
                mov_tes.anulado_por_id = usuario_id
                mov_tes.fecha_anulacion = datetime.utcnow()

        adelanto.estado = EstadoAdelanto.ANULADO.value
        adelanto.saldo_restante = Decimal("0")
        adelanto.motivo_anulacion = motivo
        adelanto.anulado_por_id = usuario_id
        adelanto.fecha_anulacion = datetime.utcnow()

        self.db.commit()
        self.db.refresh(adelanto)
        return adelanto

    # ---------------- Consumo (lo usará Fase 2) ----------------

    def consumir_para_remito(
        self,
        cliente_id: UUID,
        monto_a_consumir: Decimal,
        remito_id: UUID,
        usuario_id: UUID,
    ) -> Tuple[Decimal, List[ConsumoAdelanto]]:
        """
        Consume FIFO desde los adelantos activos del cliente hasta alcanzar
        `monto_a_consumir`. Devuelve (monto_efectivamente_consumido, consumos).

        Si el saldo total no alcanza, consume todo lo que haya y devuelve
        menos que el monto pedido — el caller decide qué hacer (bloquear
        emisión, pedir override, etc.).

        No hace commit: se espera que el flujo caller (emitir_remito) lo haga
        dentro de la misma transacción del remito.
        """
        if monto_a_consumir <= 0:
            return Decimal("0"), []

        activos = (
            self.db.query(AdelantoCliente)
            .filter(
                AdelantoCliente.cliente_id == cliente_id,
                AdelantoCliente.estado == EstadoAdelanto.ACTIVO.value,
                AdelantoCliente.saldo_restante > 0,
                AdelantoCliente.activo == True,
            )
            .order_by(AdelantoCliente.fecha_deposito.asc(), AdelantoCliente.created_at.asc())
            .with_for_update()  # evita que dos emisiones simultáneas consuman el mismo saldo
            .all()
        )

        consumos: List[ConsumoAdelanto] = []
        restante_por_consumir = Decimal(str(monto_a_consumir))
        ahora = datetime.utcnow()

        for adelanto in activos:
            if restante_por_consumir <= 0:
                break
            disponible = adelanto.saldo_restante or Decimal("0")
            if disponible <= 0:
                continue
            toma = min(disponible, restante_por_consumir)
            nuevo_saldo = disponible - toma
            adelanto.saldo_restante = nuevo_saldo
            if nuevo_saldo <= 0:
                adelanto.estado = EstadoAdelanto.AGOTADO.value

            consumo = ConsumoAdelanto(
                adelanto_id=adelanto.id,
                remito_id=remito_id,
                monto_consumido=toma,
                fecha_consumo=ahora,
                saldo_adelanto_post=nuevo_saldo,
                registrado_por_id=usuario_id,
            )
            self.db.add(consumo)
            consumos.append(consumo)
            restante_por_consumir -= toma

        monto_consumido = Decimal(str(monto_a_consumir)) - restante_por_consumir
        return monto_consumido, consumos

    def saldo_disponible(self, cliente_id: UUID) -> Decimal:
        """Suma de saldos restantes de los adelantos activos del cliente."""
        activos = (
            self.db.query(AdelantoCliente.saldo_restante)
            .filter(
                AdelantoCliente.cliente_id == cliente_id,
                AdelantoCliente.estado == EstadoAdelanto.ACTIVO.value,
                AdelantoCliente.activo == True,
            )
            .all()
        )
        return sum((row[0] or Decimal("0") for row in activos), Decimal("0"))


# ---------------- Mappers (model → schema) ----------------


def to_response(adelanto: AdelantoCliente) -> AdelantoResponse:
    return AdelantoResponse(
        id=adelanto.id,
        cliente_id=adelanto.cliente_id,
        cliente_nombre=(adelanto.cliente.razon_social if adelanto.cliente else None),
        monto_inicial=adelanto.monto_inicial,
        saldo_restante=adelanto.saldo_restante,
        porcentaje_restante=adelanto.porcentaje_restante,
        fecha_deposito=adelanto.fecha_deposito,
        medio_pago=adelanto.medio_pago,
        cuenta_destino_id=adelanto.cuenta_destino_id,
        cuenta_destino_nombre=(
            adelanto.cuenta_destino.nombre if adelanto.cuenta_destino else None
        ),
        referencia_pago=adelanto.referencia_pago,
        estado=adelanto.estado,
        notas=adelanto.notas,
        registrado_por_id=adelanto.registrado_por_id,
        registrado_por_nombre=(
            f"{adelanto.registrado_por.nombre} {adelanto.registrado_por.apellido}".strip()
            if adelanto.registrado_por else None
        ),
        created_at=adelanto.created_at,
        fecha_anulacion=adelanto.fecha_anulacion,
        motivo_anulacion=adelanto.motivo_anulacion,
    )


def to_detail_response(adelanto: AdelantoCliente) -> AdelantoDetailResponse:
    base = to_response(adelanto)
    consumos = [
        ConsumoAdelantoResponse(
            id=c.id,
            adelanto_id=c.adelanto_id,
            remito_id=c.remito_id,
            remito_numero=(c.remito.numero if c.remito else None),
            monto_consumido=c.monto_consumido,
            fecha_consumo=c.fecha_consumo,
            saldo_adelanto_post=c.saldo_adelanto_post,
        )
        for c in (adelanto.consumos or []) if c.activo
    ]
    return AdelantoDetailResponse(**base.model_dump(), consumos=consumos)
