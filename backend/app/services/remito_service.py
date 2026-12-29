"""
Servicio de Remitos.
"""

from datetime import datetime, date
from decimal import Decimal
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.remito import Remito, DetalleRemito, EstadoRemito, TipoRemito
from app.models.lote_produccion import LoteProduccion, EstadoLote, TipoLote, PrioridadLote
from app.models.producto_lavado import ProductoLavado
from app.models.cliente import Cliente
from app.models.cuenta_corriente import MovimientoCuentaCorriente, TipoMovimientoCC
from app.models.etapa_produccion import EtapaProduccion
from app.schemas.remito import (
    RemitoCreate,
    RemitoUpdate,
    GenerarRemitoRequest,
    GenerarRemitoManualRequest,
    GenerarRemitoResponse,
    EmitirRemitoResponse,
    DetalleRemitoCreate,
)
from app.services.log_service import LogService
from app.services.canasto_service import CanastoService


class RemitoService:
    """Servicio para gestión de remitos."""

    @staticmethod
    def _generar_numero_remito(db: Session, tipo: str = "normal") -> str:
        """Genera el número de remito automáticamente."""
        hoy = date.today()
        prefijo = "REM"
        if tipo == TipoRemito.COMPLEMENTARIO.value:
            prefijo = "REM"  # Se agrega -C al final

        fecha_str = hoy.strftime("%y%m%d")
        base = f"{prefijo}-{fecha_str}-"

        # Buscar el último número del día
        ultimo = db.query(Remito).filter(
            Remito.numero.like(f"{base}%")
        ).order_by(Remito.numero.desc()).first()

        if ultimo:
            try:
                ultimo_num = int(ultimo.numero.split("-")[-1].replace("C", ""))
                nuevo_num = ultimo_num + 1
            except (ValueError, IndexError):
                nuevo_num = 1
        else:
            nuevo_num = 1

        numero = f"{base}{nuevo_num:04d}"
        if tipo == TipoRemito.COMPLEMENTARIO.value:
            numero += "-C"

        return numero

    @staticmethod
    def get_all(
        db: Session,
        cliente_id: Optional[UUID] = None,
        lote_id: Optional[UUID] = None,
        estado: Optional[str] = None,
        tipo: Optional[str] = None,
        fecha_desde: Optional[date] = None,
        fecha_hasta: Optional[date] = None,
        solo_activos: bool = True,
        skip: int = 0,
        limit: int = 50
    ) -> List[Remito]:
        """Obtiene remitos con filtros."""
        from sqlalchemy.orm import joinedload

        query = db.query(Remito).options(
            joinedload(Remito.cliente),
            joinedload(Remito.lote),
            joinedload(Remito.vehiculo),
        )

        if solo_activos:
            query = query.filter(Remito.activo == True)

        if cliente_id:
            query = query.filter(Remito.cliente_id == cliente_id)

        if lote_id:
            query = query.filter(Remito.lote_id == lote_id)

        if estado:
            query = query.filter(Remito.estado == estado)

        if tipo:
            query = query.filter(Remito.tipo == tipo)

        if fecha_desde:
            query = query.filter(Remito.fecha_emision >= fecha_desde)

        if fecha_hasta:
            query = query.filter(Remito.fecha_emision <= fecha_hasta)

        return query.order_by(Remito.created_at.desc()).offset(skip).limit(limit).all()

    @staticmethod
    def get_by_id(db: Session, remito_id: UUID) -> Optional[Remito]:
        """Obtiene un remito por ID."""
        return db.query(Remito).filter(Remito.id == remito_id).first()

    @staticmethod
    def get_by_numero(db: Session, numero: str) -> Optional[Remito]:
        """Obtiene un remito por número."""
        return db.query(Remito).filter(Remito.numero == numero).first()

    @staticmethod
    def _validar_precios_detalles(
        db: Session,
        detalles: List[DetalleRemitoCreate],
    ) -> None:
        """
        Verifica que todos los artículos del remito tengan precio mayor a 0.

        Un ítem en $0 no genera cargo en la cuenta corriente, por lo que el
        trabajo nunca se cobra. Suele pasar cuando se elige un artículo que
        no está en la lista de precios del cliente.

        No se aplica al remito complementario (relavado).

        Raises:
            HTTPException 400: Si hay artículos sin precio.
        """
        ids_sin_precio = {d.producto_id for d in detalles if d.precio_unitario <= 0}
        if not ids_sin_precio:
            return

        productos = (
            db.query(ProductoLavado)
            .filter(ProductoLavado.id.in_(ids_sin_precio))
            .order_by(ProductoLavado.nombre)
            .all()
        )
        nombres = [p.nombre for p in productos]
        # Productos inexistentes: se informan por ID para no perder el dato
        encontrados = {p.id for p in productos}
        nombres += [str(pid) for pid in ids_sin_precio if pid not in encontrados]

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "No se puede emitir el remito: hay artículos sin precio "
                f"({', '.join(nombres)}). Cargá el precio o agregá el artículo "
                "a la lista de precios del cliente."
            ),
        )

    @staticmethod
    def generar_remito_desde_lote(
        db: Session,
        lote_id: UUID,
        request: GenerarRemitoRequest,
        usuario_id: UUID,
        usuario_rol: Optional[str] = None,
    ) -> GenerarRemitoResponse:
        """
        Genera un remito desde la etapa de conteo y finalización.

        Este es el método principal que:
        1. Crea el remito con los detalles
        2. Calcula totales
        3. Emite el remito (crea cargo en CC)
        4. Si hay items a relavar, crea lote de relevado
        5. Actualiza estado del lote
        """
        # Verificar lote
        lote = db.query(LoteProduccion).filter(LoteProduccion.id == lote_id).first()
        if not lote:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Lote no encontrado"
            )

        # Verificar que tiene cliente
        if not lote.cliente_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El lote no tiene cliente asignado"
            )

        cliente = lote.cliente

        RemitoService._validar_precios_detalles(db, request.detalles)

        # Determinar tipo de remito
        tiene_relevado = request.items_relevado and len(request.items_relevado) > 0
        tipo_remito = TipoRemito.PARCIAL.value if tiene_relevado else TipoRemito.NORMAL.value

        # Generar número
        numero = RemitoService._generar_numero_remito(db, tipo_remito)

        # Calcular totales
        subtotal = Decimal(0)
        for detalle in request.detalles:
            item_subtotal = detalle.cantidad * detalle.precio_unitario
            subtotal += item_subtotal

        # Aplicar descuento del cliente si tiene
        descuento = Decimal(0)
        if cliente.descuento_general and cliente.descuento_general > 0:
            descuento = subtotal * (cliente.descuento_general / 100)

        total = subtotal - descuento

        # Crear remito
        remito = Remito(
            numero=numero,
            lote_id=lote_id,
            cliente_id=cliente.id,
            tipo=tipo_remito,
            estado=EstadoRemito.BORRADOR.value,
            fecha_emision=date.today(),
            peso_total_kg=request.peso_total_kg or lote.peso_entrada_kg,
            subtotal=subtotal,
            descuento=descuento,
            total=total,
            notas=request.notas,
            emitido_por_id=usuario_id,
            # Vehículo (opcional) que hace la entrega — hereda del lote si
            # ya tenía uno asignado para la recolección y no se mandó otro.
            vehiculo_id=request.vehiculo_id or lote.vehiculo_recoleccion_id,
        )
        db.add(remito)
        db.flush()  # Para obtener el ID

        # Crear detalles
        for detalle_data in request.detalles:
            producto = db.query(ProductoLavado).filter(
                ProductoLavado.id == detalle_data.producto_id
            ).first()

            if not producto:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Producto {detalle_data.producto_id} no encontrado"
                )

            item_subtotal = detalle_data.cantidad * detalle_data.precio_unitario

            detalle = DetalleRemito(
                remito_id=remito.id,
                producto_id=detalle_data.producto_id,
                cantidad=detalle_data.cantidad,
                precio_unitario=detalle_data.precio_unitario,
                subtotal=item_subtotal,
                descripcion=detalle_data.descripcion
            )
            db.add(detalle)

        # Emitir remito: cargo en CC + posible consumo de adelantos
        try:
            movimiento_cc, consumido_adelanto, saldo_restante_adelantos = (
                RemitoService._procesar_pago_remito(
                    db, remito, cliente, usuario_id,
                    usuario_rol=usuario_rol,
                    override_sin_saldo=request.override_sin_saldo,
                    motivo_override=request.motivo_override,
                )
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        remito.movimiento_cc_id = movimiento_cc.id
        remito.estado = EstadoRemito.EMITIDO.value

        # Variables para respuesta
        lote_relevado_id = None
        lote_relevado_numero = None

        # Crear lote de relevado si hay items
        if tiene_relevado:
            lote_relevado = RemitoService._crear_lote_relevado(
                db, lote, request.items_relevado, usuario_id
            )
            lote_relevado_id = lote_relevado.id
            lote_relevado_numero = lote_relevado.numero

            # Lote original queda parcialmente completado
            lote.estado = EstadoLote.PARCIALMENTE_COMPLETADO.value
        else:
            # Lote completado
            lote.estado = EstadoLote.COMPLETADO.value
            lote.fecha_fin_proceso = datetime.utcnow()

        db.commit()

        # Log
        log_service = LogService()
        log_service.registrar(
            db=db,
            usuario_id=usuario_id,
            accion="generar_remito",
            modulo="remitos",
            descripcion=f"Remito {numero} generado para lote {lote.numero}. Total: ${total}",
            entidad_tipo="remito",
            entidad_id=remito.id
        )

        return GenerarRemitoResponse(
            remito_id=remito.id,
            remito_numero=remito.numero,
            tipo=remito.tipo,
            total=remito.total,
            movimiento_cc_id=movimiento_cc.id,
            lote_estado=lote.estado,
            lote_relevado_id=lote_relevado_id,
            lote_relevado_numero=lote_relevado_numero,
            mensaje=(
                f"Remito {numero} generado. Descontado ${consumido_adelanto:,.2f} de adelantos "
                f"(resta ${saldo_restante_adelantos:,.2f})"
                if consumido_adelanto > 0
                else f"Remito {numero} generado y cargado a cuenta corriente"
            ),
            monto_consumido_adelanto=consumido_adelanto,
            saldo_adelantos_restante=saldo_restante_adelantos,
        )

    @staticmethod
    def generar_remito_manual(
        db: Session,
        request: GenerarRemitoManualRequest,
        usuario_id: UUID,
        usuario_rol: Optional[str] = None,
    ) -> GenerarRemitoResponse:
        """Genera un remito sin pasar por el flujo de producción.

        Crea un Lote "sombra" ya completado (para respetar el FK
        obligatorio de Remito.lote_id) y después arma el remito
        reutilizando la lógica normal: detalles, cargo en cuenta
        corriente y numeración.

        No crea LoteEtapa ni asigna máquinas: el lote sombra nace y
        muere completado, sirve sólo como contenedor.
        """
        # Validar cliente
        cliente = (
            db.query(Cliente)
            .filter(Cliente.id == request.cliente_id, Cliente.activo == True)
            .first()
        )
        if not cliente:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cliente no encontrado",
            )

        RemitoService._validar_precios_detalles(db, request.detalles)

        # Crear Lote sombra (COMPLETADO, sin etapas)
        prefijo = f"L{date.today().strftime('%y%m%d')}-M"
        count_mismo_dia = (
            db.query(LoteProduccion)
            .filter(LoteProduccion.numero.like(f"{prefijo}%"))
            .count()
        )
        numero_lote = f"{prefijo}{count_mismo_dia + 1:04d}"
        ahora = datetime.utcnow()

        lote_sombra = LoteProduccion(
            id=uuid4(),
            numero=numero_lote,
            cliente_id=cliente.id,
            tipo_lote=TipoLote.NORMAL.value,
            estado=EstadoLote.COMPLETADO.value,
            prioridad=PrioridadLote.NORMAL.value,
            fecha_ingreso=ahora,
            fecha_inicio_proceso=ahora,
            fecha_fin_proceso=ahora,
            peso_entrada_kg=request.peso_total_kg,
            peso_salida_kg=request.peso_total_kg,
            creado_por_id=usuario_id,
            descripcion="Remito manual — no pasó por producción",
        )
        db.add(lote_sombra)
        db.flush()

        # Calcular totales
        subtotal = Decimal(0)
        for det in request.detalles:
            subtotal += det.cantidad * det.precio_unitario

        descuento = Decimal(0)
        if cliente.descuento_general and cliente.descuento_general > 0:
            descuento = subtotal * (cliente.descuento_general / 100)
        total = subtotal - descuento

        # Crear remito
        numero_remito = RemitoService._generar_numero_remito(db, TipoRemito.NORMAL.value)
        remito = Remito(
            numero=numero_remito,
            lote_id=lote_sombra.id,
            cliente_id=cliente.id,
            tipo=TipoRemito.NORMAL.value,
            estado=EstadoRemito.BORRADOR.value,
            fecha_emision=date.today(),
            peso_total_kg=request.peso_total_kg,
            subtotal=subtotal,
            descuento=descuento,
            total=total,
            notas=request.notas,
            emitido_por_id=usuario_id,
        )
        db.add(remito)
        db.flush()

        # Detalles
        for detalle_data in request.detalles:
            producto = (
                db.query(ProductoLavado)
                .filter(ProductoLavado.id == detalle_data.producto_id)
                .first()
            )
            if not producto:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Producto {detalle_data.producto_id} no encontrado",
                )
            item_subtotal = detalle_data.cantidad * detalle_data.precio_unitario
            db.add(DetalleRemito(
                remito_id=remito.id,
                producto_id=detalle_data.producto_id,
                cantidad=detalle_data.cantidad,
                precio_unitario=detalle_data.precio_unitario,
                subtotal=item_subtotal,
                descripcion=detalle_data.descripcion,
            ))

        # Cargo en cuenta corriente + posible consumo de adelantos
        try:
            movimiento_cc, consumido_adelanto, saldo_restante_adelantos = (
                RemitoService._procesar_pago_remito(
                    db, remito, cliente, usuario_id,
                    usuario_rol=usuario_rol,
                    override_sin_saldo=request.override_sin_saldo,
                    motivo_override=request.motivo_override,
                )
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        remito.movimiento_cc_id = movimiento_cc.id
        remito.estado = EstadoRemito.EMITIDO.value

        db.commit()

        # Log
        LogService().registrar(
            db=db,
            usuario_id=usuario_id,
            accion="generar_remito_manual",
            modulo="remitos",
            descripcion=f"Remito manual {numero_remito} generado para cliente {cliente.razon_social}. Total: ${total}",
            entidad_tipo="remito",
            entidad_id=remito.id,
        )

        return GenerarRemitoResponse(
            remito_id=remito.id,
            remito_numero=remito.numero,
            tipo=remito.tipo,
            total=remito.total,
            movimiento_cc_id=movimiento_cc.id,
            lote_estado=lote_sombra.estado,
            lote_relevado_id=None,
            lote_relevado_numero=None,
            mensaje=(
                f"Remito manual {numero_remito} generado. Descontado "
                f"${consumido_adelanto:,.2f} de adelantos "
                f"(resta ${saldo_restante_adelantos:,.2f})"
                if consumido_adelanto > 0
                else f"Remito manual {numero_remito} generado y cargado a cuenta corriente"
            ),
            monto_consumido_adelanto=consumido_adelanto,
            saldo_adelantos_restante=saldo_restante_adelantos,
        )

    @staticmethod
    def _crear_cargo_cc(
        db: Session,
        remito: Remito,
        cliente: Cliente,
        usuario_id: UUID
    ) -> MovimientoCuentaCorriente:
        """Crea el cargo en cuenta corriente del cliente."""
        # Obtener saldo anterior
        saldo_anterior = cliente.saldo_cuenta_corriente or Decimal(0)
        saldo_posterior = saldo_anterior + remito.total

        # Crear movimiento
        movimiento = MovimientoCuentaCorriente(
            cliente_id=cliente.id,
            tipo=TipoMovimientoCC.CARGO.value,
            concepto=f"Remito {remito.numero}",
            monto=remito.total,
            saldo_anterior=saldo_anterior,
            saldo_posterior=saldo_posterior,
            fecha_movimiento=date.today(),
            estado_facturacion="sin_facturar",
            lote_id=remito.lote_id,
            registrado_por_id=usuario_id,
            notas=f"Generado automáticamente desde remito {remito.numero}"
        )
        db.add(movimiento)

        # Actualizar saldo del cliente
        cliente.saldo_cuenta_corriente = saldo_posterior

        db.flush()
        return movimiento

    @staticmethod
    def _procesar_pago_remito(
        db: Session,
        remito: Remito,
        cliente: Cliente,
        usuario_id: UUID,
        usuario_rol: Optional[str] = None,
        override_sin_saldo: bool = False,
        motivo_override: Optional[str] = None,
    ) -> "tuple[MovimientoCuentaCorriente, Decimal, Decimal]":
        """
        Emite el remito contra la cuenta corriente aplicando consumo de
        adelantos si el cliente tiene saldo.

        Reglas:
        - Si el cliente tiene adelantos activos → DEBEN cubrir el total del
          remito. Si no alcanza, se bloquea la emisión con ValueError.
          Un admin puede pasar `override_sin_saldo=True` con `motivo` para
          emitir igual (queda como deuda en CC).
        - Si el cliente NO tiene adelantos → emisión normal como siempre.

        Siempre se crea el cargo CC por el total. Si hubo consumo de
        adelantos, además se crea un pago CC compensatorio y los registros
        de ConsumoAdelanto. El estado de cuenta queda:
          Cargo Remito X (+total)
          Pago  Consumo adelanto (-consumido)
          Neto en CC: total - consumido

        Devuelve (cargo_cc, monto_consumido_adelanto, saldo_adelantos_restante).
        """
        from app.services.adelanto_cliente_service import AdelantoClienteService

        adelanto_svc = AdelantoClienteService(db)
        saldo_disponible = adelanto_svc.saldo_disponible(cliente.id)
        tiene_adelantos = saldo_disponible > 0

        # Validaciones del override
        if override_sin_saldo:
            if usuario_rol not in ("superadmin", "administrador"):
                raise ValueError(
                    "Solo administrador o superadmin pueden emitir sin saldo de adelanto"
                )
            if not motivo_override or len(motivo_override.strip()) < 3:
                raise ValueError("El override requiere un motivo (mínimo 3 caracteres)")

        # Bloqueo: cliente tiene adelantos pero no alcanzan para el remito
        if tiene_adelantos and not override_sin_saldo:
            if saldo_disponible < remito.total:
                raise ValueError(
                    f"El saldo de adelantos del cliente "
                    f"(${saldo_disponible:,.2f}) no alcanza para cubrir el remito "
                    f"(${remito.total:,.2f}). Cargá un nuevo adelanto o pedile a un "
                    f"administrador que emita con override."
                )

        # 1) Cargo CC siempre (trazabilidad limpia del estado de cuenta)
        cargo = RemitoService._crear_cargo_cc(db, remito, cliente, usuario_id)

        # 2) Consumo del adelanto (solo si hay saldo y no es override)
        monto_consumido = Decimal("0")
        if tiene_adelantos and not override_sin_saldo:
            monto_consumido, _consumos = adelanto_svc.consumir_para_remito(
                cliente_id=cliente.id,
                monto_a_consumir=remito.total,
                remito_id=remito.id,
                usuario_id=usuario_id,
            )
            if monto_consumido > 0:
                # Pago CC compensatorio
                saldo_anterior = cliente.saldo_cuenta_corriente or Decimal("0")
                saldo_posterior = saldo_anterior - monto_consumido
                db.add(MovimientoCuentaCorriente(
                    cliente_id=cliente.id,
                    tipo=TipoMovimientoCC.PAGO.value,
                    concepto=f"Pago con adelanto — Remito {remito.numero}",
                    monto=monto_consumido,
                    saldo_anterior=saldo_anterior,
                    saldo_posterior=saldo_posterior,
                    medio_pago="cuenta_corriente",
                    fecha_movimiento=date.today(),
                    lote_id=remito.lote_id,
                    registrado_por_id=usuario_id,
                    notas=f"Descuento automático de adelanto para remito {remito.numero}",
                ))
                cliente.saldo_cuenta_corriente = saldo_posterior
                db.flush()

        # Dejar constancia del override en el remito
        if override_sin_saldo and motivo_override:
            remito.notas = (
                (remito.notas or "") + f"\n[OVERRIDE SIN SALDO DE ADELANTO] {motivo_override.strip()}"
            ).strip()

        saldo_restante = adelanto_svc.saldo_disponible(cliente.id)
        return cargo, monto_consumido, saldo_restante

    @staticmethod
    def _crear_lote_relevado(
        db: Session,
        lote_padre: LoteProduccion,
        items_relevado: List[dict],
        usuario_id: UUID
    ) -> LoteProduccion:
        """Crea un lote de relevado a partir del lote padre."""
        # Generar número de lote de relevado
        # Buscar cuántos relevados tiene este lote
        count_relevados = db.query(LoteProduccion).filter(
            LoteProduccion.lote_padre_id == lote_padre.id
        ).count()

        numero_relevado = f"{lote_padre.numero}-R{count_relevados + 1}"

        # Buscar etapa de lavado para que entre directo ahí
        etapa_lavado = db.query(EtapaProduccion).filter(
            EtapaProduccion.codigo == "LAV",
            EtapaProduccion.activo == True
        ).first()

        # Crear descripción de items a relavar
        descripcion_items = []
        for item in items_relevado:
            producto = db.query(ProductoLavado).filter(
                ProductoLavado.id == item.get("producto_id")
            ).first()
            if producto:
                descripcion_items.append(f"{item.get('cantidad', 0)}x {producto.nombre}")

        descripcion = f"Relevado de lote {lote_padre.numero}: {', '.join(descripcion_items)}"

        # Crear lote de relevado
        lote_relevado = LoteProduccion(
            numero=numero_relevado,
            cliente_id=lote_padre.cliente_id,
            tipo_lote=TipoLote.RELEVADO.value,
            lote_padre_id=lote_padre.id,
            estado=EstadoLote.PENDIENTE.value,
            prioridad=PrioridadLote.ALTA.value,  # Prioridad alta
            etapa_actual_id=etapa_lavado.id if etapa_lavado else None,
            fecha_ingreso=datetime.utcnow(),
            creado_por_id=usuario_id,
            descripcion=descripcion,
            notas_internas=f"Lote de relevado generado automáticamente. Items: {descripcion_items}"
        )

        db.add(lote_relevado)
        db.flush()

        # Log
        log_service = LogService()
        log_service.registrar(
            db=db,
            usuario_id=usuario_id,
            accion="crear_lote_relevado",
            modulo="produccion",
            descripcion=f"Lote de relevado {numero_relevado} creado desde {lote_padre.numero}",
            entidad_tipo="lote",
            entidad_id=lote_relevado.id
        )

        return lote_relevado

    @staticmethod
    def generar_remito_complementario(
        db: Session,
        lote_relevado_id: UUID,
        request: GenerarRemitoRequest,
        usuario_id: UUID,
        usuario_rol: Optional[str] = None,
    ) -> GenerarRemitoResponse:
        """
        Genera un remito complementario cuando termina un lote de relevado.
        """
        lote_relevado = db.query(LoteProduccion).filter(
            LoteProduccion.id == lote_relevado_id
        ).first()

        if not lote_relevado:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Lote de relevado no encontrado"
            )

        if lote_relevado.tipo_lote != TipoLote.RELEVADO.value:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Este lote no es de relevado"
            )

        if not lote_relevado.lote_padre_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Lote de relevado sin lote padre"
            )

        # Buscar remito original (parcial)
        remito_padre = db.query(Remito).filter(
            Remito.lote_id == lote_relevado.lote_padre_id,
            Remito.tipo == TipoRemito.PARCIAL.value,
            Remito.activo == True
        ).first()

        cliente = lote_relevado.cliente

        # Generar número complementario
        numero = RemitoService._generar_numero_remito(db, TipoRemito.COMPLEMENTARIO.value)

        # Calcular totales
        subtotal = Decimal(0)
        for detalle in request.detalles:
            item_subtotal = detalle.cantidad * detalle.precio_unitario
            subtotal += item_subtotal

        descuento = Decimal(0)
        if cliente.descuento_general and cliente.descuento_general > 0:
            descuento = subtotal * (cliente.descuento_general / 100)

        total = subtotal - descuento

        # Crear remito complementario
        remito = Remito(
            numero=numero,
            lote_id=lote_relevado_id,
            cliente_id=cliente.id,
            tipo=TipoRemito.COMPLEMENTARIO.value,
            estado=EstadoRemito.BORRADOR.value,
            fecha_emision=date.today(),
            peso_total_kg=request.peso_total_kg,
            subtotal=subtotal,
            descuento=descuento,
            total=total,
            remito_padre_id=remito_padre.id if remito_padre else None,
            notas=request.notas or f"Complemento de {remito_padre.numero if remito_padre else 'relevado'}",
            emitido_por_id=usuario_id
        )
        db.add(remito)
        db.flush()

        # Crear detalles
        for detalle_data in request.detalles:
            detalle = DetalleRemito(
                remito_id=remito.id,
                producto_id=detalle_data.producto_id,
                cantidad=detalle_data.cantidad,
                precio_unitario=detalle_data.precio_unitario,
                subtotal=detalle_data.cantidad * detalle_data.precio_unitario,
                descripcion=detalle_data.descripcion
            )
            db.add(detalle)

        # Emitir remito: cargo CC + posible consumo de adelantos
        try:
            movimiento_cc, consumido_adelanto, saldo_restante_adelantos = (
                RemitoService._procesar_pago_remito(
                    db, remito, cliente, usuario_id,
                    usuario_rol=usuario_rol,
                    override_sin_saldo=request.override_sin_saldo,
                    motivo_override=request.motivo_override,
                )
            )
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        remito.movimiento_cc_id = movimiento_cc.id
        remito.estado = EstadoRemito.EMITIDO.value

        # Completar lote de relevado
        lote_relevado.estado = EstadoLote.COMPLETADO.value
        lote_relevado.fecha_fin_proceso = datetime.utcnow()

        # Completar lote padre si no tiene más relevados pendientes
        lote_padre = lote_relevado.lote_padre
        if lote_padre and not lote_padre.tiene_relevado_pendiente:
            lote_padre.estado = EstadoLote.COMPLETADO.value
            lote_padre.fecha_fin_proceso = datetime.utcnow()

        db.commit()

        # Log
        log_service = LogService()
        log_service.registrar(
            db=db,
            usuario_id=usuario_id,
            accion="generar_remito_complementario",
            modulo="remitos",
            descripcion=f"Remito complementario {numero} generado. Total: ${total}",
            entidad_tipo="remito",
            entidad_id=remito.id
        )

        return GenerarRemitoResponse(
            remito_id=remito.id,
            remito_numero=remito.numero,
            tipo=remito.tipo,
            total=remito.total,
            movimiento_cc_id=movimiento_cc.id,
            lote_estado=lote_relevado.estado,
            mensaje=(
                f"Remito complementario {numero} generado. Descontado "
                f"${consumido_adelanto:,.2f} de adelantos "
                f"(resta ${saldo_restante_adelantos:,.2f})"
                if consumido_adelanto > 0
                else f"Remito complementario {numero} generado"
            ),
            monto_consumido_adelanto=consumido_adelanto,
            saldo_adelantos_restante=saldo_restante_adelantos,
        )

    @staticmethod
    def marcar_entregado(
        db: Session,
        remito_id: UUID,
        notas_entrega: Optional[str],
        usuario_id: UUID
    ) -> Remito:
        """Marca un remito como entregado."""
        remito = RemitoService.get_by_id(db, remito_id)
        if not remito:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Remito no encontrado"
            )

        if remito.estado not in [EstadoRemito.EMITIDO.value]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"No se puede entregar un remito en estado {remito.estado}"
            )

        remito.estado = EstadoRemito.ENTREGADO.value
        remito.fecha_entrega = datetime.utcnow()
        remito.entregado_por_id = usuario_id
        if notas_entrega:
            remito.notas_entrega = notas_entrega

        db.commit()
        db.refresh(remito)

        # Log
        log_service = LogService()
        log_service.registrar(
            db=db,
            usuario_id=usuario_id,
            accion="entregar_remito",
            modulo="remitos",
            descripcion=f"Remito {remito.numero} entregado",
            entidad_tipo="remito",
            entidad_id=remito.id
        )

        return remito

    @staticmethod
    def anular(
        db: Session,
        remito_id: UUID,
        motivo: str,
        usuario_id: UUID
    ) -> Remito:
        """Anula un remito."""
        remito = RemitoService.get_by_id(db, remito_id)
        if not remito:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Remito no encontrado"
            )

        if remito.estado == EstadoRemito.ANULADO.value:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El remito ya está anulado"
            )

        # Si tiene movimiento de CC, crear movimiento de reversión
        if remito.movimiento_cc_id:
            cliente = remito.cliente
            saldo_anterior = cliente.saldo_cuenta_corriente
            saldo_posterior = saldo_anterior - remito.total

            movimiento_reversion = MovimientoCuentaCorriente(
                cliente_id=cliente.id,
                tipo=TipoMovimientoCC.AJUSTE.value,
                concepto=f"Anulación remito {remito.numero}",
                monto=-remito.total,  # Negativo para revertir
                saldo_anterior=saldo_anterior,
                saldo_posterior=saldo_posterior,
                fecha_movimiento=date.today(),
                registrado_por_id=usuario_id,
                notas=f"Anulación: {motivo}"
            )
            db.add(movimiento_reversion)

            cliente.saldo_cuenta_corriente = saldo_posterior

        remito.estado = EstadoRemito.ANULADO.value
        remito.fecha_anulacion = datetime.utcnow()
        remito.motivo_anulacion = motivo
        remito.anulado_por_id = usuario_id

        db.commit()
        db.refresh(remito)

        # Log
        log_service = LogService()
        log_service.registrar(
            db=db,
            usuario_id=usuario_id,
            accion="anular_remito",
            modulo="remitos",
            descripcion=f"Remito {remito.numero} anulado. Motivo: {motivo}",
            entidad_tipo="remito",
            entidad_id=remito.id
        )

        return remito

    @staticmethod
    def eliminar(
        db: Session,
        remito_id: UUID,
        motivo: Optional[str],
        usuario_id: UUID,
    ) -> dict:
        """
        Elimina un remito (soft delete) y revierte su impacto en cuenta corriente:
        marca activo=False en el remito y en su MovimientoCuentaCorriente asociado,
        recalcula saldos posteriores del cliente y deja registro en LogActividad
        con snapshot completo para poder consultarlo en la solapa "Eliminados".
        """
        remito = db.query(Remito).filter(Remito.id == remito_id).first()
        if not remito:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Remito no encontrado",
            )
        if not remito.activo:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El remito ya está eliminado",
            )

        cliente = remito.cliente

        # Snapshot completo para el log (usado por la solapa Eliminados)
        detalles_snapshot = [
            {
                "producto_id": str(d.producto_id) if d.producto_id else None,
                "producto_nombre": d.producto.nombre if d.producto else None,
                "cantidad": d.cantidad,
                "precio_unitario": d.precio_unitario,
                "subtotal": d.subtotal,
            }
            for d in remito.detalles
        ]
        snapshot = {
            "remito_id": remito.id,
            "numero": remito.numero,
            "tipo": remito.tipo,
            "estado": remito.estado,
            "cliente_id": cliente.id if cliente else None,
            "cliente_nombre": cliente.razon_social if cliente else None,
            "lote_id": remito.lote_id,
            "fecha_emision": remito.fecha_emision,
            "subtotal": remito.subtotal,
            "descuento": remito.descuento,
            "total": remito.total,
            "movimiento_cc_id": remito.movimiento_cc_id,
            "detalles": detalles_snapshot,
            "motivo": motivo,
        }

        # Soft delete del remito
        remito.activo = False

        # Reversión del movimiento CC (si existe y está activo)
        movimiento = None
        if remito.movimiento_cc_id:
            movimiento = db.query(MovimientoCuentaCorriente).filter(
                MovimientoCuentaCorriente.id == remito.movimiento_cc_id
            ).first()

        if movimiento and movimiento.activo:
            saldo_base = Decimal(movimiento.saldo_anterior)

            # Recalcular saldos de movimientos posteriores activos
            posteriores = (
                db.query(MovimientoCuentaCorriente)
                .filter(
                    MovimientoCuentaCorriente.cliente_id == cliente.id,
                    MovimientoCuentaCorriente.created_at > movimiento.created_at,
                    MovimientoCuentaCorriente.activo == True,
                )
                .order_by(MovimientoCuentaCorriente.created_at.asc())
                .all()
            )

            saldo_running = saldo_base
            for mov_post in posteriores:
                delta = Decimal(mov_post.saldo_posterior) - Decimal(mov_post.saldo_anterior)
                mov_post.saldo_anterior = saldo_running
                mov_post.saldo_posterior = saldo_running + delta
                saldo_running = mov_post.saldo_posterior

            cliente.saldo_cuenta_corriente = saldo_running
            movimiento.activo = False

        db.commit()

        LogService().registrar(
            db=db,
            usuario_id=usuario_id,
            accion="eliminar",
            modulo="remitos",
            entidad_tipo="remito",
            entidad_id=remito.id,
            datos_anteriores=snapshot,
            descripcion=f"Eliminación de remito {remito.numero}"
            + (f" — Motivo: {motivo}" if motivo else ""),
        )

        return {
            "remito_id": str(remito.id),
            "numero": remito.numero,
            "saldo_posterior_cliente": (
                float(cliente.saldo_cuenta_corriente) if cliente else None
            ),
        }

    @staticmethod
    def get_remitos_cliente(
        db: Session,
        cliente_id: UUID,
        skip: int = 0,
        limit: int = 50
    ) -> List[Remito]:
        """Obtiene remitos de un cliente."""
        return RemitoService.get_all(
            db, cliente_id=cliente_id, skip=skip, limit=limit
        )

    @staticmethod
    def get_remitos_lote(db: Session, lote_id: UUID) -> List[Remito]:
        """Obtiene remitos de un lote."""
        return db.query(Remito).filter(
            Remito.lote_id == lote_id,
            Remito.activo == True
        ).order_by(Remito.created_at.desc()).all()
