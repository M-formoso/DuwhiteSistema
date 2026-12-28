"""
Modelo de Adelanto/Acopio de Cliente.

Caso de uso: hoteles que pagan por adelantado un monto grande (ej. $20M)
contra el que luego se descuentan los remitos. El sistema consume de los
adelantos FIFO (primero en entrar, primero en salir), muestra el saldo
restante con semáforo y bloquea la emisión de remitos cuando se agota
(salvo override explícito de admin).
"""

from enum import Enum
from sqlalchemy import Column, String, Numeric, Text, Date, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.base import BaseModelMixin


class EstadoAdelanto(str, Enum):
    """Estado del adelanto."""
    ACTIVO = "activo"       # Tiene saldo restante
    AGOTADO = "agotado"     # Saldo = 0, ya se consumió entero
    ANULADO = "anulado"     # Revertido manualmente


class AdelantoCliente(Base, BaseModelMixin):
    """
    Adelanto depositado por un cliente. Se consume FIFO contra remitos.
    """
    __tablename__ = "adelantos_cliente"

    cliente_id = Column(UUID(as_uuid=True), ForeignKey("clientes.id"), nullable=False, index=True)

    monto_inicial = Column(Numeric(14, 2), nullable=False)
    saldo_restante = Column(Numeric(14, 2), nullable=False)

    fecha_deposito = Column(Date, nullable=False)
    medio_pago = Column(String(30), nullable=False)  # efectivo, transferencia, cheque
    cuenta_destino_id = Column(
        UUID(as_uuid=True),
        ForeignKey("cuentas_bancarias.id"),
        nullable=True,
    )
    referencia_pago = Column(String(100), nullable=True)

    # Vínculos con el impacto contable generado al cargarlo
    movimiento_tesoreria_id = Column(
        UUID(as_uuid=True),
        ForeignKey("movimientos_tesoreria.id"),
        nullable=True,
    )
    movimiento_cc_id = Column(
        UUID(as_uuid=True),
        ForeignKey("movimientos_cuenta_corriente.id"),
        nullable=True,
    )

    estado = Column(String(20), nullable=False, default=EstadoAdelanto.ACTIVO.value, index=True)

    notas = Column(Text, nullable=True)

    # Anulación
    fecha_anulacion = Column(DateTime, nullable=True)
    motivo_anulacion = Column(Text, nullable=True)
    anulado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=True)

    registrado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)

    # Relaciones
    cliente = relationship("Cliente", foreign_keys=[cliente_id])
    cuenta_destino = relationship("CuentaBancaria", foreign_keys=[cuenta_destino_id])
    movimiento_tesoreria = relationship("MovimientoTesoreria", foreign_keys=[movimiento_tesoreria_id])
    movimiento_cc = relationship("MovimientoCuentaCorriente", foreign_keys=[movimiento_cc_id])
    registrado_por = relationship("Usuario", foreign_keys=[registrado_por_id])
    anulado_por = relationship("Usuario", foreign_keys=[anulado_por_id])
    consumos = relationship("ConsumoAdelanto", back_populates="adelanto", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<AdelantoCliente cliente={self.cliente_id} ${self.saldo_restante}/{self.monto_inicial}>"

    @property
    def porcentaje_restante(self) -> float:
        """0-100. Base para el semáforo (verde >30, amarillo 10-30, rojo <10)."""
        if not self.monto_inicial or float(self.monto_inicial) == 0:
            return 0.0
        return round(float(self.saldo_restante) / float(self.monto_inicial) * 100, 1)


class ConsumoAdelanto(Base, BaseModelMixin):
    """
    Trazabilidad de cada descuento aplicado desde un adelanto.
    Cada remito puede consumir de 1+ adelantos (ej. agota uno viejo y arranca
    con el siguiente). Un consumo apunta a (adelanto, remito, monto).
    """
    __tablename__ = "consumos_adelanto"

    adelanto_id = Column(
        UUID(as_uuid=True),
        ForeignKey("adelantos_cliente.id"),
        nullable=False,
        index=True,
    )
    remito_id = Column(UUID(as_uuid=True), ForeignKey("remitos.id"), nullable=False, index=True)

    monto_consumido = Column(Numeric(14, 2), nullable=False)
    fecha_consumo = Column(DateTime, nullable=False)

    # Snapshot del saldo del adelanto después de este consumo (debug/auditoría).
    saldo_adelanto_post = Column(Numeric(14, 2), nullable=False)

    registrado_por_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id"), nullable=False)

    adelanto = relationship("AdelantoCliente", back_populates="consumos")
    remito = relationship("Remito", foreign_keys=[remito_id])
    registrado_por = relationship("Usuario", foreign_keys=[registrado_por_id])

    def __repr__(self) -> str:
        return f"<ConsumoAdelanto adelanto={self.adelanto_id} remito={self.remito_id} -${self.monto_consumido}>"
