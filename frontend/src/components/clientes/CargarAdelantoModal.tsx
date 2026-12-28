/**
 * Modal para cargar un adelanto (precompra) a un cliente.
 *
 * El flujo backend lo contabiliza así:
 *   - crea el AdelantoCliente con saldo = monto
 *   - genera ingreso en tesoreria en la cuenta seleccionada
 *   - impacta CC como pago anticipado (genera saldo a favor)
 */

import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { DollarSign, Loader2 } from 'lucide-react';

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';

import { adelantoService } from '@/services/adelantoService';
import { finanzasService } from '@/services/finanzasService';
import type { CuentaBancaria } from '@/types/finanzas';

interface Props {
  clienteId: string;
  clienteNombre: string;
  open: boolean;
  onClose: () => void;
}

const MEDIOS_PAGO = [
  { value: 'efectivo', label: 'Efectivo' },
  { value: 'transferencia', label: 'Transferencia' },
  { value: 'cheque', label: 'Cheque' },
];

function hoyISO(): string {
  const d = new Date();
  const pad = (n: number) => n.toString().padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function CargarAdelantoModal({ clienteId, clienteNombre, open, onClose }: Props) {
  const queryClient = useQueryClient();

  const [monto, setMonto] = useState<string>('');
  const [fecha, setFecha] = useState<string>(hoyISO());
  const [medioPago, setMedioPago] = useState<string>('transferencia');
  const [cuentaId, setCuentaId] = useState<string>('');
  const [referencia, setReferencia] = useState<string>('');
  const [notas, setNotas] = useState<string>('');

  const { data: cuentas = [] } = useQuery<CuentaBancaria[]>({
    queryKey: ['cuentas-bancarias', 'activas'],
    queryFn: () => finanzasService.getCuentasBancarias(true),
    enabled: open,
  });

  const crearMutation = useMutation({
    mutationFn: () =>
      adelantoService.crearAdelanto({
        cliente_id: clienteId,
        monto: Number(monto),
        fecha_deposito: fecha,
        medio_pago: medioPago,
        cuenta_destino_id: cuentaId || null,
        referencia_pago: referencia || null,
        notas: notas || null,
      }),
    onSuccess: () => {
      toast.success('Adelanto cargado');
      queryClient.invalidateQueries({ queryKey: ['adelantos-cliente', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['adelantos-resumen', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['cliente', clienteId] });
      queryClient.invalidateQueries({ queryKey: ['estado-cuenta', clienteId] });
      onClose();
      resetForm();
    },
    onError: (e: any) => {
      toast.error(e?.response?.data?.detail || 'No se pudo cargar el adelanto');
    },
  });

  function resetForm() {
    setMonto('');
    setFecha(hoyISO());
    setMedioPago('transferencia');
    setCuentaId('');
    setReferencia('');
    setNotas('');
  }

  const montoNum = Number(monto);
  const puedeGuardar = montoNum > 0 && fecha && medioPago && !crearMutation.isPending;

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <DollarSign className="h-5 w-5 text-emerald-600" />
            Cargar adelanto
          </DialogTitle>
          <p className="text-xs text-muted-foreground">
            Para {clienteNombre}. Se registra el ingreso en tesorería y queda como saldo a favor en la cuenta corriente.
          </p>
        </DialogHeader>

        <div className="space-y-3 py-2">
          <div className="space-y-1">
            <Label htmlFor="adelanto-monto">
              Monto <span className="text-red-500">*</span>
            </Label>
            <Input
              id="adelanto-monto"
              type="number"
              inputMode="decimal"
              min="0"
              step="0.01"
              value={monto}
              onChange={(e) => setMonto(e.target.value)}
              placeholder="0.00"
              autoFocus
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="adelanto-fecha">
              Fecha del depósito <span className="text-red-500">*</span>
            </Label>
            <Input
              id="adelanto-fecha"
              type="date"
              value={fecha}
              onChange={(e) => setFecha(e.target.value)}
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="space-y-1">
              <Label>
                Medio de pago <span className="text-red-500">*</span>
              </Label>
              <Select value={medioPago} onValueChange={setMedioPago}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {MEDIOS_PAGO.map((m) => (
                    <SelectItem key={m.value} value={m.value}>
                      {m.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1">
              <Label>Cuenta destino</Label>
              <Select value={cuentaId || 'none'} onValueChange={(v) => setCuentaId(v === 'none' ? '' : v)}>
                <SelectTrigger>
                  <SelectValue placeholder="(sin cuenta)" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">Sin cuenta</SelectItem>
                  {cuentas.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.nombre || `${c.banco} · ${c.numero_cuenta}`}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1">
            <Label htmlFor="adelanto-referencia">Referencia / Comprobante</Label>
            <Input
              id="adelanto-referencia"
              value={referencia}
              onChange={(e) => setReferencia(e.target.value)}
              placeholder="Nro transferencia, cheque, etc."
            />
          </div>

          <div className="space-y-1">
            <Label htmlFor="adelanto-notas">Notas</Label>
            <Textarea
              id="adelanto-notas"
              value={notas}
              onChange={(e) => setNotas(e.target.value)}
              rows={2}
              placeholder="Opcional"
            />
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={crearMutation.isPending}>
            Cancelar
          </Button>
          <Button onClick={() => crearMutation.mutate()} disabled={!puedeGuardar}>
            {crearMutation.isPending && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
            Cargar adelanto
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
