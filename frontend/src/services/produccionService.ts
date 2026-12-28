/**
 * Servicio de Producción (Lotes, Etapas, Kanban)
 */

import api from './api';
import type {
  EtapaProduccion,
  Maquina,
  LoteProduccion,
  LoteProduccionList,
  LoteProduccionCreate,
  LoteEtapa,
  ConsumoInsumoLote,
  KanbanBoard,
  EstadoLote,
  PrioridadLote,
} from '@/types/produccion';
import type { PaginatedResponse } from '@/types/auth';

// ==================== OPERARIOS Y PIN ====================

export interface ValidarPinResponse {
  valido: boolean;
  operario_id: string;
  operario_nombre: string;
  mensaje?: string;
}

export async function getOperariosConPin(): Promise<{
  id: string;
  nombre: string;
  rol: string;
}[]> {
  const response = await api.get('/produccion/operarios');
  return response.data;
}

export async function validarPin(
  operarioId: string,
  pin: string
): Promise<ValidarPinResponse> {
  const response = await api.post('/produccion/validar-pin', {
    operario_id: operarioId,
    pin,
  });
  return response.data;
}

export interface IdentificarPorPinResponse {
  valido: boolean;
  operario_id: string | null;
  operario_nombre: string | null;
  mensaje?: string | null;
}

export async function identificarPorPin(
  pin: string
): Promise<IdentificarPorPinResponse> {
  const response = await api.post('/produccion/identificar-por-pin', { pin });
  return response.data;
}

// ==================== KANBAN ====================

export async function getKanbanBoard(): Promise<KanbanBoard> {
  const response = await api.get('/produccion/kanban');
  return response.data;
}

// ==================== PORTAL CLIENTE ====================

export async function getMiKanban(): Promise<KanbanBoard> {
  const response = await api.get('/produccion/mi-kanban');
  return response.data;
}

export interface MiHistorialLote {
  id: string;
  numero: string;
  fecha_ingreso: string | null;
  fecha_fin_proceso: string | null;
  peso_entrada_kg: number | null;
  peso_salida_kg: number | null;
  cantidad_prendas: number | null;
  descripcion: string | null;
  estado: string;
}

export async function getMiHistorial(params?: {
  fecha_desde?: string;
  fecha_hasta?: string;
  skip?: number;
  limit?: number;
}): Promise<PaginatedResponse<MiHistorialLote>> {
  const response = await api.get('/produccion/mi-historial', { params });
  return response.data;
}

// Seguimiento del lote del cliente logueado. El backend decide qué fase
// mostrar (recolección vs entrega) según el estado actual del lote.
export interface SeguimientoLoteVehiculo {
  id: string;
  patente: string;
  nombre: string | null;
}

export interface SeguimientoLoteUbicacion {
  lat: number;
  lng: number;
  velocidad: number | null;
  fecha: string | null;
  direccion: string | null;
}

export interface SeguimientoLoteResponse {
  lote_id: string;
  lote_numero: string;
  estado: string;
  tipo_seguimiento: 'recoleccion' | 'entrega' | null;
  vehiculo: SeguimientoLoteVehiculo | null;
  ubicacion: SeguimientoLoteUbicacion | null;
  mensaje: string | null;
}

export async function getSeguimientoMiLote(
  loteId: string,
): Promise<SeguimientoLoteResponse> {
  const response = await api.get(`/produccion/mis-lotes/${loteId}/seguimiento`);
  return response.data;
}

export interface PedidoEnCamino {
  id: string;
  numero: string;
  cliente_id: string;
  cliente_nombre: string | null;
  fecha_pedido: string | null;
  fecha_retiro: string | null;
  fecha_entrega_estimada: string | null;
  total: number;
  notas: string | null;
}

export async function getPedidosEnCamino(): Promise<PedidoEnCamino[]> {
  const response = await api.get('/produccion/pedidos-en-camino');
  return response.data;
}

// ==================== ETAPAS ====================

export async function getEtapas(soloActivas: boolean = true): Promise<EtapaProduccion[]> {
  const response = await api.get('/produccion/etapas', {
    params: { solo_activas: soloActivas },
  });
  return response.data;
}

export async function getEtapasLista(): Promise<{
  id: string;
  codigo: string;
  nombre: string;
  color: string;
  orden: number;
  tiempo_estimado_minutos?: number;
}[]> {
  const response = await api.get('/produccion/etapas/lista');
  return response.data;
}

export async function createEtapa(data: Partial<EtapaProduccion>): Promise<EtapaProduccion> {
  const response = await api.post('/produccion/etapas', data);
  return response.data;
}

export async function updateEtapa(id: string, data: Partial<EtapaProduccion>): Promise<EtapaProduccion> {
  const response = await api.put(`/produccion/etapas/${id}`, data);
  return response.data;
}

// ==================== MÁQUINAS ====================

export async function getMaquinas(params?: {
  tipo?: string;
  estado?: string;
}): Promise<Maquina[]> {
  const response = await api.get('/produccion/maquinas', { params });
  return response.data;
}

export async function getMaquinasLista(tipo?: string): Promise<{
  id: string;
  codigo: string;
  nombre: string;
  tipo: string;
  estado: string;
  capacidad_kg: number | null;
}[]> {
  const response = await api.get('/produccion/maquinas/lista', {
    params: { tipo },
  });
  return response.data;
}

export async function getMaquinasDisponibles(tipo?: string): Promise<{
  id: string;
  codigo: string;
  nombre: string;
  tipo: string;
  estado: string;
  capacidad_kg: number | null;
}[]> {
  const response = await api.get('/produccion/maquinas/disponibles', {
    params: { tipo },
  });
  return response.data;
}

export async function verificarMaquinaEnUso(maquinaId: string): Promise<{
  en_uso: boolean;
  lote_id?: string;
  lote_numero?: string;
  etapa_id?: string;
  fecha_inicio?: string;
}> {
  const response = await api.get(`/produccion/maquinas/${maquinaId}/en-uso`);
  return response.data;
}

export async function createMaquina(data: Partial<Maquina>): Promise<Maquina> {
  const response = await api.post('/produccion/maquinas', data);
  return response.data;
}

export async function updateMaquina(id: string, data: Partial<Maquina>): Promise<Maquina> {
  const response = await api.put(`/produccion/maquinas/${id}`, data);
  return response.data;
}

// ==================== LOTES ====================

export async function getLotes(params?: {
  skip?: number;
  limit?: number;
  estado?: EstadoLote;
  etapa_id?: string;
  cliente_id?: string;
  prioridad?: PrioridadLote;
  fecha_desde?: string;
  fecha_hasta?: string;
  solo_atrasados?: boolean;
}): Promise<PaginatedResponse<LoteProduccionList>> {
  const response = await api.get('/produccion/lotes', { params });
  return response.data;
}

export async function getLote(id: string): Promise<LoteProduccion> {
  const response = await api.get(`/produccion/lotes/${id}`);
  return response.data;
}

export async function createLote(data: LoteProduccionCreate): Promise<LoteProduccion> {
  const response = await api.post('/produccion/lotes', data);
  return response.data;
}

export async function updateLote(id: string, data: Partial<LoteProduccionCreate>): Promise<LoteProduccion> {
  const response = await api.put(`/produccion/lotes/${id}`, data);
  return response.data;
}

export async function deleteLote(id: string): Promise<{ message: string }> {
  const response = await api.delete(`/produccion/lotes/${id}`);
  return response.data;
}

// ==================== LOTES ARCHIVADOS ====================

export interface LoteArchivado {
  id: string;
  numero: string;
  cliente_nombre: string | null;
  estado: EstadoLote;
  etapa_actual_codigo: string | null;
  etapa_actual_nombre: string | null;
  peso_entrada_kg: string | number | null;
  fecha_ingreso: string;
  archivado_at: string;
  tiene_remito: boolean;
}

export async function getLotesArchivados(params?: {
  skip?: number;
  limit?: number;
  cliente_id?: string;
  etapa_id?: string;
  fecha_desde?: string;
  fecha_hasta?: string;
}): Promise<PaginatedResponse<LoteArchivado>> {
  const response = await api.get('/produccion/lotes/archivados', { params });
  return response.data;
}

export async function desarchivarLote(id: string): Promise<{ mensaje: string }> {
  const response = await api.post(`/produccion/lotes/${id}/desarchivar`);
  return response.data;
}

export interface PurgaResultado {
  dry_run: boolean;
  dias_minimos: number;
  umbral: string;
  lotes_borrados: number;
  lotes_protegidos_por_remito: number;
  numeros_borrados: string[];
  numeros_protegidos: string[];
}

export async function purgarArchivados(params?: {
  dias_minimos?: number;
  dry_run?: boolean;
  max_lotes?: number;
}): Promise<PurgaResultado> {
  const response = await api.post('/produccion/admin/purgar-archivados', null, { params });
  return response.data;
}

export interface LiberarMaquinaResponse {
  ok: boolean;
  maquina_codigo: string;
  asignaciones_cerradas: number;
  legacy_limpiadas: number;
}

export async function liberarMaquinaForzado(
  maquinaId: string,
): Promise<LiberarMaquinaResponse> {
  const response = await api.post(`/produccion/maquinas/${maquinaId}/liberar-forzado`);
  return response.data;
}

export async function getDiagnosticoMaquina(maquinaId: string) {
  const response = await api.get(`/produccion/maquinas/${maquinaId}/diagnostico`);
  return response.data;
}

export interface LoteTrabado {
  lote_id: string;
  lote_numero: string;
  cliente_nombre: string | null;
  etapa_id: string;
  etapa_nombre: string;
  etapa_codigo: string;
  fecha_inicio: string;
  horas_en_etapa: number;
  tiempo_estimado_minutos: number | null;
  maquinas_codigos: string[];
  severidad: 'sospechoso' | 'critico';
}

export async function getLotesTrabados(umbralHoras = 4): Promise<LoteTrabado[]> {
  const response = await api.get('/produccion/diagnostico/lotes-trabados', {
    params: { umbral_horas: umbralHoras },
  });
  return response.data;
}

export interface RevertirAccionResponse {
  ok: boolean;
  accion_revertida: 'iniciar_etapa' | 'finalizar_etapa';
  etapa: string;
  mensaje: string;
}

export async function revertirUltimaAccionLote(
  id: string,
): Promise<RevertirAccionResponse> {
  const response = await api.post(`/produccion/lotes/${id}/revertir-ultima-accion`);
  return response.data;
}

export async function cambiarEstadoLote(
  id: string,
  estado: EstadoLote,
  observaciones?: string
): Promise<{ message: string }> {
  const response = await api.post(`/produccion/lotes/${id}/estado`, {
    estado,
    observaciones,
  });
  return response.data;
}

export async function moverLote(
  id: string,
  etapa_destino_id: string,
  responsable_id?: string,
  observaciones?: string,
  canastos_ids?: string[]
): Promise<{ message: string }> {
  const response = await api.post(`/produccion/lotes/${id}/mover`, {
    etapa_destino_id,
    responsable_id,
    observaciones,
    canastos_ids,
  });
  return response.data;
}

// ==================== ETAPAS DE LOTE ====================

export async function iniciarEtapa(
  loteId: string,
  etapaId: string,
  data?: {
    responsable_id?: string;
    maquina_id?: string;
    maquinas_ids?: string[];
    maquinas_con_kg?: { maquina_id: string; kg: number }[];
    observaciones?: string;
    canastos_ids?: string[];
    peso_kg?: number;
  }
): Promise<LoteEtapa> {
  const response = await api.post(
    `/produccion/lotes/${loteId}/etapas/${etapaId}/iniciar`,
    data || {}
  );
  return response.data;
}

export async function finalizarEtapa(
  loteId: string,
  etapaId: string,
  data?: {
    peso_kg?: number;
    observaciones?: string;
    responsable_id?: string;
    canastos_ids?: string[];
    siguiente_etapa_id?: string;
  }
): Promise<LoteEtapa> {
  const response = await api.post(
    `/produccion/lotes/${loteId}/etapas/${etapaId}/finalizar`,
    data || {}
  );
  return response.data;
}

export async function corregirEtapaEnProceso(
  loteId: string,
  etapaId: string,
  data: {
    peso_entrada_kg?: number | null;
    maquinas_ids?: string[];
    observaciones?: string;
  }
): Promise<LoteEtapa> {
  const response = await api.patch(
    `/produccion/lotes/${loteId}/etapas/${etapaId}/corregir`,
    data
  );
  return response.data;
}

// ==================== CONSUMOS ====================

export async function getConsumosLote(loteId: string): Promise<ConsumoInsumoLote[]> {
  const response = await api.get(`/produccion/lotes/${loteId}/consumos`);
  return response.data;
}

export async function registrarConsumo(
  loteId: string,
  data: {
    insumo_id: string;
    etapa_id?: string;
    cantidad: number;
    unidad: string;
    notas?: string;
  }
): Promise<ConsumoInsumoLote> {
  const response = await api.post(`/produccion/lotes/${loteId}/consumos`, data);
  return response.data;
}

// ==================== LOTE DIRECTO ====================

export interface LoteDirectoCreate {
  cliente_id: string;
  tipo_servicio: string;
  peso_entrada_kg?: number;
  cantidad_prendas?: number;
  monto_cobro: number;
  estado_facturacion: string;
  descripcion?: string;
  concepto?: string;
}

export interface LoteDirectoResponse {
  lote: LoteProduccion;
  movimiento_cc_id: string;
  mensaje: string;
}

export async function crearLoteDirecto(data: LoteDirectoCreate): Promise<LoteDirectoResponse> {
  const response = await api.post('/produccion/lotes/directo', data);
  return response.data;
}

// ==================== BIFURCACIÓN / DIVISIÓN DE LOTES ====================

export interface EtapaBifurcacionInfo {
  permite_bifurcacion: boolean;
  etapa_destino_principal_id: string | null;
  etapa_destino_principal_nombre: string | null;
  etapa_destino_alternativa_id: string | null;
  etapa_destino_alternativa_nombre: string | null;
}

export interface DividirLoteRequest {
  peso_destino_principal_kg: number;
  peso_destino_alternativo_kg?: number;
  canastos_ids_principal?: string[];
  canastos_ids_alternativo?: string[];
  observaciones_principal?: string;
  observaciones_alternativo?: string;
}

export interface DividirLoteResponse {
  lote_principal: LoteProduccionList;
  lote_secundario: LoteProduccionList | null;
  mensaje: string;
  etapa_destino_principal: string;
  etapa_destino_alternativo: string | null;
}

export async function getBifurcacionInfo(etapaId: string): Promise<EtapaBifurcacionInfo> {
  const response = await api.get(`/produccion/etapas/${etapaId}/bifurcacion`);
  return response.data;
}

export async function dividirLote(
  loteId: string,
  etapaId: string,
  data: DividirLoteRequest
): Promise<DividirLoteResponse> {
  const response = await api.post(
    `/produccion/lotes/${loteId}/etapas/${etapaId}/dividir`,
    data
  );
  return response.data;
}

// ==================== EXPORTS ====================

export const produccionService = {
  // Operarios y PIN
  getOperariosConPin,
  validarPin,
  identificarPorPin,
  // Kanban
  getKanbanBoard,
  getPedidosEnCamino,
  // Etapas
  getEtapas,
  getEtapasLista,
  createEtapa,
  updateEtapa,
  // Máquinas
  getMaquinas,
  getMaquinasLista,
  getMaquinasDisponibles,
  verificarMaquinaEnUso,
  liberarMaquinaForzado,
  getDiagnosticoMaquina,
  getLotesTrabados,
  createMaquina,
  updateMaquina,
  // Lotes
  getLotes,
  getLote,
  createLote,
  updateLote,
  deleteLote,
  cambiarEstadoLote,
  revertirUltimaAccionLote,
  moverLote,
  crearLoteDirecto,
  // Etapas de lote
  iniciarEtapa,
  finalizarEtapa,
  corregirEtapaEnProceso,
  // Consumos
  getConsumosLote,
  registrarConsumo,
  // Bifurcación / División
  getBifurcacionInfo,
  dividirLote,
  // Archivados
  getLotesArchivados,
  desarchivarLote,
  purgarArchivados,
  // Portal cliente
  getMiKanban,
  getMiHistorial,
  getSeguimientoMiLote,
};

export default produccionService;
