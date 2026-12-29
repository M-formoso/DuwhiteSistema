"""
Servicio de Facturación.

Responsable de:
- Crear facturas (desde pedido o manual) en estado BORRADOR.
- Calcular totales con IVA discriminado.
- Determinar tipo de comprobante según condición IVA.
- Listar / obtener / anular borradores.

La emisión contra AFIP (solicitar CAE) está en ``emitir_factura`` pero su
implementación completa se agrega en la Fase 4. Aquí solo queda el esqueleto.
"""

import logging
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Tuple
from uuid import UUID
import uuid

from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timezone import today_ar
from app.models.cliente import Cliente, CondicionIVA
from app.models.cuenta_corriente import (
    MovimientoCuentaCorriente,
    TipoMovimientoCC,
    EstadoFacturacion,
    MedioPago,
)
from app.models.factura import (
    Factura,
    FacturaDetalle,
    TipoComprobante,
    EstadoFactura,
    EstadoPago,
    ConceptoAfip,
    CondicionVenta,
    CODIGO_AFIP,
    LETRA_COMPROBANTE,
)
from app.models.pedido import Pedido, EstadoPedido
from app.models.remito import Remito, DetalleRemito, EstadoRemito
from app.schemas.factura import (
    FacturaCreateDesdePedido,
    FacturaCreateDesdeRemito,
    FacturaCreateManual,
    FacturaDetalleCreate,
    FacturaFiltros,
    NotaCreditoCreate,
    NotaDebitoCreate,
    RegistrarCobroRequest,
)

logger = logging.getLogger(__name__)


# ==================== CONSTANTES ====================

DOS_DECIMALES = Decimal("0.01")
CUATRO_DECIMALES = Decimal("0.0001")


def _q2(value: Decimal) -> Decimal:
    """Redondeo bancario a 2 decimales."""
    return value.quantize(DOS_DECIMALES, rounding=ROUND_HALF_UP)


# ==================== TIPO DE COMPROBANTE ====================


def determinar_tipo_factura(condicion_iva: str) -> TipoComprobante:
    """
    DUWHITE es Responsable Inscripto; emite:
    - Factura A si el cliente también es RI.
    - Factura B en los demás casos.
    """
    if condicion_iva == CondicionIVA.RESPONSABLE_INSCRIPTO.value:
        return TipoComprobante.FACTURA_A
    return TipoComprobante.FACTURA_B


def tipo_nc_para(factura: Factura) -> TipoComprobante:
    letra = LETRA_COMPROBANTE.get(TipoComprobante(factura.tipo))
    return TipoComprobante.NOTA_CREDITO_A if letra == "A" else TipoComprobante.NOTA_CREDITO_B


def tipo_nd_para(factura: Factura) -> TipoComprobante:
    letra = LETRA_COMPROBANTE.get(TipoComprobante(factura.tipo))
    return TipoComprobante.NOTA_DEBITO_A if letra == "A" else TipoComprobante.NOTA_DEBITO_B


# ==================== CÁLCULOS ====================


def calcular_linea(
    precio_unitario_neto: Decimal,
    cantidad: Decimal,
    descuento_porcentaje: Decimal,
    iva_porcentaje: Decimal,
    precio_incluye_iva: bool = False,
) -> dict:
    """
    Calcula los montos de una línea de factura.

    Dos modos:
    - ``precio_incluye_iva=False`` (default): el precio recibido es NETO. Se
      calcula ``iva = neto * alicuota`` y ``total = neto + iva``. Es el modo
      histórico y aplica cuando la lista de precios tiene precios netos y
      el receptor es Responsable Inscripto (Factura A discriminada).
    - ``precio_incluye_iva=True``: el precio recibido ya incluye IVA (precio
      "final" al cliente). Se calcula ``neto = precio / (1 + alicuota)`` y
      ``iva = precio - neto``. El total al cliente es exactamente el precio
      cargado — no se infla en 21%. Aplica cuando la lista de precios está
      cargada con precios finales (``lista.incluye_iva=True``) o cuando el
      receptor es Consumidor Final / Monotributo / Exento (Factura B con
      IVA no discriminado pero declarado a AFIP).
    """
    precio = Decimal(precio_unitario_neto)
    cant = Decimal(cantidad)
    descuento_pct = Decimal(descuento_porcentaje or 0)
    iva_pct = Decimal(iva_porcentaje or 0)

    subtotal_bruto = precio * cant
    descuento_monto = subtotal_bruto * (descuento_pct / Decimal("100"))
    subtotal_final = subtotal_bruto - descuento_monto

    if precio_incluye_iva and iva_pct > 0:
        # Modo "precio final": el subtotal ya trae IVA adentro.
        factor = Decimal("1") + iva_pct / Decimal("100")
        subtotal_neto = _q2(subtotal_final / factor)
        total_linea = _q2(subtotal_final)
        iva_monto = _q2(total_linea - subtotal_neto)
    else:
        subtotal_neto = _q2(subtotal_final)
        iva_monto = _q2(subtotal_neto * (iva_pct / Decimal("100")))
        total_linea = _q2(subtotal_neto + iva_monto)

    return {
        "subtotal_neto": subtotal_neto,
        "iva_monto": iva_monto,
        "total_linea": total_linea,
    }


def calcular_totales(detalles: List[FacturaDetalle]) -> dict:
    """Agrega los totales de una factura a partir de sus líneas."""
    subtotal = Decimal("0")
    neto_21 = Decimal("0")
    neto_105 = Decimal("0")
    neto_no_grav = Decimal("0")
    iva_21 = Decimal("0")
    iva_105 = Decimal("0")

    for d in detalles:
        subtotal += d.subtotal_neto
        iva_pct = Decimal(d.iva_porcentaje)
        if iva_pct == Decimal("21"):
            neto_21 += d.subtotal_neto
            iva_21 += d.iva_monto
        elif iva_pct == Decimal("10.5"):
            neto_105 += d.subtotal_neto
            iva_105 += d.iva_monto
        else:
            neto_no_grav += d.subtotal_neto

    total = neto_21 + iva_21 + neto_105 + iva_105 + neto_no_grav

    return {
        "subtotal": _q2(subtotal),
        "neto_gravado_21": _q2(neto_21),
        "neto_gravado_105": _q2(neto_105),
        "neto_no_gravado": _q2(neto_no_grav),
        "iva_21": _q2(iva_21),
        "iva_105": _q2(iva_105),
        "total": _q2(total),
    }


# ==================== MODO DE PRECIO (NETO vs FINAL) ====================


def _precio_incluye_iva(cliente: Cliente, lista=None) -> bool:
    """
    Decide si los precios cargados en el remito/pedido deben tratarse como
    "finales" (IVA adentro) o "netos" (se les suma IVA al facturar).

    Única fuente de verdad: el flag ``incluye_iva`` de la lista de precios.
    DUWHITE carga listas con precios NETOS por default. Al facturar siempre
    se suma el 21% — sea Factura A (IVA discriminado arriba del neto) o
    Factura B (IVA incluido en el total emitido al cliente CF / Monotributo
    / Exento).

    Reglas:
    - Lista con ``incluye_iva=True`` → precios finales (IVA ya adentro),
      la factura descompone IVA desde el total.
    - Lista con ``incluye_iva=False`` (default) o sin lista → precios netos,
      se suma IVA al emitir — independiente de la condición IVA del cliente.

    Nota: antes esta función forzaba ``incluye_iva=True`` para todos los
    clientes NO Responsables Inscriptos, lo que generaba Facturas B con
    "IVA incluido" pero sobre precios netos — el total no incluía realmente
    el 21%. Ver reporte VILLA PIREN APART 0002-00000006.
    """
    if lista is not None and getattr(lista, "incluye_iva", False):
        return True
    return False


def _lista_precios_de_cliente(db: Session, cliente: Cliente):
    if not cliente.lista_precios_id:
        return None
    from app.models.lista_precios import ListaPrecios
    return db.query(ListaPrecios).filter(ListaPrecios.id == cliente.lista_precios_id).first()


# ==================== SNAPSHOT CLIENTE ====================


def _snapshot_cliente(cliente: Cliente) -> dict:
    """Toma los datos fiscales del cliente al momento de crear la factura."""
    if cliente.cuit:
        doc_tipo, doc_nro = "CUIT", cliente.cuit
    elif cliente.condicion_iva == CondicionIVA.CONSUMIDOR_FINAL.value:
        doc_tipo, doc_nro = "CF", ""
    else:
        doc_tipo, doc_nro = "DNI", ""

    domicilio = ", ".join(
        filter(None, [cliente.direccion, cliente.ciudad, cliente.provincia])
    )

    return {
        "cliente_razon_social_snap": cliente.razon_social,
        "cliente_cuit_snap": cliente.cuit,
        "cliente_documento_tipo_snap": doc_tipo,
        "cliente_documento_nro_snap": doc_nro,
        "cliente_condicion_iva_snap": cliente.condicion_iva,
        "cliente_domicilio_snap": domicilio or None,
    }


# ==================== CREAR FACTURAS ====================


def crear_desde_pedido(
    db: Session,
    data: FacturaCreateDesdePedido,
    usuario_id: UUID,
    punto_venta: int,
) -> Factura:
    """
    Crea una factura BORRADOR a partir de un pedido confirmado.

    Raises:
        404 si el pedido no existe.
        400 si el pedido ya tiene una factura activa (no ANULADA/RECHAZADA).
        400 si el pedido no tiene detalles.
    """
    pedido = db.query(Pedido).filter(
        Pedido.id == data.pedido_id,
        Pedido.activo == True,
    ).first()

    if not pedido:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Pedido no encontrado")

    # Evitar facturas duplicadas (borrador, autorizada) para el mismo pedido
    existente = (
        db.query(Factura)
        .filter(
            Factura.pedido_id == pedido.id,
            Factura.activo == True,
            Factura.estado.in_(
                [EstadoFactura.BORRADOR.value, EstadoFactura.AUTORIZADA.value]
            ),
        )
        .first()
    )
    if existente:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"El pedido ya tiene una factura activa ({existente.estado})",
        )

    if not pedido.detalles:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="El pedido no tiene detalles para facturar",
        )

    cliente = db.query(Cliente).filter(Cliente.id == pedido.cliente_id).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente del pedido no encontrado")

    tipo = determinar_tipo_factura(cliente.condicion_iva)
    snap = _snapshot_cliente(cliente)
    incluye_iva = _precio_incluye_iva(cliente, _lista_precios_de_cliente(db, cliente))

    factura = Factura(
        id=uuid.uuid4(),
        tipo=tipo.value,
        punto_venta=punto_venta,
        pedido_id=pedido.id,
        cliente_id=cliente.id,
        fecha_emision=data.fecha_emision or today_ar(),
        fecha_servicio_desde=data.fecha_servicio_desde or pedido.fecha_pedido,
        fecha_servicio_hasta=data.fecha_servicio_hasta or pedido.fecha_entrega_real or pedido.fecha_entrega_estimada,
        fecha_vencimiento_pago=data.fecha_vencimiento_pago,
        concepto_afip=data.concepto_afip or ConceptoAfip.SERVICIOS.value,
        condicion_venta=data.condicion_venta or CondicionVenta.CUENTA_CORRIENTE.value,
        observaciones=data.observaciones,
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
        **snap,
    )
    db.add(factura)
    db.flush()

    # Mapear detalles del pedido a detalles de factura (todos a IVA 21%)
    iva_default = Decimal("21")
    for det in pedido.detalles:
        montos = calcular_linea(
            precio_unitario_neto=det.precio_unitario,
            cantidad=det.cantidad,
            descuento_porcentaje=det.descuento_porcentaje or Decimal("0"),
            iva_porcentaje=iva_default,
            precio_incluye_iva=incluye_iva,
        )
        db.add(
            FacturaDetalle(
                id=uuid.uuid4(),
                factura_id=factura.id,
                detalle_pedido_id=det.id,
                descripcion=det.descripcion,
                cantidad=det.cantidad,
                unidad_medida=det.unidad or "unidad",
                precio_unitario_neto=det.precio_unitario,
                descuento_porcentaje=det.descuento_porcentaje or Decimal("0"),
                iva_porcentaje=iva_default,
                **montos,
            )
        )

    db.flush()
    db.refresh(factura)
    _recalcular_y_persistir_totales(db, factura)
    return factura


def crear_manual(
    db: Session,
    data: FacturaCreateManual,
    usuario_id: UUID,
    punto_venta: int,
) -> Factura:
    """Crea una factura BORRADOR sin pedido (venta suelta)."""
    cliente = db.query(Cliente).filter(
        Cliente.id == data.cliente_id, Cliente.activo == True
    ).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    if not data.detalles:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="La factura necesita al menos un ítem")

    tipo = determinar_tipo_factura(cliente.condicion_iva)
    snap = _snapshot_cliente(cliente)
    incluye_iva = _precio_incluye_iva(cliente, _lista_precios_de_cliente(db, cliente))

    factura = Factura(
        id=uuid.uuid4(),
        tipo=tipo.value,
        punto_venta=punto_venta,
        cliente_id=cliente.id,
        fecha_emision=data.fecha_emision or today_ar(),
        fecha_servicio_desde=data.fecha_servicio_desde,
        fecha_servicio_hasta=data.fecha_servicio_hasta,
        fecha_vencimiento_pago=data.fecha_vencimiento_pago,
        concepto_afip=data.concepto_afip or ConceptoAfip.SERVICIOS.value,
        condicion_venta=data.condicion_venta or CondicionVenta.CUENTA_CORRIENTE.value,
        observaciones=data.observaciones,
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
        **snap,
    )
    db.add(factura)
    db.flush()

    for d in data.detalles:
        montos = calcular_linea(
            precio_unitario_neto=d.precio_unitario_neto,
            cantidad=d.cantidad,
            descuento_porcentaje=d.descuento_porcentaje,
            iva_porcentaje=d.iva_porcentaje,
            precio_incluye_iva=incluye_iva,
        )
        db.add(
            FacturaDetalle(
                id=uuid.uuid4(),
                factura_id=factura.id,
                detalle_pedido_id=d.detalle_pedido_id,
                producto_lavado_id=d.producto_lavado_id,
                descripcion=d.descripcion,
                cantidad=d.cantidad,
                unidad_medida=d.unidad_medida or "unidad",
                precio_unitario_neto=d.precio_unitario_neto,
                descuento_porcentaje=d.descuento_porcentaje,
                iva_porcentaje=d.iva_porcentaje,
                **montos,
            )
        )

    db.flush()
    db.refresh(factura)
    _recalcular_y_persistir_totales(db, factura)
    return factura


def _recalcular_y_persistir_totales(db: Session, factura: Factura) -> None:
    """Recalcula totales de la factura sumando sus líneas y guarda."""
    totales = calcular_totales(factura.detalles)
    factura.subtotal = totales["subtotal"]
    factura.neto_gravado_21 = totales["neto_gravado_21"]
    factura.neto_gravado_105 = totales["neto_gravado_105"]
    factura.neto_no_gravado = totales["neto_no_gravado"]
    factura.iva_21 = totales["iva_21"]
    factura.iva_105 = totales["iva_105"]
    factura.total = totales["total"]
    db.flush()


# ==================== PEDIDOS PENDIENTES DE FACTURAR ====================


def listar_pedidos_pendientes(
    db: Session,
    cliente_id: Optional[UUID] = None,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    solo_listos: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> Tuple[List[Pedido], int]:
    """
    Pedidos pendientes de facturar.

    Criterios:
      - pedido.activo == True
      - pedido.estado NOT IN ('cancelado', 'facturado', 'borrador')
      - NO tienen factura activa (borrador o autorizada) asociada
      - Si ``solo_listos=True``, filtra además a ('listo', 'entregado').

    Se ordena poniendo primero los que ya terminaron producción.
    """
    from sqlalchemy import case

    subq_facturas_activas = (
        db.query(Factura.pedido_id)
        .filter(
            Factura.activo == True,
            Factura.pedido_id.isnot(None),
            Factura.estado.in_(
                [EstadoFactura.BORRADOR.value, EstadoFactura.AUTORIZADA.value]
            ),
        )
        .subquery()
    )

    # Estados "candidatos a factura": todo lo que no sea terminal
    estados_validos = [
        EstadoPedido.CONFIRMADO.value,
        EstadoPedido.EN_PROCESO.value,
        EstadoPedido.LISTO.value,
        EstadoPedido.ENTREGADO.value,
    ]
    if solo_listos:
        estados_validos = [EstadoPedido.LISTO.value, EstadoPedido.ENTREGADO.value]

    query = db.query(Pedido).filter(
        Pedido.activo == True,
        Pedido.estado.in_(estados_validos),
        ~Pedido.id.in_(subq_facturas_activas),
    )

    if cliente_id:
        query = query.filter(Pedido.cliente_id == cliente_id)
    if fecha_desde:
        query = query.filter(Pedido.fecha_pedido >= fecha_desde)
    if fecha_hasta:
        query = query.filter(Pedido.fecha_pedido <= fecha_hasta)

    total = query.count()

    # Orden: primero entregados, después listos, después en_proceso, después confirmado.
    orden_estado = case(
        (Pedido.estado == EstadoPedido.ENTREGADO.value, 1),
        (Pedido.estado == EstadoPedido.LISTO.value, 2),
        (Pedido.estado == EstadoPedido.EN_PROCESO.value, 3),
        (Pedido.estado == EstadoPedido.CONFIRMADO.value, 4),
        else_=5,
    )
    query = (
        query.order_by(
            orden_estado,
            Pedido.fecha_entrega_real.desc().nullslast(),
            Pedido.fecha_pedido.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    return query.all(), total


# ==================== REMITOS PENDIENTES / FACTURACIÓN DESDE REMITO ====================
#
# Flujo real DUWHITE: el conteo del lote genera un Remito que carga la CC del
# cliente. La unidad de facturación es el remito (no el pedido). Estas
# funciones espejean las de "pedidos" pero operando sobre remitos.
# Vínculo factura↔remito: vía MovimientoCuentaCorriente.factura_id +
# remito.movimiento_cc_id.


def _remitos_facturados_subquery(db: Session):
    """Sub-query: IDs de movimientos_cc que ya tienen factura ACTIVA
    (borrador o autorizada). Se JOINea con Factura y se filtra por
    ``factura.activo=True``: si el borrador fue eliminado (soft-delete),
    su vínculo desaparece del subquery y el remito vuelve al listado de
    pendientes.
    """
    return (
        db.query(MovimientoCuentaCorriente.id)
        .join(Factura, Factura.id == MovimientoCuentaCorriente.factura_id)
        .filter(
            MovimientoCuentaCorriente.activo == True,
            MovimientoCuentaCorriente.factura_id.isnot(None),
            Factura.activo == True,
        )
        .subquery()
    )


def listar_remitos_pendientes(
    db: Session,
    cliente_id: Optional[UUID] = None,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    page: int = 1,
    page_size: int = 50,
) -> Tuple[List[Remito], int]:
    """
    Remitos pendientes de facturar.

    Criterios:
      - remito.activo == True
      - remito.estado IN ('emitido', 'entregado')  (no borrador/anulado)
      - El movimiento_cc del remito NO está vinculado a factura activa
    """
    subq_facturados = _remitos_facturados_subquery(db)

    estados_validos = [EstadoRemito.EMITIDO.value, EstadoRemito.ENTREGADO.value]

    query = db.query(Remito).filter(
        Remito.activo == True,
        Remito.estado.in_(estados_validos),
        Remito.movimiento_cc_id.isnot(None),
        ~Remito.movimiento_cc_id.in_(subq_facturados),
    )

    if cliente_id:
        query = query.filter(Remito.cliente_id == cliente_id)
    if fecha_desde:
        query = query.filter(Remito.fecha_emision >= fecha_desde)
    if fecha_hasta:
        query = query.filter(Remito.fecha_emision <= fecha_hasta)

    total = query.count()

    query = (
        query.order_by(Remito.fecha_emision.desc(), Remito.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    return query.all(), total


def _vincular_movimientos_cc_a_factura(
    db: Session, movimiento_ids: List[UUID], factura: Factura
) -> None:
    """Marca los movimientos_cc como facturados y los vincula a la factura."""
    if not movimiento_ids:
        return
    estado_facturacion_value = (
        EstadoFacturacion.FACTURA_A.value
        if factura.tipo == TipoComprobante.FACTURA_A.value
        else EstadoFacturacion.FACTURA_B.value
    )
    db.query(MovimientoCuentaCorriente).filter(
        MovimientoCuentaCorriente.id.in_(movimiento_ids)
    ).update(
        {
            "factura_id": factura.id,
            "estado_facturacion": estado_facturacion_value,
        },
        synchronize_session=False,
    )


def crear_desde_remito(
    db: Session,
    data: FacturaCreateDesdeRemito,
    usuario_id: UUID,
    punto_venta: int,
) -> Factura:
    """
    Crea una factura BORRADOR a partir de uno o más remitos del mismo cliente.

    - Si se pasa 1 remito: factura individual de ese remito.
    - Si se pasan N remitos: factura consolidada (todos del mismo cliente).

    Vincula los movimientos_cc de los remitos a la factura creada.
    """
    if not data.remito_ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Lista de remitos vacía")

    remito_uuids = [UUID(r) for r in data.remito_ids]
    remitos = (
        db.query(Remito)
        .filter(
            Remito.id.in_(remito_uuids),
            Remito.activo == True,
        )
        .all()
    )

    if len(remitos) != len(remito_uuids):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="Uno o más remitos no existen o están inactivos",
        )

    # Todos los remitos deben ser del mismo cliente
    clientes_ids = {r.cliente_id for r in remitos}
    if len(clientes_ids) != 1:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Todos los remitos deben pertenecer al mismo cliente",
        )

    # Validar estados y que no estén ya facturados
    movimiento_ids: List[UUID] = []
    for remito in remitos:
        if remito.estado not in (EstadoRemito.EMITIDO.value, EstadoRemito.ENTREGADO.value):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Remito {remito.numero} en estado '{remito.estado}' no se puede facturar",
            )
        if not remito.movimiento_cc_id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Remito {remito.numero} no tiene movimiento de cuenta corriente",
            )
        mcc = db.query(MovimientoCuentaCorriente).filter(
            MovimientoCuentaCorriente.id == remito.movimiento_cc_id
        ).first()
        if not mcc:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Movimiento CC del remito {remito.numero} no encontrado",
            )
        if mcc.factura_id is not None:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Remito {remito.numero} ya está facturado",
            )
        movimiento_ids.append(mcc.id)

    cliente = db.query(Cliente).filter(Cliente.id == remitos[0].cliente_id).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente del remito no encontrado")

    tipo = determinar_tipo_factura(cliente.condicion_iva)
    snap = _snapshot_cliente(cliente)
    incluye_iva = _precio_incluye_iva(cliente, _lista_precios_de_cliente(db, cliente))

    fechas_remitos = [r.fecha_emision for r in remitos if r.fecha_emision]
    fecha_servicio_desde = data.fecha_servicio_desde or (min(fechas_remitos) if fechas_remitos else None)
    fecha_servicio_hasta = data.fecha_servicio_hasta or (max(fechas_remitos) if fechas_remitos else None)

    if len(remitos) > 1:
        numeros = ", ".join(sorted(r.numero for r in remitos))
        obs_default = f"Facturación de {len(remitos)} remitos: {numeros}"
    else:
        obs_default = f"Facturación de remito {remitos[0].numero}"

    factura = Factura(
        id=uuid.uuid4(),
        tipo=tipo.value,
        punto_venta=punto_venta,
        cliente_id=cliente.id,
        fecha_emision=data.fecha_emision or today_ar(),
        fecha_servicio_desde=fecha_servicio_desde,
        fecha_servicio_hasta=fecha_servicio_hasta,
        fecha_vencimiento_pago=data.fecha_vencimiento_pago,
        concepto_afip=data.concepto_afip or ConceptoAfip.SERVICIOS.value,
        condicion_venta=data.condicion_venta or CondicionVenta.CUENTA_CORRIENTE.value,
        observaciones=data.observaciones or obs_default,
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
        **snap,
    )
    db.add(factura)
    db.flush()

    # Mapear DetalleRemito → FacturaDetalle agrupando por producto + precio.
    # Sin esto, facturar N remitos que comparten productos genera N líneas por
    # producto ("SABANAS (Remito #REM-...)" × N) y la factura se vuelve un
    # choclazo ilegible. Con el agrupamiento sale una línea por producto con
    # la cantidad y el subtotal consolidados, como el reporte de
    # "Productos entregados".
    iva_default = Decimal("21")
    agrupados: dict = {}
    for remito in remitos:
        for det in remito.detalles:
            descripcion_base = det.descripcion
            if not descripcion_base and det.producto:
                descripcion_base = det.producto.nombre
            if not descripcion_base:
                descripcion_base = "Servicio de lavandería"

            codigo = (det.producto.codigo if det.producto else "") or ""
            # Clave de agrupación: producto_id si existe (líneas distintas por
            # precio unitario, para no mezclar renglones con precios pactados
            # diferentes); si no hay producto, agrupa por texto de la descripción.
            clave_prod = (
                str(det.producto_id)
                if det.producto_id
                else f"desc:{descripcion_base.strip().lower()}"
            )
            clave = (clave_prod, Decimal(det.precio_unitario))

            if clave in agrupados:
                agrupados[clave]["cantidad"] += Decimal(det.cantidad)
            else:
                agrupados[clave] = {
                    "producto_id": det.producto_id,
                    "codigo": codigo,
                    "descripcion": descripcion_base,
                    "cantidad": Decimal(det.cantidad),
                    "precio_unitario": Decimal(det.precio_unitario),
                }

    def _sort_key(item: dict):
        cod = (item.get("codigo") or "").strip()
        if cod.isdigit():
            return (0, int(cod), "")
        return (1, 0, (item.get("descripcion") or "").lower())

    for datos in sorted(agrupados.values(), key=_sort_key):
        montos = calcular_linea(
            precio_unitario_neto=datos["precio_unitario"],
            cantidad=datos["cantidad"],
            descuento_porcentaje=Decimal("0"),
            iva_porcentaje=iva_default,
            precio_incluye_iva=incluye_iva,
        )
        db.add(
            FacturaDetalle(
                id=uuid.uuid4(),
                factura_id=factura.id,
                producto_lavado_id=datos["producto_id"],
                descripcion=datos["descripcion"][:255],
                cantidad=datos["cantidad"],
                unidad_medida="unidad",
                precio_unitario_neto=datos["precio_unitario"],
                descuento_porcentaje=Decimal("0"),
                iva_porcentaje=iva_default,
                **montos,
            )
        )

    db.flush()
    db.refresh(factura)
    _recalcular_y_persistir_totales(db, factura)

    _vincular_movimientos_cc_a_factura(db, movimiento_ids, factura)
    db.flush()

    return factura


def preview_factura_mes_consolidado_remitos(
    db: Session,
    cliente_id: UUID,
    mes: int,
    anio: int,
) -> dict:
    """
    Previsualiza qué remitos entrarían en una factura consolidada del mes.
    Devuelve incluidos / excluidos por separado con totales. NO crea nada.
    """
    from datetime import date as _date

    cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.activo == True).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    desde = _date(anio, mes, 1)
    hasta = _date(anio + 1, 1, 1) if mes == 12 else _date(anio, mes + 1, 1)

    todos = (
        db.query(Remito)
        .filter(
            Remito.cliente_id == cliente_id,
            Remito.activo == True,
            Remito.fecha_emision >= desde,
            Remito.fecha_emision < hasta,
        )
        .order_by(Remito.fecha_emision.asc())
        .all()
    )

    # IDs de movimientos_cc ya facturados con factura ACTIVA (borradores
    # eliminados no cuentan — sus remitos vuelven al listado de pendientes).
    mov_facturados = (
        db.query(MovimientoCuentaCorriente.id, MovimientoCuentaCorriente.factura_id)
        .join(Factura, Factura.id == MovimientoCuentaCorriente.factura_id)
        .filter(
            MovimientoCuentaCorriente.activo == True,
            MovimientoCuentaCorriente.factura_id.isnot(None),
            Factura.activo == True,
            MovimientoCuentaCorriente.id.in_([r.movimiento_cc_id for r in todos if r.movimiento_cc_id]),
        )
        .all()
        if todos
        else []
    )
    facturados_set = {mid for mid, _ in mov_facturados}

    incluidos = []
    excluidos = []
    total_incluido = Decimal("0")

    for r in todos:
        item = {
            "id": str(r.id),
            "numero": r.numero,
            "fecha": r.fecha_emision.isoformat() if r.fecha_emision else None,
            "estado": r.estado,
            "total": float(r.total or 0),
            "lote_numero": r.lote.numero if r.lote else None,
            "cantidad_items": len(r.detalles or []),
        }
        if r.estado in (EstadoRemito.BORRADOR.value, EstadoRemito.ANULADO.value):
            item["motivo_exclusion"] = f"Estado {r.estado}"
            excluidos.append(item)
        elif not r.movimiento_cc_id:
            item["motivo_exclusion"] = "Sin movimiento de cuenta corriente"
            excluidos.append(item)
        elif r.movimiento_cc_id in facturados_set:
            item["motivo_exclusion"] = "Ya facturado"
            excluidos.append(item)
        elif not r.detalles:
            item["motivo_exclusion"] = "Sin ítems"
            excluidos.append(item)
        else:
            incluidos.append(item)
            total_incluido += Decimal(r.total or 0)

    return {
        "cliente_id": str(cliente.id),
        "cliente_nombre": cliente.razon_social,
        "mes": mes,
        "anio": anio,
        "periodo_label": f"{mes:02d}/{anio}",
        "incluidos": incluidos,
        "excluidos": excluidos,
        "total_a_facturar": float(total_incluido),
        "cantidad_a_facturar": len(incluidos),
        "cantidad_excluidos": len(excluidos),
    }


def facturar_mes_consolidado_remitos(
    db: Session,
    cliente_id: UUID,
    mes: int,
    anio: int,
    usuario_id: UUID,
    punto_venta: int,
    fecha_emision: Optional[date] = None,
) -> Factura:
    """
    Genera UNA SOLA factura BORRADOR consolidando todos los remitos del
    cliente en el mes/año indicado que todavía no estén facturados.
    """
    from datetime import date as _date

    cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.activo == True).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    desde = _date(anio, mes, 1)
    hasta = _date(anio + 1, 1, 1) if mes == 12 else _date(anio, mes + 1, 1)

    subq_facturados = _remitos_facturados_subquery(db)

    remitos = (
        db.query(Remito)
        .filter(
            Remito.cliente_id == cliente_id,
            Remito.activo == True,
            Remito.fecha_emision >= desde,
            Remito.fecha_emision < hasta,
            Remito.estado.in_([EstadoRemito.EMITIDO.value, EstadoRemito.ENTREGADO.value]),
            Remito.movimiento_cc_id.isnot(None),
            ~Remito.movimiento_cc_id.in_(subq_facturados),
        )
        .order_by(Remito.fecha_emision.asc())
        .all()
    )

    if not remitos:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"No hay remitos pendientes de facturar para el cliente en {mes:02d}/{anio}",
        )

    # Reuso la lógica de crear_desde_remito armando el request
    fecha_emision_final = fecha_emision or today_ar()
    request = FacturaCreateDesdeRemito(
        remito_ids=[str(r.id) for r in remitos],
        fecha_emision=fecha_emision_final,
        fecha_servicio_desde=desde,
        fecha_servicio_hasta=min(hasta, fecha_emision_final),
        concepto_afip=ConceptoAfip.SERVICIOS.value,
        condicion_venta=CondicionVenta.CUENTA_CORRIENTE.value,
        observaciones=f"Facturación consolidada {mes:02d}/{anio} — {len(remitos)} remitos",
    )
    return crear_desde_remito(db, request, usuario_id, punto_venta)


def preview_factura_mes_consolidado(
    db: Session,
    cliente_id: UUID,
    mes: int,
    anio: int,
) -> dict:
    """
    Previsualiza qué pedidos entrarían en una factura consolidada del mes:
    devuelve los pedidos incluidos (sin factura activa) y los excluidos (ya
    facturados) por separado, con totales. NO crea nada en BD.
    """
    from datetime import date as _date

    cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.activo == True).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    desde = _date(anio, mes, 1)
    if mes == 12:
        hasta = _date(anio + 1, 1, 1)
    else:
        hasta = _date(anio, mes + 1, 1)

    # Todos los pedidos del cliente en ese período (sin filtrar por factura)
    todos = (
        db.query(Pedido)
        .filter(
            Pedido.cliente_id == cliente_id,
            Pedido.activo == True,
            Pedido.fecha_pedido >= desde,
            Pedido.fecha_pedido < hasta,
        )
        .order_by(Pedido.fecha_pedido.asc())
        .all()
    )

    # IDs de pedidos que ya tienen factura activa (borrador/autorizada)
    pedidos_con_factura = {
        r[0]: (r[1], r[2])
        for r in db.query(Factura.pedido_id, Factura.numero_completo, Factura.estado)
        .filter(
            Factura.activo == True,
            Factura.pedido_id.in_([p.id for p in todos]) if todos else False,
            Factura.estado.in_([EstadoFactura.BORRADOR.value, EstadoFactura.AUTORIZADA.value]),
        )
        .all()
    } if todos else {}

    incluidos = []
    excluidos = []
    total_incluido = Decimal("0")

    for p in todos:
        item = {
            "id": str(p.id),
            "numero": p.numero,
            "fecha": p.fecha_pedido.isoformat(),
            "estado": p.estado,
            "total": float(p.total or 0),
            "cantidad_items": len(p.detalles or []),
        }
        if p.id in pedidos_con_factura:
            numero_fac, estado_fac = pedidos_con_factura[p.id]
            item["motivo_exclusion"] = f"Ya facturado ({estado_fac}): {numero_fac or 'borrador'}"
            excluidos.append(item)
        elif p.estado in (EstadoPedido.CANCELADO.value, EstadoPedido.BORRADOR.value):
            item["motivo_exclusion"] = f"Estado {p.estado}"
            excluidos.append(item)
        elif not p.detalles:
            item["motivo_exclusion"] = "Sin ítems"
            excluidos.append(item)
        else:
            incluidos.append(item)
            total_incluido += Decimal(p.total or 0)

    return {
        "cliente_id": str(cliente.id),
        "cliente_nombre": cliente.razon_social,
        "mes": mes,
        "anio": anio,
        "periodo_label": f"{mes:02d}/{anio}",
        "incluidos": incluidos,
        "excluidos": excluidos,
        "total_a_facturar": float(total_incluido),
        "cantidad_a_facturar": len(incluidos),
        "cantidad_excluidos": len(excluidos),
    }


def facturar_mes_consolidado(
    db: Session,
    cliente_id: UUID,
    mes: int,
    anio: int,
    usuario_id: UUID,
    punto_venta: int,
    fecha_emision: Optional[date] = None,
) -> Factura:
    """
    Genera UNA SOLA factura BORRADOR consolidando todos los pedidos del
    cliente en el mes/año indicado que todavía no estén facturados.

    Cada pedido aporta sus detalles como líneas adicionales de la factura.
    Si no hay pedidos pendientes en ese período, levanta 404.
    """
    from datetime import date as _date

    cliente = db.query(Cliente).filter(Cliente.id == cliente_id, Cliente.activo == True).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    desde = _date(anio, mes, 1)
    if mes == 12:
        hasta = _date(anio + 1, 1, 1)
    else:
        hasta = _date(anio, mes + 1, 1)

    # Sub-query: pedidos ya facturados (borrador o autorizada)
    subq_facturas_activas = (
        db.query(Factura.pedido_id)
        .filter(
            Factura.activo == True,
            Factura.pedido_id.isnot(None),
            Factura.estado.in_([EstadoFactura.BORRADOR.value, EstadoFactura.AUTORIZADA.value]),
        )
        .subquery()
    )

    pedidos = (
        db.query(Pedido)
        .filter(
            Pedido.cliente_id == cliente_id,
            Pedido.activo == True,
            Pedido.fecha_pedido >= desde,
            Pedido.fecha_pedido < hasta,
            Pedido.estado.in_(
                [
                    EstadoPedido.CONFIRMADO.value,
                    EstadoPedido.EN_PROCESO.value,
                    EstadoPedido.LISTO.value,
                    EstadoPedido.ENTREGADO.value,
                ]
            ),
            ~Pedido.id.in_(subq_facturas_activas),
        )
        .order_by(Pedido.fecha_pedido.asc())
        .all()
    )

    if not pedidos:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"No hay pedidos pendientes de facturar para el cliente en {mes:02d}/{anio}",
        )

    pedidos_con_detalles = [p for p in pedidos if p.detalles]
    if not pedidos_con_detalles:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Ningún pedido del período tiene ítems para facturar",
        )

    tipo = determinar_tipo_factura(cliente.condicion_iva)
    snap = _snapshot_cliente(cliente)
    incluye_iva = _precio_incluye_iva(cliente, _lista_precios_de_cliente(db, cliente))
    iva_default = Decimal("21")

    factura = Factura(
        id=uuid.uuid4(),
        tipo=tipo.value,
        punto_venta=punto_venta,
        cliente_id=cliente.id,
        fecha_emision=fecha_emision or today_ar(),
        fecha_servicio_desde=desde,
        fecha_servicio_hasta=min(hasta, today_ar()),
        concepto_afip=ConceptoAfip.SERVICIOS.value,
        condicion_venta=CondicionVenta.CUENTA_CORRIENTE.value,
        observaciones=f"Facturación consolidada {mes:02d}/{anio} — {len(pedidos_con_detalles)} pedidos",
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
        **snap,
    )
    db.add(factura)
    db.flush()

    for pedido in pedidos_con_detalles:
        for det in pedido.detalles:
            montos = calcular_linea(
                precio_unitario_neto=det.precio_unitario,
                cantidad=det.cantidad,
                descuento_porcentaje=det.descuento_porcentaje or Decimal("0"),
                iva_porcentaje=iva_default,
                precio_incluye_iva=incluye_iva,
            )
            descripcion = (det.descripcion or f"Servicio pedido #{pedido.numero}")
            descripcion = f"{descripcion} (Pedido #{pedido.numero})"
            db.add(
                FacturaDetalle(
                    id=uuid.uuid4(),
                    factura_id=factura.id,
                    detalle_pedido_id=det.id,
                    descripcion=descripcion[:255],
                    cantidad=det.cantidad,
                    unidad_medida=det.unidad or "unidad",
                    precio_unitario_neto=det.precio_unitario,
                    descuento_porcentaje=det.descuento_porcentaje or Decimal("0"),
                    iva_porcentaje=iva_default,
                    **montos,
                )
            )

    db.flush()
    db.refresh(factura)
    _recalcular_y_persistir_totales(db, factura)

    # Vincular el primer pedido como pedido_id de la factura (referencia,
    # pero la factura abarca varios). Esto permite que el flujo de
    # cuenta corriente y B3 (anular cargos previos) siga funcionando.
    factura.pedido_id = pedidos_con_detalles[0].id
    db.flush()

    return factura


def facturar_pedidos_masivo(
    db: Session,
    pedido_ids: List[UUID],
    usuario_id: UUID,
    punto_venta: int,
) -> dict:
    """
    Crea facturas BORRADOR para una lista de pedidos.
    No emite a AFIP — solo crea los borradores (el usuario después revisa y emite).

    Devuelve ``{creadas: [factura_ids], errores: [{pedido_id, detail}]}``
    sin abortar la transacción si algún pedido falla (se saltea).
    """
    from app.schemas.factura import FacturaCreateDesdePedido

    creadas: List[str] = []
    errores: List[dict] = []

    for pid in pedido_ids:
        try:
            factura = crear_desde_pedido(
                db=db,
                data=FacturaCreateDesdePedido(pedido_id=str(pid)),
                usuario_id=usuario_id,
                punto_venta=punto_venta,
            )
            creadas.append(str(factura.id))
        except HTTPException as exc:
            errores.append({"pedido_id": str(pid), "detail": exc.detail})
        except Exception as exc:  # defensive: no romper el batch
            errores.append({"pedido_id": str(pid), "detail": str(exc)})

    return {"creadas": creadas, "errores": errores}


# ==================== LECTURA ====================


def obtener(db: Session, factura_id: UUID) -> Optional[Factura]:
    return (
        db.query(Factura)
        .filter(Factura.id == factura_id, Factura.activo == True)
        .first()
    )


def listar(
    db: Session,
    filtros: FacturaFiltros,
) -> Tuple[List[Factura], int]:
    query = db.query(Factura).filter(Factura.activo == True)

    if filtros.cliente_id:
        query = query.filter(Factura.cliente_id == filtros.cliente_id)
    if filtros.tipo:
        query = query.filter(Factura.tipo == filtros.tipo)
    if filtros.estado:
        query = query.filter(Factura.estado == filtros.estado)
    if filtros.estado_pago:
        query = query.filter(Factura.estado_pago == filtros.estado_pago)
    if filtros.fecha_desde:
        query = query.filter(Factura.fecha_emision >= filtros.fecha_desde)
    if filtros.fecha_hasta:
        query = query.filter(Factura.fecha_emision <= filtros.fecha_hasta)
    if filtros.numero:
        like = f"%{filtros.numero}%"
        query = query.filter(
            or_(
                Factura.numero_completo.ilike(like),
                Factura.cae.ilike(like),
            )
        )

    total = query.count()

    query = query.order_by(Factura.fecha_emision.desc(), Factura.created_at.desc())
    query = query.offset((filtros.page - 1) * filtros.page_size).limit(filtros.page_size)

    return query.all(), total


# ==================== EDICIÓN / ANULACIÓN BORRADOR ====================


def eliminar_borrador(db: Session, factura_id: UUID) -> None:
    """
    Soft-delete de una factura BORRADOR. No se permite para autorizadas.
    Para anular una factura con CAE hay que emitir una NC.
    """
    factura = obtener(db, factura_id)
    if not factura:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Factura no encontrada")

    if factura.estado != EstadoFactura.BORRADOR.value:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Solo se pueden eliminar facturas en estado borrador. Para anular una factura autorizada emití una Nota de Crédito.",
        )

    # Liberar los movimientos de CC que quedaron linkeados a este borrador
    # (los remitos vinculados vuelven a estar disponibles para facturar).
    db.query(MovimientoCuentaCorriente).filter(
        MovimientoCuentaCorriente.factura_id == factura.id
    ).update(
        {
            MovimientoCuentaCorriente.factura_id: None,
            MovimientoCuentaCorriente.estado_facturacion: "sin_facturar",
            MovimientoCuentaCorriente.factura_numero: None,
        },
        synchronize_session=False,
    )

    factura.activo = False
    db.flush()


# ==================== NOTAS DE CRÉDITO / DÉBITO ====================


def crear_nota_credito(
    db: Session,
    factura_original_id: UUID,
    data: NotaCreditoCreate,
    usuario_id: UUID,
) -> Factura:
    """
    Crea una Nota de Crédito BORRADOR asociada a una factura AUTORIZADA.

    - Si ``data.total=True`` la NC cubre el total de la factura original
      (generará anulación al emitirse).
    - Si se pasan ``data.detalles`` la NC es parcial. La suma de totales no
      puede superar el total de la factura original.
    """
    original = obtener(db, factura_original_id)
    if not original:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Factura original no encontrada")
    if original.estado != EstadoFactura.AUTORIZADA.value:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Solo se pueden generar notas de crédito sobre facturas autorizadas.",
        )
    if original.es_nota_credito or original.es_nota_debito:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="No se puede emitir NC sobre otra nota.",
        )

    tipo_nc = tipo_nc_para(original)

    nc = Factura(
        id=uuid.uuid4(),
        tipo=tipo_nc.value,
        punto_venta=original.punto_venta,
        cliente_id=original.cliente_id,
        cliente_razon_social_snap=original.cliente_razon_social_snap,
        cliente_cuit_snap=original.cliente_cuit_snap,
        cliente_documento_tipo_snap=original.cliente_documento_tipo_snap,
        cliente_documento_nro_snap=original.cliente_documento_nro_snap,
        cliente_condicion_iva_snap=original.cliente_condicion_iva_snap,
        cliente_domicilio_snap=original.cliente_domicilio_snap,
        factura_original_id=original.id,
        fecha_emision=data.fecha_emision or today_ar(),
        fecha_servicio_desde=original.fecha_servicio_desde,
        fecha_servicio_hasta=original.fecha_servicio_hasta,
        concepto_afip=original.concepto_afip,
        condicion_venta=original.condicion_venta,
        motivo=data.motivo,
        observaciones=data.observaciones,
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
    )
    db.add(nc)
    db.flush()

    if data.total:
        # Replicar las mismas líneas de la original
        for det_orig in original.detalles:
            db.add(
                FacturaDetalle(
                    id=uuid.uuid4(),
                    factura_id=nc.id,
                    descripcion=det_orig.descripcion,
                    cantidad=det_orig.cantidad,
                    unidad_medida=det_orig.unidad_medida,
                    precio_unitario_neto=det_orig.precio_unitario_neto,
                    descuento_porcentaje=det_orig.descuento_porcentaje,
                    iva_porcentaje=det_orig.iva_porcentaje,
                    subtotal_neto=det_orig.subtotal_neto,
                    iva_monto=det_orig.iva_monto,
                    total_linea=det_orig.total_linea,
                )
            )
    else:
        if not data.detalles:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail="Indicá total=true o al menos un detalle a creditar.",
            )
        # NC hereda el modo de precio de la factura original: si el receptor no
        # es RI, los precios se consideran finales (mismo criterio que la original).
        nc_incluye_iva = (
            original.cliente_condicion_iva_snap != CondicionIVA.RESPONSABLE_INSCRIPTO.value
        )
        for item in data.detalles:
            iva_pct = Decimal(item.iva_porcentaje or Decimal("21"))
            montos = calcular_linea(
                precio_unitario_neto=item.precio_unitario_neto,
                cantidad=item.cantidad,
                descuento_porcentaje=Decimal("0"),
                iva_porcentaje=iva_pct,
                precio_incluye_iva=nc_incluye_iva,
            )
            db.add(
                FacturaDetalle(
                    id=uuid.uuid4(),
                    factura_id=nc.id,
                    descripcion=item.descripcion,
                    cantidad=item.cantidad,
                    unidad_medida="unidad",
                    precio_unitario_neto=item.precio_unitario_neto,
                    descuento_porcentaje=Decimal("0"),
                    iva_porcentaje=iva_pct,
                    **montos,
                )
            )

    db.flush()
    db.refresh(nc)
    _recalcular_y_persistir_totales(db, nc)

    if Decimal(nc.total) > Decimal(original.total):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="El total de la NC no puede superar el total de la factura original.",
        )

    return nc


def crear_nota_debito(
    db: Session,
    factura_original_id: UUID,
    data: NotaDebitoCreate,
    usuario_id: UUID,
) -> Factura:
    """Crea una Nota de Débito BORRADOR asociada a una factura AUTORIZADA."""
    original = obtener(db, factura_original_id)
    if not original:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Factura original no encontrada")
    if original.estado != EstadoFactura.AUTORIZADA.value:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Solo se pueden generar notas de débito sobre facturas autorizadas.",
        )

    tipo_nd = tipo_nd_para(original)

    nd = Factura(
        id=uuid.uuid4(),
        tipo=tipo_nd.value,
        punto_venta=original.punto_venta,
        cliente_id=original.cliente_id,
        cliente_razon_social_snap=original.cliente_razon_social_snap,
        cliente_cuit_snap=original.cliente_cuit_snap,
        cliente_documento_tipo_snap=original.cliente_documento_tipo_snap,
        cliente_documento_nro_snap=original.cliente_documento_nro_snap,
        cliente_condicion_iva_snap=original.cliente_condicion_iva_snap,
        cliente_domicilio_snap=original.cliente_domicilio_snap,
        factura_original_id=original.id,
        fecha_emision=data.fecha_emision or today_ar(),
        concepto_afip=original.concepto_afip,
        condicion_venta=original.condicion_venta,
        motivo=data.motivo,
        observaciones=data.observaciones,
        estado=EstadoFactura.BORRADOR.value,
        creado_por_id=usuario_id,
    )
    db.add(nd)
    db.flush()

    # ND hereda el modo de precio de la factura original (mismo criterio).
    nd_incluye_iva = (
        original.cliente_condicion_iva_snap != CondicionIVA.RESPONSABLE_INSCRIPTO.value
    )
    for d in data.detalles:
        montos = calcular_linea(
            precio_unitario_neto=d.precio_unitario_neto,
            cantidad=d.cantidad,
            descuento_porcentaje=d.descuento_porcentaje,
            iva_porcentaje=d.iva_porcentaje,
            precio_incluye_iva=nd_incluye_iva,
        )
        db.add(
            FacturaDetalle(
                id=uuid.uuid4(),
                factura_id=nd.id,
                descripcion=d.descripcion,
                cantidad=d.cantidad,
                unidad_medida=d.unidad_medida or "unidad",
                precio_unitario_neto=d.precio_unitario_neto,
                descuento_porcentaje=d.descuento_porcentaje,
                iva_porcentaje=d.iva_porcentaje,
                **montos,
            )
        )

    db.flush()
    db.refresh(nd)
    _recalcular_y_persistir_totales(db, nd)
    return nd


# ==================== EMISIÓN AFIP ====================


# Mapping CondicionIVA DUWHITE → CondicionIVAReceptorId AFIP (RG 5616/2024)
CONDICION_IVA_AFIP = {
    CondicionIVA.RESPONSABLE_INSCRIPTO.value: 1,
    CondicionIVA.EXENTO.value: 4,
    CondicionIVA.CONSUMIDOR_FINAL.value: 5,
    CondicionIVA.MONOTRIBUTO.value: 6,
    CondicionIVA.NO_RESPONSABLE.value: 7,
}

# Mapping alícuota IVA → Id AFIP
ALICUOTA_AFIP = {
    Decimal("0"): 3,
    Decimal("10.5"): 4,
    Decimal("21"): 5,
    Decimal("27"): 6,
    Decimal("5"): 8,
    Decimal("2.5"): 9,
}


def _doc_tipo_y_numero(factura: Factura) -> Tuple[int, int]:
    """Devuelve (DocTipo, DocNro) para AFIP según los datos del cliente."""
    if factura.cliente_cuit_snap:
        numero = int(factura.cliente_cuit_snap.replace("-", "").replace(" ", ""))
        return 80, numero  # CUIT
    # Consumidor final sin identificar
    return 99, 0


def _construir_alicuotas(factura: Factura) -> list:
    """Convierte los totales por alícuota de la factura a AlicuotaIva (AFIP)."""
    from app.integrations.afip.types import AlicuotaIva

    alicuotas = []
    if Decimal(factura.neto_gravado_21) > 0:
        alicuotas.append(
            AlicuotaIva(
                id=ALICUOTA_AFIP[Decimal("21")],
                base_imponible=Decimal(factura.neto_gravado_21),
                importe=Decimal(factura.iva_21),
            )
        )
    if Decimal(factura.neto_gravado_105) > 0:
        alicuotas.append(
            AlicuotaIva(
                id=ALICUOTA_AFIP[Decimal("10.5")],
                base_imponible=Decimal(factura.neto_gravado_105),
                importe=Decimal(factura.iva_105),
            )
        )
    return alicuotas


def _construir_solicitud_cae(
    factura: Factura,
    numero_comprobante: int,
) -> "SolicitudCae":
    from app.integrations.afip.types import SolicitudCae, ComprobanteAsociado

    doc_tipo, doc_nro = _doc_tipo_y_numero(factura)

    # Neto gravado a declarar: solo para Factura A (IVA discriminado).
    # Factura B en AFIP también va discriminada aunque el PDF muestre total con IVA.
    imp_neto = Decimal(factura.neto_gravado_21) + Decimal(factura.neto_gravado_105)
    imp_iva = Decimal(factura.iva_21) + Decimal(factura.iva_105)
    imp_op_ex = Decimal("0")
    imp_tot_conc = Decimal(factura.neto_no_gravado)
    imp_trib = Decimal(factura.percepciones)
    imp_total = imp_neto + imp_iva + imp_op_ex + imp_tot_conc + imp_trib

    concepto = int(factura.concepto_afip)

    comprobantes_asoc = []
    if factura.factura_original_id and factura.factura_original:
        original = factura.factura_original
        if original.numero_comprobante and original.codigo_afip:
            comprobantes_asoc.append(
                ComprobanteAsociado(
                    tipo=original.codigo_afip,
                    punto_venta=original.punto_venta,
                    numero=original.numero_comprobante,
                    cuit=str(settings.EMPRESA_CUIT_NUMERICO),
                )
            )

    condicion_receptor = CONDICION_IVA_AFIP.get(factura.cliente_condicion_iva_snap)

    # ARCA exige las 3 fechas juntas (FchServDesde + FchServHasta + FchVtoPago)
    # cuando el concepto es 2 (Servicios) o 3 (Productos y Servicios). Si alguna
    # está vacía y se manda otra → error 10033. Completamos con fecha_emision
    # como fallback razonable: "el servicio se prestó/se completó en la fecha
    # de emisión y el pago vence el día de emisión".
    if concepto in (2, 3):
        f_desde = factura.fecha_servicio_desde or factura.fecha_emision
        f_hasta = factura.fecha_servicio_hasta or factura.fecha_emision
        f_vto = factura.fecha_vencimiento_pago or factura.fecha_emision
    else:
        f_desde = f_hasta = f_vto = None

    return SolicitudCae(
        cbte_tipo=factura.codigo_afip,
        punto_venta=factura.punto_venta,
        concepto=concepto,
        doc_tipo=doc_tipo,
        doc_nro=doc_nro,
        cbte_desde=numero_comprobante,
        cbte_hasta=numero_comprobante,
        cbte_fecha=factura.fecha_emision,
        imp_total=imp_total,
        imp_tot_conc=imp_tot_conc,
        imp_neto=imp_neto,
        imp_op_ex=imp_op_ex,
        imp_trib=imp_trib,
        imp_iva=imp_iva,
        fecha_servicio_desde=f_desde,
        fecha_servicio_hasta=f_hasta,
        fecha_vto_pago=f_vto,
        alicuotas=_construir_alicuotas(factura),
        comprobantes_asociados=comprobantes_asoc,
        condicion_iva_receptor_id=condicion_receptor,
    )


def _registrar_impacto_cuenta_corriente(
    db: Session, factura: Factura, usuario_id: UUID
) -> Optional[MovimientoCuentaCorriente]:
    """
    Impacto de la factura sobre la cuenta corriente del cliente.

    Reglas:
    - **Facturas comunes con cargos previos** (típicamente desde remito(s) o
      pedido con remitos autogenerados): esos cargos ya sumaron a la CC cuando
      se emitieron los remitos. La factura NO genera un cargo adicional —
      solo se **marca** cada cargo previo con la factura que los cubre
      (factura_id / factura_numero / estado_facturacion). El saldo del cliente
      no cambia. Los movimientos originales quedan visibles en la CC con badge
      "Facturada".
    - **Facturas sin cargos previos** (facturación manual sin remitos): se
      crea un CARGO nuevo por el total de la factura, porque no hay
      movimientos anteriores que cubran el importe.
    - **Notas de Débito**: siempre generan un CARGO adicional (representan
      una deuda extra sobre una factura ya emitida).
    - **Notas de Crédito**: siempre generan un PAGO (cancelan deuda).

    Retorna el movimiento creado (o `None` si la factura solo marcó cargos
    previos y no generó movimiento nuevo).
    """
    cliente = db.query(Cliente).filter(Cliente.id == factura.cliente_id).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    estado_fact = (
        EstadoFacturacion.FACTURA_A.value
        if factura.letra == "A"
        else EstadoFacturacion.FACTURA_B.value
    )

    # Facturas comunes (no NC/ND): buscar cargos previos que ya cubran el
    # importe. Si los hay, la factura NO crea movimiento — solo los marca.
    if not factura.es_nota_credito and not factura.es_nota_debito:
        from app.models.lote_produccion import LoteProduccion

        filtros_or = []
        if factura.pedido_id:
            lote_ids_pedido = [
                r[0]
                for r in db.query(LoteProduccion.id)
                .filter(LoteProduccion.pedido_id == factura.pedido_id)
                .all()
            ]
            filtros_or.append(
                and_(
                    MovimientoCuentaCorriente.factura_id.is_(None),
                    or_(
                        MovimientoCuentaCorriente.pedido_id == factura.pedido_id,
                        MovimientoCuentaCorriente.lote_id.in_(lote_ids_pedido)
                        if lote_ids_pedido
                        else False,
                    ),
                )
            )
        # Movimientos ya vinculados a esta factura (flujo desde remitos:
        # crear_desde_remito setea factura_id antes de emitir).
        filtros_or.append(MovimientoCuentaCorriente.factura_id == factura.id)

        cargos_previos = (
            db.query(MovimientoCuentaCorriente)
            .filter(
                MovimientoCuentaCorriente.cliente_id == cliente.id,
                MovimientoCuentaCorriente.tipo == TipoMovimientoCC.CARGO.value,
                MovimientoCuentaCorriente.activo == True,
                or_(*filtros_or),
            )
            .all()
        )

        if cargos_previos:
            for cp in cargos_previos:
                cp.factura_id = factura.id
                cp.factura_numero = factura.numero_completo
                cp.estado_facturacion = estado_fact
            db.flush()
            return None  # No hay movimiento nuevo — solo se marcaron previos.

    # No hubo cargos previos (o es Nota de Débito): se crea el movimiento
    # correspondiente.
    saldo_anterior = Decimal(cliente.saldo_cuenta_corriente or 0)
    monto = Decimal(factura.total)

    if factura.es_nota_credito:
        tipo_mov = TipoMovimientoCC.PAGO.value
        delta = -monto
        concepto_txt = f"Nota de Crédito {factura.letra} {factura.numero_completo}"
    else:  # Factura sin cargos previos o Nota de Débito
        tipo_mov = TipoMovimientoCC.CARGO.value
        delta = monto
        concepto_txt = f"{'Nota de Débito' if factura.es_nota_debito else 'Factura'} {factura.letra} {factura.numero_completo}"

    saldo_posterior = saldo_anterior + delta

    movimiento = MovimientoCuentaCorriente(
        id=uuid.uuid4(),
        cliente_id=cliente.id,
        tipo=tipo_mov,
        concepto=concepto_txt,
        pedido_id=factura.pedido_id,
        factura_id=factura.id,
        factura_numero=factura.numero_completo,
        estado_facturacion=estado_fact,
        monto=monto,
        saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior,
        fecha_movimiento=factura.fecha_emision,
        fecha_vencimiento=factura.fecha_vencimiento_pago,
        registrado_por_id=usuario_id,
    )
    db.add(movimiento)

    cliente.saldo_cuenta_corriente = saldo_posterior
    db.flush()
    return movimiento


def _actualizar_pedido_emitido(db: Session, factura: Factura) -> None:
    if not factura.pedido_id:
        return
    pedido = db.query(Pedido).filter(Pedido.id == factura.pedido_id).first()
    if not pedido:
        return

    pedido.factura_numero = factura.numero_completo
    pedido.factura_tipo = factura.letra
    pedido.fecha_facturacion = factura.fecha_emision

    if pedido.estado not in (EstadoPedido.CANCELADO.value, EstadoPedido.FACTURADO.value):
        pedido.estado = EstadoPedido.FACTURADO.value

    db.flush()


def emitir_factura(db: Session, factura_id: UUID, usuario_id: UUID) -> Factura:
    """
    Emite una factura BORRADOR contra AFIP (WSFEv1) y la marca AUTORIZADA
    si AFIP devuelve resultado 'A'. Si rebota, la deja RECHAZADA con los errores.

    Efectos en caso de éxito:
      - Setea CAE, cae_vencimiento, número_comprobante, numero_completo.
      - Estado → AUTORIZADA, emitido_at, emitido_por_id.
      - Actualiza el pedido asociado (factura_numero / tipo / fecha / estado=FACTURADO).
      - Crea movimiento en cuenta corriente (CARGO para facturas/ND, PAGO para NC).
    """
    factura = obtener(db, factura_id)
    if not factura:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Factura no encontrada")

    if factura.estado not in (EstadoFactura.BORRADOR.value, EstadoFactura.RECHAZADA.value):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"La factura no se puede emitir en estado {factura.estado}.",
        )

    lineas_sin_precio = [
        d.descripcion for d in factura.detalles if d.precio_unitario_neto <= 0
    ]
    if lineas_sin_precio:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=(
                "No se puede emitir la factura: hay líneas sin precio "
                f"({', '.join(lineas_sin_precio)}). Corregí el precio antes de emitir."
            ),
        )

    codigo_afip = factura.codigo_afip
    if not codigo_afip:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de comprobante no soportado por AFIP: {factura.tipo}",
        )

    # Lazy import para no fallar si las deps AFIP aún no están instaladas
    try:
        from app.integrations.afip.wsfev1 import WsfeClient
        from app.integrations.afip.exceptions import AfipError
    except ImportError as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Integración AFIP no disponible: {exc}",
        )

    client = WsfeClient()

    # 1. Consultar último número autorizado
    try:
        ultimo = client.obtener_ultimo_comprobante(factura.punto_venta, codigo_afip)
    except AfipError as exc:
        logger.exception("Error al consultar último comprobante")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail=f"AFIP no respondió: {exc}",
        )

    numero_propuesto = ultimo + 1
    solicitud = _construir_solicitud_cae(factura, numero_propuesto)

    # 2. Solicitar CAE
    try:
        respuesta = client.solicitar_cae(solicitud)
    except AfipError as exc:
        logger.exception("Error en FECAESolicitar")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail=f"AFIP no respondió: {exc}",
        )

    # 3. Persistir respuesta
    factura.afip_resultado = respuesta.resultado
    factura.afip_response_raw = respuesta.raw
    factura.afip_observaciones = (
        "\n".join(f"[{o.get('code')}] {o.get('msg')}" for o in respuesta.observaciones)
        if respuesta.observaciones
        else None
    )
    factura.afip_errores = (
        "\n".join(f"[{e.get('code')}] {e.get('msg')}" for e in respuesta.errores)
        if respuesta.resultado == "R" and respuesta.errores
        else None
    )

    if respuesta.resultado == "A" and respuesta.cae:
        factura.numero_comprobante = respuesta.numero_comprobante or numero_propuesto
        factura.numero_completo = f"{factura.punto_venta:04d}-{factura.numero_comprobante:08d}"
        factura.cae = respuesta.cae
        factura.cae_vencimiento = respuesta.cae_vencimiento
        factura.estado = EstadoFactura.AUTORIZADA.value
        factura.emitido_at = datetime.utcnow()
        factura.emitido_por_id = usuario_id

        # Estado de pago inicial según tipo
        if factura.es_nota_credito:
            factura.estado_pago = EstadoPago.NO_APLICA.value
        else:
            factura.estado_pago = EstadoPago.SIN_COBRAR.value
            factura.monto_pagado = Decimal("0")

        # Impacto en cuenta corriente (solo si factura no es borrador previo rechazado que ya creó mov).
        # Puede retornar None si la factura sólo marcó cargos previos (flujo
        # desde remito(s)) sin generar movimiento nuevo — en ese caso la
        # factura queda sin `movimiento_cuenta_corriente_id`, lo que es válido
        # (el campo es nullable) y el vínculo con la CC se resuelve vía los
        # movimientos con `factura_id == factura.id`.
        if not factura.movimiento_cuenta_corriente_id:
            mov = _registrar_impacto_cuenta_corriente(db, factura, usuario_id)
            if mov is not None:
                factura.movimiento_cuenta_corriente_id = mov.id

        # Solo facturas "comunes" actualizan el pedido asociado
        if not factura.es_nota_credito and not factura.es_nota_debito:
            _actualizar_pedido_emitido(db, factura)

        # Si es una NC que cubre el total de la factura original, la marca ANULADA
        if factura.es_nota_credito and factura.factura_original_id:
            original = db.query(Factura).filter(Factura.id == factura.factura_original_id).first()
            if original and Decimal(factura.total) >= Decimal(original.total):
                original.estado = EstadoFactura.ANULADA.value
                original.anulada_por_nc_id = factura.id
                # Anular el CARGO original en cuenta corriente para que el
                # historial muestre estado real (factura emitida → anulada),
                # en vez de tener CARGO y PAGO de NC vivos a la vez.
                cargo_original = (
                    db.query(MovimientoCuentaCorriente)
                    .filter(
                        MovimientoCuentaCorriente.factura_id == original.id,
                        MovimientoCuentaCorriente.tipo == TipoMovimientoCC.CARGO.value,
                        MovimientoCuentaCorriente.activo == True,
                    )
                    .first()
                )
                if cargo_original:
                    cargo_original.activo = False
                    cargo_original.notas = (cargo_original.notas or "") + f"\n[anulado] por NC {factura.numero_completo or factura.id}"
    else:
        factura.estado = EstadoFactura.RECHAZADA.value

    db.flush()
    return factura


# ==================== COBROS SOBRE FACTURA ====================


def registrar_cobro(
    db: Session,
    factura_id: UUID,
    data: RegistrarCobroRequest,
    usuario_id: UUID,
) -> dict:
    """
    Registra un cobro sobre una factura AUTORIZADA.

    Efectos:
      - Crea un ``MovimientoCuentaCorriente`` tipo PAGO con `factura_numero` de la factura.
      - Actualiza ``factura.monto_pagado`` y ``factura.estado_pago``:
        * pagada si monto_pagado == total
        * parcial si 0 < monto_pagado < total
      - Baja el ``cliente.saldo_cuenta_corriente`` en el monto del cobro.

    Validaciones:
      - La factura debe estar AUTORIZADA (no borrador, rechazada ni anulada).
      - No debe ser NC/ND (esas tienen ``estado_pago = no_aplica``).
      - El cobro no puede hacer que ``monto_pagado`` supere ``total``.
    """
    factura = obtener(db, factura_id)
    if not factura:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Factura no encontrada")

    if factura.estado != EstadoFactura.AUTORIZADA.value:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"No se pueden registrar cobros sobre una factura en estado {factura.estado}.",
        )
    if factura.es_nota_credito or factura.es_nota_debito:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Los cobros se registran sobre facturas, no sobre notas de crédito/débito.",
        )

    total = Decimal(factura.total)
    ya_pagado = Decimal(factura.monto_pagado or 0)
    nuevo_pagado = ya_pagado + Decimal(data.monto)
    if nuevo_pagado > total + Decimal("0.01"):  # tolerancia centavos
        adeudado = total - ya_pagado
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"El cobro supera el saldo adeudado de la factura (adeudado: {adeudado}).",
        )

    cliente = db.query(Cliente).filter(Cliente.id == factura.cliente_id).first()
    if not cliente:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Cliente no encontrado")

    saldo_anterior = Decimal(cliente.saldo_cuenta_corriente or 0)
    saldo_posterior = saldo_anterior - Decimal(data.monto)

    estado_fact = (
        EstadoFacturacion.FACTURA_A.value
        if factura.letra == "A"
        else EstadoFacturacion.FACTURA_B.value
    )

    movimiento = MovimientoCuentaCorriente(
        id=uuid.uuid4(),
        cliente_id=cliente.id,
        tipo=TipoMovimientoCC.PAGO.value,
        concepto=f"Cobro Factura {factura.letra} {factura.numero_completo}",
        pedido_id=factura.pedido_id,
        factura_id=factura.id,
        factura_numero=factura.numero_completo,
        estado_facturacion=estado_fact,
        monto=Decimal(data.monto),
        saldo_anterior=saldo_anterior,
        saldo_posterior=saldo_posterior,
        medio_pago=data.medio_pago,
        referencia_pago=data.referencia_pago,
        fecha_movimiento=data.fecha_cobro or today_ar(),
        registrado_por_id=usuario_id,
        notas=data.observaciones,
    )
    db.add(movimiento)

    cliente.saldo_cuenta_corriente = saldo_posterior
    factura.monto_pagado = nuevo_pagado
    factura.fecha_ultimo_cobro = data.fecha_cobro or today_ar()

    # Recalcular estado_pago
    if nuevo_pagado >= total - Decimal("0.01"):
        factura.estado_pago = EstadoPago.PAGADA.value
    elif nuevo_pagado > 0:
        factura.estado_pago = EstadoPago.PARCIAL.value
    else:
        factura.estado_pago = EstadoPago.SIN_COBRAR.value

    db.flush()

    return {
        "factura_id": str(factura.id),
        "estado_pago": factura.estado_pago,
        "monto_pagado": factura.monto_pagado,
        "monto_adeudado": total - nuevo_pagado,
        "movimiento_cuenta_corriente_id": str(movimiento.id),
    }
