"""
Servicio de Producción (Lotes, Etapas, Kanban).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import and_, func, or_, text
from sqlalchemy.orm import Session, joinedload

from app.core.timezone import today_ar
from app.models.etapa_produccion import EtapaProduccion
from app.models.maquina import Maquina
from app.models.lote_produccion import (
    LoteProduccion,
    LoteEtapa,
    LoteEtapaMaquina,
    ConsumoInsumoLote,
    EstadoLote,
    PrioridadLote,
)
from app.models.canasto import Canasto, LoteCanasto
from app.models.orden_produccion import (
    OrdenProduccion,
    AsignacionEmpleadoOP,
    IncidenciaProduccion,
    EstadoOrdenProduccion,
)
from app.models.insumo import Insumo
from app.models.movimiento_stock import TipoMovimiento, OrigenMovimiento
from app.schemas.etapa_produccion import EtapaProduccionCreate, EtapaProduccionUpdate
from app.schemas.maquina import MaquinaCreate, MaquinaUpdate
from app.schemas.lote_produccion import (
    LoteProduccionCreate,
    LoteProduccionUpdate,
    LoteProduccionList,
    LoteEtapaUpdate,
    ConsumoInsumoLoteCreate,
    IniciarEtapaRequest,
    FinalizarEtapaRequest,
    MoverLoteRequest,
    KanbanBoard,
    KanbanColumna,
    KanbanLote,
    KanbanCanasto,
    KanbanEtapaResumen,
    LoteTrabado,
    DividirLoteRequest,
    DividirLoteResponse,
    EtapaBifurcacionInfo,
)
from app.services.log_service import log_service
from app.services.stock_service import StockService
from app.models.usuario import Usuario


class ProduccionService:
    """Servicio para gestión de producción."""

    def __init__(self, db: Session):
        self.db = db
        self.log_service = log_service

    # ==================== VALIDACIÓN DE PIN ====================

    def validar_pin_operario(
        self,
        operario_id: UUID,
        pin: str,
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Valida el PIN de un operario.

        Returns:
            Tuple[valido, operario_nombre, mensaje_error]
        """
        usuario = self.db.query(Usuario).filter(Usuario.id == operario_id).first()

        if not usuario:
            return (False, None, "Operario no encontrado")

        if not usuario.activo:
            return (False, None, "Usuario inactivo")

        if not usuario.pin:
            return (False, usuario.nombre_completo, "El operario no tiene PIN configurado")

        if usuario.pin != pin:
            return (False, usuario.nombre_completo, "PIN incorrecto")

        return (True, usuario.nombre_completo, None)

    def _validar_pin_si_requerido(
        self,
        operario_id: Optional[UUID],
        pin: Optional[str],
    ) -> Tuple[bool, Optional[str]]:
        """
        Valida el PIN si se proporcionaron los datos.
        Retorna (valido, mensaje_error)
        """
        if operario_id and pin:
            valido, nombre, error = self.validar_pin_operario(operario_id, pin)
            if not valido:
                return (False, error)
        return (True, None)

    def identificar_operario_por_pin(
        self,
        pin: str,
    ) -> Tuple[bool, Optional[UUID], Optional[str], Optional[str]]:
        """
        Identifica un operario a partir de su PIN, sin necesidad de seleccionarlo antes.

        Returns:
            Tuple[valido, operario_id, operario_nombre, mensaje_error]
        """
        roles_operativos = ["operador", "jefe_produccion", "administrador", "superadmin"]
        candidatos = (
            self.db.query(Usuario)
            .filter(
                Usuario.activo == True,
                Usuario.pin == pin,
                Usuario.rol.in_(roles_operativos),
            )
            .all()
        )

        if len(candidatos) == 0:
            return (False, None, None, "PIN no reconocido")

        if len(candidatos) > 1:
            # PIN duplicado: no se puede identificar unívocamente.
            # Why: el modelo permite PINs repetidos, así que hay que avisar al admin
            # en lugar de aceptar cualquiera de los usuarios.
            return (False, None, None, "PIN duplicado, contactá al administrador")

        usuario = candidatos[0]
        return (True, usuario.id, usuario.nombre_completo, None)

    def get_operarios_con_pin(self) -> List[dict]:
        """Obtiene lista de operarios que tienen PIN configurado."""
        usuarios = (
            self.db.query(Usuario)
            .filter(
                Usuario.activo == True,
                Usuario.pin.isnot(None),
                Usuario.rol.in_(["operador", "jefe_produccion", "administrador", "superadmin"])
            )
            .all()
        )

        return [
            {
                "id": str(u.id),
                "nombre": u.nombre_completo,
                "rol": u.rol,
            }
            for u in usuarios
        ]

    # ==================== ETAPAS ====================

    def get_etapas(
        self,
        solo_activas: bool = True,
    ) -> List[EtapaProduccion]:
        """Obtiene lista de etapas ordenadas."""
        query = self.db.query(EtapaProduccion)

        if solo_activas:
            query = query.filter(EtapaProduccion.activo == True)

        return query.order_by(EtapaProduccion.orden).all()

    def get_etapa(self, etapa_id: UUID) -> Optional[EtapaProduccion]:
        """Obtiene una etapa por ID."""
        return self.db.query(EtapaProduccion).filter(EtapaProduccion.id == etapa_id).first()

    def create_etapa(self, data: EtapaProduccionCreate, usuario_id: UUID) -> EtapaProduccion:
        """Crea una nueva etapa."""
        etapa = EtapaProduccion(**data.model_dump())
        self.db.add(etapa)
        self.db.commit()
        self.db.refresh(etapa)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="EtapaProduccion",
            entidad_id=etapa.id,
            datos_nuevos=data.model_dump(),
        )

        return etapa

    def update_etapa(
        self,
        etapa_id: UUID,
        data: EtapaProduccionUpdate,
        usuario_id: UUID,
    ) -> Optional[EtapaProduccion]:
        """Actualiza una etapa."""
        etapa = self.get_etapa(etapa_id)
        if not etapa:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(etapa, field, value)

        self.db.commit()
        self.db.refresh(etapa)

        return etapa

    # ==================== MÁQUINAS ====================

    def get_maquinas(
        self,
        tipo: Optional[str] = None,
        estado: Optional[str] = None,
        solo_activas: bool = True,
    ) -> List[Maquina]:
        """Obtiene lista de máquinas."""
        query = self.db.query(Maquina)

        if solo_activas:
            query = query.filter(Maquina.activo == True)

        if tipo:
            query = query.filter(Maquina.tipo == tipo)

        if estado:
            query = query.filter(Maquina.estado == estado)

        return query.order_by(Maquina.codigo).all()

    def get_maquina(self, maquina_id: UUID) -> Optional[Maquina]:
        """Obtiene una máquina por ID."""
        return self.db.query(Maquina).filter(Maquina.id == maquina_id).first()

    def create_maquina(self, data: MaquinaCreate, usuario_id: UUID) -> Maquina:
        """Crea una nueva máquina."""
        maquina = Maquina(**data.model_dump())
        self.db.add(maquina)
        self.db.commit()
        self.db.refresh(maquina)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="Maquina",
            entidad_id=maquina.id,
            datos_nuevos=data.model_dump(),
        )

        return maquina

    def update_maquina(
        self,
        maquina_id: UUID,
        data: MaquinaUpdate,
        usuario_id: UUID,
    ) -> Optional[Maquina]:
        """Actualiza una máquina."""
        maquina = self.get_maquina(maquina_id)
        if not maquina:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(maquina, field, value)

        self.db.commit()
        self.db.refresh(maquina)

        return maquina

    def cambiar_estado_maquina(
        self,
        maquina_id: UUID,
        estado: str,
        usuario_id: UUID,
    ) -> Optional[Maquina]:
        """Cambia el estado de una máquina."""
        maquina = self.get_maquina(maquina_id)
        if not maquina:
            return None

        maquina.estado = estado
        self.db.commit()
        self.db.refresh(maquina)

        return maquina

    def _intermedia_en_uso_query(self):
        """LoteEtapaMaquina activas en una etapa en proceso de un lote activo."""
        return (
            self.db.query(LoteEtapaMaquina.maquina_id)
            .join(LoteEtapa, LoteEtapaMaquina.lote_etapa_id == LoteEtapa.id)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .filter(
                LoteEtapaMaquina.fecha_liberacion.is_(None),
                LoteEtapa.estado == "en_proceso",
                LoteProduccion.activo == True,
                LoteProduccion.estado.notin_((
                    EstadoLote.COMPLETADO.value,
                    EstadoLote.CANCELADO.value,
                )),
            )
        )

    def _legacy_en_uso_query(self):
        """LoteEtapa con maquina_id legacy en etapa en proceso de un lote activo."""
        return (
            self.db.query(LoteEtapa.maquina_id)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .filter(
                LoteEtapa.maquina_id.isnot(None),
                LoteEtapa.estado == "en_proceso",
                LoteProduccion.activo == True,
                LoteProduccion.estado.notin_((
                    EstadoLote.COMPLETADO.value,
                    EstadoLote.CANCELADO.value,
                )),
            )
        )

    def is_maquina_disponible(self, maquina_id: UUID) -> bool:
        """Verifica si una máquina está disponible para asignación."""
        maquina = self.get_maquina(maquina_id)
        if not maquina or not maquina.activo:
            return False
        if maquina.estado in ("mantenimiento", "fuera_servicio"):
            return False

        en_uso = (
            self._intermedia_en_uso_query()
            .filter(LoteEtapaMaquina.maquina_id == maquina_id)
            .first()
        )
        if en_uso:
            return False

        en_uso_legacy = (
            self._legacy_en_uso_query()
            .filter(LoteEtapa.maquina_id == maquina_id)
            .first()
        )
        return en_uso_legacy is None

    def get_maquinas_disponibles(self, tipo: Optional[str] = None) -> List[Maquina]:
        """
        Máquinas asignables ahora.

        Se basa en LoteEtapaMaquina (tabla de asignaciones) como fuente de
        verdad, no en el flag Maquina.estado, para evitar que máquinas
        queden "fantasma" en uso si una etapa anterior no liberó bien.

        Adicional: ignora asignaciones cuyo lote ya está completado o
        cancelado (puede quedar la etapa "en_proceso" si se cerró por
        otra ruta).
        """
        # Subqueries correlativas (SQLAlchemy las convierte en NOT IN (SELECT...))
        query = self.db.query(Maquina).filter(
            Maquina.activo == True,
            Maquina.estado.notin_(("mantenimiento", "fuera_servicio")),
            ~Maquina.id.in_(self._intermedia_en_uso_query().subquery().select()),
            ~Maquina.id.in_(self._legacy_en_uso_query().subquery().select()),
        )

        if tipo:
            # Case-insensitive y tolera variantes ("Secadora", "secadora",
            # "SEC", etc.). Si la BD tiene tipos con mayúsculas o algun
            # typo no rompe el flujo.
            from sqlalchemy import func
            query = query.filter(func.lower(Maquina.tipo) == tipo.lower())

        return query.order_by(Maquina.codigo).all()

    def get_diagnostico_maquina(self, maquina_id: UUID) -> dict:
        """
        Devuelve por qué una máquina aparece como ocupada (o disponible).
        Útil para diagnosticar "lavadoras fantasma".
        """
        maquina = self.get_maquina(maquina_id)
        if not maquina:
            return {"error": "Máquina no encontrada"}

        intermedias = (
            self.db.query(LoteEtapaMaquina, LoteEtapa, LoteProduccion)
            .join(LoteEtapa, LoteEtapaMaquina.lote_etapa_id == LoteEtapa.id)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .filter(
                LoteEtapaMaquina.maquina_id == maquina_id,
                LoteEtapaMaquina.fecha_liberacion.is_(None),
            )
            .all()
        )
        legacy = (
            self.db.query(LoteEtapa, LoteProduccion)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .filter(
                LoteEtapa.maquina_id == maquina_id,
                LoteEtapa.estado == "en_proceso",
            )
            .all()
        )

        return {
            "maquina": {
                "id": str(maquina.id),
                "codigo": maquina.codigo,
                "nombre": maquina.nombre,
                "estado_flag": maquina.estado,
                "activo": maquina.activo,
            },
            "disponible_real": self.is_maquina_disponible(maquina_id),
            "asignaciones_intermedia": [
                {
                    "lote_numero": lp.numero,
                    "lote_estado": lp.estado,
                    "lote_activo": lp.activo,
                    "etapa_estado": le.estado,
                    "fecha_asignacion": lem.fecha_asignacion.isoformat() if lem.fecha_asignacion else None,
                    "lote_etapa_maquina_id": str(lem.id),
                }
                for lem, le, lp in intermedias
            ],
            "asignaciones_legacy": [
                {
                    "lote_numero": lp.numero,
                    "lote_estado": lp.estado,
                    "etapa_estado": le.estado,
                    "lote_etapa_id": str(le.id),
                }
                for le, lp in legacy
            ],
        }

    def liberar_maquina_forzado(self, maquina_id: UUID, usuario_id: UUID) -> dict:
        """
        Libera una máquina cerrando todas sus asignaciones activas y
        seteando estado=disponible. Para limpiar máquinas "fantasma" que
        quedaron pegadas tras un bug previo. Solo para superadmin.
        """
        maquina = self.get_maquina(maquina_id)
        if not maquina:
            raise ValueError("Máquina no encontrada")

        intermedias = (
            self.db.query(LoteEtapaMaquina)
            .filter(
                LoteEtapaMaquina.maquina_id == maquina_id,
                LoteEtapaMaquina.fecha_liberacion.is_(None),
            )
            .all()
        )
        cerradas = 0
        for lem in intermedias:
            lem.fecha_liberacion = datetime.utcnow()
            cerradas += 1

        # Limpiar LoteEtapa.maquina_id legacy en etapas ya completadas
        # (no tocar etapas en_proceso por seguridad).
        legacy_completadas = (
            self.db.query(LoteEtapa)
            .filter(
                LoteEtapa.maquina_id == maquina_id,
                LoteEtapa.estado.in_(("completado", "omitida")),
            )
            .all()
        )
        for le in legacy_completadas:
            le.maquina_id = None

        maquina.estado = "disponible"
        self.db.commit()

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="liberar_maquina_forzado",
            modulo="produccion",
            entidad_tipo="Maquina",
            entidad_id=maquina_id,
            descripcion=f"Liberación forzada de {maquina.codigo}",
            datos_nuevos={
                "asignaciones_cerradas": cerradas,
                "legacy_limpiadas": len(legacy_completadas),
            },
        )

        return {
            "ok": True,
            "maquina_codigo": maquina.codigo,
            "asignaciones_cerradas": cerradas,
            "legacy_limpiadas": len(legacy_completadas),
        }

    def get_lote_usando_maquina(self, maquina_id: UUID) -> Optional[dict]:
        """Obtiene el lote que está usando una máquina (busca en tabla intermedia y campo legacy)."""
        # Primero buscar en la tabla intermedia (nuevo sistema)
        lote_etapa_maquina = (
            self.db.query(LoteEtapaMaquina)
            .join(LoteEtapa, LoteEtapaMaquina.lote_etapa_id == LoteEtapa.id)
            .filter(
                LoteEtapaMaquina.maquina_id == maquina_id,
                LoteEtapaMaquina.fecha_liberacion.is_(None),
                LoteEtapa.estado == "en_proceso",
            )
            .first()
        )

        if lote_etapa_maquina:
            lote_etapa = self.db.query(LoteEtapa).filter(LoteEtapa.id == lote_etapa_maquina.lote_etapa_id).first()
            if lote_etapa:
                lote = self.get_lote(lote_etapa.lote_id)
                if lote:
                    return {
                        "lote_id": str(lote.id),
                        "lote_numero": lote.numero,
                        "etapa_id": str(lote_etapa.etapa_id),
                        "fecha_inicio": lote_etapa.fecha_inicio.isoformat() if lote_etapa.fecha_inicio else None,
                    }

        # Fallback: buscar en campo legacy maquina_id (compatibilidad)
        lote_etapa = (
            self.db.query(LoteEtapa)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .filter(
                LoteEtapa.maquina_id == maquina_id,
                LoteEtapa.estado == "en_proceso",
            )
            .first()
        )

        if not lote_etapa:
            return None

        lote = self.get_lote(lote_etapa.lote_id)
        if not lote:
            return None

        return {
            "lote_id": str(lote.id),
            "lote_numero": lote.numero,
            "etapa_id": str(lote_etapa.etapa_id),
            "fecha_inicio": lote_etapa.fecha_inicio.isoformat() if lote_etapa.fecha_inicio else None,
        }

    # ==================== LOTES ====================

    def get_lotes(
        self,
        skip: int = 0,
        limit: int = 50,
        estado: Optional[EstadoLote] = None,
        etapa_id: Optional[UUID] = None,
        cliente_id: Optional[UUID] = None,
        prioridad: Optional[PrioridadLote] = None,
        fecha_desde: Optional[date] = None,
        fecha_hasta: Optional[date] = None,
        solo_atrasados: bool = False,
    ) -> Tuple[List[LoteProduccion], int]:
        """Obtiene lista de lotes con filtros."""
        query = self.db.query(LoteProduccion).options(
            joinedload(LoteProduccion.cliente),
            joinedload(LoteProduccion.etapa_actual),
            joinedload(LoteProduccion.creado_por),
        )

        query = query.filter(LoteProduccion.activo == True)
        query = query.filter(LoteProduccion.archivado_at.is_(None))

        if estado:
            query = query.filter(LoteProduccion.estado == estado.value)

        if etapa_id:
            query = query.filter(LoteProduccion.etapa_actual_id == etapa_id)

        if cliente_id:
            query = query.filter(LoteProduccion.cliente_id == cliente_id)

        if prioridad:
            query = query.filter(LoteProduccion.prioridad == prioridad.value)

        if fecha_desde:
            query = query.filter(func.date(LoteProduccion.fecha_ingreso) >= fecha_desde)

        if fecha_hasta:
            query = query.filter(func.date(LoteProduccion.fecha_ingreso) <= fecha_hasta)

        if solo_atrasados:
            query = query.filter(
                and_(
                    LoteProduccion.fecha_compromiso != None,
                    LoteProduccion.fecha_compromiso < datetime.utcnow(),
                    LoteProduccion.estado != EstadoLote.COMPLETADO.value,
                )
            )

        total = query.count()
        lotes = (
            query.order_by(
                LoteProduccion.prioridad.desc(),
                LoteProduccion.fecha_ingreso,
            )
            .offset(skip)
            .limit(limit)
            .all()
        )

        return lotes, total

    def get_lote(self, lote_id: UUID) -> Optional[LoteProduccion]:
        """Obtiene un lote por ID con todas sus relaciones."""
        return (
            self.db.query(LoteProduccion)
            .options(
                joinedload(LoteProduccion.cliente),
                joinedload(LoteProduccion.pedido),
                joinedload(LoteProduccion.etapa_actual),
                joinedload(LoteProduccion.creado_por),
                joinedload(LoteProduccion.etapas).joinedload(LoteEtapa.etapa),
                joinedload(LoteProduccion.etapas).joinedload(LoteEtapa.responsable),
                joinedload(LoteProduccion.etapas).joinedload(LoteEtapa.maquina),
            )
            .filter(LoteProduccion.id == lote_id)
            .first()
        )

    def get_lotes_archivados(
        self,
        skip: int = 0,
        limit: int = 50,
        cliente_id: Optional[UUID] = None,
        etapa_id: Optional[UUID] = None,
        fecha_desde: Optional[date] = None,
        fecha_hasta: Optional[date] = None,
    ) -> Tuple[List[LoteProduccion], int]:
        """Lista lotes archivados (archivado_at != NULL)."""
        query = self.db.query(LoteProduccion).options(
            joinedload(LoteProduccion.cliente),
            joinedload(LoteProduccion.etapa_actual),
        ).filter(
            LoteProduccion.archivado_at.isnot(None),
            LoteProduccion.activo == True,
        )

        if cliente_id:
            query = query.filter(LoteProduccion.cliente_id == cliente_id)
        if etapa_id:
            query = query.filter(LoteProduccion.etapa_actual_id == etapa_id)
        if fecha_desde:
            query = query.filter(func.date(LoteProduccion.archivado_at) >= fecha_desde)
        if fecha_hasta:
            query = query.filter(func.date(LoteProduccion.archivado_at) <= fecha_hasta)

        total = query.count()
        lotes = (
            query.order_by(LoteProduccion.archivado_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return lotes, total

    def desarchivar_lote(self, lote_id: UUID) -> Optional[LoteProduccion]:
        """Quita el flag archivado para que el lote vuelva al Kanban."""
        lote = self.db.query(LoteProduccion).filter(LoteProduccion.id == lote_id).first()
        if not lote:
            return None
        lote.archivado_at = None
        lote.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(lote)
        return lote

    def purgar_lotes_archivados(
        self,
        dias_minimos: int = 30,
        dry_run: bool = False,
        max_lotes: Optional[int] = None,
        usuario_id: Optional[UUID] = None,
    ) -> Dict[str, Any]:
        """
        Borra físicamente lotes archivados de más de `dias_minimos` días que
        no tengan remitos asociados. Los lotes con remito quedan protegidos.

        Cascada manual:
          lotes_etapas_maquinas (vía CASCADE de lotes_etapas)
          lotes_etapas, lotes_canastos, consumos_insumo_lote,
          analisis_costos_lotes, incidencias_produccion, detalles_liquidacion
          → finalmente lotes_produccion.

        dry_run=True: solo lista los lotes que se borrarían, sin tocar nada.
        """
        from app.models.remito import Remito
        from app.models.canasto import LoteCanasto
        from app.models.log_actividad import LogActividad

        umbral = datetime.utcnow() - timedelta(days=dias_minimos)

        query = (
            self.db.query(LoteProduccion)
            .filter(
                LoteProduccion.archivado_at.isnot(None),
                LoteProduccion.archivado_at < umbral,
            )
            .order_by(LoteProduccion.archivado_at)
        )
        if max_lotes:
            query = query.limit(max_lotes)

        candidatos = query.all()

        # Filtrar los que tienen remito (protegidos)
        ids_candidatos = [l.id for l in candidatos]
        ids_con_remito: set = set()
        if ids_candidatos:
            rows = (
                self.db.query(Remito.lote_id)
                .filter(Remito.lote_id.in_(ids_candidatos))
                .all()
            )
            ids_con_remito = {r[0] for r in rows}

        a_borrar = [l for l in candidatos if l.id not in ids_con_remito]
        protegidos = [l for l in candidatos if l.id in ids_con_remito]

        resultado: Dict[str, Any] = {
            "dry_run": dry_run,
            "dias_minimos": dias_minimos,
            "umbral": umbral.isoformat(),
            "lotes_borrados": 0,
            "lotes_protegidos_por_remito": len(protegidos),
            "numeros_borrados": [l.numero for l in a_borrar],
            "numeros_protegidos": [l.numero for l in protegidos],
        }

        if dry_run or not a_borrar:
            return resultado

        ids_borrar = [l.id for l in a_borrar]

        # Cascada manual: borrar dependencias primero. lotes_etapas_maquinas
        # se borra solo por ondelete=CASCADE de la FK a lotes_etapas.
        for table_name in [
            "lotes_etapas",
            "lotes_canastos",
            "consumos_insumo_lote",
            "analisis_costos_lotes",
            "incidencias_produccion",
            "detalles_liquidacion",
        ]:
            self.db.execute(
                text(f"DELETE FROM {table_name} WHERE lote_id = ANY(:ids)"),
                {"ids": ids_borrar},
            )

        # Limpiar self-reference (lote_padre_id) en lotes que apunten a estos
        self.db.execute(
            text(
                "UPDATE lotes_produccion SET lote_padre_id = NULL "
                "WHERE lote_padre_id = ANY(:ids)"
            ),
            {"ids": ids_borrar},
        )

        # Borrar los lotes
        self.db.execute(
            text("DELETE FROM lotes_produccion WHERE id = ANY(:ids)"),
            {"ids": ids_borrar},
        )

        # Auditoría
        if usuario_id:
            self.db.add(
                LogActividad(
                    usuario_id=usuario_id,
                    accion="eliminar",
                    modulo="produccion",
                    entidad_tipo="lote_produccion",
                    descripcion=(
                        f"Purga automática de {len(a_borrar)} lotes archivados "
                        f"con más de {dias_minimos} días."
                    ),
                    datos_anteriores={"numeros": resultado["numeros_borrados"]},
                )
            )

        self.db.commit()
        resultado["lotes_borrados"] = len(a_borrar)
        return resultado

    def get_lote_by_numero(self, numero: str) -> Optional[LoteProduccion]:
        """Obtiene un lote por número."""
        return self.db.query(LoteProduccion).filter(LoteProduccion.numero == numero).first()

    def create_lote(self, data: LoteProduccionCreate, usuario_id: UUID) -> LoteProduccion:
        """Crea un nuevo lote de producción."""
        # Generar número de lote
        numero = self._generar_numero_lote()

        # Obtener etapa inicial
        etapa_inicial = (
            self.db.query(EtapaProduccion)
            .filter(EtapaProduccion.es_inicial == True, EtapaProduccion.activo == True)
            .first()
        )

        lote = LoteProduccion(
            numero=numero,
            cliente_id=data.cliente_id,
            pedido_id=data.pedido_id,
            tipo_servicio=data.tipo_servicio.value,
            estado=EstadoLote.PENDIENTE.value,
            prioridad=data.prioridad.value,
            etapa_actual_id=etapa_inicial.id if etapa_inicial else None,
            peso_entrada_kg=data.peso_entrada_kg,
            cantidad_prendas=data.cantidad_prendas,
            fecha_compromiso=data.fecha_compromiso,
            creado_por_id=usuario_id,
            descripcion=data.descripcion,
            notas_internas=data.notas_internas,
            notas_cliente=data.notas_cliente,
            tiene_manchas=data.tiene_manchas,
            tiene_roturas=data.tiene_roturas,
        )

        self.db.add(lote)
        self.db.flush()

        # Crear registros de etapas
        etapas = self.get_etapas(solo_activas=True)
        for i, etapa in enumerate(etapas):
            lote_etapa = LoteEtapa(
                lote_id=lote.id,
                etapa_id=etapa.id,
                orden=i,
                estado="pendiente",
            )
            self.db.add(lote_etapa)

        self.db.commit()
        self.db.refresh(lote)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote.id,
            datos_nuevos={"numero": numero},
        )

        return lote

    def update_lote(
        self,
        lote_id: UUID,
        data: LoteProduccionUpdate,
        usuario_id: UUID,
    ) -> Optional[LoteProduccion]:
        """Actualiza un lote."""
        lote = self.get_lote(lote_id)
        if not lote:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            if hasattr(value, 'value'):  # Es un Enum
                setattr(lote, field, value.value)
            else:
                setattr(lote, field, value)

        self.db.commit()
        self.db.refresh(lote)

        return lote

    def _liberar_maquinas_lote(self, lote_id: UUID) -> int:
        """Libera todas las máquinas asignadas al lote (sin tocar estado etapa).

        Usado cuando un lote se archiva o se termina abruptamente: cerramos
        las asignaciones vigentes en ``lotes_etapas_maquinas`` y limpiamos
        ``LoteEtapa.maquina_id`` de las etapas en_proceso para que esas
        máquinas vuelvan al pool de disponibles. Si no se hace, quedan
        "fantasma" y el dropdown de "Iniciar etapa" las esconde.
        """
        now = datetime.utcnow()
        liberadas = 0

        # Intermedia (nueva): fecha_liberacion = now
        intermedias = (
            self.db.query(LoteEtapaMaquina)
            .join(LoteEtapa, LoteEtapa.id == LoteEtapaMaquina.lote_etapa_id)
            .filter(
                LoteEtapa.lote_id == lote_id,
                LoteEtapaMaquina.fecha_liberacion.is_(None),
            )
            .all()
        )
        for lem in intermedias:
            lem.fecha_liberacion = now
            liberadas += 1

        # Legacy (LoteEtapa.maquina_id): solo etapas en_proceso.
        # Las etapas completadas conservan su maquina_id como histórico.
        legacy_en_proceso = (
            self.db.query(LoteEtapa)
            .filter(
                LoteEtapa.lote_id == lote_id,
                LoteEtapa.maquina_id.isnot(None),
                LoteEtapa.estado == "en_proceso",
            )
            .all()
        )
        for le in legacy_en_proceso:
            le.maquina_id = None
            liberadas += 1

        return liberadas

    def delete_lote(self, lote_id: UUID, usuario_id: UUID) -> bool:
        """Archiva un lote (oculto del Kanban pero sigue contando en stats).

        Antes esto hacía ``activo=False`` lo cual sacaba al lote de todas
        las queries de kg lavados / reportes. Ahora archiva igual que
        ``archivar_lote``: lo oculta del Kanban pero el lote sigue siendo
        ``activo=True`` y por lo tanto suma en los totales operativos.

        Además libera todas las máquinas que el lote tuviera asignadas.
        Sin esto, archivar un lote en medio de una etapa deja a la máquina
        "pegada" y no aparece en el dropdown de iniciar etapa (bug reportado
        en producción 2026-12-01).

        Si alguien quiere borrar FÍSICAMENTE un lote archivado puede usar
        ``purgar_lotes_archivados`` desde Producción → Archivados.
        """
        lote = self.get_lote(lote_id)
        if not lote:
            return False

        ya_archivado = lote.archivado_at is not None
        maquinas_liberadas = 0
        if not ya_archivado:
            lote.archivado_at = datetime.utcnow()
            maquinas_liberadas = self._liberar_maquinas_lote(lote_id)
            self.db.commit()

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="archivar",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote.id,
            datos_anteriores={"numero": lote.numero, "archivado_at": None},
            datos_nuevos={
                "archivado_at": lote.archivado_at.isoformat() if lote.archivado_at else None,
                "maquinas_liberadas": maquinas_liberadas,
            },
        )

        return True

    def revertir_ultima_accion(self, lote_id: UUID, usuario_id: UUID) -> dict:
        """
        Revierte la última acción de cambio de etapa hecha sobre un lote.

        Resuelve dos casos:
        1. Hay una etapa "en_proceso": se revierte el "iniciar". La etapa
           vuelve a "pendiente", se liberan máquinas y responsable.
        2. No hay etapa en proceso: se revierte el último "finalizar".
           La última etapa completada vuelve a "en_proceso", se reabre
           fecha_fin, el lote vuelve a esa etapa y, si estaba COMPLETADO,
           pasa a EN_PROCESO. Las máquinas que tenía se reintentan asignar
           (si siguen libres).
        """
        lote = self.get_lote(lote_id)
        if not lote:
            raise ValueError("Lote no encontrado")

        # Caso 1: etapa en proceso → deshacer el "iniciar".
        etapa_en_proceso = (
            self.db.query(LoteEtapa)
            .filter(
                LoteEtapa.lote_id == lote_id,
                LoteEtapa.estado == "en_proceso",
            )
            .first()
        )

        if etapa_en_proceso:
            etapa_obj = self.get_etapa(etapa_en_proceso.etapa_id)
            etapa_nombre = etapa_obj.nombre if etapa_obj else "etapa"

            # Liberar máquinas activas en esta etapa.
            maquinas_activas = (
                self.db.query(LoteEtapaMaquina)
                .filter(
                    LoteEtapaMaquina.lote_etapa_id == etapa_en_proceso.id,
                    LoteEtapaMaquina.fecha_liberacion.is_(None),
                )
                .all()
            )
            for lem in maquinas_activas:
                lem.fecha_liberacion = datetime.utcnow()
                m = self.get_maquina(lem.maquina_id)
                if m and m.estado == "en_uso":
                    m.estado = "disponible"

            # Compatibilidad: maquina_id legacy.
            if etapa_en_proceso.maquina_id and not maquinas_activas:
                m = self.get_maquina(etapa_en_proceso.maquina_id)
                if m and m.estado == "en_uso":
                    m.estado = "disponible"

            # Volver la etapa a pendiente.
            etapa_en_proceso.estado = "pendiente"
            etapa_en_proceso.fecha_inicio = None
            etapa_en_proceso.fecha_fin = None  # defensivo: si estaba sucia, limpiar
            etapa_en_proceso.responsable_id = None
            etapa_en_proceso.maquina_id = None

            # Si el lote estaba PENDIENTE → EN_PROCESO al iniciar la primera
            # etapa, lo volvemos a PENDIENTE si ya no quedan etapas en proceso
            # ni completadas con fecha_inicio.
            otras_arrancadas = (
                self.db.query(LoteEtapa)
                .filter(
                    LoteEtapa.lote_id == lote_id,
                    LoteEtapa.id != etapa_en_proceso.id,
                    LoteEtapa.fecha_inicio.isnot(None),
                )
                .first()
            )
            if not otras_arrancadas and lote.estado == EstadoLote.EN_PROCESO.value:
                lote.estado = EstadoLote.PENDIENTE.value
                lote.fecha_inicio_proceso = None

            self.db.commit()

            self.log_service.registrar(
                db=self.db,
                usuario_id=usuario_id,
                accion="revertir_accion",
                modulo="produccion",
                entidad_tipo="LoteProduccion",
                entidad_id=lote_id,
                descripcion=f"Revertido inicio de {etapa_nombre} en lote {lote.numero}",
                datos_nuevos={
                    "accion_revertida": "iniciar_etapa",
                    "etapa": etapa_nombre,
                    "etapa_id": str(etapa_en_proceso.etapa_id),
                },
            )

            return {
                "ok": True,
                "accion_revertida": "iniciar_etapa",
                "etapa": etapa_nombre,
                "mensaje": f"Se canceló el inicio de {etapa_nombre}",
            }

        # Caso 2: revertir el último "finalizar".
        ultima_completada = (
            self.db.query(LoteEtapa)
            .filter(
                LoteEtapa.lote_id == lote_id,
                LoteEtapa.estado == "completado",
                LoteEtapa.fecha_fin.isnot(None),
            )
            .order_by(LoteEtapa.fecha_fin.desc())
            .first()
        )

        if not ultima_completada:
            raise ValueError("No hay acciones que revertir en este lote")

        etapa_obj = self.get_etapa(ultima_completada.etapa_id)
        etapa_nombre = etapa_obj.nombre if etapa_obj else "etapa"

        # Reabrir la etapa.
        ultima_completada.estado = "en_proceso"
        ultima_completada.fecha_fin = None

        # Reactivar máquinas que tenía asignadas, sólo si siguen libres.
        maquinas_a_reactivar = (
            self.db.query(LoteEtapaMaquina)
            .filter(LoteEtapaMaquina.lote_etapa_id == ultima_completada.id)
            .all()
        )
        for lem in maquinas_a_reactivar:
            if lem.fecha_liberacion is None:
                continue  # ya estaba activa, raro pero ok
            if self.is_maquina_disponible(lem.maquina_id):
                lem.fecha_liberacion = None
                m = self.get_maquina(lem.maquina_id)
                if m:
                    m.estado = "en_uso"

        # El lote vuelve a esa etapa.
        lote.etapa_actual_id = etapa_obj.id if etapa_obj else ultima_completada.etapa_id

        # Si estaba COMPLETADO, volver a EN_PROCESO.
        if lote.estado == EstadoLote.COMPLETADO.value:
            lote.estado = EstadoLote.EN_PROCESO.value
            lote.fecha_fin_proceso = None
            lote.peso_salida_kg = None

        self.db.commit()

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="revertir_accion",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote_id,
            descripcion=f"Reabierta {etapa_nombre} en lote {lote.numero}",
            datos_nuevos={
                "accion_revertida": "finalizar_etapa",
                "etapa": etapa_nombre,
                "etapa_id": str(ultima_completada.etapa_id),
            },
        )

        return {
            "ok": True,
            "accion_revertida": "finalizar_etapa",
            "etapa": etapa_nombre,
            "mensaje": f"Se reabrió {etapa_nombre}",
        }

    def cambiar_estado_lote(
        self,
        lote_id: UUID,
        estado: EstadoLote,
        usuario_id: UUID,
        observaciones: Optional[str] = None,
    ) -> Optional[LoteProduccion]:
        """Cambia el estado de un lote."""
        lote = self.get_lote(lote_id)
        if not lote:
            return None

        estado_anterior = lote.estado
        lote.estado = estado.value

        if estado == EstadoLote.EN_PROCESO and not lote.fecha_inicio_proceso:
            lote.fecha_inicio_proceso = datetime.utcnow()

        if estado == EstadoLote.COMPLETADO:
            lote.fecha_fin_proceso = datetime.utcnow()

        if observaciones:
            lote.notas_internas = (lote.notas_internas or "") + f"\n[{datetime.utcnow()}] {observaciones}"

        self.db.commit()
        self.db.refresh(lote)

        # Cuando el lote pasa a COMPLETADO, sincronizar estado del pedido
        # (LISTO si todos los lotes del pedido están completados) y calcular
        # automáticamente el análisis de costos del lote.
        if estado == EstadoLote.COMPLETADO:
            self._calcular_costo_lote_auto(lote.id)
            if lote.pedido_id:
                self._sincronizar_estado_pedido_si_lotes_completos(lote.pedido_id)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="cambiar_estado",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote.id,
            datos_anteriores={"estado": estado_anterior},
            datos_nuevos={"estado": estado.value},
        )

        return lote

    def get_lotes_trabados(
        self,
        umbral_horas: float = 4.0,
        umbral_critico_horas: float = 24.0,
    ) -> List[LoteTrabado]:
        """
        Devuelve lotes que están reteniendo máquinas desde hace más de
        `umbral_horas`. Filtra por reservas activas en `LoteEtapaMaquina`
        — si la etapa no tiene máquinas asignadas, no entra, porque lo que
        preocupa es la retención de recursos compartidos.

        Pensado para el banner del panel de operarios: etapas de lavandería
        duran ~10-45 min, un lote con máquinas tomadas >4h casi siempre es
        un flujo roto (operario no finalizó, bug, etc.) y traba a otros.
        """
        ahora = datetime.utcnow()
        umbral = ahora - timedelta(hours=umbral_horas)

        # Filtra por reserva activa (LoteEtapaMaquina sin fecha_liberacion)
        # para no inundar al operario con etapas que no retienen recursos
        # (Finalizada, Recolección) aunque estén colgadas hace días.
        etapas_colgadas = (
            self.db.query(LoteEtapa, LoteProduccion, EtapaProduccion)
            .join(LoteProduccion, LoteEtapa.lote_id == LoteProduccion.id)
            .join(EtapaProduccion, LoteEtapa.etapa_id == EtapaProduccion.id)
            .filter(
                LoteEtapa.estado == "en_proceso",
                LoteEtapa.fecha_inicio.isnot(None),
                LoteEtapa.fecha_inicio < umbral,
                LoteProduccion.activo == True,
                LoteProduccion.estado.notin_((
                    EstadoLote.COMPLETADO.value,
                    EstadoLote.CANCELADO.value,
                )),
                LoteEtapa.id.in_(
                    self.db.query(LoteEtapaMaquina.lote_etapa_id)
                    .filter(LoteEtapaMaquina.fecha_liberacion.is_(None))
                    .subquery()
                    .select()
                ),
            )
            .order_by(LoteEtapa.fecha_inicio.asc())
            .all()
        )

        resultado: List[LoteTrabado] = []
        for lote_etapa, lote, etapa in etapas_colgadas:
            horas = (ahora - lote_etapa.fecha_inicio).total_seconds() / 3600
            maquinas_codigos = [
                m.codigo for m in (lote_etapa.maquinas_en_uso or []) if m and m.codigo
            ]
            severidad = "critico" if horas >= umbral_critico_horas else "sospechoso"
            resultado.append(LoteTrabado(
                lote_id=lote.id,
                lote_numero=lote.numero,
                cliente_nombre=lote.cliente.razon_social if lote.cliente else None,
                etapa_id=etapa.id,
                etapa_nombre=etapa.nombre,
                etapa_codigo=etapa.codigo,
                fecha_inicio=lote_etapa.fecha_inicio,
                horas_en_etapa=round(horas, 1),
                tiempo_estimado_minutos=etapa.tiempo_estimado_minutos,
                maquinas_codigos=maquinas_codigos,
                severidad=severidad,
            ))

        return resultado

    def _calcular_costo_lote_auto(self, lote_id: UUID) -> None:
        """
        Dispara el análisis de costo del lote al completarse. Defensivo: si
        falla (ej: faltan parámetros de costo fijo), loguea y sigue — no
        bloquea la operación de cierre del lote.
        """
        try:
            from app.services.costo_service import CostoService
            CostoService(self.db).calcular_costo_lote(lote_id)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "No se pudo calcular costo automático del lote %s al completar", lote_id
            )

    def _sincronizar_estado_pedido_si_lotes_completos(self, pedido_id: UUID) -> None:
        """
        Si todos los lotes activos de un pedido están en COMPLETADO, transiciona
        el pedido a LISTO. Pensado para llamar desde el cambio de estado del lote.
        Es defensivo: cualquier error se loguea pero no rompe la operación principal.
        """
        try:
            from app.models.pedido import Pedido, EstadoPedido

            pedido = self.db.query(Pedido).filter(Pedido.id == pedido_id).first()
            if not pedido:
                return
            # Si el pedido ya está en LISTO o más adelante, no hacemos nada
            if pedido.estado in (
                EstadoPedido.LISTO.value,
                EstadoPedido.ENTREGADO.value,
                EstadoPedido.FACTURADO.value,
                EstadoPedido.CANCELADO.value,
            ):
                return

            lotes_pedido = (
                self.db.query(LoteProduccion)
                .filter(
                    LoteProduccion.pedido_id == pedido_id,
                    LoteProduccion.activo == True,
                    LoteProduccion.estado != EstadoLote.CANCELADO.value,
                )
                .all()
            )
            if not lotes_pedido:
                return  # no hay lotes para juzgar
            if not all(l.estado == EstadoLote.COMPLETADO.value for l in lotes_pedido):
                return  # falta algún lote por completar

            # Todos completos → pedido LISTO
            pedido.estado = EstadoPedido.LISTO.value
            self.db.commit()
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "No se pudo sincronizar estado del pedido %s tras completar lote", pedido_id
            )

    # ==================== ETAPAS DE LOTE ====================

    def iniciar_etapa(
        self,
        lote_id: UUID,
        etapa_id: UUID,
        data: IniciarEtapaRequest,
        usuario_id: UUID,
    ) -> Optional[LoteEtapa]:
        """Inicia una etapa para un lote."""
        lote_etapa = (
            self.db.query(LoteEtapa)
            .filter(LoteEtapa.lote_id == lote_id, LoteEtapa.etapa_id == etapa_id)
            .first()
        )

        # Si no existe el registro LoteEtapa, crearlo
        if not lote_etapa:
            etapa = self.get_etapa(etapa_id)
            if not etapa:
                return None
            lote_etapa = LoteEtapa(
                lote_id=lote_id,
                etapa_id=etapa_id,
                orden=etapa.orden,
                estado="pendiente"
            )
            self.db.add(lote_etapa)

        # Guard anti-doble-inicio: si esta misma etapa ya está en_proceso,
        # no arrancarla de nuevo. Caso real que originó este guard: el
        # Kanban mostraba "INICIAR" por un bug (ver _build_kanban) y al
        # click se re-ejecutaba iniciar → nuevo fecha_inicio pisado, nuevas
        # reservas de máquinas creadas sin liberar las anteriores → máquinas
        # "fantasma" que quedaban retenidas por días.
        if lote_etapa.estado == "en_proceso":
            etapa_nombre = (self.get_etapa(etapa_id) or type("_", (), {"nombre": "etapa"})).nombre
            raise ValueError(
                f"La etapa '{etapa_nombre}' ya está en proceso desde "
                f"{lote_etapa.fecha_inicio.strftime('%d/%m/%Y %H:%M') if lote_etapa.fecha_inicio else '?'}. "
                f"Finalizala o revertí el inicio antes de arrancarla otra vez."
            )

        # Guard: el lote no puede tener OTRA etapa en_proceso en paralelo.
        # Si quedó alguna colgada (típicamente por un flujo roto), avisamos
        # al operario con el detalle para que la cierre primero.
        otra_en_proceso = (
            self.db.query(LoteEtapa)
            .filter(
                LoteEtapa.lote_id == lote_id,
                LoteEtapa.estado == "en_proceso",
                LoteEtapa.id != lote_etapa.id,
            )
            .first()
        )
        if otra_en_proceso:
            otra_nombre = (self.get_etapa(otra_en_proceso.etapa_id) or type("_", (), {"nombre": "otra etapa"})).nombre
            raise ValueError(
                f"El lote ya tiene la etapa '{otra_nombre}' en proceso. "
                f"Finalizala o revertila antes de iniciar otra."
            )

        # Defensivo: si la etapa quedó con fecha_fin de un flujo anterior
        # (no debería, pero por las dudas), la limpiamos al reiniciar.
        lote_etapa.fecha_fin = None

        # Obtener la etapa para verificar si requiere máquina
        etapa = self.get_etapa(etapa_id)

        # Determinar las máquinas a usar:
        # Prioridad: maquinas_con_kg > maquinas_ids > maquina_id (legado)
        maquinas_con_kg = getattr(data, 'maquinas_con_kg', None) or []
        if maquinas_con_kg:
            maquinas_ids = [m.maquina_id for m in maquinas_con_kg]
        else:
            maquinas_ids = data.maquinas_ids or ([data.maquina_id] if data.maquina_id else [])

        # Validar que se seleccione máquina si la etapa lo requiere
        if etapa and etapa.requiere_maquina and not maquinas_ids:
            raise ValueError(
                f"La etapa '{etapa.nombre}' requiere seleccionar al menos una máquina"
            )

        # Verificar si las máquinas están disponibles
        for maq_id in maquinas_ids:
            if not self.is_maquina_disponible(maq_id):
                lote_en_uso = self.get_lote_usando_maquina(maq_id)
                maquina_info = self.get_maquina(maq_id)
                maquina_codigo = maquina_info.codigo if maquina_info else str(maq_id)
                if lote_en_uso:
                    raise ValueError(
                        f"La máquina {maquina_codigo} está siendo usada por el lote {lote_en_uso['lote_numero']}"
                    )
                raise ValueError(f"La máquina {maquina_codigo} no está disponible")

        lote_etapa.estado = "en_proceso"
        lote_etapa.fecha_inicio = datetime.utcnow()
        lote_etapa.responsable_id = data.responsable_id or usuario_id
        # Mantener maquina_id para compatibilidad (primera máquina)
        lote_etapa.maquina_id = maquinas_ids[0] if maquinas_ids else None
        lote_etapa.observaciones = data.observaciones

        # Construir mapa maquina_id → kg (para maquinas_con_kg)
        kg_por_maquina = {str(m.maquina_id): m.kg for m in maquinas_con_kg} if maquinas_con_kg else {}

        # Asignar todas las máquinas usando la tabla intermedia
        for maq_id in maquinas_ids:
            lote_etapa_maquina = LoteEtapaMaquina(
                lote_etapa_id=lote_etapa.id,
                maquina_id=maq_id,
                fecha_asignacion=datetime.utcnow(),
                peso_kg=kg_por_maquina.get(str(maq_id)),
            )
            self.db.add(lote_etapa_maquina)

            # Actualizar máquina a "en_uso"
            maquina = self.get_maquina(maq_id)
            if maquina:
                maquina.estado = "en_uso"

        # Actualizar etapa actual del lote
        lote = self.get_lote(lote_id)
        if lote:
            lote.etapa_actual_id = etapa_id
            if lote.estado == EstadoLote.PENDIENTE.value:
                lote.estado = EstadoLote.EN_PROCESO.value
                lote.fecha_inicio_proceso = datetime.utcnow()

            # Si se proporcionó peso (etapa Recepción y Pesaje), actualizar el lote
            if data.peso_kg is not None:
                lote.peso_entrada_kg = data.peso_kg

            # Si se proporcionaron canastos, asignarlos al lote
            if data.canastos_ids:
                for canasto_id in data.canastos_ids:
                    canasto = self.db.query(Canasto).filter(Canasto.id == canasto_id).first()
                    if canasto:
                        canasto.estado = "en_uso"
                        # Crear relación en LoteCanasto
                        lote_canasto = LoteCanasto(
                            lote_id=lote_id,
                            canasto_id=canasto_id,
                            etapa_id=etapa_id,
                            asignado_por_id=usuario_id
                        )
                        self.db.add(lote_canasto)

        self.db.commit()
        self.db.refresh(lote_etapa)

        # Auditoría: registrar quién inició esta etapa
        try:
            etapa_obj = self.get_etapa(etapa_id)
            self.log_service.registrar(
                db=self.db,
                usuario_id=usuario_id,
                accion="iniciar_etapa",
                modulo="produccion",
                entidad_tipo="LoteEtapa",
                entidad_id=lote_etapa.id,
                datos_nuevos={
                    "lote_id": str(lote_id),
                    "etapa_id": str(etapa_id),
                    "etapa_nombre": etapa_obj.nombre if etapa_obj else str(etapa_id),
                    "estado": "en_proceso",
                    "responsable_id": str(lote_etapa.responsable_id) if lote_etapa.responsable_id else None,
                    "maquinas_ids": [str(m) for m in maquinas_ids] if maquinas_ids else [],
                    "peso_kg": float(data.peso_kg) if data.peso_kg else None,
                    "observaciones": data.observaciones,
                    "fecha_inicio": lote_etapa.fecha_inicio.isoformat() if lote_etapa.fecha_inicio else None,
                },
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("No se pudo registrar log de iniciar_etapa")

        return lote_etapa

    def corregir_etapa_en_proceso(
        self,
        lote_id: UUID,
        etapa_id: UUID,
        data,  # CorregirEtapaRequest (import circular si la tipamos)
        usuario_id: UUID,
    ) -> Optional[LoteEtapa]:
        """
        Corrige datos de una etapa en proceso: peso del lote y/o máquinas asignadas.

        Si se pasa `maquinas_ids`, libera las máquinas activas actuales y asigna las nuevas.
        Si se pasa `peso_entrada_kg`, actualiza el peso del lote.
        """
        lote_etapa = (
            self.db.query(LoteEtapa)
            .filter(LoteEtapa.lote_id == lote_id, LoteEtapa.etapa_id == etapa_id)
            .first()
        )
        if not lote_etapa:
            return None
        if lote_etapa.estado != "en_proceso":
            raise ValueError("Solo se puede corregir una etapa en proceso")

        lote = self.get_lote(lote_id)
        if not lote:
            return None

        cambios: dict = {}

        # Actualizar peso del lote
        if data.peso_entrada_kg is not None:
            cambios["peso_entrada_kg_anterior"] = (
                float(lote.peso_entrada_kg) if lote.peso_entrada_kg else None
            )
            lote.peso_entrada_kg = data.peso_entrada_kg
            cambios["peso_entrada_kg"] = float(data.peso_entrada_kg)

        # Reemplazar máquinas si vinieron en el request
        if data.maquinas_ids is not None:
            nuevas_ids = [str(m) for m in data.maquinas_ids]
            # Liberar máquinas actualmente activas en esta etapa
            asignadas_activas = (
                self.db.query(LoteEtapaMaquina)
                .filter(
                    LoteEtapaMaquina.lote_etapa_id == lote_etapa.id,
                    LoteEtapaMaquina.fecha_liberacion.is_(None),
                )
                .all()
            )
            actuales_ids = {str(lem.maquina_id) for lem in asignadas_activas}

            for lem in asignadas_activas:
                if str(lem.maquina_id) not in nuevas_ids:
                    lem.fecha_liberacion = datetime.utcnow()
                    m = self.get_maquina(lem.maquina_id)
                    if m:
                        m.estado = "disponible"

            # Validar y asignar las nuevas (las que no estaban ya)
            for maq_id in data.maquinas_ids:
                if str(maq_id) in actuales_ids:
                    continue
                if not self.is_maquina_disponible(maq_id):
                    info = self.get_maquina(maq_id)
                    codigo = info.codigo if info else str(maq_id)
                    raise ValueError(f"La máquina {codigo} no está disponible")
                self.db.add(
                    LoteEtapaMaquina(
                        lote_etapa_id=lote_etapa.id,
                        maquina_id=maq_id,
                        fecha_asignacion=datetime.utcnow(),
                    )
                )
                m = self.get_maquina(maq_id)
                if m:
                    m.estado = "en_uso"

            # Compatibilidad con campo legacy lote_etapa.maquina_id
            lote_etapa.maquina_id = data.maquinas_ids[0] if data.maquinas_ids else None
            cambios["maquinas_ids"] = nuevas_ids

        if data.observaciones:
            lote_etapa.observaciones = (
                (lote_etapa.observaciones or "") + f"\n[Corrección] {data.observaciones}"
            )
            cambios["observaciones"] = data.observaciones

        self.db.commit()
        self.db.refresh(lote_etapa)

        try:
            self.log_service.registrar(
                db=self.db,
                usuario_id=usuario_id,
                accion="corregir_etapa",
                modulo="produccion",
                entidad_tipo="LoteEtapa",
                entidad_id=lote_etapa.id,
                datos_nuevos={
                    "lote_id": str(lote_id),
                    "etapa_id": str(etapa_id),
                    **cambios,
                },
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "No se pudo registrar log de corregir_etapa"
            )

        return lote_etapa

    def finalizar_etapa(
        self,
        lote_id: UUID,
        etapa_id: UUID,
        data: FinalizarEtapaRequest,
        usuario_id: UUID,
        monto_cobro: Optional[Decimal] = None,
        estado_facturacion: Optional[str] = "sin_facturar",
    ) -> Optional[LoteEtapa]:
        """
        Finaliza una etapa para un lote.
        Si es la última etapa y el lote tiene cliente, se registra cargo automático en cuenta corriente.
        """
        lote_etapa = (
            self.db.query(LoteEtapa)
            .filter(LoteEtapa.lote_id == lote_id, LoteEtapa.etapa_id == etapa_id)
            .first()
        )

        if not lote_etapa:
            return None

        lote_etapa.estado = "completado"
        lote_etapa.fecha_fin = datetime.utcnow()
        lote_etapa.peso_kg = data.peso_kg

        if data.responsable_id:
            lote_etapa.responsable_id = data.responsable_id

        if data.observaciones:
            lote_etapa.observaciones = (lote_etapa.observaciones or "") + f"\n{data.observaciones}"

        # Liberar todas las máquinas asignadas
        maquinas_asignadas = (
            self.db.query(LoteEtapaMaquina)
            .filter(
                LoteEtapaMaquina.lote_etapa_id == lote_etapa.id,
                LoteEtapaMaquina.fecha_liberacion.is_(None)
            )
            .all()
        )

        for lem in maquinas_asignadas:
            lem.fecha_liberacion = datetime.utcnow()
            maquina = self.get_maquina(lem.maquina_id)
            if maquina:
                maquina.estado = "disponible"
                # Actualizar horas de uso
                if lote_etapa.fecha_inicio:
                    horas = (lote_etapa.fecha_fin - lote_etapa.fecha_inicio).total_seconds() / 3600
                    maquina.horas_uso_totales += int(horas)

        # Compatibilidad: también liberar maquina_id si existe
        if lote_etapa.maquina_id and not maquinas_asignadas:
            maquina = self.get_maquina(lote_etapa.maquina_id)
            if maquina:
                maquina.estado = "disponible"
                if lote_etapa.fecha_inicio:
                    horas = (lote_etapa.fecha_fin - lote_etapa.fecha_inicio).total_seconds() / 3600
                    maquina.horas_uso_totales += int(horas)

        # Manejo de canastos al finalizar:
        # - Si llegó canastos_ids explícito desde el frontend (incluso lista
        #   vacía): el operario decidió cuáles siguen. Liberamos los que
        #   sacó del lote y asignamos los nuevos que agregó.
        # - Si NO llegó canastos_ids (compatibilidad): la etapa PLA libera
        #   todos los canastos del lote (era el comportamiento anterior).
        etapa = self.get_etapa(etapa_id)
        canastos_ids_solicitados = getattr(data, 'canastos_ids', None)
        if canastos_ids_solicitados is not None:
            self._liberar_canastos_selectivo(
                lote_id, canastos_ids_solicitados, usuario_id
            )
            self._asignar_canastos(
                lote_id,
                etapa.id if etapa else None,
                canastos_ids_solicitados,
                usuario_id,
            )
        elif etapa and etapa.codigo == "PLA":
            self._liberar_canastos_lote(lote_id, usuario_id)

        # Verificar si hay siguiente etapa
        lote = self.get_lote(lote_id)
        if lote:
            # Si el lote todavía no tiene peso_entrada_kg (típico cuando se
            # creó desde Recolección sin peso pre-cargado), heredar el peso
            # ingresado al finalizar esta etapa. Sin esto, el card no muestra
            # peso y las etapas siguientes (División) no pueden repartir.
            if data.peso_kg is not None and not lote.peso_entrada_kg:
                lote.peso_entrada_kg = data.peso_kg

            siguiente_etapa_override = getattr(data, 'siguiente_etapa_id', None)
            if siguiente_etapa_override:
                # Override explícito: saltar a la etapa indicada (ej: LAV → SEC, saltando DIV)
                lote.etapa_actual_id = siguiente_etapa_override
            else:
                siguiente_etapa = self._get_siguiente_etapa(lote, etapa_id)
                if siguiente_etapa:
                    lote.etapa_actual_id = siguiente_etapa.id
                else:
                    # Es la última etapa, completar el lote
                    lote.estado = EstadoLote.COMPLETADO.value
                    lote.fecha_fin_proceso = datetime.utcnow()
                    lote.peso_salida_kg = data.peso_kg

                    # Si tiene cliente y monto_cobro, registrar cargo en cuenta corriente
                    if lote.cliente_id and monto_cobro and monto_cobro > 0:
                        self._registrar_cargo_cc_desde_lote(
                            lote=lote,
                            monto=monto_cobro,
                            usuario_id=usuario_id,
                            estado_facturacion=estado_facturacion or "sin_facturar",
                        )

        # Reunificar sublote con su padre si ambos alcanzaron FIN.
        # Se hace acá para que el lote quede unificado antes del conteo.
        if lote:
            self._reunificar_en_fin_si_corresponde(lote, usuario_id)

        self.db.commit()
        self.db.refresh(lote_etapa)

        # Auditoría: registrar quién finalizó esta etapa
        try:
            etapa_obj = etapa or self.get_etapa(etapa_id)
            etapa_nombre = etapa_obj.nombre if etapa_obj else str(etapa_id)
            self.log_service.registrar(
                db=self.db,
                usuario_id=usuario_id,
                accion="finalizar_etapa",
                modulo="produccion",
                entidad_tipo="LoteEtapa",
                entidad_id=lote_etapa.id,
                datos_nuevos={
                    "lote_id": str(lote_id),
                    "etapa_id": str(etapa_id),
                    "etapa_nombre": etapa_nombre,
                    "estado": "completado",
                    "peso_kg": float(data.peso_kg) if data.peso_kg else None,
                    "observaciones": data.observaciones,
                    "fecha_fin": lote_etapa.fecha_fin.isoformat() if lote_etapa.fecha_fin else None,
                },
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("No se pudo registrar log de finalizar_etapa")

        return lote_etapa

    def _liberar_canastos_selectivo(
        self,
        lote_id: UUID,
        mantener_ids: List[UUID],
        usuario_id: UUID,
    ) -> None:
        """Libera canastos del lote que NO están en mantener_ids."""
        asignaciones = (
            self.db.query(LoteCanasto)
            .filter(
                LoteCanasto.lote_id == lote_id,
                LoteCanasto.fecha_liberacion.is_(None),
                LoteCanasto.activo == True,
            )
            .all()
        )
        for asig in asignaciones:
            if asig.canasto_id not in set(mantener_ids):
                asig.fecha_liberacion = datetime.utcnow()
                asig.liberado_por_id = usuario_id
                canasto = self.db.query(Canasto).filter(Canasto.id == asig.canasto_id).first()
                if canasto:
                    canasto.estado = "disponible"

    def _asignar_canastos(
        self,
        lote_id: UUID,
        etapa_id: Optional[UUID],
        canasto_ids: List[UUID],
        usuario_id: UUID,
    ) -> None:
        """Asigna canastos a un lote/etapa (solo los que no están ya asignados)."""
        existentes = {
            str(a.canasto_id)
            for a in self.db.query(LoteCanasto).filter(
                LoteCanasto.lote_id == lote_id,
                LoteCanasto.fecha_liberacion.is_(None),
                LoteCanasto.activo == True,
            ).all()
        }
        for canasto_id in canasto_ids:
            if str(canasto_id) not in existentes:
                canasto = self.db.query(Canasto).filter(Canasto.id == canasto_id).first()
                if canasto:
                    canasto.estado = "en_uso"
                    self.db.add(LoteCanasto(
                        lote_id=lote_id,
                        canasto_id=canasto_id,
                        etapa_id=etapa_id,
                        asignado_por_id=usuario_id,
                    ))

    def _liberar_canastos_lote(
        self,
        lote_id: UUID,
        usuario_id: UUID,
    ) -> int:
        """
        Libera TODOS los canastos asignados a un lote.
        Se llama al finalizar la etapa de Planchado (PLA).
        Retorna la cantidad de canastos liberados.
        """
        # Buscar canastos asignados a este lote que aún no fueron liberados
        asignaciones = (
            self.db.query(LoteCanasto)
            .filter(
                LoteCanasto.lote_id == lote_id,
                LoteCanasto.fecha_liberacion.is_(None),
                LoteCanasto.activo == True,
            )
            .all()
        )

        liberados = 0
        for asignacion in asignaciones:
            # Marcar la asignación como liberada
            asignacion.fecha_liberacion = datetime.utcnow()
            asignacion.liberado_por_id = usuario_id

            # Cambiar el estado del canasto a disponible
            canasto = self.db.query(Canasto).filter(Canasto.id == asignacion.canasto_id).first()
            if canasto:
                canasto.estado = "disponible"
                liberados += 1

        return liberados

    def mover_lote_a_etapa(
        self,
        lote_id: UUID,
        data: MoverLoteRequest,
        usuario_id: UUID,
    ) -> Optional[LoteProduccion]:
        """Mueve un lote directamente a otra etapa."""
        lote = self.get_lote(lote_id)
        if not lote:
            return None

        # Finalizar etapa actual si está en proceso
        etapa_actual = None
        for le in lote.etapas:
            if le.estado == "en_proceso":
                le.estado = "completado"
                le.fecha_fin = datetime.utcnow()
                etapa_actual = le
                break

        # Iniciar nueva etapa
        for le in lote.etapas:
            if le.etapa_id == data.etapa_destino_id:
                le.estado = "en_proceso"
                le.fecha_inicio = datetime.utcnow()
                le.responsable_id = data.responsable_id or usuario_id
                break

        lote.etapa_actual_id = data.etapa_destino_id

        if data.observaciones:
            lote.notas_internas = (lote.notas_internas or "") + f"\n[Movido] {data.observaciones}"

        # Manejar canastos: si se especifican, los no listados quedan libres
        if getattr(data, 'canastos_ids', None) is not None:
            self._liberar_canastos_selectivo(lote_id, data.canastos_ids, usuario_id)
            self._asignar_canastos(lote_id, data.etapa_destino_id, data.canastos_ids, usuario_id)
        else:
            # Sin especificación: liberar todos (el lote se "vacía" de canastos al moverse)
            self._liberar_canastos_lote(lote_id, usuario_id)

        self.db.commit()
        self.db.refresh(lote)

        return lote

    # ==================== CONSUMO DE INSUMOS ====================

    def registrar_consumo_insumo(
        self,
        lote_id: UUID,
        data: ConsumoInsumoLoteCreate,
        usuario_id: UUID,
    ) -> ConsumoInsumoLote:
        """Registra consumo de insumo en un lote."""
        # Obtener insumo para precio
        insumo = self.db.query(Insumo).filter(Insumo.id == data.insumo_id).first()
        if not insumo:
            raise ValueError("Insumo no encontrado")

        costo_unitario = insumo.precio_promedio_ponderado or insumo.precio_unitario_costo or Decimal("0")
        costo_total = data.cantidad * costo_unitario

        consumo = ConsumoInsumoLote(
            lote_id=lote_id,
            insumo_id=data.insumo_id,
            etapa_id=data.etapa_id,
            cantidad=data.cantidad,
            unidad=data.unidad,
            costo_unitario=costo_unitario,
            costo_total=costo_total,
            registrado_por_id=usuario_id,
            notas=data.notas,
        )

        self.db.add(consumo)

        # Descontar del stock
        stock_service = StockService(self.db)
        lote = self.get_lote(lote_id)

        stock_service.registrar_salida(
            insumo_id=data.insumo_id,
            cantidad=data.cantidad,
            usuario_id=usuario_id,
            origen=OrigenMovimiento.PRODUCCION,
            documento_tipo="lote_produccion",
            documento_id=lote_id,
            numero_documento=lote.numero if lote else None,
            notas=f"Consumo en producción - Lote {lote.numero if lote else 'N/A'}",
        )

        self.db.commit()
        self.db.refresh(consumo)

        return consumo

    def get_consumos_lote(self, lote_id: UUID) -> List[ConsumoInsumoLote]:
        """Obtiene los consumos de un lote."""
        return (
            self.db.query(ConsumoInsumoLote)
            .options(
                joinedload(ConsumoInsumoLote.insumo),
                joinedload(ConsumoInsumoLote.registrado_por),
            )
            .filter(ConsumoInsumoLote.lote_id == lote_id)
            .order_by(ConsumoInsumoLote.created_at)
            .all()
        )

    # ==================== KANBAN ====================

    def get_kanban_board(
        self,
        etapas_permitidas: Optional[List[str]] = None,
        cliente_id: Optional[UUID] = None,
    ) -> KanbanBoard:
        """
        Obtiene el tablero Kanban.

        Si `etapas_permitidas` es una lista no vacía, filtra las columnas
        a solo esas etapas (por id como string). Lista vacía o None = todas.

        Si `cliente_id` está seteado, solo devuelve lotes de ese cliente.
        Usado por el portal de clientes para mostrar la vista read-only
        del progreso de sus propios lotes.
        """
        etapas = self.get_etapas(solo_activas=True)
        if etapas_permitidas:
            ids_set = set(etapas_permitidas)
            etapas = [e for e in etapas if str(e.id) in ids_set]

        columnas = []
        total_lotes = 0
        lotes_atrasados = 0

        for etapa in etapas:
            # Obtener lotes en esta etapa
            base_query = (
                self.db.query(LoteProduccion)
                .options(
                    joinedload(LoteProduccion.cliente),
                    joinedload(LoteProduccion.canastos).joinedload(LoteCanasto.canasto)
                )
                .filter(
                    LoteProduccion.etapa_actual_id == etapa.id,
                    LoteProduccion.activo == True,
                    LoteProduccion.archivado_at.is_(None),
                    LoteProduccion.estado.in_([
                        EstadoLote.PENDIENTE.value,
                        EstadoLote.EN_PROCESO.value,
                        EstadoLote.PAUSADO.value,
                    ]),
                )
            )
            if cliente_id is not None:
                base_query = base_query.filter(LoteProduccion.cliente_id == cliente_id)
            lotes_en_etapa = (
                base_query.order_by(
                    LoteProduccion.prioridad.desc(),
                    LoteProduccion.fecha_ingreso,
                )
                .all()
            )

            kanban_lotes = []
            for lote in lotes_en_etapa:
                # Calcular tiempo en etapa y si está en proceso
                lote_etapa = (
                    self.db.query(LoteEtapa)
                    .filter(
                        LoteEtapa.lote_id == lote.id,
                        LoteEtapa.etapa_id == etapa.id,
                    )
                    .first()
                )

                tiempo_en_etapa = 0
                etapa_en_proceso = False
                responsable_nombre = None
                maquinas_nombres = []
                maquinas_ids = []
                if lote_etapa and lote_etapa.fecha_inicio:
                    delta = datetime.utcnow() - lote_etapa.fecha_inicio
                    tiempo_en_etapa = int(delta.total_seconds() / 60)
                    # Fuente de verdad: columna `estado`. Antes mirábamos
                    # fecha_fin is None, pero si una etapa quedaba con
                    # fecha_fin seteada por un flujo roto (ej. fix a medias)
                    # el Kanban mostraba "INICIAR" aunque la etapa estuviera
                    # en_proceso en DB con máquinas reservadas → doble-inicio
                    # y máquinas fantasma.
                    etapa_en_proceso = lote_etapa.estado == "en_proceso"
                    if etapa_en_proceso:
                        if lote_etapa.responsable:
                            r = lote_etapa.responsable
                            responsable_nombre = (
                                f"{r.nombre} {r.apellido}".strip()
                                if hasattr(r, "apellido") and r.apellido
                                else getattr(r, "nombre", None) or getattr(r, "username", None)
                            )
                        for m in (lote_etapa.maquinas_en_uso or []):
                            if m and getattr(m, "nombre", None):
                                maquinas_nombres.append(m.nombre)
                                maquinas_ids.append(str(m.id))

                # Obtener canastos asignados al lote (a través de la relación lote.canastos)
                canastos_data = []
                if hasattr(lote, 'canastos') and lote.canastos:
                    for lc in lote.canastos:
                        if lc.fecha_liberacion is None and lc.activo and lc.canasto:
                            canastos_data.append(KanbanCanasto(
                                id=lc.canasto.id,
                                numero=lc.canasto.numero,
                                codigo=lc.canasto.codigo
                            ))

                # Obtener lote padre si es relevado
                lote_padre_numero = None
                if lote.tipo_lote == "relevado" and lote.lote_padre_id:
                    lote_padre = self.get_lote(lote.lote_padre_id)
                    if lote_padre:
                        lote_padre_numero = lote_padre.numero

                # Resumen de etapas previas (solo en la posta Finalizada).
                etapas_resumen: List[KanbanEtapaResumen] = []
                peso_total_procesado: Optional[Decimal] = None
                duracion_total = 0
                fecha_llegada_etapa: Optional[datetime] = None
                if etapa.codigo == "FIN":
                    etapas_previas = (
                        self.db.query(LoteEtapa)
                        .options(joinedload(LoteEtapa.etapa))
                        .filter(
                            LoteEtapa.lote_id == lote.id,
                            LoteEtapa.fecha_fin.isnot(None),
                        )
                        .order_by(LoteEtapa.orden)
                        .all()
                    )
                    for le in etapas_previas:
                        if not le.etapa:
                            continue
                        etapas_resumen.append(KanbanEtapaResumen(
                            etapa_codigo=le.etapa.codigo,
                            etapa_nombre=le.etapa.nombre,
                            peso_kg=le.peso_kg,
                            duracion_minutos=le.duracion_minutos,
                        ))
                        duracion_total += le.duracion_minutos
                    peso_total_procesado = lote.peso_entrada_kg
                    # Cuándo llegó a Finalizada = fecha_fin de la última etapa
                    # productiva completada (Secado o Planchado).
                    if etapas_previas:
                        fecha_llegada_etapa = etapas_previas[-1].fecha_fin

                kanban_lotes.append(KanbanLote(
                    id=lote.id,
                    numero=lote.numero,
                    cliente_nombre=lote.cliente.razon_social if lote.cliente else None,
                    tipo_servicio=lote.tipo_servicio,
                    prioridad=lote.prioridad,
                    peso_entrada_kg=lote.peso_entrada_kg,
                    cantidad_prendas=lote.cantidad_prendas,
                    fecha_compromiso=lote.fecha_compromiso,
                    esta_atrasado=lote.esta_atrasado,
                    tiempo_en_etapa_minutos=tiempo_en_etapa,
                    etapa_en_proceso=etapa_en_proceso,
                    fecha_inicio_etapa=lote_etapa.fecha_inicio if lote_etapa else None,
                    tipo_lote=lote.tipo_lote or "normal",
                    lote_padre_numero=lote_padre_numero,
                    canastos=canastos_data,
                    responsable_nombre=responsable_nombre,
                    maquinas_nombres=maquinas_nombres,
                    maquinas_ids=maquinas_ids,
                    etapas_resumen=etapas_resumen,
                    peso_total_procesado_kg=peso_total_procesado,
                    duracion_total_minutos=duracion_total,
                    fecha_llegada_etapa=fecha_llegada_etapa,
                ))

                total_lotes += 1
                if lote.esta_atrasado:
                    lotes_atrasados += 1

            # Determinar tipo de máquina según código de etapa
            tipo_maquina = None
            if etapa.requiere_maquina:
                if etapa.codigo == "LAV":
                    tipo_maquina = "lavadora"
                elif etapa.codigo == "SEC":
                    tipo_maquina = "secadora"
                elif etapa.codigo == "PLA":
                    tipo_maquina = "planchadora"

            columnas.append(KanbanColumna(
                etapa_id=etapa.id,
                etapa_codigo=etapa.codigo,
                etapa_nombre=etapa.nombre,
                etapa_color=etapa.color,
                orden=etapa.orden,
                tiempo_estimado_minutos=etapa.tiempo_estimado_minutos,
                requiere_maquina=etapa.requiere_maquina,
                tipo_maquina=tipo_maquina,
                permite_bifurcacion=etapa.permite_bifurcacion or False,
                lotes=kanban_lotes,
            ))

        return KanbanBoard(
            columnas=columnas,
            total_lotes=total_lotes,
            lotes_atrasados=lotes_atrasados,
        )

    def get_pedidos_en_camino(self) -> List[dict]:
        """
        Obtiene los pedidos que están 'en camino' a producción.
        Son pedidos confirmados (con o sin fecha de retiro) que no tienen lote de producción asociado.
        """
        from app.models.pedido import Pedido
        from sqlalchemy.orm import aliased

        # Subquery para encontrar pedidos que ya tienen lote
        pedidos_con_lote = (
            self.db.query(LoteProduccion.pedido_id)
            .filter(
                LoteProduccion.pedido_id.isnot(None),
                LoteProduccion.activo == True,
            )
            .subquery()
        )

        # Pedidos confirmados sin lote de producción
        pedidos = (
            self.db.query(Pedido)
            .filter(
                Pedido.estado == "confirmado",
                Pedido.activo == True,
                ~Pedido.id.in_(self.db.query(pedidos_con_lote.c.pedido_id)),
            )
            .options(joinedload(Pedido.cliente))
            .order_by(Pedido.fecha_pedido.desc())
            .all()
        )

        result = []
        for p in pedidos:
            result.append({
                "id": str(p.id),
                "numero": p.numero,
                "cliente_id": str(p.cliente_id),
                "cliente_nombre": p.cliente.razon_social if p.cliente else None,
                "fecha_pedido": p.fecha_pedido.isoformat() if p.fecha_pedido else None,
                "fecha_retiro": p.fecha_retiro.isoformat() if p.fecha_retiro else None,
                "fecha_entrega_estimada": p.fecha_entrega_estimada.isoformat() if p.fecha_entrega_estimada else None,
                "total": float(p.total) if p.total else 0,
                "notas": p.notas,
            })

        return result

    # ==================== HELPERS ====================

    def _generar_numero_lote(self) -> str:
        """Genera el número del siguiente lote."""
        today = today_ar()
        prefijo = f"L{today.strftime('%y%m%d')}-"

        # Ignorar sublotes de división (formato Lyymmdd-NNNN-B), que romperían int(...)
        numeros = (
            self.db.query(LoteProduccion.numero)
            .filter(LoteProduccion.numero.like(f"{prefijo}%"))
            .all()
        )

        max_num = 0
        for (numero,) in numeros:
            sufijo = numero[len(prefijo):]
            if sufijo.isdigit():
                num = int(sufijo)
                if num > max_num:
                    max_num = num

        return f"{prefijo}{max_num + 1:04d}"

    def _get_siguiente_etapa(
        self,
        lote: LoteProduccion,
        etapa_actual_id: UUID,
    ) -> Optional[EtapaProduccion]:
        """
        Obtiene la siguiente etapa en el flujo.

        Prioridad:
        1. Si la etapa actual tiene `siguiente_etapa_id` configurado, usar esa
        2. Si no, seguir el orden secuencial de etapas activas
        """
        # Obtener la etapa actual
        etapa_actual = self.get_etapa(etapa_actual_id)

        # Si la etapa tiene una siguiente etapa específica configurada, usarla
        if etapa_actual and etapa_actual.siguiente_etapa_id:
            return self.get_etapa(etapa_actual.siguiente_etapa_id)

        # Si no, seguir el orden secuencial
        etapas_activas = self.get_etapas(solo_activas=True)

        encontrado = False
        for etapa in etapas_activas:
            if encontrado:
                return etapa
            if etapa.id == etapa_actual_id:
                encontrado = True

        return None

    # ==================== ÓRDENES DE PRODUCCIÓN ====================

    def get_ordenes_produccion(
        self,
        skip: int = 0,
        limit: int = 50,
        estado: Optional[str] = None,
        cliente_id: Optional[UUID] = None,
        search: Optional[str] = None,
        solo_activas: bool = True,
    ) -> Tuple[List[OrdenProduccion], int]:
        """Obtiene lista de órdenes de producción."""
        query = self.db.query(OrdenProduccion)

        if solo_activas:
            query = query.filter(OrdenProduccion.activo == True)

        if estado:
            query = query.filter(OrdenProduccion.estado == estado)

        if cliente_id:
            query = query.filter(OrdenProduccion.cliente_id == cliente_id)

        if search:
            search_term = f"%{search}%"
            query = query.filter(
                or_(
                    OrdenProduccion.numero.ilike(search_term),
                    OrdenProduccion.descripcion.ilike(search_term),
                )
            )

        total = query.count()
        ordenes = (
            query.options(
                joinedload(OrdenProduccion.cliente),
                joinedload(OrdenProduccion.responsable),
            )
            .order_by(OrdenProduccion.fecha_emision.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return ordenes, total

    def get_orden_produccion(self, orden_id: UUID) -> Optional[OrdenProduccion]:
        """Obtiene una orden de producción por ID."""
        return (
            self.db.query(OrdenProduccion)
            .options(
                joinedload(OrdenProduccion.cliente),
                joinedload(OrdenProduccion.responsable),
                joinedload(OrdenProduccion.lotes),
            )
            .filter(OrdenProduccion.id == orden_id)
            .first()
        )

    def create_orden_produccion(
        self,
        data,  # OrdenProduccionCreate
        usuario_id: UUID,
    ) -> OrdenProduccion:
        """Crea una nueva orden de producción."""
        numero = self._generar_numero_orden_produccion()

        orden = OrdenProduccion(
            numero=numero,
            cliente_id=data.cliente_id,
            pedido_id=data.pedido_id,
            prioridad=data.prioridad,
            fecha_programada_inicio=data.fecha_programada_inicio,
            fecha_programada_fin=data.fecha_programada_fin,
            descripcion=data.descripcion,
            instrucciones_especiales=data.instrucciones_especiales,
            cantidad_prendas_estimada=data.cantidad_prendas_estimada,
            peso_estimado_kg=data.peso_estimado_kg,
            responsable_id=data.responsable_id,
            creado_por_id=usuario_id,
            notas_internas=data.notas_internas,
            notas_produccion=data.notas_produccion,
        )

        self.db.add(orden)
        self.db.flush()

        # Asociar lotes existentes si se proporcionaron
        if hasattr(data, 'lotes_ids') and data.lotes_ids:
            for lote_id in data.lotes_ids:
                lote = self.get_lote(lote_id)
                if lote:
                    lote.orden_produccion_id = orden.id

        self.db.commit()
        self.db.refresh(orden)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="OrdenProduccion",
            entidad_id=orden.id,
            datos_nuevos={"numero": numero},
        )

        return orden

    def update_orden_produccion(
        self,
        orden_id: UUID,
        data,  # OrdenProduccionUpdate
        usuario_id: UUID,
    ) -> Optional[OrdenProduccion]:
        """Actualiza una orden de producción."""
        orden = self.get_orden_produccion(orden_id)
        if not orden:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(orden, field, value)

        self.db.commit()
        self.db.refresh(orden)

        return orden

    def cambiar_estado_orden_produccion(
        self,
        orden_id: UUID,
        nuevo_estado: EstadoOrdenProduccion,
        usuario_id: UUID,
    ) -> Optional[OrdenProduccion]:
        """Cambia el estado de una orden de producción."""
        orden = self.get_orden_produccion(orden_id)
        if not orden:
            return None

        estado_anterior = orden.estado
        orden.estado = nuevo_estado.value

        if nuevo_estado == EstadoOrdenProduccion.EN_PROCESO and not orden.fecha_inicio_real:
            orden.fecha_inicio_real = datetime.utcnow()
        elif nuevo_estado == EstadoOrdenProduccion.COMPLETADA:
            orden.fecha_fin_real = datetime.utcnow()

        self.db.commit()
        self.db.refresh(orden)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="cambiar_estado",
            modulo="produccion",
            entidad_tipo="OrdenProduccion",
            entidad_id=orden.id,
            datos_anteriores={"estado": estado_anterior},
            datos_nuevos={"estado": nuevo_estado.value},
        )

        return orden

    def _generar_numero_orden_produccion(self) -> str:
        """Genera el número de la siguiente orden de producción (OP-YYYY-NNNNN)."""
        year = today_ar().year
        prefijo = f"OP-{year}-"

        ultima = (
            self.db.query(OrdenProduccion)
            .filter(OrdenProduccion.numero.like(f"{prefijo}%"))
            .order_by(OrdenProduccion.numero.desc())
            .first()
        )

        if ultima:
            ultimo_num = int(ultima.numero.split("-")[-1])
            nuevo_num = ultimo_num + 1
        else:
            nuevo_num = 1

        return f"{prefijo}{nuevo_num:05d}"

    # ==================== ASIGNACIÓN DE EMPLEADOS ====================

    def get_asignaciones_orden(self, orden_id: UUID) -> List[AsignacionEmpleadoOP]:
        """Obtiene las asignaciones de empleados de una orden."""
        return (
            self.db.query(AsignacionEmpleadoOP)
            .options(
                joinedload(AsignacionEmpleadoOP.empleado),
                joinedload(AsignacionEmpleadoOP.etapa),
            )
            .filter(
                AsignacionEmpleadoOP.orden_id == orden_id,
                AsignacionEmpleadoOP.activo == True,
            )
            .order_by(AsignacionEmpleadoOP.fecha_asignacion)
            .all()
        )

    def crear_asignacion_empleado(
        self,
        data,  # AsignacionEmpleadoCreate
        usuario_id: UUID,
    ) -> AsignacionEmpleadoOP:
        """Crea una asignación de empleado a una orden."""
        asignacion = AsignacionEmpleadoOP(
            orden_id=data.orden_id,
            empleado_id=data.empleado_id,
            etapa_id=data.etapa_id,
            fecha_asignacion=data.fecha_asignacion,
            fecha_fin_asignacion=data.fecha_fin_asignacion,
            turno=data.turno,
            horas_estimadas=data.horas_estimadas,
            notas=data.notas,
        )

        self.db.add(asignacion)
        self.db.commit()
        self.db.refresh(asignacion)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="AsignacionEmpleadoOP",
            entidad_id=asignacion.id,
            datos_nuevos={"orden_id": str(data.orden_id), "empleado_id": str(data.empleado_id)},
        )

        return asignacion

    def actualizar_asignacion_empleado(
        self,
        asignacion_id: UUID,
        data,  # AsignacionEmpleadoUpdate
        usuario_id: UUID,
    ) -> Optional[AsignacionEmpleadoOP]:
        """Actualiza una asignación de empleado."""
        asignacion = (
            self.db.query(AsignacionEmpleadoOP)
            .filter(AsignacionEmpleadoOP.id == asignacion_id)
            .first()
        )

        if not asignacion:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(asignacion, field, value)

        self.db.commit()
        self.db.refresh(asignacion)

        return asignacion

    def eliminar_asignacion_empleado(
        self,
        asignacion_id: UUID,
        usuario_id: UUID,
    ) -> bool:
        """Elimina (soft delete) una asignación."""
        asignacion = (
            self.db.query(AsignacionEmpleadoOP)
            .filter(AsignacionEmpleadoOP.id == asignacion_id)
            .first()
        )

        if not asignacion:
            return False

        asignacion.activo = False
        self.db.commit()

        return True

    # ==================== INCIDENCIAS ====================

    def get_incidencias(
        self,
        skip: int = 0,
        limit: int = 50,
        orden_id: Optional[UUID] = None,
        estado: Optional[str] = None,
        severidad: Optional[str] = None,
    ) -> Tuple[List[IncidenciaProduccion], int]:
        """Obtiene lista de incidencias."""
        query = self.db.query(IncidenciaProduccion)

        if orden_id:
            query = query.filter(IncidenciaProduccion.orden_id == orden_id)

        if estado:
            query = query.filter(IncidenciaProduccion.estado == estado)

        if severidad:
            query = query.filter(IncidenciaProduccion.severidad == severidad)

        total = query.count()
        incidencias = (
            query.options(
                joinedload(IncidenciaProduccion.orden),
                joinedload(IncidenciaProduccion.lote),
                joinedload(IncidenciaProduccion.reportado_por),
            )
            .order_by(IncidenciaProduccion.fecha_incidencia.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        return incidencias, total

    def get_incidencia(self, incidencia_id: UUID) -> Optional[IncidenciaProduccion]:
        """Obtiene una incidencia por ID."""
        return (
            self.db.query(IncidenciaProduccion)
            .options(
                joinedload(IncidenciaProduccion.orden),
                joinedload(IncidenciaProduccion.lote),
                joinedload(IncidenciaProduccion.etapa),
                joinedload(IncidenciaProduccion.reportado_por),
                joinedload(IncidenciaProduccion.resuelto_por),
            )
            .filter(IncidenciaProduccion.id == incidencia_id)
            .first()
        )

    def crear_incidencia(
        self,
        data,  # IncidenciaCreate
        usuario_id: UUID,
    ) -> IncidenciaProduccion:
        """Crea una nueva incidencia."""
        fotos_str = None
        if hasattr(data, 'fotos') and data.fotos:
            fotos_str = ",".join(data.fotos)

        incidencia = IncidenciaProduccion(
            orden_id=data.orden_id,
            lote_id=data.lote_id,
            etapa_id=data.etapa_id,
            tipo=data.tipo,
            severidad=data.severidad,
            titulo=data.titulo,
            descripcion=data.descripcion,
            reportado_por_id=usuario_id,
            fotos=fotos_str,
        )

        self.db.add(incidencia)
        self.db.commit()
        self.db.refresh(incidencia)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="IncidenciaProduccion",
            entidad_id=incidencia.id,
            datos_nuevos={"titulo": data.titulo, "tipo": data.tipo, "severidad": data.severidad},
        )

        return incidencia

    def actualizar_incidencia(
        self,
        incidencia_id: UUID,
        data,  # IncidenciaUpdate
        usuario_id: UUID,
    ) -> Optional[IncidenciaProduccion]:
        """Actualiza una incidencia."""
        incidencia = self.get_incidencia(incidencia_id)
        if not incidencia:
            return None

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(incidencia, field, value)

        self.db.commit()
        self.db.refresh(incidencia)

        return incidencia

    def resolver_incidencia(
        self,
        incidencia_id: UUID,
        data,  # IncidenciaResolverRequest
        usuario_id: UUID,
    ) -> Optional[IncidenciaProduccion]:
        """Resuelve una incidencia."""
        incidencia = self.get_incidencia(incidencia_id)
        if not incidencia:
            return None

        incidencia.estado = "resuelta"
        incidencia.fecha_resolucion = datetime.utcnow()
        incidencia.resuelto_por_id = usuario_id
        incidencia.acciones_tomadas = data.acciones_tomadas
        incidencia.tiempo_perdido_minutos = data.tiempo_perdido_minutos
        incidencia.costo_estimado = data.costo_estimado

        self.db.commit()
        self.db.refresh(incidencia)

        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="resolver",
            modulo="produccion",
            entidad_tipo="IncidenciaProduccion",
            entidad_id=incidencia.id,
            datos_nuevos={"acciones_tomadas": data.acciones_tomadas},
        )

        return incidencia

    def agregar_foto_incidencia(
        self,
        incidencia_id: UUID,
        ruta_foto: str,
        usuario_id: UUID,
    ) -> Optional[IncidenciaProduccion]:
        """Agrega una foto a una incidencia."""
        incidencia = self.get_incidencia(incidencia_id)
        if not incidencia:
            return None

        incidencia.agregar_foto(ruta_foto)
        self.db.commit()
        self.db.refresh(incidencia)

        return incidencia

    # ==================== LOTE DIRECTO CON CARGO A CC ====================

    def _registrar_cargo_cc_desde_lote(
        self,
        lote: LoteProduccion,
        monto: Decimal,
        usuario_id: UUID,
        estado_facturacion: str = "sin_facturar",
        concepto: Optional[str] = None,
    ) -> None:
        """
        Registra un cargo en la cuenta corriente del cliente desde un lote de producción.
        Este método es interno y NO hace commit (se espera que el llamador lo haga).
        """
        from app.models.cliente import Cliente
        from app.models.cuenta_corriente import MovimientoCuentaCorriente, TipoMovimientoCC
        from uuid import uuid4

        if not lote.cliente_id:
            return

        cliente = self.db.query(Cliente).filter(Cliente.id == lote.cliente_id).first()
        if not cliente:
            return

        # Generar concepto automático si no se proporciona
        if not concepto:
            tipo_servicio_label = {
                "lavado_normal": "Lavado Normal",
                "lavado_delicado": "Lavado Delicado",
                "lavado_industrial": "Lavado Industrial",
                "tintoreria": "Tintorería",
                "planchado": "Planchado",
                "desmanchado": "Desmanchado",
            }.get(lote.tipo_servicio, lote.tipo_servicio)

            peso_str = f" - {lote.peso_entrada_kg}kg" if lote.peso_entrada_kg else ""
            concepto = f"{tipo_servicio_label}{peso_str} - Lote {lote.numero}"

        saldo_anterior = cliente.saldo_cuenta_corriente or Decimal("0")
        saldo_posterior = saldo_anterior + monto

        movimiento = MovimientoCuentaCorriente(
            id=str(uuid4()),
            cliente_id=str(lote.cliente_id),
            tipo=TipoMovimientoCC.CARGO.value,
            concepto=concepto,
            monto=monto,
            saldo_anterior=saldo_anterior,
            saldo_posterior=saldo_posterior,
            lote_id=str(lote.id),
            pedido_id=str(lote.pedido_id) if lote.pedido_id else None,
            estado_facturacion=estado_facturacion,
            fecha_movimiento=today_ar(),
            registrado_por_id=str(usuario_id),
        )

        self.db.add(movimiento)
        cliente.saldo_cuenta_corriente = saldo_posterior

    def crear_lote_directo(
        self,
        cliente_id: UUID,
        monto_cobro: Decimal,
        usuario_id: UUID,
        tipo_servicio: str = "lavado_normal",
        peso_entrada_kg: Optional[Decimal] = None,
        cantidad_prendas: Optional[int] = None,
        descripcion: Optional[str] = None,
        notas_cliente: Optional[str] = None,
        estado_facturacion: str = "sin_facturar",
        concepto: Optional[str] = None,
    ) -> Tuple[LoteProduccion, str]:
        """
        Crea un lote de lavado directo y registra el cargo en cuenta corriente inmediatamente.
        No pasa por el flujo de etapas de producción.

        Returns:
            Tuple con (lote creado, id del movimiento de cuenta corriente)
        """
        from app.models.cliente import Cliente
        from app.models.cuenta_corriente import MovimientoCuentaCorriente, TipoMovimientoCC
        from uuid import uuid4

        # Verificar que el cliente existe
        cliente = self.db.query(Cliente).filter(Cliente.id == cliente_id).first()
        if not cliente:
            raise ValueError("Cliente no encontrado")

        # Crear el lote con estado COMPLETADO directamente
        numero = self._generar_numero_lote()

        lote = LoteProduccion(
            numero=numero,
            cliente_id=cliente_id,
            tipo_servicio=tipo_servicio,
            prioridad="normal",
            peso_entrada_kg=peso_entrada_kg,
            peso_salida_kg=peso_entrada_kg,  # En lote directo asumimos mismo peso
            cantidad_prendas=cantidad_prendas,
            descripcion=descripcion,
            notas_cliente=notas_cliente,
            estado=EstadoLote.COMPLETADO.value,
            fecha_ingreso=datetime.utcnow(),
            fecha_inicio_proceso=datetime.utcnow(),
            fecha_fin_proceso=datetime.utcnow(),
            creado_por_id=usuario_id,
        )

        self.db.add(lote)
        self.db.flush()  # Para obtener el ID del lote

        # Generar concepto automático si no se proporciona
        if not concepto:
            tipo_servicio_label = {
                "lavado_normal": "Lavado Normal",
                "lavado_delicado": "Lavado Delicado",
                "lavado_industrial": "Lavado Industrial",
                "tintoreria": "Tintorería",
                "planchado": "Planchado",
                "desmanchado": "Desmanchado",
            }.get(tipo_servicio, tipo_servicio)

            peso_str = f" - {peso_entrada_kg}kg" if peso_entrada_kg else ""
            concepto = f"{tipo_servicio_label}{peso_str} - Lote {numero}"

        # Registrar cargo en cuenta corriente
        saldo_anterior = cliente.saldo_cuenta_corriente or Decimal("0")
        saldo_posterior = saldo_anterior + monto_cobro

        movimiento = MovimientoCuentaCorriente(
            id=str(uuid4()),
            cliente_id=str(cliente_id),
            tipo=TipoMovimientoCC.CARGO.value,
            concepto=concepto,
            monto=monto_cobro,
            saldo_anterior=saldo_anterior,
            saldo_posterior=saldo_posterior,
            lote_id=str(lote.id),
            estado_facturacion=estado_facturacion,
            fecha_movimiento=today_ar(),
            registrado_por_id=str(usuario_id),
        )

        self.db.add(movimiento)
        cliente.saldo_cuenta_corriente = saldo_posterior

        self.db.commit()
        self.db.refresh(lote)

        # Log
        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="crear",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote.id,
            datos_nuevos={
                "tipo": "lote_directo",
                "numero": numero,
                "cliente_id": str(cliente_id),
                "monto_cobro": float(monto_cobro),
            },
        )

        return lote, movimiento.id

    # ==================== BIFURCACIÓN / DIVISIÓN DE LOTES ====================

    def get_bifurcacion_info(self, etapa_id: UUID) -> EtapaBifurcacionInfo:
        """
        Obtiene la información de bifurcación de una etapa.
        Útil para el frontend para saber si mostrar opciones de división.
        """
        etapa = self.get_etapa(etapa_id)
        if not etapa:
            return EtapaBifurcacionInfo()

        info = EtapaBifurcacionInfo(
            permite_bifurcacion=etapa.permite_bifurcacion or False,
        )

        if etapa.permite_bifurcacion:
            if etapa.etapa_destino_principal_id:
                etapa_principal = self.get_etapa(etapa.etapa_destino_principal_id)
                if etapa_principal:
                    info.etapa_destino_principal_id = etapa_principal.id
                    info.etapa_destino_principal_nombre = etapa_principal.nombre

            if etapa.etapa_destino_alternativa_id:
                etapa_alt = self.get_etapa(etapa.etapa_destino_alternativa_id)
                if etapa_alt:
                    info.etapa_destino_alternativa_id = etapa_alt.id
                    info.etapa_destino_alternativa_nombre = etapa_alt.nombre

        return info

    def _reunificar_en_fin_si_corresponde(
        self, lote: LoteProduccion, usuario_id: UUID
    ) -> None:
        """
        Reunifica un sublote de división (`-B`) con su lote padre cuando
        ambos alcanzan la etapa Finalizada (FIN). Al conteo llega un único
        lote consolidado con el peso total.

        Reglas:
          - Solo aplica si el lote recién movido tiene etapa_actual = FIN.
          - Se busca el gemelo (padre si el lote es sublote, o hijo -B si es
            padre). Ambos deben estar en FIN, activos, no archivados y no
            haber empezado conteo todavía.
          - El sublote se archiva (archivado_at = NOW) con nota de fusión.
            Su peso se suma al padre y sus canastos activos migran al padre.
        """
        etapa_actual = self.get_etapa(lote.etapa_actual_id) if lote.etapa_actual_id else None
        if not etapa_actual or etapa_actual.codigo != "FIN":
            return

        # Determinar padre / hijo. Solo trabajamos con el par 1:1 creado en
        # dividir_lote (hijo con lote_padre_id y tipo_lote='relevado').
        if lote.lote_padre_id:
            padre = self.get_lote(lote.lote_padre_id)
            hijo = lote
        else:
            hijo = (
                self.db.query(LoteProduccion)
                .filter(
                    LoteProduccion.lote_padre_id == lote.id,
                    LoteProduccion.tipo_lote == "relevado",
                    LoteProduccion.activo == True,
                    LoteProduccion.archivado_at.is_(None),
                )
                .first()
            )
            padre = lote

        if not padre or not hijo or padre.id == hijo.id:
            return

        # Ambos deben estar en FIN
        etapa_padre = self.get_etapa(padre.etapa_actual_id) if padre.etapa_actual_id else None
        etapa_hijo = self.get_etapa(hijo.etapa_actual_id) if hijo.etapa_actual_id else None
        if not (etapa_padre and etapa_padre.codigo == "FIN"):
            return
        if not (etapa_hijo and etapa_hijo.codigo == "FIN"):
            return

        # Salvaguarda: si el hijo ya arrancó conteo o está completado, no tocar
        if hijo.estado == EstadoLote.COMPLETADO.value or hijo.archivado_at is not None:
            return

        # Sumar peso al padre
        peso_padre = Decimal(padre.peso_entrada_kg or 0)
        peso_hijo = Decimal(hijo.peso_entrada_kg or 0)
        padre.peso_entrada_kg = peso_padre + peso_hijo

        # Migrar canastos activos del hijo al padre
        for lc in hijo.canastos:
            if lc.fecha_liberacion is None and lc.activo:
                lc.lote_id = padre.id

        # Trazabilidad en notas
        ahora = datetime.utcnow()
        padre.notas_internas = (padre.notas_internas or "") + (
            f"\n{ahora}: [Reunificación] Sublote {hijo.numero} "
            f"({peso_hijo} kg) fusionado en Finalizada."
        )
        hijo.notas_internas = (hijo.notas_internas or "") + (
            f"\n{ahora}: [Reunificación] Fusionado en lote padre {padre.numero}."
        )

        # Archivar el hijo (no borrado físico — queda para trazabilidad).
        hijo.archivado_at = ahora
        hijo.estado = EstadoLote.COMPLETADO.value
        hijo.fecha_fin_proceso = ahora

        try:
            self.log_service.registrar(
                db=self.db,
                usuario_id=usuario_id,
                accion="reunificar_sublote",
                modulo="produccion",
                entidad_tipo="LoteProduccion",
                entidad_id=padre.id,
                datos_nuevos={
                    "padre": padre.numero,
                    "hijo_archivado": hijo.numero,
                    "peso_sumado_kg": float(peso_hijo),
                    "peso_total_kg": float(padre.peso_entrada_kg),
                },
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("No se pudo registrar log de reunificación")

    def _generar_numero_sublote(self, numero_padre: str) -> str:
        """
        Devuelve un número libre para un sub-lote de división.
        Prueba `-B`, `-C`, ..., `-Z` y, si todos están tomados (activos o
        archivados), cae en `-B1`, `-B2`, etc. La UNIQUE constraint de
        `numero` no filtra por archivado, así que tenemos que mirar TODOS
        los lotes existentes con ese prefijo.
        """
        prefijo = f"{numero_padre}-"
        tomados = {
            n for (n,) in self.db.query(LoteProduccion.numero)
            .filter(LoteProduccion.numero.like(f"{prefijo}%"))
            .all()
        }
        for letra in "BCDEFGHIJKLMNOPQRSTUVWXYZ":
            candidato = f"{prefijo}{letra}"
            if candidato not in tomados:
                return candidato
        i = 1
        while True:
            candidato = f"{prefijo}B{i}"
            if candidato not in tomados:
                return candidato
            i += 1

    def dividir_lote(
        self,
        lote_id: UUID,
        etapa_id: UUID,
        data: DividirLoteRequest,
        usuario_id: UUID,
    ) -> DividirLoteResponse:
        """
        Divide un lote en la etapa de bifurcación (ej: Estirado).

        - El lote principal continúa a la etapa destino principal (ej: Secado)
        - Si hay peso para destino alternativo, se crea un sub-lote que va a esa etapa (ej: Lavado)
        """
        lote = self.get_lote(lote_id)
        if not lote:
            raise ValueError("Lote no encontrado")

        etapa = self.get_etapa(etapa_id)
        if not etapa:
            raise ValueError("Etapa no encontrada")

        if not etapa.permite_bifurcacion:
            raise ValueError(f"La etapa '{etapa.nombre}' no permite bifurcación")

        # Obtener etapas destino
        etapa_principal = None
        etapa_alternativa = None

        if etapa.etapa_destino_principal_id:
            etapa_principal = self.get_etapa(etapa.etapa_destino_principal_id)
        if etapa.etapa_destino_alternativa_id:
            etapa_alternativa = self.get_etapa(etapa.etapa_destino_alternativa_id)

        if not etapa_principal:
            # Si no hay etapa principal configurada, usar la siguiente en el flujo
            etapa_principal = self._get_siguiente_etapa(lote, etapa_id)

        if not etapa_principal:
            raise ValueError("No se encontró etapa destino principal")

        # Validar pesos. Cuantizamos a 2 decimales y damos tolerancia de
        # 0.01 kg para absorber errores de redondeo de float (132.65 +
        # 132.65 puede dar 265.30000000000002 al deserializar JSON).
        from decimal import ROUND_HALF_UP
        cuant = Decimal("0.01")
        peso_principal = Decimal(data.peso_destino_principal_kg).quantize(cuant, rounding=ROUND_HALF_UP)
        peso_alternativo = Decimal(data.peso_destino_alternativo_kg).quantize(cuant, rounding=ROUND_HALF_UP)
        peso_total = (peso_principal + peso_alternativo).quantize(cuant, rounding=ROUND_HALF_UP)
        if lote.peso_entrada_kg:
            limite = Decimal(lote.peso_entrada_kg).quantize(cuant, rounding=ROUND_HALF_UP) + cuant
            if peso_total > limite:
                raise ValueError(
                    f"La suma de pesos ({peso_total} kg) excede el peso del lote ({lote.peso_entrada_kg} kg)"
                )
        data.peso_destino_principal_kg = peso_principal
        data.peso_destino_alternativo_kg = peso_alternativo

        # Finalizar la etapa actual del lote principal
        lote_etapa = (
            self.db.query(LoteEtapa)
            .filter(LoteEtapa.lote_id == lote_id, LoteEtapa.etapa_id == etapa_id)
            .first()
        )

        if lote_etapa:
            lote_etapa.estado = "completado"
            lote_etapa.fecha_fin = datetime.utcnow()
            lote_etapa.peso_kg = data.peso_destino_principal_kg
            if data.observaciones_principal:
                lote_etapa.observaciones = (lote_etapa.observaciones or "") + f"\n{data.observaciones_principal}"

        # Liberar todas las máquinas asignadas
        if lote_etapa:
            maquinas_asignadas = (
                self.db.query(LoteEtapaMaquina)
                .filter(
                    LoteEtapaMaquina.lote_etapa_id == lote_etapa.id,
                    LoteEtapaMaquina.fecha_liberacion.is_(None)
                )
                .all()
            )
            for lem in maquinas_asignadas:
                lem.fecha_liberacion = datetime.utcnow()
                maquina = self.get_maquina(lem.maquina_id)
                if maquina:
                    maquina.estado = "disponible"

            # Compatibilidad: también liberar maquina_id legacy si existe
            if lote_etapa.maquina_id and not maquinas_asignadas:
                maquina = self.get_maquina(lote_etapa.maquina_id)
                if maquina:
                    maquina.estado = "disponible"

        # Actualizar el lote principal - mover a etapa destino principal
        lote.etapa_actual_id = etapa_principal.id
        lote.peso_entrada_kg = data.peso_destino_principal_kg  # Actualizar peso

        # Agregar nota de división
        nota_division = f"[División en {etapa.nombre}] {data.peso_destino_principal_kg}kg → {etapa_principal.nombre}"
        lote.notas_internas = (lote.notas_internas or "") + f"\n{datetime.utcnow()}: {nota_division}"

        # Manejar canastos del lote principal
        todos_ids_usados: List[UUID] = []
        if data.canastos_ids_principal:
            todos_ids_usados.extend(data.canastos_ids_principal)
        if data.canastos_ids_alternativo:
            todos_ids_usados.extend(data.canastos_ids_alternativo)
        # Liberar canastos no reasignados a ningún branch
        self._liberar_canastos_selectivo(lote.id, todos_ids_usados, usuario_id)
        # Asignar canastos del branch principal
        if data.canastos_ids_principal:
            self._asignar_canastos(lote.id, etapa_principal.id, data.canastos_ids_principal, usuario_id)

        lote_secundario = None

        # Si hay peso para destino alternativo, crear sub-lote
        if data.peso_destino_alternativo_kg > 0 and etapa_alternativa:
            # Generar número de sub-lote único. El parent puede haber sido
            # dividido antes y el `-B` previo seguir existiendo (activo o
            # archivado por reunificación en FIN) — el UNIQUE sobre `numero`
            # es a nivel DB y no filtra por archivado. Probamos -B, -C, ...
            # y, si se agotan las letras, caemos a -B1, -B2, ...
            numero_sublote = self._generar_numero_sublote(lote.numero)

            lote_secundario = LoteProduccion(
                numero=numero_sublote,
                cliente_id=lote.cliente_id,
                pedido_id=lote.pedido_id,
                tipo_servicio=lote.tipo_servicio,
                tipo_lote="relevado",  # Marcamos como relevado/sub-lote
                lote_padre_id=lote.id,  # Referencia al lote original
                # El sub-lote queda pendiente: el operario tiene que apretar
                # "Iniciar" en la posta destino, igual que el lote principal.
                estado=EstadoLote.PENDIENTE.value,
                prioridad=lote.prioridad,
                etapa_actual_id=etapa_alternativa.id,
                peso_entrada_kg=data.peso_destino_alternativo_kg,
                cantidad_prendas=None,  # No se puede dividir cantidad exacta de prendas
                fecha_compromiso=lote.fecha_compromiso,
                fecha_ingreso=datetime.utcnow(),
                fecha_inicio_proceso=None,
                creado_por_id=usuario_id,
                descripcion=f"Sub-lote de {lote.numero} - División en {etapa.nombre}",
                notas_internas=data.observaciones_alternativo or f"Creado por división en etapa {etapa.nombre}",
                notas_cliente=lote.notas_cliente,
            )

            self.db.add(lote_secundario)
            self.db.flush()

            # Crear registros de etapas para el sub-lote, todas en estado
            # "pendiente" (incluida la etapa alternativa donde aterriza).
            etapas_activas = self.get_etapas(solo_activas=True)
            etapa_alt_orden = etapa_alternativa.orden

            for i, e in enumerate(etapas_activas):
                if e.orden >= etapa_alt_orden:
                    lote_etapa_nuevo = LoteEtapa(
                        lote_id=lote_secundario.id,
                        etapa_id=e.id,
                        orden=i,
                        estado="pendiente",
                    )
                    self.db.add(lote_etapa_nuevo)

            # Asignar canastos al sub-lote
            if data.canastos_ids_alternativo:
                self._asignar_canastos(
                    lote_secundario.id,
                    etapa_alternativa.id,
                    data.canastos_ids_alternativo,
                    usuario_id,
                )

        self.db.commit()
        self.db.refresh(lote)

        # Log de la operación
        self.log_service.registrar(
            db=self.db,
            usuario_id=usuario_id,
            accion="dividir_lote",
            modulo="produccion",
            entidad_tipo="LoteProduccion",
            entidad_id=lote.id,
            datos_nuevos={
                "peso_principal": float(data.peso_destino_principal_kg),
                "peso_alternativo": float(data.peso_destino_alternativo_kg),
                "etapa_division": etapa.nombre,
                "destino_principal": etapa_principal.nombre,
                "destino_alternativo": etapa_alternativa.nombre if etapa_alternativa else None,
                "sublote_creado": lote_secundario.numero if lote_secundario else None,
            },
        )

        # Preparar respuesta
        lote_principal_list = LoteProduccionList(
            id=lote.id,
            numero=lote.numero,
            cliente_nombre=lote.cliente.razon_social if lote.cliente else None,
            tipo_servicio=lote.tipo_servicio,
            estado=lote.estado,
            prioridad=lote.prioridad,
            etapa_actual_nombre=etapa_principal.nombre,
            etapa_actual_color=etapa_principal.color,
            peso_entrada_kg=lote.peso_entrada_kg,
            fecha_ingreso=lote.fecha_ingreso,
            fecha_compromiso=lote.fecha_compromiso,
            esta_atrasado=lote.esta_atrasado,
            porcentaje_avance=lote.porcentaje_avance,
        )

        lote_secundario_list = None
        if lote_secundario:
            self.db.refresh(lote_secundario)
            lote_secundario_list = LoteProduccionList(
                id=lote_secundario.id,
                numero=lote_secundario.numero,
                cliente_nombre=lote.cliente.razon_social if lote.cliente else None,
                tipo_servicio=lote_secundario.tipo_servicio,
                estado=lote_secundario.estado,
                prioridad=lote_secundario.prioridad,
                etapa_actual_nombre=etapa_alternativa.nombre,
                etapa_actual_color=etapa_alternativa.color,
                peso_entrada_kg=lote_secundario.peso_entrada_kg,
                fecha_ingreso=lote_secundario.fecha_ingreso,
                fecha_compromiso=lote_secundario.fecha_compromiso,
                esta_atrasado=False,
                porcentaje_avance=0,
            )

        return DividirLoteResponse(
            lote_principal=lote_principal_list,
            lote_secundario=lote_secundario_list,
            mensaje=f"Lote dividido correctamente. {data.peso_destino_principal_kg}kg → {etapa_principal.nombre}"
                    + (f", {data.peso_destino_alternativo_kg}kg → {etapa_alternativa.nombre}" if lote_secundario else ""),
            etapa_destino_principal=etapa_principal.nombre,
            etapa_destino_alternativo=etapa_alternativa.nombre if etapa_alternativa and lote_secundario else None,
        )
