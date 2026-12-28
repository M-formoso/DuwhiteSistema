# Models module
# Importar todos los modelos aquí para que Alembic los detecte

# Auth
from app.models.usuario import Usuario
from app.models.log_actividad import LogActividad

# Stock
from app.models.categoria_insumo import CategoriaInsumo
from app.models.insumo import Insumo
from app.models.movimiento_stock import MovimientoStock, TipoMovimiento, OrigenMovimiento

# Proveedores
from app.models.proveedor import Proveedor
from app.models.producto_proveedor import ProductoProveedor
from app.models.historial_precios_proveedor import HistorialPreciosProveedor
from app.models.orden_compra import (
    OrdenCompra,
    OrdenCompraDetalle,
    RecepcionCompra,
    RecepcionCompraDetalle,
    EstadoOrdenCompra,
)

# Producción
from app.models.etapa_produccion import EtapaProduccion
from app.models.maquina import Maquina
from app.models.lote_produccion import (
    LoteProduccion,
    LoteEtapa,
    ConsumoInsumoLote,
    EstadoLote,
    PrioridadLote,
    TipoServicio as TipoServicioLote,
    TipoLote,
)
from app.models.orden_produccion import (
    OrdenProduccion,
    AsignacionEmpleadoOP,
    IncidenciaProduccion,
    EstadoOrdenProduccion,
    PrioridadOrden,
)
from app.models.canasto import (
    Canasto,
    LoteCanasto,
    EstadoCanasto,
)
from app.models.producto_lavado import (
    ProductoLavado,
    PrecioProductoLavado,
    CategoriaProductoLavado,
)
from app.models.remito import (
    Remito,
    DetalleRemito,
    EstadoRemito,
    TipoRemito,
)

# Clientes
from app.models.cliente import Cliente, TipoCliente, CondicionIVA
from app.models.titular_fiscal import TitularFiscal
from app.models.pedido import Pedido, DetallePedido, EstadoPedido, TipoEntrega
from app.models.cuenta_corriente import (
    MovimientoCuentaCorriente,
    Recibo,
    DetalleRecibo,
    TipoMovimientoCC,
    MedioPago,
)
from app.models.aplicacion_pago import AplicacionPagoFactura
from app.models.adelanto_cliente import (
    AdelantoCliente,
    ConsumoAdelanto,
    EstadoAdelanto,
)
from app.models.lista_precios import (
    ListaPrecios,
    Servicio,
    ItemListaPrecios,
    TipoServicio,
    UnidadCobro,
)

# Finanzas
from app.models.caja import (
    Caja,
    MovimientoCaja,
    GastoRecurrente,
    EstadoCaja,
    TipoMovimientoCaja,
    CategoriaMovimiento,
)
from app.models.cuenta_bancaria import (
    CuentaBancaria,
    MovimientoBancario,
    TipoCuenta,
    TipoMovimientoBanco,
)
from app.models.cuenta_corriente_proveedor import (
    MovimientoCuentaCorrienteProveedor,
    OrdenPago,
    DetalleOrdenPago,
    ImputacionPagoProveedor,
    TipoMovimientoCCProveedor,
    EstadoOrdenPago,
)
from app.models.conciliacion_bancaria import (
    ConciliacionBancaria,
    ItemConciliacion,
    EstadoConciliacion,
)

# Empleados
from app.models.empleado import (
    Empleado,
    Asistencia,
    JornadaLaboral,
    MovimientoNomina,
    Liquidacion,
    TipoEmpleado,
    TipoContrato,
    EstadoEmpleado,
    TipoAsistencia,
    TipoMovimientoNomina,
)

# Costos
from app.models.costo import (
    CostoFijo,
    CostoVariable,
    TarifaServicio,
    AnalisisCostoLote,
    ParametroCosto,
    TipoCosto,
    CategoriaCosto,
)

# Liquidaciones
from app.models.liquidacion import (
    LiquidacionPedido,
    DetalleLiquidacion,
    EstadoLiquidacion,
)

# Tesorería
from app.models.tesoreria import (
    Cheque,
    MovimientoTesoreria,
)

# Configuración
from app.models.configuracion_sistema import ConfiguracionSistema

# Geolocalización (catálogo local sincronizado con GeoTrackers)
from app.models.vehiculo import Vehiculo

# Facturación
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
