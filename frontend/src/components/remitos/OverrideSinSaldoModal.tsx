/**
 * Modal de override cuando el cliente tiene adelantos pero el saldo no
 * alcanza para cubrir el remito. Solo admin/superadmin lo pueden usar.
 */

import { useState } from 'react';
import { AlertTriangle, Loader2 } from 'lucide-react';

import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { useAuthStore } from '@/stores/authStore';

interface Props {
  open: boolean;
  /** Mensaje del backend (del detail del error 400). */
  mensajeError: string;
  onCancel: () => void;
  /** Se llama con el motivo ingresado cuando el admin confirma el override. */
  onConfirm: (motivo: string) => void;
  loading?: boolean;
}

export function OverrideSinSaldoModal({
  open,
  mensajeError,
  onCancel,
  onConfirm,
  loading = false,
}: Props) {
  const { user } = useAuthStore();
  const esAdmin = user?.rol === 'superadmin' || user?.rol === 'administrador';
  const [motivo, setMotivo] = useState('');

  const puedeConfirmar = esAdmin && motivo.trim().length >= 3 && !loading;

  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        if (!v && !loading) {
          onCancel();
          setMotivo('');
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-red-700">
            <AlertTriangle className="h-5 w-5" />
            Saldo de adelanto insuficiente
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-3 py-2">
          <div className="rounded-lg bg-red-50 border border-red-200 p-3 text-sm text-red-800">
            {mensajeError}
          </div>

          {esAdmin ? (
            <div className="space-y-1.5">
              <Label htmlFor="motivo-override">
                Motivo del override <span className="text-red-500">*</span>
              </Label>
              <Textarea
                id="motivo-override"
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
                rows={3}
                placeholder="Justificá por qué emitís sin saldo (queda registrado en el remito)."
                autoFocus
              />
              <p className="text-[11px] text-gray-500">
                El remito se emitirá como deuda normal en cuenta corriente.
                No se descontará del adelanto.
              </p>
            </div>
          ) : (
            <p className="text-sm text-gray-700">
              Pedile a un administrador o superadmin que emita este remito con override,
              o cargá un nuevo adelanto desde el detalle del cliente.
            </p>
          )}
        </div>

        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => {
              onCancel();
              setMotivo('');
            }}
            disabled={loading}
          >
            Cancelar
          </Button>
          {esAdmin && (
            <Button
              variant="destructive"
              disabled={!puedeConfirmar}
              onClick={() => onConfirm(motivo.trim())}
            >
              {loading && <Loader2 className="h-4 w-4 mr-2 animate-spin" />}
              Forzar emisión
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
