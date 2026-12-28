/**
 * Tipos de Adelantos / Precompra de Cliente.
 */

export type EstadoAdelanto = 'activo' | 'agotado' | 'anulado';
export type SemaforoAdelanto = 'verde' | 'amarillo' | 'rojo' | 'agotado' | 'sin_adelanto';

export interface Adelanto {
  id: string;
  cliente_id: string;
  cliente_nombre: string | null;
  monto_inicial: number;
  saldo_restante: number;
  porcentaje_restante: number;  // 0-100
  fecha_deposito: string;       // YYYY-MM-DD
  medio_pago: string;           // efectivo | transferencia | cheque
  cuenta_destino_id: string | null;
  cuenta_destino_nombre: string | null;
  referencia_pago: string | null;
  estado: EstadoAdelanto;
  notas: string | null;
  registrado_por_id: string;
  registrado_por_nombre: string | null;
  created_at: string;
  fecha_anulacion: string | null;
  motivo_anulacion: string | null;
}

export interface ConsumoAdelanto {
  id: string;
  adelanto_id: string;
  remito_id: string;
  remito_numero: string | null;
  monto_consumido: number;
  fecha_consumo: string;
  saldo_adelanto_post: number;
}

export interface AdelantoDetalle extends Adelanto {
  consumos: ConsumoAdelanto[];
}

export interface ClienteAdelantosResumen {
  cliente_id: string;
  saldo_total_restante: number;
  monto_total_inicial: number;
  porcentaje_restante: number;
  semaforo: SemaforoAdelanto;
  cantidad_adelantos_activos: number;
}

export interface AdelantoCreatePayload {
  cliente_id: string;
  monto: number;
  fecha_deposito: string;
  medio_pago: string;
  cuenta_destino_id?: string | null;
  referencia_pago?: string | null;
  notas?: string | null;
}
