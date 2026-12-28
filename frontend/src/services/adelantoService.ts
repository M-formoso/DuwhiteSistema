import api from './api';
import type {
  Adelanto,
  AdelantoDetalle,
  AdelantoCreatePayload,
  ClienteAdelantosResumen,
} from '@/types/adelanto';

export async function listarAdelantosCliente(
  clienteId: string,
  soloActivos = false,
): Promise<Adelanto[]> {
  const response = await api.get(`/clientes/${clienteId}/adelantos`, {
    params: { solo_activos: soloActivos },
  });
  return response.data;
}

export async function resumenAdelantosCliente(
  clienteId: string,
): Promise<ClienteAdelantosResumen> {
  const response = await api.get(`/clientes/${clienteId}/adelantos/resumen`);
  return response.data;
}

export async function obtenerAdelanto(adelantoId: string): Promise<AdelantoDetalle> {
  const response = await api.get(`/adelantos/${adelantoId}`);
  return response.data;
}

export async function crearAdelanto(payload: AdelantoCreatePayload): Promise<Adelanto> {
  const response = await api.post('/adelantos', payload);
  return response.data;
}

export async function anularAdelanto(adelantoId: string, motivo: string): Promise<Adelanto> {
  const response = await api.post(`/adelantos/${adelantoId}/anular`, { motivo });
  return response.data;
}

export const adelantoService = {
  listarAdelantosCliente,
  resumenAdelantosCliente,
  obtenerAdelanto,
  crearAdelanto,
  anularAdelanto,
};

export default adelantoService;
