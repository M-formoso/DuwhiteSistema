"""
Router principal de la API v1.
Registra todos los endpoints de los módulos.
"""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    usuarios,
    categorias_insumo,
    insumos,
    proveedores,
    ordenes_compra,
    produccion,
    clientes,
    titulares_fiscales,
    pedidos,
    finanzas,
    empleados,
    costos,
    reportes,
    dashboard,
    seed,
    servicios,
    historial_lavados,
    cuenta_corriente_proveedor,
    cuenta_corriente_cliente,
    ordenes_pago,
    conciliacion_bancaria,
    tesoreria,
    liquidaciones,
    canastos,
    productos_lavado,
    remitos,
    facturas,
    aplicaciones_pago,
    cobranzas,
    recoleccion,
    configuracion,
    geotrackers,
    adelantos_cliente,
)

api_router = APIRouter()

# Autenticación
api_router.include_router(
    auth.router,
    prefix="/auth",
    tags=["Autenticación"],
)

# Usuarios
api_router.include_router(
    usuarios.router,
    prefix="/usuarios",
    tags=["Usuarios"],
)

# Stock - Categorías
api_router.include_router(
    categorias_insumo.router,
    prefix="/categorias-insumo",
    tags=["Stock - Categorías"],
)

# Stock - Insumos
api_router.include_router(
    insumos.router,
    prefix="/insumos",
    tags=["Stock - Insumos"],
)

# Proveedores
api_router.include_router(
    proveedores.router,
    prefix="/proveedores",
    tags=["Proveedores"],
)

# Órdenes de Compra
api_router.include_router(
    ordenes_compra.router,
    prefix="/ordenes-compra",
    tags=["Órdenes de Compra"],
)

# Producción
api_router.include_router(
    produccion.router,
    prefix="/produccion",
    tags=["Producción"],
)

# Clientes
api_router.include_router(
    clientes.router,
    prefix="/clientes",
    tags=["Clientes"],
)

# Titulares Fiscales
api_router.include_router(
    titulares_fiscales.router,
    prefix="/titulares-fiscales",
    tags=["Titulares Fiscales"],
)

# Pedidos
api_router.include_router(
    pedidos.router,
    prefix="/pedidos",
    tags=["Pedidos"],
)

# Finanzas
api_router.include_router(
    finanzas.router,
    prefix="/finanzas",
    tags=["Finanzas"],
)

# Empleados
api_router.include_router(
    empleados.router,
    prefix="/empleados",
    tags=["Empleados"],
)

# Costos
api_router.include_router(
    costos.router,
    prefix="/costos",
    tags=["Costos"],
)

# Reportes
api_router.include_router(
    reportes.router,
    prefix="/reportes",
    tags=["Reportes"],
)

# Dashboard
api_router.include_router(
    dashboard.router,
    prefix="/dashboard",
    tags=["Dashboard"],
)

# Seed (datos de prueba)
api_router.include_router(
    seed.router,
    prefix="/seed",
    tags=["Seed"],
)

# Servicios y Listas de Precios
api_router.include_router(
    servicios.router,
    prefix="/servicios",
    tags=["Servicios y Listas de Precios"],
)

# Historial de Lavados (ex-Actividades)
api_router.include_router(
    historial_lavados.router,
    prefix="/historial-lavados",
    tags=["Historial de Lavados"],
)

# Cuenta Corriente Proveedores
api_router.include_router(
    cuenta_corriente_proveedor.router,
    prefix="/proveedores/cuenta-corriente",
    tags=["Cuenta Corriente Proveedores"],
)

# Cuenta Corriente Clientes
api_router.include_router(
    cuenta_corriente_cliente.router,
    prefix="/clientes/cuenta-corriente",
    tags=["Cuenta Corriente Clientes"],
)

# Adelantos / Precompra de Clientes
api_router.include_router(
    adelantos_cliente.router,
    tags=["Adelantos Cliente"],
)

# Aplicaciones pago↔factura
api_router.include_router(
    aplicaciones_pago.router,
    tags=["Aplicaciones Pago"],
)

# Cobranzas (aging, dashboard, compensación)
api_router.include_router(
    cobranzas.router,
    prefix="/cobranzas",
    tags=["Cobranzas"],
)

# Órdenes de Pago
api_router.include_router(
    ordenes_pago.router,
    prefix="/ordenes-pago",
    tags=["Órdenes de Pago"],
)

# Conciliación Bancaria
api_router.include_router(
    conciliacion_bancaria.router,
    prefix="/conciliacion-bancaria",
    tags=["Conciliación Bancaria"],
)

# Tesorería
api_router.include_router(
    tesoreria.router,
    prefix="/tesoreria",
    tags=["Tesorería"],
)

# Liquidaciones
api_router.include_router(
    liquidaciones.router,
    prefix="/liquidaciones",
    tags=["Liquidaciones"],
)

# Canastos (Producción v2)
api_router.include_router(
    canastos.router,
    prefix="/produccion/canastos",
    tags=["Producción - Canastos"],
)

# Productos de Lavado (Producción v2)
api_router.include_router(
    productos_lavado.router,
    prefix="/produccion/productos-lavado",
    tags=["Producción - Productos de Lavado"],
)

# Remitos (Producción v2)
api_router.include_router(
    remitos.router,
    prefix="/remitos",
    tags=["Remitos"],
)

# Facturación (A/B + NC/ND)
api_router.include_router(
    facturas.router,
    prefix="/facturas",
    tags=["Facturación"],
)

# Recolección (chico que retira la ropa del cliente)
api_router.include_router(
    recoleccion.router,
    prefix="/recoleccion",
    tags=["Recolección"],
)

# Configuración del sistema (singleton: datos de empresa)
api_router.include_router(
    configuracion.router,
    prefix="/configuracion",
    tags=["Configuración"],
)

# GeoTrackers (geolocalización de flota — proxy a www.geotrackers.com.ar)
api_router.include_router(
    geotrackers.router,
    prefix="/geotrackers",
    tags=["Geolocalización"],
)
