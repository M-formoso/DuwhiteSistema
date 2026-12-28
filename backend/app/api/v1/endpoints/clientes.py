"""
Endpoints de Clientes.
"""

from datetime import date
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, get_current_user
from app.models.usuario import Usuario
from app.services.cliente_service import ClienteService
from app.schemas.cliente import (
    ClienteCreate,
    ClienteUpdate,
    ClienteResponse,
    ClienteList,
    ClienteSelect,
    TIPOS_CLIENTE,
    CONDICIONES_IVA,
)
from app.schemas.common import PaginatedResponse

router = APIRouter()


# ==================== CLIENTES ====================

@router.get("", response_model=PaginatedResponse[ClienteList])
def listar_clientes(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    tipo: Optional[str] = None,
    activo: Optional[bool] = None,
    con_deuda: Optional[bool] = None,
    buscar: Optional[str] = None,
    orden: Optional[str] = Query(None, description="Ordenar por: nombre, codigo, saldo_desc, saldo_asc"),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Lista clientes con filtros y paginación."""
    service = ClienteService(db)
    clientes, total = service.get_clientes(
        skip=skip,
        limit=limit,
        tipo=tipo,
        activo=activo,
        con_deuda=con_deuda,
        buscar=buscar,
        orden=orden,
    )

    # Semáforo de adelantos: una sola query agregada para TODOS los clientes
    # del page actual (evita N+1). Solo incluimos clientes con saldo > 0.
    from app.models.adelanto_cliente import AdelantoCliente, EstadoAdelanto
    from sqlalchemy import func
    ids_pagina = [c.id for c in clientes]
    adelantos_por_cliente: dict = {}
    if ids_pagina:
        rows = (
            db.query(
                AdelantoCliente.cliente_id,
                func.sum(AdelantoCliente.saldo_restante).label("saldo_restante"),
                func.sum(AdelantoCliente.monto_inicial).label("monto_inicial"),
            )
            .filter(
                AdelantoCliente.cliente_id.in_(ids_pagina),
                AdelantoCliente.estado == EstadoAdelanto.ACTIVO.value,
                AdelantoCliente.activo == True,
                AdelantoCliente.saldo_restante > 0,
            )
            .group_by(AdelantoCliente.cliente_id)
            .all()
        )
        for row in rows:
            porc = (
                float(row.saldo_restante) / float(row.monto_inicial) * 100
                if row.monto_inicial and float(row.monto_inicial) > 0
                else 0.0
            )
            semaforo = "verde" if porc >= 30 else ("amarillo" if porc >= 10 else "rojo")
            adelantos_por_cliente[row.cliente_id] = {
                "semaforo": semaforo,
                "saldo_restante": row.saldo_restante,
            }

    return {
        "items": [
            ClienteList(
                id=str(c.id),
                codigo=c.codigo,
                tipo=c.tipo,
                razon_social=c.razon_social,
                nombre_fantasia=c.nombre_fantasia,
                cuit=c.cuit,
                email=c.email,
                telefono=c.telefono,
                ciudad=c.ciudad,
                saldo_cuenta_corriente=c.saldo_cuenta_corriente,
                activo=c.activo,
                tiene_deuda=c.tiene_deuda,
                titular_fiscal_id=str(c.titular_fiscal_id) if c.titular_fiscal_id else None,
                adelanto_semaforo=adelantos_por_cliente.get(c.id, {}).get("semaforo"),
                adelanto_saldo_restante=adelantos_por_cliente.get(c.id, {}).get("saldo_restante"),
            )
            for c in clientes
        ],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.get("/lista", response_model=List[ClienteSelect])
def listar_clientes_select(
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Lista simplificada de clientes para selectores."""
    service = ClienteService(db)
    return service.get_clientes_lista()


@router.post("/asignar-lista-precios")
def asignar_lista_a_clientes(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """
    Asigna una lista de precios a varios clientes en una sola pasada.

    Body:
      { "lista_precios_id": "...", "cliente_ids": ["...", "..."] }

    Si `lista_precios_id` es null o "", limpia la asignación de esos clientes.
    Cualquier cliente no incluido en `cliente_ids` queda como estaba.
    """
    from app.models.cliente import Cliente

    lista_id_raw = payload.get("lista_precios_id")
    lista_id = str(lista_id_raw) if lista_id_raw else None
    cliente_ids_raw = payload.get("cliente_ids", [])
    if not isinstance(cliente_ids_raw, list) or not cliente_ids_raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="`cliente_ids` debe ser una lista no vacía",
        )
    cliente_ids = [str(c) for c in cliente_ids_raw]

    actualizados = (
        db.query(Cliente)
        .filter(Cliente.id.in_(cliente_ids))
        .update({Cliente.lista_precios_id: lista_id}, synchronize_session=False)
    )
    db.commit()
    return {"actualizados": actualizados, "lista_precios_id": lista_id}


@router.get("/tipos")
def obtener_tipos_cliente():
    """Obtiene los tipos de cliente disponibles."""
    return TIPOS_CLIENTE


@router.get("/condiciones-iva")
def obtener_condiciones_iva():
    """Obtiene las condiciones de IVA disponibles."""
    return CONDICIONES_IVA


@router.get("/{cliente_id}", response_model=ClienteResponse)
def obtener_cliente(
    cliente_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Obtiene un cliente por ID."""
    service = ClienteService(db)
    cliente = service.get_cliente(cliente_id)

    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente no encontrado",
        )

    return ClienteResponse(
        id=str(cliente.id),
        codigo=cliente.codigo,
        tipo=cliente.tipo,
        razon_social=cliente.razon_social,
        nombre_fantasia=cliente.nombre_fantasia,
        titular_fiscal_id=str(cliente.titular_fiscal_id) if cliente.titular_fiscal_id else None,
        cuit=cliente.cuit,
        condicion_iva=cliente.condicion_iva,
        email=cliente.email,
        telefono=cliente.telefono,
        celular=cliente.celular,
        contacto_nombre=cliente.contacto_nombre,
        contacto_cargo=cliente.contacto_cargo,
        direccion=cliente.direccion,
        ciudad=cliente.ciudad,
        provincia=cliente.provincia,
        codigo_postal=cliente.codigo_postal,
        lista_precios_id=str(cliente.lista_precios_id) if cliente.lista_precios_id else None,
        descuento_general=cliente.descuento_general,
        limite_credito=cliente.limite_credito,
        dias_credito=cliente.dias_credito,
        saldo_cuenta_corriente=cliente.saldo_cuenta_corriente,
        dia_retiro_preferido=cliente.dia_retiro_preferido,
        horario_retiro_preferido=cliente.horario_retiro_preferido,
        requiere_factura=cliente.requiere_factura,
        enviar_notificaciones=cliente.enviar_notificaciones,
        fecha_alta=cliente.fecha_alta,
        fecha_ultima_compra=cliente.fecha_ultima_compra,
        notas=cliente.notas,
        notas_internas=cliente.notas_internas,
        activo=cliente.activo,
        created_at=cliente.created_at,
        updated_at=cliente.updated_at,
        nombre_display=cliente.nombre_display,
        tiene_deuda=cliente.tiene_deuda,
        supera_limite_credito=cliente.supera_limite_credito,
    )


@router.post("", response_model=ClienteResponse, status_code=status.HTTP_201_CREATED)
def crear_cliente(
    data: ClienteCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Crea un nuevo cliente."""
    service = ClienteService(db)

    # Validar titular fiscal si se proporciona
    if data.titular_fiscal_id:
        from app.models.titular_fiscal import TitularFiscal
        titular = db.query(TitularFiscal).filter(TitularFiscal.id == data.titular_fiscal_id).first()
        if not titular:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Titular fiscal no encontrado",
            )

    cliente = service.create_cliente(data)

    return ClienteResponse(
        id=str(cliente.id),
        codigo=cliente.codigo,
        tipo=cliente.tipo,
        razon_social=cliente.razon_social,
        nombre_fantasia=cliente.nombre_fantasia,
        titular_fiscal_id=str(cliente.titular_fiscal_id) if cliente.titular_fiscal_id else None,
        cuit=cliente.cuit,
        condicion_iva=cliente.condicion_iva,
        email=cliente.email,
        telefono=cliente.telefono,
        celular=cliente.celular,
        contacto_nombre=cliente.contacto_nombre,
        contacto_cargo=cliente.contacto_cargo,
        direccion=cliente.direccion,
        ciudad=cliente.ciudad,
        provincia=cliente.provincia,
        codigo_postal=cliente.codigo_postal,
        lista_precios_id=None,
        descuento_general=cliente.descuento_general,
        limite_credito=cliente.limite_credito,
        dias_credito=cliente.dias_credito,
        saldo_cuenta_corriente=cliente.saldo_cuenta_corriente,
        dia_retiro_preferido=cliente.dia_retiro_preferido,
        horario_retiro_preferido=cliente.horario_retiro_preferido,
        requiere_factura=cliente.requiere_factura,
        enviar_notificaciones=cliente.enviar_notificaciones,
        fecha_alta=cliente.fecha_alta,
        fecha_ultima_compra=cliente.fecha_ultima_compra,
        notas=cliente.notas,
        notas_internas=cliente.notas_internas,
        activo=cliente.activo,
        created_at=cliente.created_at,
        updated_at=cliente.updated_at,
        nombre_display=cliente.nombre_display,
        tiene_deuda=cliente.tiene_deuda,
        supera_limite_credito=cliente.supera_limite_credito,
    )


@router.put("/{cliente_id}", response_model=ClienteResponse)
def actualizar_cliente(
    cliente_id: str,
    data: ClienteUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Actualiza un cliente."""
    service = ClienteService(db)

    # Validar titular fiscal si se proporciona
    if data.titular_fiscal_id:
        from app.models.titular_fiscal import TitularFiscal
        titular = db.query(TitularFiscal).filter(TitularFiscal.id == data.titular_fiscal_id).first()
        if not titular:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Titular fiscal no encontrado",
            )

    cliente = service.update_cliente(cliente_id, data)

    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente no encontrado",
        )

    return ClienteResponse(
        id=str(cliente.id),
        codigo=cliente.codigo,
        tipo=cliente.tipo,
        razon_social=cliente.razon_social,
        nombre_fantasia=cliente.nombre_fantasia,
        titular_fiscal_id=str(cliente.titular_fiscal_id) if cliente.titular_fiscal_id else None,
        cuit=cliente.cuit,
        condicion_iva=cliente.condicion_iva,
        email=cliente.email,
        telefono=cliente.telefono,
        celular=cliente.celular,
        contacto_nombre=cliente.contacto_nombre,
        contacto_cargo=cliente.contacto_cargo,
        direccion=cliente.direccion,
        ciudad=cliente.ciudad,
        provincia=cliente.provincia,
        codigo_postal=cliente.codigo_postal,
        lista_precios_id=str(cliente.lista_precios_id) if cliente.lista_precios_id else None,
        descuento_general=cliente.descuento_general,
        limite_credito=cliente.limite_credito,
        dias_credito=cliente.dias_credito,
        saldo_cuenta_corriente=cliente.saldo_cuenta_corriente,
        dia_retiro_preferido=cliente.dia_retiro_preferido,
        horario_retiro_preferido=cliente.horario_retiro_preferido,
        requiere_factura=cliente.requiere_factura,
        enviar_notificaciones=cliente.enviar_notificaciones,
        fecha_alta=cliente.fecha_alta,
        fecha_ultima_compra=cliente.fecha_ultima_compra,
        notas=cliente.notas,
        notas_internas=cliente.notas_internas,
        activo=cliente.activo,
        created_at=cliente.created_at,
        updated_at=cliente.updated_at,
        nombre_display=cliente.nombre_display,
        tiene_deuda=cliente.tiene_deuda,
        supera_limite_credito=cliente.supera_limite_credito,
    )


@router.delete("/{cliente_id}")
def desactivar_cliente(
    cliente_id: str,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Desactiva un cliente (soft delete)."""
    service = ClienteService(db)
    cliente = service.get_cliente(cliente_id)

    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente no encontrado",
        )

    # Verificar si tiene deuda
    if cliente.tiene_deuda:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se puede desactivar un cliente con deuda pendiente",
        )

    from app.schemas.cliente import ClienteUpdate

    service.update_cliente(cliente_id, ClienteUpdate(activo=False))

    return {"message": "Cliente desactivado correctamente"}


# ==================== CUENTA CORRIENTE ====================

@router.get("/{cliente_id}/cuenta-corriente")
def obtener_estado_cuenta(
    cliente_id: str,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Obtiene el estado de cuenta corriente de un cliente.

    Si se pasan fechas, las cifras se calculan sobre ese rango.
    """
    service = ClienteService(db)

    try:
        return service.get_estado_cuenta(
            cliente_id, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get("/{cliente_id}/estado-cuenta/pdf")
def descargar_estado_cuenta_pdf(
    cliente_id: str,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Descarga el estado de cuenta del cliente como PDF."""
    from fastapi.responses import Response
    from app.services import estado_cuenta_pdf_service

    pdf_bytes = estado_cuenta_pdf_service.generar_pdf(
        db, cliente_id, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )
    filename = f"estado_cuenta_{cliente_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=\"{filename}\""},
    )


@router.get("/{cliente_id}/remitos/pdf")
def descargar_remitos_pdf(
    cliente_id: str,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """
    Descarga un PDF con el detalle de todos los remitos del cliente en el
    período. Sin datos de saldo — solo el detalle de entregas.
    """
    from fastapi.responses import Response
    from app.services import remitos_cliente_pdf_service

    pdf_bytes = remitos_cliente_pdf_service.generar_pdf(
        db, cliente_id, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )
    filename = f"remitos_{cliente_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=\"{filename}\""},
    )


@router.get("/{cliente_id}/movimientos")
def listar_movimientos_cuenta(
    cliente_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Lista movimientos de cuenta corriente de un cliente."""
    service = ClienteService(db)

    # Verificar que el cliente existe
    cliente = service.get_cliente(cliente_id)
    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente no encontrado",
        )

    movimientos, total = service.get_movimientos_cuenta(
        cliente_id=cliente_id,
        skip=skip,
        limit=limit,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
    )

    from app.api.v1.endpoints.cuenta_corriente_cliente import _serializar_movimiento

    return {
        "items": [_serializar_movimiento(m, db) for m in movimientos],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.post("/{cliente_id}/pagos")
def registrar_pago(
    cliente_id: str,
    data: dict,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Registra un pago de un cliente."""
    from app.schemas.cuenta_corriente import RegistrarPagoRequest

    service = ClienteService(db)

    # Verificar que el cliente existe
    cliente = service.get_cliente(cliente_id)
    if not cliente:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cliente no encontrado",
        )

    try:
        # Pasar todos los campos que vengan en el body — Pydantic valida el resto.
        pago_data = RegistrarPagoRequest(
            **{**data, "cliente_id": cliente_id}
        )

        recibo, movimiento = service.registrar_pago(pago_data, str(current_user.id))

        return {
            "recibo_numero": recibo.numero,
            "monto": recibo.monto_total,
            "saldo_anterior": movimiento.saldo_anterior,
            "saldo_posterior": movimiento.saldo_posterior,
        }

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )
