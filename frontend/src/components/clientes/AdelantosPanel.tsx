/**
 * Panel de Adelantos (precompra / acopio) para el detalle de un cliente.
 *
 * Muestra:
 * - Semáforo global del cliente con saldo total restante.
 * - Botón para cargar nuevo adelanto.
 * - Listado compacto de adelantos (activos + agotados + anulados).
 *
 * Qué NO hace (fases siguientes):
 * - Fase 2: el descuento automático al emitir remito.
 * - Fase 3: las notificaciones al cruzar umbrales.
 */

import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  Wallet,
  Plus,
  Loader2,
  AlertTriangle,
  Ban,
} from 'lucide-react';

import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';

import { adelantoService } from '@/services/adelantoService';
import { formatNumber } from '@/utils/formatters';
import { formatDateAR } from '@/lib/utils';
import type { Adelanto, ClienteAdelantosResumen, SemaforoAdelanto } from '@/types/adelanto';
import { CargarAdelantoModal } from './CargarAdelantoModal';
import { useAuthStore } from '@/stores/authStore';

interface Props {
  clienteId: string;
  clienteNombre: string;
}

const SEMAFORO_UI: Record<SemaforoAdelanto, { label: string; ring: string; bar: string; text: string }> = {
  verde: {
    label: 'OK',
    ring: 'ring-emerald-200 bg-emerald-50',
    bar: 'bg-emerald-500',
    text: 'text-emerald-700',
  },
  amarillo: {
    label: 'Por agotarse',
    ring: 'ring-amber-200 bg-amber-50',
    bar: 'bg-amber-500',
    text: 'text-amber-700',
  },
  rojo: {
    label: 'Crítico',
    ring: 'ring-red-200 bg-red-50',
    bar: 'bg-red-500',
    text: 'text-red-700',
  },
  agotado: {
    label: 'Agotado',
    ring: 'ring-gray-200 bg-gray-50',
    bar: 'bg-gray-400',
    text: 'text-gray-700',
  },
  sin_adelanto: {
    label: 'Sin adelantos',
    ring: 'ring-gray-200 bg-gray-50',
    bar: 'bg-gray-300',
    text: 'text-gray-600',
  },
};

const MEDIO_PAGO_LABEL: Record<string, string> = {
  efectivo: 'Efectivo',
  transferencia: 'Transferencia',
  cheque: 'Cheque',
};

export function AdelantosPanel({ clienteId, clienteNombre }: Props) {
  const queryClient = useQueryClient();
  const { user } = useAuthStore();
  const puedeAnular = user?.rol === 'superadmin' || user?.rol === 'administrador';

  const [showCargarModal, setShowCargarModal] = useState(false);
  const [anulandoId, setAnulandoId] = useState<string | null>(null);
  const [motivoAnulacion, setMotivoAnulacion] = useState('');

  const { data: resumen } = useQuery<ClienteAdelantosResumen>({
    queryKey: ['adelantos-resumen', clienteId],
    queryFn: () => adelantoService.resumenAdelantosCliente(clienteId),
  });

  const { data: adelantos = [], isLoading } = useQuery<Adelanto[]>({
    queryKey: ['adelantos-cliente', clienteId],
    queryFn: () => adelantoService.listarAdelantosCliente(clienteId, false),
  });

  const anularMutation = useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string }) =>
      adelantoService.anularAdelanto(id, motivo),
    onSuccess: () => {
      toast.success('Adelanto anulado');
      queryClient.invalidateQueries({ queryKey: ['adelantos-cliente', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['adelantos-resumen', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['cliente', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['estado-cuenta', clienteId] });
      setAnulandoId(null);
      setMotivoAnulacion('');
    },
    onError: (e: any) => {
      toast.error(e?.response?.data?.detail || 'No se pudo anular');
    },
  });

  const semaforo = resumen?.semaforo ?? 'sin_adelanto';
  const semUI = SEMAFORO_UI[semaforo];
  const porcentaje = resumen?.porcentaje_restante ?? 0;

  return (
    <>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <CardTitle className="flex items-center gap-2">
            <Wallet className="h-5 w-5 text-emerald-600" />
            Adelantos / Precompra
          </CardTitle>
          <Button size="sm" onClick={() => setShowCargarModal(true)}>
            <Plus className="h-4 w-4 mr-1" />
            Cargar
          </Button>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* Semáforo global */}
          <div className={`rounded-lg ring-1 ${semUI.ring} p-3`}>
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-xs text-gray-600 font-medium">Saldo disponible</p>
                <p className={`text-2xl font-bold ${semUI.text}`}>
                  ${formatNumber(resumen?.saldo_total_restante ?? 0, 2)}
                </p>
                {resumen && resumen.monto_total_inicial > 0 && (
                  <p className="text-[11px] text-gray-500 mt-0.5">
                    de ${formatNumber(resumen.monto_total_inicial, 2)} depositados ·{' '}
                    {resumen.cantidad_adelantos_activos} adelanto
                    {resumen.cantidad_adelantos_activos === 1 ? '' : 's'} activo
                    {resumen.cantidad_adelantos_activos === 1 ? '' : 's'}
                  </p>
                )}
              </div>
              <Badge className={`${semUI.text} bg-white/70 border`}>{semUI.label}</Badge>
            </div>
            {semaforo !== 'sin_adelanto' && (
              <div className="mt-2">
                <div className="h-2 w-full rounded-full bg-white/70 overflow-hidden">
                  <div
                    className={`h-full ${semUI.bar} transition-all`}
                    style={{ width: `${Math.max(2, Math.min(100, porcentaje))}%` }}
                  />
                </div>
                <p className="text-[11px] text-gray-500 mt-1">
                  {porcentaje.toFixed(1)}% restante
                </p>
              </div>
            )}
          </div>

          {/* Listado */}
          {isLoading ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              Cargando…
            </div>
          ) : adelantos.length === 0 ? (
            <div className="text-center py-6 text-sm text-gray-500">
              Todavía no hay adelantos cargados.
            </div>
          ) : (
            <div className="space-y-2">
              {adelantos.map((a) => (
                <AdelantoRow
                  key={a.id}
                  adelanto={a}
                  puedeAnular={puedeAnular}
                  onAnular={() => {
                    setAnulandoId(a.id);
                    setMotivoAnulacion('');
                  }}
                />
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <CargarAdelantoModal
        clienteId={clienteId}
        clienteNombre={clienteNombre}
        open={showCargarModal}
        onClose={() => setShowCargarModal(false)}
      />

      {/* Modal de anulación */}
      <Dialog open={!!anulandoId} onOpenChange={(v) => !v && setAnulandoId(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-700">
              <AlertTriangle className="h-5 w-5" />
              Anular adelanto
            </DialogTitle>
            <p className="text-xs text-muted-foreground">
              Revierte el movimiento de cuenta corriente y marca el ingreso de tesorería como anulado.
              No se puede anular si ya tuvo consumos imputados a remitos.
            </p>
          </DialogHeader>
          <div className="space-y-2 py-2">
            <Label htmlFor="motivo-anul">Motivo *</Label>
            <Textarea
              id="motivo-anul"
              value={motivoAnulacion}
              onChange={(e) => setMotivoAnulacion(e.target.value)}
              rows={3}
              placeholder="Explicá por qué anulás este adelanto"
              autoFocus
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAnulandoId(null)}>
              Cancelar
            </Button>
            <Button
              variant="destructive"
              disabled={motivoAnulacion.trim().length < 3 || anularMutation.isPending}
              onClick={() =>
                anulandoId &&
                anularMutation.mutate({ id: anulandoId, motivo: motivoAnulacion.trim() })
              }
            >
              {anularMutation.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Anular
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function AdelantoRow({
  adelanto,
  puedeAnular,
  onAnular,
}: {
  adelanto: Adelanto;
  puedeAnular: boolean;
  onAnular: () => void;
}) {
  const esActivo = adelanto.estado === 'activo';
  const esAnulado = adelanto.estado === 'anulado';
  const porc = adelanto.porcentaje_restante;
  const barColor =
    porc >= 30 ? 'bg-emerald-500' : porc >= 10 ? 'bg-amber-500' : porc > 0 ? 'bg-red-500' : 'bg-gray-400';

  return (
    <div
      className={`rounded-lg border p-2.5 ${
        esAnulado ? 'bg-gray-50 opacity-70' : 'bg-white'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-sm font-semibold text-gray-900">
              ${formatNumber(adelanto.monto_inicial, 2)}
            </span>
            <Badge
              className={
                esActivo
                  ? 'bg-emerald-100 text-emerald-700'
                  : esAnulado
                  ? 'bg-red-100 text-red-700'
                  : 'bg-gray-200 text-gray-700'
              }
            >
              {adelanto.estado}
            </Badge>
          </div>
          <div className="text-[11px] text-gray-500 mt-0.5">
            {formatDateAR(adelanto.fecha_deposito)} ·{' '}
            {MEDIO_PAGO_LABEL[adelanto.medio_pago] || adelanto.medio_pago}
            {adelanto.cuenta_destino_nombre ? ` → ${adelanto.cuenta_destino_nombre}` : ''}
            {adelanto.referencia_pago ? ` · ${adelanto.referencia_pago}` : ''}
          </div>
          {esActivo && (
            <div className="mt-1.5">
              <div className="h-1.5 w-full rounded-full bg-gray-100 overflow-hidden">
                <div
                  className={`h-full ${barColor}`}
                  style={{ width: `${Math.max(2, Math.min(100, porc))}%` }}
                />
              </div>
              <p className="text-[11px] text-gray-600 mt-1">
                Restan ${formatNumber(adelanto.saldo_restante, 2)} ({porc.toFixed(1)}%)
              </p>
            </div>
          )}
          {esAnulado && adelanto.motivo_anulacion && (
            <p className="text-[11px] text-red-600 mt-1">Motivo: {adelanto.motivo_anulacion}</p>
          )}
          {adelanto.notas && (
            <p className="text-[11px] text-gray-500 mt-1 italic">{adelanto.notas}</p>
          )}
        </div>
        {puedeAnular && esActivo && (
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 flex-shrink-0 text-red-600 hover:bg-red-50"
            title="Anular"
            onClick={onAnular}
          >
            <Ban className="h-4 w-4" />
          </Button>
        )}
      </div>
    </div>
  );
}
