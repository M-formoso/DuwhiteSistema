/**
 * Panel de Producción para Operarios
 * Interfaz táctil optimizada para tablets en planta
 */

import { useState, useEffect, useRef } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { formatDateTimeAR } from '@/lib/utils';
import {
  Play,
  CheckCircle,
  Clock,
  Package,
  User,
  AlertTriangle,
  RefreshCw,
  Timer,
  ChevronRight,
  Maximize2,
  X,
  Lock,
  Shirt,
  Scale,
  Settings,
  Keyboard,
  Split,
  Pencil,
  Calculator,
  Plus,
  Undo2,
  Search,
  Eye,
  Loader2,
  Check,
  FileText,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useToast } from '@/hooks/use-toast';

import { produccionService } from '@/services/produccionService';
import { canastoService } from '@/services/canastoService';
import { formatDate, formatNumber } from '@/utils/formatters';
import type { KanbanLote, KanbanColumna, PrioridadLote } from '@/types/produccion';
import { useAuthStore } from '@/stores/authStore';
import { DividirLoteModal } from '@/components/produccion/DividirLoteModal';
import { CorregirEtapaModal } from '@/components/produccion/CorregirEtapaModal';

function formatTiempo(minutos: number): string {
  if (minutos < 60) return `${minutos}m`;
  const horas = Math.floor(minutos / 60);
  const mins = minutos % 60;
  if (horas < 24) return `${horas}h ${mins}m`;
  const dias = Math.floor(horas / 24);
  const horasRestantes = horas % 24;
  return `${dias}d ${horasRestantes}h`;
}

// Tipo local para máquinas disponibles
interface MaquinaDisponible {
  id: string;
  codigo: string;
  nombre: string;
  tipo: string;
  estado: string;
  capacidad_kg: number | null;
}

interface RoutingOption {
  label: string;
  etapaId: string;
  description?: string;
}

// Tipo local para canastos disponibles
interface CanastoDisponible {
  id: string;
  numero: number;
  codigo: string;
  estado: string;
}

// Colores más vivos para prioridades
const PRIORIDAD_CONFIG: Record<PrioridadLote, { bg: string; text: string; border: string; label: string }> = {
  baja: { bg: 'bg-slate-100', text: 'text-slate-700', border: 'border-slate-300', label: 'BAJA' },
  normal: { bg: 'bg-sky-100', text: 'text-sky-700', border: 'border-sky-400', label: 'NORMAL' },
  alta: { bg: 'bg-amber-100', text: 'text-amber-700', border: 'border-amber-400', label: 'ALTA' },
  urgente: { bg: 'bg-rose-100', text: 'text-rose-700', border: 'border-rose-500', label: 'URGENTE' },
};

// Componente de tiempo en vivo
function TiempoEnVivo({ minutos }: { minutos: number }) {
  const [tiempo, setTiempo] = useState(minutos);

  useEffect(() => {
    const interval = setInterval(() => {
      setTiempo((t) => t + 1);
    }, 60000); // Actualizar cada minuto
    return () => clearInterval(interval);
  }, []);

  const horas = Math.floor(tiempo / 60);
  const mins = tiempo % 60;

  return (
    <div className="flex items-center gap-1 font-mono text-sm font-bold">
      <Timer className="h-3.5 w-3.5 text-blue-500 animate-pulse" />
      <span>{horas > 0 ? `${horas}h ${mins}m` : `${mins}m`}</span>
    </div>
  );
}

// Tarjeta de lote grande y táctil
function LoteCard({
  lote,
  columna,
  onIniciar,
  onFinalizar,
  onDividir,
  onCorregir,
  onIrConteo,
  onRevertir,
  esSuperadmin,
  enProceso,
}: {
  lote: KanbanLote;
  columna: KanbanColumna;
  onIniciar: () => void;
  onFinalizar: () => void;
  onDividir: () => void;
  onCorregir: () => void;
  onIrConteo: () => void;
  onRevertir?: () => void;
  esSuperadmin: boolean;
  enProceso: boolean;
}) {
  const prioridad = PRIORIDAD_CONFIG[lote.prioridad];
  const tiempoExcedido = columna.tiempo_estimado_minutos && lote.tiempo_en_etapa_minutos > columna.tiempo_estimado_minutos;

  return (
    <div
      className={`
        relative rounded-xl border-2 p-3 sm:p-4 transition-all duration-300
        ${enProceso ? 'border-blue-500 bg-blue-50 shadow-md shadow-blue-100' : ''}
        ${lote.esta_atrasado && !enProceso ? 'border-red-500 bg-red-50' : ''}
        ${!enProceso && !lote.esta_atrasado ? `${prioridad.border} bg-white` : ''}
        ${tiempoExcedido ? 'ring-2 ring-orange-300' : ''}
      `}
    >
      {/* Badge de prioridad */}
      <div className="absolute -top-2 left-3">
        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${prioridad.bg} ${prioridad.text}`}>
          {prioridad.label}
        </span>
      </div>

      {/* Indicador en proceso */}
      {enProceso && (
        <div className="absolute -top-2 right-3">
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-500 text-white flex items-center gap-1">
            <span className="w-1.5 h-1.5 bg-white rounded-full animate-pulse" />
            EN PROCESO
          </span>
        </div>
      )}

      {/* Atrasado */}
      {lote.esta_atrasado && !enProceso && (
        <div className="absolute -top-2 right-3">
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-red-500 text-white flex items-center gap-1">
            <AlertTriangle className="h-2.5 w-2.5" />
            ATRASADO
          </span>
        </div>
      )}

      {/* Contenido principal */}
      <div className="mt-1">
        {/* Número de lote */}
        <div className="flex items-center justify-between mb-2 gap-2">
          <h3 className="text-base sm:text-lg font-bold font-mono tracking-wide truncate">{lote.numero}</h3>
          <div className="flex items-center gap-2">
            {esSuperadmin && onRevertir && (
              <button
                type="button"
                title="Revertir última acción"
                onClick={onRevertir}
                className="p-1.5 rounded-full bg-white border border-amber-300 text-amber-600 hover:text-amber-700 hover:border-amber-500"
              >
                <Undo2 className="h-3.5 w-3.5" />
              </button>
            )}
            {enProceso && (
              <button
                type="button"
                title="Corregir peso o máquina"
                onClick={onCorregir}
                className="p-1.5 rounded-full bg-white border border-gray-200 text-gray-600 hover:text-primary hover:border-primary"
              >
                <Pencil className="h-3.5 w-3.5" />
              </button>
            )}
            {lote.tiempo_en_etapa_minutos > 0 && (
              <TiempoEnVivo minutos={lote.tiempo_en_etapa_minutos} />
            )}
          </div>
        </div>

        {/* Cliente */}
        {lote.cliente_nombre && (
          <div className="flex items-center gap-1.5 text-xs sm:text-sm text-gray-700 mb-2">
            <User className="h-3.5 w-3.5 flex-shrink-0" />
            <span className="font-medium truncate">{lote.cliente_nombre}</span>
          </div>
        )}

        {/* Info del lote */}
        <div className="grid grid-cols-2 gap-2 mb-2">
          {lote.peso_entrada_kg && (
            <div className="flex items-center gap-1.5 bg-gray-100 rounded-lg px-2 py-1.5">
              <Scale className="h-4 w-4 text-gray-600 flex-shrink-0" />
              <div className="min-w-0">
                <p className="text-[10px] text-gray-500 leading-none">Peso</p>
                <p className="text-sm font-bold truncate">{Number(lote.peso_entrada_kg).toFixed(1)} kg</p>
              </div>
            </div>
          )}
          {lote.cantidad_prendas && (
            <div className="flex items-center gap-1.5 bg-gray-100 rounded-lg px-2 py-1.5">
              <Shirt className="h-4 w-4 text-gray-600 flex-shrink-0" />
              <div className="min-w-0">
                <p className="text-[10px] text-gray-500 leading-none">Prendas</p>
                <p className="text-sm font-bold truncate">{lote.cantidad_prendas}</p>
              </div>
            </div>
          )}
        </div>

        {/* Tiempo estimado vs real */}
        {columna.tiempo_estimado_minutos && lote.tiempo_en_etapa_minutos > 0 && (
          <div className={`rounded-lg px-2 py-1.5 mb-2 ${tiempoExcedido ? 'bg-orange-100' : 'bg-gray-100'}`}>
            <div className="flex items-center justify-between text-xs">
              <span className="text-gray-600">Estimado:</span>
              <span className="font-medium">
                {columna.tiempo_estimado_minutos >= 60
                  ? `${Math.floor(columna.tiempo_estimado_minutos / 60)}h ${columna.tiempo_estimado_minutos % 60}m`
                  : `${columna.tiempo_estimado_minutos}m`}
              </span>
            </div>
            {tiempoExcedido && (
              <div className="flex items-center gap-1 mt-0.5 text-orange-600 font-medium text-[11px]">
                <AlertTriangle className="h-3 w-3" />
                <span>
                  +{Math.floor((lote.tiempo_en_etapa_minutos - columna.tiempo_estimado_minutos) / 60)}h {' '}
                  {(lote.tiempo_en_etapa_minutos - columna.tiempo_estimado_minutos) % 60}m sobre est.
                </span>
              </div>
            )}
          </div>
        )}

        {/* Fecha compromiso */}
        {lote.fecha_compromiso && (
          <div className={`text-xs mb-2 ${lote.esta_atrasado ? 'text-red-600 font-medium' : 'text-gray-500'}`}>
            Compromiso: {formatDate(lote.fecha_compromiso)}
          </div>
        )}

        {/* Resumen de procesamiento (solo en posta Finalizada) */}
        {columna.etapa_codigo === 'FIN' && lote.etapas_resumen && lote.etapas_resumen.length > 0 && (
          <div className="mb-2 rounded-xl border border-emerald-200 bg-emerald-50/60 p-2">
            <div className="text-[11px] font-bold text-emerald-700 mb-1.5 uppercase tracking-wide">
              Resumen del proceso
            </div>
            {lote.fecha_llegada_etapa && (
              <div className="text-[11px] text-emerald-800 font-medium mb-1.5">
                Finalizado: {formatDateTimeAR(lote.fecha_llegada_etapa)}
              </div>
            )}
            <div className="space-y-1">
              {lote.etapas_resumen.map((er) => (
                <div key={er.etapa_codigo} className="flex items-center justify-between text-xs">
                  <span className="text-gray-700 truncate">{er.etapa_nombre}</span>
                  <span className="font-medium text-gray-900 flex items-center gap-2 flex-shrink-0">
                    {er.peso_kg !== null && er.peso_kg !== undefined && (
                      <span>{Number(er.peso_kg).toFixed(1)} kg</span>
                    )}
                    <span className="text-gray-500">{formatTiempo(er.duracion_minutos)}</span>
                  </span>
                </div>
              ))}
            </div>
            <div className="mt-1.5 pt-1.5 border-t border-emerald-200 flex items-center justify-between text-xs font-bold text-emerald-800">
              <span>Total</span>
              <span className="flex items-center gap-2">
                {lote.peso_total_procesado_kg !== null && lote.peso_total_procesado_kg !== undefined && (
                  <span>{Number(lote.peso_total_procesado_kg).toFixed(1)} kg</span>
                )}
                <span>{formatTiempo(lote.duracion_total_minutos || 0)}</span>
              </span>
            </div>
          </div>
        )}

        {/* Botón de acción */}
        {(columna.etapa_codigo === 'CONT' || columna.etapa_codigo === 'FIN' || (lote as unknown as { _estaEnConteo?: boolean })._estaEnConteo) ? (
          // Última posta (Finalizada/Conteo): saltar el "iniciar etapa" y abrir directo la página de conteo
          <button
            onClick={onIrConteo}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-500 to-emerald-600
                       text-white text-sm font-bold flex items-center justify-center gap-2
                       hover:from-emerald-600 hover:to-emerald-700 active:scale-98
                       transition-all shadow-md shadow-emerald-100"
          >
            <Calculator className="h-4 w-4" />
            IR A CONTEO
          </button>
        ) : !enProceso ? (
          columna.permite_bifurcacion ? (
            // División: al llegar, abrir directamente el modal de dividir
            <button
              onClick={onDividir}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-purple-500 to-purple-600
                         text-white text-sm font-bold flex items-center justify-center gap-2
                         hover:from-purple-600 hover:to-purple-700 active:scale-98
                         transition-all shadow-md shadow-purple-100"
            >
              <Split className="h-4 w-4" />
              DIVIDIR
            </button>
          ) : (
            <button
              onClick={onIniciar}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-green-500 to-green-600
                         text-white text-sm font-bold flex items-center justify-center gap-2
                         hover:from-green-600 hover:to-green-700 active:scale-98
                         transition-all shadow-md shadow-green-100"
            >
              <Play className="h-4 w-4" />
              INICIAR ETAPA
            </button>
          )
        ) : (
          <button
            onClick={onFinalizar}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-blue-500 to-blue-600
                       text-white text-sm font-bold flex items-center justify-center gap-2
                       hover:from-blue-600 hover:to-blue-700 active:scale-98
                       transition-all shadow-md shadow-blue-100"
          >
            <CheckCircle className="h-4 w-4" />
            FINALIZAR ETAPA
          </button>
        )}
      </div>
    </div>
  );
}

// Columna de etapa visual
function EtapaColumna({
  columna,
  onIniciar,
  onFinalizar,
  onDividir,
  onCorregir,
  onIrConteo,
  onRevertir,
  esSuperadmin,
  getLoteEnProceso,
}: {
  columna: KanbanColumna;
  onIniciar: (lote: KanbanLote, columna: KanbanColumna) => void;
  onFinalizar: (lote: KanbanLote, columna: KanbanColumna) => void;
  onDividir: (lote: KanbanLote, columna: KanbanColumna) => void;
  onCorregir: (lote: KanbanLote, columna: KanbanColumna) => void;
  onIrConteo: (lote: KanbanLote, columna: KanbanColumna) => void;
  onRevertir: (lote: KanbanLote) => void;
  esSuperadmin: boolean;
  getLoteEnProceso: (lote: KanbanLote) => boolean;
}) {
  const [search, setSearch] = useState('');
  const [showDetalleModal, setShowDetalleModal] = useState(false);

  const lotesAtrasados = columna.lotes.filter((l) => l.esta_atrasado).length;
  const lotesUrgentes = columna.lotes.filter((l) => l.prioridad === 'urgente').length;
  const totalKgColumna = columna.lotes.reduce(
    (sum, l) => sum + (Number(l.peso_entrada_kg) || 0),
    0,
  );

  // Filtro por número o cliente (case-insensitive)
  const searchNorm = search.trim().toLowerCase();
  const lotesFiltrados = searchNorm
    ? columna.lotes.filter(
        (l) =>
          l.numero.toLowerCase().includes(searchNorm) ||
          (l.cliente_nombre || '').toLowerCase().includes(searchNorm),
      )
    : columna.lotes;

  // La columna FIN (Finalizada) recibe además el botón "Ver detalle"
  // porque suele acumular muchos lotes esperando conteo.
  const esUltimaPosta = columna.etapa_codigo === 'FIN';

  return (
    <div className="flex-shrink-0 w-[88vw] sm:w-[320px] lg:w-[340px] flex flex-col h-full">
      {/* Header de etapa */}
      <div
        className="rounded-t-2xl p-3 sm:p-4 text-white"
        style={{ backgroundColor: columna.etapa_color }}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-lg sm:text-2xl font-bold truncate">{columna.etapa_nombre}</h2>
            {columna.tiempo_estimado_minutos && (
              <p className="text-white/80 text-xs sm:text-sm flex items-center gap-1">
                <Clock className="h-3 w-3 sm:h-4 sm:w-4" />
                Est: {columna.tiempo_estimado_minutos >= 60
                  ? `${Math.floor(columna.tiempo_estimado_minutos / 60)}h ${columna.tiempo_estimado_minutos % 60}m`
                  : `${columna.tiempo_estimado_minutos}m`}
              </p>
            )}
          </div>
          <div className="text-right flex-shrink-0">
            <div className="text-2xl sm:text-4xl font-bold leading-none">{columna.lotes.length}</div>
            <div className="text-xs sm:text-sm text-white/80">lotes</div>
            {totalKgColumna > 0 && (
              <div className="mt-1 flex items-center justify-end gap-1 text-xs sm:text-sm font-semibold text-white/95">
                <Scale className="h-3 w-3 sm:h-3.5 sm:w-3.5" />
                {formatNumber(totalKgColumna, 1)} kg
              </div>
            )}
          </div>
        </div>

        {/* Indicadores */}
        {(lotesAtrasados > 0 || lotesUrgentes > 0) && (
          <div className="flex gap-2 mt-3">
            {lotesAtrasados > 0 && (
              <span className="px-2 py-1 rounded-full bg-red-500 text-white text-xs font-bold flex items-center gap-1">
                <AlertTriangle className="h-3 w-3" />
                {lotesAtrasados} atrasados
              </span>
            )}
            {lotesUrgentes > 0 && (
              <span className="px-2 py-1 rounded-full bg-amber-500 text-white text-xs font-bold">
                {lotesUrgentes} urgentes
              </span>
            )}
          </div>
        )}
      </div>

      {/* Buscador/filtro fijo por columna */}
      <div className="bg-gray-100 px-2 sm:px-3 pt-2 pb-1.5 border-b border-gray-200 flex items-center gap-1.5">
        <div className="relative flex-1">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-gray-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar lote o cliente…"
            className="w-full pl-7 pr-7 py-1.5 text-sm rounded-lg border border-gray-200 bg-white focus:outline-none focus:ring-2 focus:ring-primary/30"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch('')}
              className="absolute right-1.5 top-1/2 -translate-y-1/2 p-0.5 rounded hover:bg-gray-100"
            >
              <X className="h-3.5 w-3.5 text-gray-500" />
            </button>
          )}
        </div>
        {esUltimaPosta && columna.lotes.length > 0 && (
          <button
            type="button"
            onClick={() => setShowDetalleModal(true)}
            className="flex-shrink-0 flex items-center gap-1 px-2 py-1.5 text-xs font-semibold rounded-lg bg-emerald-600 text-white hover:bg-emerald-700 active:scale-95 transition-all"
            title="Ver detalle de todos los lotes"
          >
            <Eye className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Ver detalle</span>
          </button>
        )}
      </div>

      {/* Lista de lotes */}
      <div className="bg-gray-100 rounded-b-2xl p-2 sm:p-3 flex-1 overflow-y-auto space-y-3">
        {columna.lotes.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-48 text-gray-400">
            <Package className="h-16 w-16 mb-4 opacity-50" />
            <span className="text-xl">Sin lotes en esta etapa</span>
          </div>
        ) : lotesFiltrados.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-32 text-gray-400">
            <Search className="h-8 w-8 mb-2 opacity-50" />
            <span className="text-sm">Sin resultados para «{search}»</span>
          </div>
        ) : (
          lotesFiltrados.map((lote) => (
            <LoteCard
              key={lote.id}
              lote={lote}
              columna={columna}
              onIniciar={() => onIniciar(lote, columna)}
              onFinalizar={() => onFinalizar(lote, columna)}
              onDividir={() => onDividir(lote, columna)}
              onCorregir={() => onCorregir(lote, columna)}
              onIrConteo={() => onIrConteo(lote, columna)}
              onRevertir={() => onRevertir(lote)}
              esSuperadmin={esSuperadmin}
              enProceso={getLoteEnProceso(lote)}
            />
          ))
        )}
      </div>

      {/* Modal Ver detalle (solo en FIN) */}
      {esUltimaPosta && (
        <VerDetalleModal
          open={showDetalleModal}
          onClose={() => setShowDetalleModal(false)}
          columna={columna}
          onIrConteo={onIrConteo}
        />
      )}
    </div>
  );
}

/**
 * Modal "Ver detalle" para la columna FIN — lista consolidada,
 * ordenable, buscable, click abre el conteo.
 */
function VerDetalleModal({
  open,
  onClose,
  columna,
  onIrConteo,
}: {
  open: boolean;
  onClose: () => void;
  columna: KanbanColumna;
  onIrConteo: (lote: KanbanLote, columna: KanbanColumna) => void;
}) {
  const [search, setSearch] = useState('');

  if (!open) return null;

  const searchNorm = search.trim().toLowerCase();
  const lotes = searchNorm
    ? columna.lotes.filter(
        (l) =>
          l.numero.toLowerCase().includes(searchNorm) ||
          (l.cliente_nombre || '').toLowerCase().includes(searchNorm),
      )
    : columna.lotes;

  const totalKg = lotes.reduce((s, l) => s + (Number(l.peso_entrada_kg) || 0), 0);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-3 sm:p-6"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl w-full max-w-3xl max-h-[92vh] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          className="flex items-center justify-between p-4 sm:p-5 rounded-t-2xl text-white"
          style={{ backgroundColor: columna.etapa_color }}
        >
          <div className="min-w-0">
            <h3 className="text-lg sm:text-xl font-bold">{columna.etapa_nombre}</h3>
            <p className="text-white/90 text-xs sm:text-sm">
              {lotes.length} de {columna.lotes.length} lote{columna.lotes.length === 1 ? '' : 's'}
              {totalKg > 0 && (
                <> · <Scale className="inline h-3 w-3 mb-0.5" /> {formatNumber(totalKg, 1)} kg</>
              )}
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-white/20 transition-colors"
            aria-label="Cerrar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Buscador */}
        <div className="p-3 sm:p-4 border-b border-gray-100">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar por número o cliente…"
              autoFocus
              className="w-full pl-9 pr-9 py-2.5 rounded-lg border border-gray-200 focus:outline-none focus:ring-2 focus:ring-primary/30"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded hover:bg-gray-100"
              >
                <X className="h-4 w-4 text-gray-500" />
              </button>
            )}
          </div>
        </div>

        {/* Lista */}
        <div className="flex-1 overflow-y-auto p-3 sm:p-4 space-y-2">
          {lotes.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-40 text-gray-400">
              <Package className="h-10 w-10 mb-2 opacity-50" />
              <span>{searchNorm ? `Sin resultados para «${search}»` : 'Sin lotes'}</span>
            </div>
          ) : (
            lotes.map((lote) => (
              <button
                key={lote.id}
                type="button"
                onClick={() => {
                  onIrConteo(lote, columna);
                  onClose();
                }}
                className="w-full text-left flex items-center gap-3 p-3 rounded-xl border border-gray-200 bg-white hover:bg-emerald-50 hover:border-emerald-300 transition-all group"
              >
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono font-bold text-base">{lote.numero}</span>
                    <span className="text-xs px-1.5 py-0.5 rounded-full bg-gray-100 text-gray-700">
                      {PRIORIDAD_CONFIG[lote.prioridad].label}
                    </span>
                    {lote.esta_atrasado && (
                      <span className="text-xs px-1.5 py-0.5 rounded-full bg-red-100 text-red-700 flex items-center gap-0.5">
                        <AlertTriangle className="h-3 w-3" />
                        atrasado
                      </span>
                    )}
                  </div>
                  {lote.cliente_nombre && (
                    <div className="text-sm text-gray-600 truncate flex items-center gap-1 mt-0.5">
                      <User className="h-3 w-3 flex-shrink-0" />
                      {lote.cliente_nombre}
                    </div>
                  )}
                  <div className="flex items-center gap-3 text-xs text-gray-500 mt-1 flex-wrap">
                    {lote.peso_entrada_kg && (
                      <span className="flex items-center gap-0.5">
                        <Scale className="h-3 w-3" />
                        {formatNumber(Number(lote.peso_entrada_kg), 1)} kg
                      </span>
                    )}
                    {lote.cantidad_prendas && (
                      <span className="flex items-center gap-0.5">
                        <Shirt className="h-3 w-3" />
                        {lote.cantidad_prendas}
                      </span>
                    )}
                    {lote.fecha_llegada_etapa && (
                      <span
                        className="flex items-center gap-0.5 text-emerald-700 font-medium"
                        title="Fecha y hora en que el lote terminó su última etapa productiva"
                      >
                        <CheckCircle className="h-3 w-3" />
                        Terminó {formatDateTimeAR(lote.fecha_llegada_etapa)}
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex-shrink-0 flex items-center gap-1 px-3 py-2 rounded-lg bg-emerald-600 text-white text-sm font-semibold group-hover:bg-emerald-700">
                  <Calculator className="h-4 w-4" />
                  Conteo
                </div>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

// Modal de PIN para iniciar/finalizar etapa (sin máquinas)
function PinModalGrande({
  open,
  onClose,
  onConfirm,
  title,
  loteNumero,
  etapaNombre,
  etapaCodigo,
  accion,
  routingOptions,
  requiereMaquina = false,
  tipoMaquina = null,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: (
    operarioId: string,
    operarioNombre: string,
    canastosIds?: string[],
    pesoKg?: number,
    siguienteEtapaId?: string,
    maquinasConKg?: { maquinaId: string; kg: number }[],
    maquinasIds?: string[],
  ) => void;
  title: string;
  loteNumero?: string;
  etapaNombre?: string;
  etapaCodigo?: string;
  accion: 'iniciar' | 'finalizar';
  routingOptions?: RoutingOption[];
  requiereMaquina?: boolean;
  tipoMaquina?: string | null;
}) {
  const [operarioReconocido, setOperarioReconocido] = useState<{ id: string; nombre: string } | null>(null);
  const [identificando, setIdentificando] = useState(false);
  const [selectedCanastos, setSelectedCanastos] = useState<string[]>([]);
  const [pesoKg, setPesoKg] = useState('');
  const [pin, setPin] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [selectedRoutingId, setSelectedRoutingId] = useState<string | null>(null);
  const [maquinasConKg, setMaquinasConKg] = useState<{ maquinaId: string; kg: number }[]>([]);
  const [selectedMaquinas, setSelectedMaquinas] = useState<string[]>([]);
  // Teclado virtual visible u oculto (persistido en localStorage,
  // compartido con IniciarEtapaModal vía misma key).
  const [mostrarTeclado, setMostrarTeclado] = useState<boolean>(() => {
    try {
      const v = localStorage.getItem('pin-teclado-visible');
      return v === null ? true : v === 'true';
    } catch {
      return true;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem('pin-teclado-visible', String(mostrarTeclado));
    } catch {
      /* ignore */
    }
  }, [mostrarTeclado]);
  const pinInputRef = useRef<HTMLInputElement>(null);

  // Mostrar peso en REC (iniciar y finalizar)
  const requierePeso = etapaCodigo === 'REC';
  // Mostrar canastos en REC, LAV, SEC, DIV, PLA
  const muestraCanastos = ['REC', 'LAV', 'SEC', 'DIV', 'PLA'].includes(etapaCodigo || '');
  const esRecepcion = etapaCodigo === 'REC';
  const esLavado = etapaCodigo === 'LAV';
  const muestraRouting = accion === 'finalizar' && !!routingOptions?.length;

  // Fallback por código de etapa: si la prop `requiereMaquina` no vino
  // (o vino en false) pero el código es LAV/SEC/PLA, asumimos que la
  // etapa requiere máquina. Evita que se rompa el flujo si el backend
  // no envía bien el flag.
  const MAQUINA_POR_CODIGO: Record<string, string> = {
    LAV: 'lavadora',
    SEC: 'secadora',
    PLA: 'planchadora',
  };
  const codigoEtapaUpper = (etapaCodigo || '').toUpperCase();
  const tipoMaquinaSegunCodigo = MAQUINA_POR_CODIGO[codigoEtapaUpper];
  const requiereMaquinaEfectivo = requiereMaquina || !!tipoMaquinaSegunCodigo;
  const tipoMaquinaEfectivo = tipoMaquina || tipoMaquinaSegunCodigo || null;

  const requiereMaquinaIniciar = requiereMaquinaEfectivo && accion === 'iniciar';
  const muestraMaquinasLav =
    (esLavado || tipoMaquinaEfectivo === 'lavadora') && requiereMaquinaIniciar;
  const muestraMaquinasSimple = requiereMaquinaIniciar && !muestraMaquinasLav;
  const tipoMaquinaQuery = muestraMaquinasLav ? 'lavadora' : (tipoMaquinaEfectivo || undefined);

  const { data: canastos = [] } = useQuery<CanastoDisponible[]>({
    queryKey: ['canastos-disponibles'],
    queryFn: () => canastoService.getDisponibles(),
    enabled: open && muestraCanastos,
  });

  // Trae máquinas del tipo solicitado. Si vuelve vacío reintenta sin
  // tipo (fallback defensivo). Evita que un mismatch case-sensitive en
  // BD bloquee al operario.
  const { data: maquinasDisponibles = [] } = useQuery<MaquinaDisponible[]>({
    queryKey: ['maquinas-disponibles', tipoMaquinaQuery || 'all'],
    queryFn: async () => {
      const conTipo = await produccionService.getMaquinasDisponibles(tipoMaquinaQuery);
      if (conTipo.length > 0 || !tipoMaquinaQuery) return conTipo;
      return produccionService.getMaquinasDisponibles(undefined);
    },
    enabled: open && requiereMaquinaIniciar,
  });
  const lavadoras = maquinasDisponibles;

  useEffect(() => {
    if (open) {
      setOperarioReconocido(null);
      setIdentificando(false);
      setSelectedCanastos([]);
      setPesoKg('');
      setPin('');
      setError('');
      setSelectedRoutingId(null);
      setMaquinasConKg([]);
      setSelectedMaquinas([]);
      setTimeout(() => pinInputRef.current?.focus(), 50);
    }
  }, [open]);

  // Listener global: permite tipear el PIN con el teclado fisico incluso
  // si el focus se perdio (ej: usuario toco el pad en pantalla o un selector
  // de canastos/maquinas). No actua cuando el focus esta en otro input.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      const active = document.activeElement as HTMLElement | null;
      if (active === pinInputRef.current) return;
      const tag = active?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (/^[0-9]$/.test(e.key)) {
        e.preventDefault();
        setPin((p) => (p.length >= 6 ? p : p + e.key));
        setError('');
      } else if (e.key === 'Backspace') {
        e.preventDefault();
        setPin((p) => p.slice(0, -1));
        setError('');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  useEffect(() => {
    if (muestraMaquinasLav && lavadoras.length > 0) {
      setMaquinasConKg(lavadoras.map((m) => ({ maquinaId: m.id, kg: 0 })));
    }
  }, [muestraMaquinasLav, lavadoras]);

  // Auto-identifica al operario cuando el PIN alcanza 4-6 dígitos.
  // Why: se eliminó el paso de seleccionar operario — el PIN identifica solo.
  useEffect(() => {
    if (!open) return;
    if (pin.length < 4) {
      if (operarioReconocido) setOperarioReconocido(null);
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      setIdentificando(true);
      try {
        const result = await produccionService.identificarPorPin(pin);
        if (cancelled) return;
        if (result.valido && result.operario_id && result.operario_nombre) {
          setOperarioReconocido({ id: result.operario_id, nombre: result.operario_nombre });
          setError('');
        } else {
          setOperarioReconocido(null);
          const esAmbiguo = result.mensaje?.toLowerCase().includes('duplicado');
          if (pin.length >= 6 || esAmbiguo) {
            setError(result.mensaje || 'PIN no reconocido');
          } else {
            setError('');
          }
        }
      } catch {
        if (!cancelled) setOperarioReconocido(null);
      } finally {
        if (!cancelled) setIdentificando(false);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [pin, open]);

  const handleConfirm = async () => {
    if (!operarioReconocido) { setError('Ingresá tu PIN para identificarte'); return; }
    if (requierePeso && (!pesoKg || parseFloat(pesoKg) <= 0)) {
      setError('Debe ingresar el peso del lote');
      return;
    }
    if (esRecepcion && selectedCanastos.length === 0) {
      setError('Debe seleccionar al menos un canasto');
      return;
    }
    if (muestraRouting && !selectedRoutingId) {
      setError('Debe seleccionar el destino del lote');
      return;
    }
    if (muestraMaquinasLav) {
      const conKg = maquinasConKg.filter((m) => m.kg > 0);
      if (conKg.length === 0) {
        setError('Ingresá los kg en al menos una lavadora');
        return;
      }
    }
    if (muestraMaquinasSimple && selectedMaquinas.length === 0) {
      setError('Seleccioná al menos una máquina para esta etapa');
      return;
    }

    setLoading(true);
    setError('');

    try {
      const maqKgFinal = muestraMaquinasLav && maquinasConKg.some((m) => m.kg > 0)
        ? maquinasConKg.filter((m) => m.kg > 0)
        : undefined;
      onConfirm(
        operarioReconocido.id,
        operarioReconocido.nombre,
        selectedCanastos.length > 0 ? selectedCanastos : undefined,
        pesoKg ? parseFloat(pesoKg) : undefined,
        selectedRoutingId ?? undefined,
        maqKgFinal,
        selectedMaquinas.length > 0 ? selectedMaquinas : undefined,
      );
      setPin('');
      setOperarioReconocido(null);
      setSelectedCanastos([]);
      setPesoKg('');
      setSelectedRoutingId(null);
      setMaquinasConKg([]);
      setSelectedMaquinas([]);
    } finally {
      setLoading(false);
    }
  };

  const toggleCanasto = (canastoId: string) => {
    setSelectedCanastos((prev) =>
      prev.includes(canastoId) ? prev.filter((id) => id !== canastoId) : [...prev, canastoId]
    );
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && operarioReconocido) handleConfirm();
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-2 sm:p-4">
      <div className="bg-white rounded-xl w-full max-w-[450px] max-h-[95vh] flex flex-col p-4 sm:p-6 relative shadow-xl">
        {/* Cerrar */}
        <button
          onClick={onClose}
          className="absolute top-3 right-3 sm:top-4 sm:right-4 p-1 rounded-full hover:bg-gray-100"
        >
          <X className="h-5 w-5 text-gray-400" />
        </button>

        {/* Header */}
        <div className="mb-4 sm:mb-6 flex-shrink-0 pr-8">
          <div className="flex items-center gap-2 mb-1">
            <Lock className="h-5 w-5 text-primary flex-shrink-0" />
            <h2 className="text-base sm:text-lg font-semibold text-gray-900 truncate">{title}</h2>
          </div>
          <p className="text-xs sm:text-sm text-gray-500">
            Valida tu PIN para {accion === 'iniciar' ? 'iniciar' : 'finalizar'} esta etapa
          </p>
          {loteNumero && etapaNombre && (
            <p className="text-xs sm:text-sm font-medium text-gray-900 mt-1 truncate">
              Lote {loteNumero} - {etapaNombre}
            </p>
          )}
        </div>

        <div className="space-y-3 sm:space-y-4 flex-1 overflow-y-auto pr-1">
          {/* Input de PIN + teclado numérico en pantalla — identifica al operario */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="block text-sm font-medium text-gray-700">
                PIN
              </label>
              <button
                type="button"
                onClick={() => setMostrarTeclado((v) => !v)}
                className="flex items-center gap-1 text-[11px] px-2 py-1 rounded-md border border-gray-200 bg-gray-50 text-gray-600 hover:bg-gray-100"
                title={mostrarTeclado ? 'Ocultar teclado en pantalla' : 'Mostrar teclado en pantalla'}
              >
                <Keyboard className="h-3.5 w-3.5" />
                {mostrarTeclado ? 'Ocultar' : 'Mostrar'} teclado
              </button>
            </div>
            <input
              ref={pinInputRef}
              type="password"
              inputMode="numeric"
              pattern="[0-9]*"
              maxLength={6}
              value={pin}
              onChange={(e) => {
                const value = e.target.value.replace(/\D/g, '');
                setPin(value);
                setError('');
              }}
              onKeyDown={handleKeyDown}
              placeholder="Ingresá tu PIN de 4-6 dígitos"
              autoFocus
              className="w-full h-12 px-3 rounded-md border border-gray-300 text-center text-2xl tracking-widest font-mono bg-white"
            />
            {identificando && pin.length >= 4 && !operarioReconocido && (
              <div className="flex items-center gap-2 text-xs text-gray-500">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Identificando...
              </div>
            )}
            {operarioReconocido && (
              <div className="flex items-center gap-2 rounded-md border border-green-300 bg-green-50 px-3 py-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-full bg-green-500 text-white">
                  <Check className="h-4 w-4" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-[11px] text-green-700 font-medium">Operario identificado</div>
                  <div className="text-sm font-semibold text-green-900 truncate flex items-center gap-1">
                    <User className="h-3.5 w-3.5" />
                    {operarioReconocido.nombre}
                  </div>
                </div>
              </div>
            )}

            {/* Teclado numérico en pantalla — funciona sin depender del teclado del SO */}
            {mostrarTeclado && (
            <div className="grid grid-cols-3 gap-2 pt-1 select-none">
              {(['1', '2', '3', '4', '5', '6', '7', '8', '9'] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    if (pin.length >= 6) return;
                    setPin((p) => p + d);
                    setError('');
                    pinInputRef.current?.focus();
                  }}
                  className="h-14 sm:h-16 rounded-xl border border-gray-300 bg-white text-2xl font-bold text-gray-800
                             active:bg-gray-200 active:scale-95 transition disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  {d}
                </button>
              ))}
              <button
                type="button"
                disabled={pin.length === 0}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  setPin('');
                  setError('');
                  pinInputRef.current?.focus();
                }}
                className="h-14 sm:h-16 rounded-xl border border-amber-300 bg-amber-50 text-sm font-semibold text-amber-700
                           active:bg-amber-100 active:scale-95 transition disabled:opacity-40 disabled:cursor-not-allowed"
              >
                Borrar
              </button>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  if (pin.length >= 6) return;
                  setPin((p) => p + '0');
                  setError('');
                  pinInputRef.current?.focus();
                }}
                className="h-14 sm:h-16 rounded-xl border border-gray-300 bg-white text-2xl font-bold text-gray-800
                           active:bg-gray-200 active:scale-95 transition disabled:opacity-40 disabled:cursor-not-allowed"
              >
                0
              </button>
              <button
                type="button"
                disabled={pin.length === 0}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  setPin((p) => p.slice(0, -1));
                  setError('');
                  pinInputRef.current?.focus();
                }}
                className="h-14 sm:h-16 rounded-xl border border-gray-300 bg-white text-xl font-semibold text-gray-700
                           active:bg-gray-200 active:scale-95 transition disabled:opacity-40 disabled:cursor-not-allowed"
              >
                ←
              </button>
            </div>
            )}
          </div>

          {/* Input de peso (solo para Recepción y Pesaje) */}
          {requierePeso && (
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-700 flex items-center gap-2">
                <Scale className="h-4 w-4" />
                Peso de Entrada (kg) <span className="text-red-500">*</span>
              </label>
              <input
                type="number"
                step="0.1"
                min="0"
                value={pesoKg}
                onChange={(e) => setPesoKg(e.target.value)}
                placeholder="Ej: 45.5"
                className="w-full h-12 px-4 rounded-md border border-gray-300 text-xl
                           focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
              />
              <p className="text-xs text-gray-500">Ingresa el peso que marca la balanza</p>
            </div>
          )}

          {/* Selector de canastos (REC, LAV, SEC) */}
          {muestraCanastos && (
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-700 flex items-center gap-2">
                <Package className="h-4 w-4" />
                Canastos {esRecepcion && <span className="text-red-500">*</span>}
                {selectedCanastos.length > 0 && (
                  <span className="ml-2 px-2 py-0.5 bg-primary/10 text-primary rounded text-xs">
                    {selectedCanastos.length} seleccionados
                  </span>
                )}
              </label>
              {canastos.length === 0 ? (
                <div className="bg-red-50 border border-red-200 rounded-md p-3 text-red-700 text-sm">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4" />
                    <span>No hay canastos disponibles. Todos están en uso.</span>
                  </div>
                </div>
              ) : (
                <div className="max-h-40 overflow-y-auto border rounded-md p-2">
                  <div className="grid grid-cols-4 xs:grid-cols-5 gap-1.5 sm:gap-2">
                    {canastos.map((canasto) => (
                      <div
                        key={canasto.id}
                        onClick={() => toggleCanasto(canasto.id)}
                        className={`
                          flex items-center justify-center p-2 sm:p-3 rounded-lg cursor-pointer
                          border-2 transition-all text-base sm:text-lg font-bold
                          ${selectedCanastos.includes(canasto.id)
                            ? 'bg-primary text-white border-primary'
                            : 'bg-green-50 border-green-300 hover:border-green-500 text-green-700'
                          }
                        `}
                      >
                        #{canasto.numero}
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <p className="text-xs text-gray-500">
                {esRecepcion ? 'Seleccioná los canastos donde se colocará el lote' : 'Canastos para esta etapa (opcional)'}
              </p>
            </div>
          )}

          {/* Kg por lavadora (solo LAV + iniciar) */}
          {muestraMaquinasLav && lavadoras.length > 0 && (
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-700 flex items-center gap-2">
                <Scale className="h-4 w-4" />
                Kg por lavadora
              </label>
              <div className="space-y-2">
                {lavadoras.map((lav) => {
                  const row = maquinasConKg.find((m) => m.maquinaId === lav.id);
                  return (
                    <div key={lav.id} className="flex items-center gap-2">
                      <span className="text-sm text-gray-600 w-28 truncate">{lav.nombre}</span>
                      <input
                        type="number"
                        min="0"
                        step="0.1"
                        value={row?.kg ?? 0}
                        onChange={(e) => {
                          const val = parseFloat(e.target.value) || 0;
                          setMaquinasConKg((prev) =>
                            prev.map((m) => m.maquinaId === lav.id ? { ...m, kg: val } : m)
                          );
                        }}
                        className="flex-1 h-10 px-3 rounded-md border border-gray-300 text-sm"
                        placeholder="0"
                      />
                      <span className="text-sm text-gray-500">kg</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Selección de máquinas simple (PLA, SEC) */}
          {muestraMaquinasSimple && (
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-700 flex items-center gap-2">
                <Settings className="h-4 w-4" />
                Máquinas <span className="text-red-500">*</span>
              </label>
              {maquinasDisponibles.length === 0 ? (
                <div className="bg-amber-50 border border-amber-200 rounded-md p-3 text-amber-800 text-sm">
                  No hay máquinas disponibles{tipoMaquinaEfectivo ? ` del tipo "${tipoMaquinaEfectivo}"` : ''}.
                  Liberá una desde Máquinas o esperá a que termine otro lote.
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  {maquinasDisponibles.map((m) => {
                    const selected = selectedMaquinas.includes(m.id);
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() =>
                          setSelectedMaquinas((prev) =>
                            prev.includes(m.id) ? prev.filter((id) => id !== m.id) : [...prev, m.id]
                          )
                        }
                        className={`flex items-center gap-2 p-2 rounded-lg border-2 text-left transition-all active:scale-[0.98] ${
                          selected
                            ? 'border-primary bg-primary/10'
                            : 'border-gray-200 bg-white hover:border-primary/40'
                        }`}
                      >
                        <div
                          className={`h-4 w-4 rounded border flex items-center justify-center flex-shrink-0 ${
                            selected ? 'bg-primary border-primary text-white text-xs' : 'border-gray-300'
                          }`}
                        >
                          {selected && '✓'}
                        </div>
                        <div className="min-w-0">
                          <div className="font-medium text-sm truncate">{m.codigo || m.nombre}</div>
                          {m.codigo && m.nombre && m.codigo !== m.nombre && (
                            <div className="text-[11px] text-gray-500 truncate">{m.nombre}</div>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
              <p className="text-xs text-gray-500">
                Podés elegir una o varias. Quedan reservadas hasta finalizar la etapa.
              </p>
            </div>
          )}

          {/* Opciones de destino (LAV finalizar) */}
          {muestraRouting && routingOptions && (
            <div className="space-y-2">
              <label className="block text-sm font-medium text-gray-700">
                Destino del lote <span className="text-red-500">*</span>
              </label>
              <div className="space-y-2">
                {routingOptions.map((opt) => (
                  <button
                    key={opt.etapaId}
                    type="button"
                    onClick={() => setSelectedRoutingId(opt.etapaId)}
                    className={`w-full text-left px-4 py-3 rounded-lg border-2 transition-all ${
                      selectedRoutingId === opt.etapaId
                        ? 'border-primary bg-primary/10 text-primary'
                        : 'border-gray-200 hover:border-gray-300 text-gray-700'
                    }`}
                  >
                    <div className="font-medium text-sm">{opt.label}</div>
                    {opt.description && (
                      <div className="text-xs text-gray-500 mt-0.5">{opt.description}</div>
                    )}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="bg-red-50 border border-red-200 rounded-md p-3 text-red-700 text-sm">
              {error}
            </div>
          )}
        </div>

        {/* Botones */}
        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2 sm:gap-3 mt-4 sm:mt-6 flex-shrink-0 pt-3 sm:pt-4 border-t">
          <button
            onClick={onClose}
            disabled={loading}
            className="w-full sm:w-auto px-4 py-2 rounded-md border border-gray-300 text-gray-700 hover:bg-gray-50
                       disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Cancelar
          </button>
          <button
            onClick={handleConfirm}
            disabled={
              loading ||
              !operarioReconocido ||
              (requierePeso && (!pesoKg || parseFloat(pesoKg) <= 0)) ||
              (esRecepcion && selectedCanastos.length === 0) ||
              (muestraRouting && !selectedRoutingId)
            }
            className="w-full sm:w-auto px-4 py-2 rounded-md bg-primary text-white hover:bg-primary/90
                       disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
          >
            {loading ? (
              <>
                <RefreshCw className="h-4 w-4 animate-spin" />
                Validando...
              </>
            ) : (
              <>{accion === 'iniciar' ? 'Iniciar Etapa' : 'Finalizar Etapa'}</>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

// Componente principal
export default function PanelOperariosPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const user = useAuthStore((s) => s.user);
  const esOperario = user?.rol === 'operador';

  const [fullscreen, setFullscreen] = useState(false);
  const [pinModal, setPinModal] = useState<{
    open: boolean;
    accion: 'iniciar' | 'finalizar';
    lote?: KanbanLote;
    columna?: KanbanColumna;
  }>({ open: false, accion: 'iniciar' });

  // Estado para el modal de Dividir lote (bifurcación)
  const [dividirData, setDividirData] = useState<{
    loteId: string;
    loteNumero: string;
    etapaId: string;
    etapaNombre: string;
    pesoKg: number;
  } | null>(null);

  // Estado para el modal de Corrección (peso/máquinas) del lote en proceso
  const [corregirData, setCorregirData] = useState<{
    loteId: string;
    etapaId: string;
    loteNumero: string;
    etapaNombre: string;
    pesoActualKg: number | null;
    requiereMaquina: boolean;
    tipoMaquina: string | null;
    maquinasActuales: string[];
  } | null>(null);

  // Cargar Kanban - refetch cada 10 segundos para mantener sincronizado
  const { data: kanban, isLoading, refetch } = useQuery({
    queryKey: ['kanban'],
    queryFn: () => produccionService.getKanbanBoard(),
    refetchInterval: 10000,
  });

  // Alerta de lotes "trabados" (etapa en_proceso >4h). Fast-poll: si pasa,
  // bloquea máquinas al resto; el jefe tiene que verlo apenas aparece.
  const { data: lotesTrabados = [] } = useQuery({
    queryKey: ['lotes-trabados'],
    queryFn: () => produccionService.getLotesTrabados(),
    refetchInterval: 30000,
  });

  // Mutations
  const iniciarMutation = useMutation({
    mutationFn: ({ loteId, etapaId, operarioId, maquinasIds, canastosIds, pesoKg, maquinasConKg }: {
      loteId: string;
      etapaId: string;
      operarioId: string;
      maquinasIds?: string[];
      canastosIds?: string[];
      pesoKg?: number;
      maquinasConKg?: { maquinaId: string; kg: number }[];
    }) =>
      produccionService.iniciarEtapa(loteId, etapaId, {
        responsable_id: operarioId,
        maquinas_ids: maquinasIds,
        canastos_ids: canastosIds,
        peso_kg: pesoKg,
        maquinas_con_kg: maquinasConKg?.map((m) => ({ maquina_id: m.maquinaId, kg: m.kg })),
      }),
    onSuccess: () => {
      // Invalidar inmediatamente y refetch para actualizar UI
      queryClient.invalidateQueries({ queryKey: ['kanban'] });
      queryClient.invalidateQueries({ queryKey: ['maquinas-disponibles'] });
      queryClient.invalidateQueries({ queryKey: ['canastos-disponibles'] });
      toast({ title: 'Etapa iniciada correctamente' });
    },
    onError: (error: Error & { response?: { data?: { detail?: string } } }) => {
      const detail = error.response?.data?.detail || 'Error al iniciar etapa';
      toast({ title: 'Error', description: detail, variant: 'destructive' });
    },
  });

  const finalizarMutation = useMutation({
    mutationFn: ({ loteId, etapaId, responsable_id, canastos_ids, peso_kg, siguiente_etapa_id }: {
      loteId: string;
      etapaId: string;
      responsable_id?: string;
      canastos_ids?: string[];
      peso_kg?: number;
      siguiente_etapa_id?: string;
    }) =>
      produccionService.finalizarEtapa(loteId, etapaId, { responsable_id, canastos_ids, peso_kg, siguiente_etapa_id }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['kanban'] });
      queryClient.invalidateQueries({ queryKey: ['canastos-disponibles'] });
      toast({ title: 'Etapa finalizada correctamente' });
    },
    onError: () => {
      toast({ title: 'Error al finalizar etapa', variant: 'destructive' });
    },
  });

  const handleIniciar = (lote: KanbanLote, columna: KanbanColumna) => {
    setPinModal({ open: true, accion: 'iniciar', lote, columna });
  };

  const handleFinalizar = (lote: KanbanLote, columna: KanbanColumna) => {
    setPinModal({ open: true, accion: 'finalizar', lote, columna });
  };

  const handleDividir = (lote: KanbanLote, columna: KanbanColumna) => {
    setDividirData({
      loteId: lote.id,
      loteNumero: lote.numero,
      etapaId: columna.etapa_id,
      etapaNombre: columna.etapa_nombre,
      pesoKg: Number(lote.peso_entrada_kg) || 0,
    });
  };

  const handleIrConteo = (lote: KanbanLote) => {
    navigate(`/produccion/lotes/${lote.id}/conteo`);
  };

  const revertirMutation = useMutation({
    mutationFn: (loteId: string) => produccionService.revertirUltimaAccionLote(loteId),
    onSuccess: (res) => {
      toast({ title: 'Acción revertida', description: res.mensaje });
      queryClient.invalidateQueries({ queryKey: ['kanban'] });
      queryClient.invalidateQueries({ queryKey: ['maquinas-disponibles'] });
    },
    onError: (err: unknown) => {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'No se pudo revertir la acción.';
      toast({ title: 'Error', description: detail, variant: 'destructive' });
    },
  });

  const handleRevertir = (lote: KanbanLote) => {
    if (
      !window.confirm(
        `¿Revertir la última acción del lote ${lote.numero}? Esto reabre la etapa o cancela el inicio.`,
      )
    ) {
      return;
    }
    revertirMutation.mutate(lote.id);
  };

  const handleCorregir = (lote: KanbanLote, columna: KanbanColumna) => {
    setCorregirData({
      loteId: lote.id,
      etapaId: columna.etapa_id,
      loteNumero: lote.numero,
      etapaNombre: columna.etapa_nombre,
      pesoActualKg:
        lote.peso_entrada_kg !== null && lote.peso_entrada_kg !== undefined
          ? Number(lote.peso_entrada_kg)
          : null,
      requiereMaquina: !!columna.requiere_maquina,
      tipoMaquina: columna.tipo_maquina ?? null,
      maquinasActuales: lote.maquinas_ids || [],
    });
  };

  const handlePinConfirm = (
    operarioId: string,
    operarioNombre: string,
    canastosIds?: string[],
    pesoKg?: number,
    siguienteEtapaId?: string,
    maquinasConKg?: { maquinaId: string; kg: number }[],
    maquinasIds?: string[],
  ) => {
    const { accion, lote, columna } = pinModal;

    if (!lote || !columna) return;

    toast({ title: `Validado: ${operarioNombre}` });

    if (accion === 'iniciar') {
      iniciarMutation.mutate({
        loteId: lote.id,
        etapaId: columna.etapa_id,
        operarioId,
        maquinasIds,
        canastosIds,
        pesoKg,
        maquinasConKg,
      });
    } else {
      // Al finalizar LAV el lote SIEMPRE debe pasar por DIVISIÓN
      // antes de cualquier bifurcación a SEC/PLA. Si existe una columna
      // que permite bifurcación (División), se fuerza como siguiente etapa.
      let overrideSiguiente = siguienteEtapaId;
      if (columna.etapa_codigo === 'LAV' && !overrideSiguiente) {
        const divCol = kanban?.columnas.find((c) => c.permite_bifurcacion);
        if (divCol) overrideSiguiente = divCol.etapa_id;
      }
      finalizarMutation.mutate({
        loteId: lote.id,
        etapaId: columna.etapa_id,
        responsable_id: operarioId,
        canastos_ids: canastosIds,
        peso_kg: pesoKg,
        siguiente_etapa_id: overrideSiguiente,
      });
    }

    setPinModal({ open: false, accion: 'iniciar' });
  };

  // Usar el campo del backend para determinar si está en proceso
  const getLoteEnProceso = (lote: KanbanLote) => {
    return lote.etapa_en_proceso;
  };

  // Toggle fullscreen
  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen();
      setFullscreen(true);
    } else {
      document.exitFullscreen();
      setFullscreen(false);
    }
  };

  // Resumen stats - calculado desde los datos del backend
  const stats = kanban ? {
    total: kanban.total_lotes,
    atrasados: kanban.lotes_atrasados,
    enProceso: kanban.columnas.reduce((acc, col) =>
      acc + col.lotes.filter((l) => l.etapa_en_proceso).length, 0),
    urgentes: kanban.columnas.reduce((acc, col) =>
      acc + col.lotes.filter((l) => l.prioridad === 'urgente').length, 0),
  } : { total: 0, atrasados: 0, enProceso: 0, urgentes: 0 };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <RefreshCw className="h-16 w-16 animate-spin text-primary mx-auto mb-4" />
          <p className="text-xl text-gray-600">Cargando producción...</p>
        </div>
      </div>
    );
  }

  return (
    <div className={`h-screen bg-gray-50 flex flex-col overflow-hidden ${fullscreen ? 'p-4' : ''}`}>
      {/* Header fijo */}
      <div className="bg-white border-b flex-shrink-0 px-3 sm:px-6 py-3 sm:py-4">
        <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-3">
          {/* Logo y título */}
          <div className="flex items-center gap-3 sm:gap-4">
            <div className="w-10 h-10 sm:w-12 sm:h-12 bg-primary rounded-xl flex items-center justify-center flex-shrink-0">
              <Package className="h-6 w-6 sm:h-7 sm:w-7 text-white" />
            </div>
            <div className="min-w-0">
              <h1 className="text-lg sm:text-2xl font-bold text-gray-900 truncate">Panel de Producción</h1>
              <p className="text-gray-500 text-xs sm:text-sm truncate">
                {new Date().toLocaleDateString('es-AR', {
                  weekday: 'long',
                  day: 'numeric',
                  month: 'long'
                })}
              </p>
            </div>
          </div>

          {/* Stats rápidos */}
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:flex xl:items-center gap-2 sm:gap-3 xl:gap-6">
            <div className="text-center px-2 sm:px-4 py-2 bg-gray-100 rounded-xl">
              <p className="text-xl sm:text-3xl font-bold text-gray-900">{stats.total}</p>
              <p className="text-[10px] sm:text-xs text-gray-500 leading-tight">LOTES ACTIVOS</p>
            </div>
            {stats.enProceso > 0 && (
              <div className="text-center px-2 sm:px-4 py-2 bg-blue-100 rounded-xl">
                <p className="text-xl sm:text-3xl font-bold text-blue-700">{stats.enProceso}</p>
                <p className="text-[10px] sm:text-xs text-blue-600 leading-tight">EN PROCESO</p>
              </div>
            )}
            {stats.atrasados > 0 && (
              <div className="text-center px-2 sm:px-4 py-2 bg-red-100 rounded-xl">
                <p className="text-xl sm:text-3xl font-bold text-red-700">{stats.atrasados}</p>
                <p className="text-[10px] sm:text-xs text-red-600 leading-tight">ATRASADOS</p>
              </div>
            )}
            {stats.urgentes > 0 && (
              <div className="text-center px-2 sm:px-4 py-2 bg-amber-100 rounded-xl">
                <p className="text-xl sm:text-3xl font-bold text-amber-700">{stats.urgentes}</p>
                <p className="text-[10px] sm:text-xs text-amber-600 leading-tight">URGENTES</p>
              </div>
            )}
          </div>

          {/* Acciones */}
          <div className="flex items-center gap-2 sm:gap-3">
            <Button
              onClick={() => navigate('/produccion/lotes/nuevo')}
              className="h-10 sm:h-12 flex-1 xl:flex-initial bg-primary hover:bg-primary/90"
            >
              <Plus className="h-4 w-4 sm:h-5 sm:w-5 sm:mr-2" />
              <span className="hidden sm:inline">Nuevo Lote</span>
            </Button>
            <Button
              variant="outline"
              onClick={() => navigate('/remitos/manual')}
              className="h-10 sm:h-12 flex-1 xl:flex-initial"
            >
              <FileText className="h-4 w-4 sm:h-5 sm:w-5 sm:mr-2" />
              <span className="hidden sm:inline">Remito manual</span>
            </Button>
            <Button
              variant="outline"
              onClick={() => refetch()}
              className="h-10 sm:h-12 flex-1 xl:flex-initial"
            >
              <RefreshCw className="h-4 w-4 sm:h-5 sm:w-5 sm:mr-2" />
              <span className="hidden sm:inline">Actualizar</span>
            </Button>
            <Button
              variant="outline"
              onClick={toggleFullscreen}
              className="h-10 sm:h-12 hidden sm:inline-flex"
            >
              <Maximize2 className="h-5 w-5" />
            </Button>
            {!esOperario && (
              <Button
                variant="outline"
                onClick={() => navigate('/produccion')}
                className="h-10 sm:h-12 flex-1 xl:flex-initial"
              >
                <span className="text-sm sm:text-base">Vista Admin</span>
                <ChevronRight className="h-4 w-4 sm:h-5 sm:w-5 ml-1" />
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* Alerta de lotes trabados: etapas con máquinas tomadas hace más de
          4h (sospechoso) o 24h (crítico). El banner lo ve el jefe para
          intervenir antes de que la retención trabe a otros lotes. */}
      {lotesTrabados.length > 0 && (
        <div
          className={`flex-shrink-0 px-3 sm:px-6 py-2.5 border-b ${
            lotesTrabados.some((l) => l.severidad === 'critico')
              ? 'bg-red-50 border-red-200'
              : 'bg-amber-50 border-amber-200'
          }`}
        >
          <div className="flex items-start gap-2">
            <AlertTriangle
              className={`h-5 w-5 mt-0.5 flex-shrink-0 ${
                lotesTrabados.some((l) => l.severidad === 'critico') ? 'text-red-600' : 'text-amber-600'
              }`}
            />
            <div className="min-w-0 flex-1">
              <p
                className={`text-sm font-semibold ${
                  lotesTrabados.some((l) => l.severidad === 'critico') ? 'text-red-800' : 'text-amber-800'
                }`}
              >
                {lotesTrabados.length === 1
                  ? '1 lote trabado está reteniendo máquinas'
                  : `${lotesTrabados.length} lotes trabados están reteniendo máquinas`}
              </p>
              <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-gray-700 mt-0.5">
                {lotesTrabados.map((l) => (
                  <span key={l.lote_id}>
                    <strong>{l.lote_numero}</strong> en {l.etapa_nombre} hace{' '}
                    {l.horas_en_etapa < 24
                      ? `${l.horas_en_etapa.toFixed(1)}h`
                      : `${Math.floor(l.horas_en_etapa / 24)}d ${Math.round(l.horas_en_etapa % 24)}h`}
                    {l.maquinas_codigos.length > 0 && ` (${l.maquinas_codigos.join(', ')})`}
                  </span>
                ))}
              </div>
              <p className="text-[11px] text-gray-500 mt-1">
                Revertí el inicio o finalizá la etapa para liberar las máquinas.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Tablero Kanban */}
      <div className="p-3 sm:p-6 overflow-x-auto flex-1 overflow-y-hidden">
        <div className="flex gap-3 sm:gap-6 h-full" style={{ minWidth: 'max-content' }}>
          {/* Columnas — los lotes en CONT se fusionan en la columna FIN
              (con flag _estaEnConteo para que la card muestre "IR A CONTEO"). */}
          {(() => {
            const contLotes = (kanban?.columnas.find((c) => c.etapa_codigo === 'CONT')?.lotes ?? [])
              .map((l) => ({ ...l, _estaEnConteo: true }));
            return kanban?.columnas
              .filter((c) => c.etapa_codigo !== 'CONT')
              .map((columna) => {
                const columnaFinal =
                  columna.etapa_codigo === 'FIN'
                    ? { ...columna, lotes: [...contLotes, ...columna.lotes] }
                    : columna;
                return (
                  <EtapaColumna
                    key={columna.etapa_id}
                    columna={columnaFinal}
                    onIniciar={handleIniciar}
                    onFinalizar={handleFinalizar}
                    onDividir={handleDividir}
                    onCorregir={handleCorregir}
                    onIrConteo={handleIrConteo}
                    onRevertir={handleRevertir}
                    esSuperadmin={user?.rol === 'superadmin'}
                    getLoteEnProceso={getLoteEnProceso}
                  />
                );
              });
          })()}

        </div>
      </div>

      {/* Modal PIN */}
      <PinModalGrande
        open={pinModal.open}
        onClose={() => setPinModal({ open: false, accion: 'iniciar' })}
        onConfirm={handlePinConfirm}
        title={pinModal.accion === 'iniciar' ? 'Iniciar Etapa' : 'Finalizar Etapa'}
        loteNumero={pinModal.lote?.numero}
        etapaNombre={pinModal.columna?.etapa_nombre}
        etapaCodigo={pinModal.columna?.etapa_codigo}
        accion={pinModal.accion}
        requiereMaquina={!!pinModal.columna?.requiere_maquina}
        tipoMaquina={pinModal.columna?.tipo_maquina ?? null}
        routingOptions={undefined}
      />

      {/* Modal Dividir lote (bifurcación: Estirado, Planchado/Secado) */}
      {dividirData && (
        <DividirLoteModal
          open={true}
          onClose={() => setDividirData(null)}
          loteId={dividirData.loteId}
          loteNumero={dividirData.loteNumero}
          etapaId={dividirData.etapaId}
          etapaNombre={dividirData.etapaNombre}
          pesoTotalKg={dividirData.pesoKg}
        />
      )}

      {/* Modal Corregir lote en proceso */}
      {corregirData && (
        <CorregirEtapaModal
          open={true}
          onClose={() => setCorregirData(null)}
          loteId={corregirData.loteId}
          etapaId={corregirData.etapaId}
          loteNumero={corregirData.loteNumero}
          etapaNombre={corregirData.etapaNombre}
          pesoActualKg={corregirData.pesoActualKg}
          requiereMaquina={corregirData.requiereMaquina}
          tipoMaquina={corregirData.tipoMaquina}
          maquinasActuales={corregirData.maquinasActuales}
        />
      )}
    </div>
  );
}
