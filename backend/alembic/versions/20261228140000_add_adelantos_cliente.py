"""Agregar tablas adelantos_cliente y consumos_adelanto

Hoteles con precompra: cargan plata por adelantado y a medida que se
emiten remitos se descuenta del saldo (FIFO entre varios adelantos).
Usado por el semáforo del cliente y para bloquear la emisión al agotarse.

Revision ID: 20261228140000
Revises: 20261105100000
Create Date: 2026-12-28
"""

from alembic import op


revision = "20261228140000"
# Merge de ramas: en prod convivian dos cabezas (20261105100000 de main y
# 20261027120000 de la rama arreglos-vero). Ambas se aplicaron por separado
# y todas sus migraciones son idempotentes (CREATE TABLE IF NOT EXISTS /
# ADD COLUMN IF NOT EXISTS), asi que al correr alembic upgrade head desde
# cualquiera de las dos puntas el otro lado no rompe.
down_revision = ("20261105100000", "20261027120000")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS adelantos_cliente (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            cliente_id UUID NOT NULL REFERENCES clientes(id),
            monto_inicial NUMERIC(14, 2) NOT NULL,
            saldo_restante NUMERIC(14, 2) NOT NULL,
            fecha_deposito DATE NOT NULL,
            medio_pago VARCHAR(30) NOT NULL,
            cuenta_destino_id UUID REFERENCES cuentas_bancarias(id),
            referencia_pago VARCHAR(100),
            movimiento_tesoreria_id UUID REFERENCES movimientos_tesoreria(id),
            movimiento_cc_id UUID REFERENCES movimientos_cuenta_corriente(id),
            estado VARCHAR(20) NOT NULL DEFAULT 'activo',
            notas TEXT,
            fecha_anulacion TIMESTAMP,
            motivo_anulacion TEXT,
            anulado_por_id UUID REFERENCES usuarios(id),
            registrado_por_id UUID NOT NULL REFERENCES usuarios(id),
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_adelantos_cliente_cliente_id "
        "ON adelantos_cliente(cliente_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_adelantos_cliente_estado "
        "ON adelantos_cliente(estado)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS consumos_adelanto (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            adelanto_id UUID NOT NULL REFERENCES adelantos_cliente(id),
            remito_id UUID NOT NULL REFERENCES remitos(id),
            monto_consumido NUMERIC(14, 2) NOT NULL,
            fecha_consumo TIMESTAMP NOT NULL,
            saldo_adelanto_post NUMERIC(14, 2) NOT NULL,
            registrado_por_id UUID NOT NULL REFERENCES usuarios(id),
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMP NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_consumos_adelanto_adelanto_id "
        "ON consumos_adelanto(adelanto_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_consumos_adelanto_remito_id "
        "ON consumos_adelanto(remito_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS consumos_adelanto")
    op.execute("DROP TABLE IF EXISTS adelantos_cliente")
