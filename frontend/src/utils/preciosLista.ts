import { ProductoConPrecio } from '@/types/produccion-v2';

/** Indica si el producto está en la lista de precios del cliente con un precio válido. */
export const tienePrecioEnLista = (p: ProductoConPrecio): boolean =>
  p.tiene_precio && Number(p.precio_unitario) > 0;

export const mensajeSinPrecio = (p: ProductoConPrecio): string =>
  `"${p.producto_nombre}" no tiene precio en la lista del cliente. Agregalo a la lista de precios antes de usarlo.`;
