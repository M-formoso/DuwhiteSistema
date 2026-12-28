/**
 * Detalle de Cliente
 */

import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeft,
  Edit,
  RefreshCw,
  User,
  Phone,
  Mail,
  MapPin,
  Building,
  DollarSign,
  Calendar,
  CreditCard,
  FileText,
  Plus,
  ChevronRight,
  Key,
  UserPlus,
  Copy,
  Check,
  Eye,
  EyeOff,
  Shield,
  Trash2,
  AlertTriangle,
  Shirt,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { useToast } from '@/hooks/use-toast';

import { clienteService } from '@/services/clienteService';
import { usuarioService, type Usuario } from '@/services/usuarioService';
import { produccionService } from '@/services/produccionService';
import { listaPreciosService } from '@/services/servicioService';
import { formatNumber, formatDate } from '@/utils/formatters';
import { TIPOS_CLIENTE, CONDICIONES_IVA, MEDIOS_PAGO } from '@/types/cliente';
import type { MedioPago } from '@/types/cliente';
import { BANCOS_ARGENTINA, TIPOS_CHEQUE } from '@/types/tesoreria';
import { AdelantosPanel } from '@/components/clientes/AdelantosPanel';

export default function ClienteDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();

  const [showPagoModal, setShowPagoModal] = useState(false);
  const [pagoMonto, setPagoMonto] = useState('');
  const [pagoMedio, setPagoMedio] = useState<MedioPago>('efectivo');
  const [pagoReferencia, setPagoReferencia] = useState('');
  // Detalle Cheque
  const [pagoChequeNumero, setPagoChequeNumero] = useState('');
  const [pagoChequeBanco, setPagoChequeBanco] = useState('');
  const [pagoChequeFechaVenc, setPagoChequeFechaVenc] = useState('');
  const [pagoChequeLibrador, setPagoChequeLibrador] = useState('');
  const [pagoChequeTipo, setPagoChequeTipo] = useState<'fisico' | 'echeq'>('fisico');
  // Detalle Transferencia
  const [pagoTransfBanco, setPagoTransfBanco] = useState('');
  const [pagoTransfNumero, setPagoTransfNumero] = useState('');

  // Estados para gestión de usuario
  const [showCrearUsuarioModal, setShowCrearUsuarioModal] = useState(false);
  const [showResetPasswordModal, setShowResetPasswordModal] = useState(false);
  const [nuevoUsuarioEmail, setNuevoUsuarioEmail] = useState('');
  const [nuevoUsuarioPassword, setNuevoUsuarioPassword] = useState('');
  const [nuevoUsuarioNombre, setNuevoUsuarioNombre] = useState('');
  const [nuevoUsuarioApellido, setNuevoUsuarioApellido] = useState('');
  const [nuevoUsuarioVePrecios, setNuevoUsuarioVePrecios] = useState(true);
  const [nuevaPassword, setNuevaPassword] = useState('');
  // Id del usuario del cliente actualmente "expandido" (para ver password / actuar sobre él)
  const [usuarioGestionadoId, setUsuarioGestionadoId] = useState<string | null>(null);
  const [usuarioEliminarId, setUsuarioEliminarId] = useState<string | null>(null);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [showEliminarModal, setShowEliminarModal] = useState(false);

  // Estado para asignar lista de precios desde el detalle
  const [showListaPreciosModal, setShowListaPreciosModal] = useState(false);
  const [listaPreciosSeleccionada, setListaPreciosSeleccionada] = useState<string>('');

  // Estados para lote directo
  const [showLoteDirectoModal, setShowLoteDirectoModal] = useState(false);
  const [loteDirectoForm, setLoteDirectoForm] = useState({
    tipo_servicio: 'lavado_normal',
    peso_entrada_kg: '',
    cantidad_prendas: '',
    monto_cobro: '',
    estado_facturacion: 'sin_facturar',
    descripcion: '',
  });

  // Query del cliente
  const { data: cliente, isLoading } = useQuery({
    queryKey: ['cliente', id],
    queryFn: () => clienteService.getCliente(id!),
    enabled: Boolean(id),
  });

  // Query del estado de cuenta
  const { data: estadoCuenta } = useQuery({
    queryKey: ['cliente-estado-cuenta', id],
    queryFn: () => clienteService.getEstadoCuenta(id!),
    enabled: Boolean(id),
  });

  // Query de movimientos (solo unos pocos, hay un "Ver más" al cuenta corriente)
  const { data: movimientos } = useQuery({
    queryKey: ['cliente-movimientos', id],
    queryFn: () => clienteService.getMovimientosCuenta(id!, { limit: 5 }),
    enabled: Boolean(id),
  });

  // Query de pedidos (solo los últimos, hay un "Ver más" a la lista completa)
  const { data: pedidos } = useQuery({
    queryKey: ['cliente-pedidos', id],
    queryFn: () => clienteService.getPedidos({ cliente_id: id, limit: 4 }),
    enabled: Boolean(id),
  });

  // Listas de precios activas (para el selector rápido)
  const { data: listasPreciosResp } = useQuery({
    queryKey: ['listas-precios-activas'],
    queryFn: () => listaPreciosService.listar({ activa: true, limit: 100 }),
  });
  const listasPrecios = listasPreciosResp?.items || [];
  const listaPreciosActual = listasPrecios.find((l: any) => l.id === cliente?.lista_precios_id);

  const asignarListaMutation = useMutation({
    mutationFn: (listaId: string | null) =>
      clienteService.updateCliente(id!, { lista_precios_id: listaId }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['cliente', id] });
      toast({
        title: 'Lista de precios actualizada',
        description: 'Los pedidos, conteos y facturas manuales van a usar estos precios.',
      });
      setShowListaPreciosModal(false);
    },
    onError: () => {
      toast({
        title: 'Error',
        description: 'No se pudo actualizar la lista de precios.',
        variant: 'destructive',
      });
    },
  });

  // Query de usuarios del cliente
  const { data: usuariosCliente, isLoading: loadingUsuarios } = useQuery({
    queryKey: ['cliente-usuarios', id],
    queryFn: () => usuarioService.getUsuariosPorCliente(id!),
    enabled: Boolean(id),
  });

  // Lista de usuarios y usuario "gestionado" actualmente (reset/ver password)
  const usuariosClienteList = (usuariosCliente || []) as Usuario[];
  const usuarioGestionado = usuariosClienteList.find((u) => u.id === usuarioGestionadoId);

  // Query para obtener credenciales del usuario gestionado (para mostrar password)
  const { data: usuarioConCredenciales } = useQuery({
    queryKey: ['usuario-credenciales', usuarioGestionadoId],
    queryFn: () => usuarioService.getUsuarioConCredenciales(usuarioGestionadoId!),
    enabled: Boolean(usuarioGestionadoId),
  });

  // Mutation para registrar pago
  const pagoMutation = useMutation({
    mutationFn: () => {
      // Validación local para cheque
      if (pagoMedio === 'cheque') {
        if (!pagoChequeNumero.trim() || !pagoChequeBanco || !pagoChequeFechaVenc) {
          throw new Error(
            'Para pagos con cheque: número, banco emisor y fecha de vencimiento son obligatorios.'
          );
        }
      }
      return clienteService.registrarPago(id!, {
        monto: parseFloat(pagoMonto),
        fecha: new Date().toLocaleDateString('en-CA'),
        medio_pago: pagoMedio,
        referencia_pago: pagoReferencia || undefined,
        // Cheque
        cheque_numero: pagoMedio === 'cheque' ? pagoChequeNumero.trim() : undefined,
        cheque_banco: pagoMedio === 'cheque' ? pagoChequeBanco : undefined,
        cheque_fecha_vencimiento:
          pagoMedio === 'cheque' ? pagoChequeFechaVenc : undefined,
        cheque_librador:
          pagoMedio === 'cheque' && pagoChequeLibrador ? pagoChequeLibrador : undefined,
        cheque_tipo: pagoMedio === 'cheque' ? pagoChequeTipo : undefined,
        // Transferencia
        transferencia_banco_origen:
          pagoMedio === 'transferencia' && pagoTransfBanco ? pagoTransfBanco : undefined,
        transferencia_numero:
          pagoMedio === 'transferencia' && pagoTransfNumero ? pagoTransfNumero : undefined,
      });
    },
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['cliente', id] });
      queryClient.invalidateQueries({ queryKey: ['cliente-estado-cuenta', id] });
      queryClient.invalidateQueries({ queryKey: ['cliente-movimientos', id] });
      toast({
        title: 'Pago registrado',
        description: `Recibo ${result.recibo_numero} generado. Nuevo saldo: $${formatNumber(result.saldo_posterior, 2)}`,
      });
      setShowPagoModal(false);
      setPagoMonto('');
      setPagoReferencia('');
      setPagoChequeNumero('');
      setPagoChequeBanco('');
      setPagoChequeFechaVenc('');
      setPagoChequeLibrador('');
      setPagoChequeTipo('fisico');
      setPagoTransfBanco('');
      setPagoTransfNumero('');
    },
    onError: (e: unknown) => {
      const msg =
        e instanceof Error
          ? e.message
          : (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
            'No se pudo registrar el pago.';
      toast({
        title: 'Error',
        description: msg,
        variant: 'destructive',
      });
    },
  });

  // Mutation para crear usuario
  const crearUsuarioMutation = useMutation({
    mutationFn: (payload: {
      email: string;
      password: string;
      nombre?: string;
      apellido?: string;
      ve_precios: boolean;
    }) =>
      usuarioService.createUsuarioParaCliente({
        cliente_id: id!,
        email: payload.email,
        password: payload.password,
        nombre: payload.nombre || cliente?.razon_social?.split(' ')[0],
        apellido: payload.apellido || '',
        ve_precios: payload.ve_precios,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['cliente-usuarios', id] });
      toast({
        title: 'Usuario creado',
        description: 'El usuario para el cliente ha sido creado exitosamente.',
      });
      setShowCrearUsuarioModal(false);
      setNuevoUsuarioEmail('');
      setNuevoUsuarioPassword('');
      setNuevoUsuarioNombre('');
      setNuevoUsuarioApellido('');
      setNuevoUsuarioVePrecios(true);
    },
    onError: (error: Error) => {
      toast({
        title: 'Error',
        description: error.message || 'No se pudo crear el usuario.',
        variant: 'destructive',
      });
    },
  });

  // Mutation para resetear contraseña del usuario gestionado
  const resetPasswordMutation = useMutation({
    mutationFn: () =>
      usuarioService.resetPassword(usuarioGestionadoId!, {
        password_nuevo: nuevaPassword,
        guardar_password_visible: true,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['cliente-usuarios', id] });
      queryClient.invalidateQueries({ queryKey: ['usuario-credenciales', usuarioGestionadoId] });
      toast({
        title: 'Contraseña actualizada',
        description: 'La contraseña ha sido cambiada exitosamente.',
      });
      setShowResetPasswordModal(false);
      setNuevaPassword('');
    },
    onError: () => {
      toast({
        title: 'Error',
        description: 'No se pudo cambiar la contraseña.',
        variant: 'destructive',
      });
    },
  });

  // Mutation para alternar el permiso ve_precios de un usuario
  const toggleVePreciosMutation = useMutation({
    mutationFn: ({ usuarioId, vePrecios }: { usuarioId: string; vePrecios: boolean }) =>
      usuarioService.updateUsuario(usuarioId, { ve_precios: vePrecios }),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['cliente-usuarios', id] });
      toast({
        title: 'Permiso actualizado',
        description: vars.vePrecios
          ? 'El usuario ahora puede ver precios y deudas.'
          : 'El usuario ya no verá precios ni deudas.',
      });
    },
    onError: () => {
      toast({
        title: 'Error',
        description: 'No se pudo actualizar el permiso.',
        variant: 'destructive',
      });
    },
  });

  // Mutation para eliminar (soft delete) un usuario del cliente
  const eliminarUsuarioMutation = useMutation({
    mutationFn: (usuarioId: string) => usuarioService.deleteUsuario(usuarioId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['cliente-usuarios', id] });
      toast({
        title: 'Usuario eliminado',
        description: 'El usuario fue desactivado correctamente.',
      });
      setUsuarioEliminarId(null);
    },
    onError: (err: Error & { response?: { data?: { detail?: string } } }) => {
      toast({
        title: 'Error',
        description: err.response?.data?.detail || 'No se pudo eliminar el usuario.',
        variant: 'destructive',
      });
    },
  });

  // Mutation para eliminar (desactivar) cliente
  const eliminarMutation = useMutation({
    mutationFn: () => clienteService.deleteCliente(id!),
    onSuccess: () => {
      toast({
        title: 'Cliente desactivado',
        description: 'El cliente ha sido desactivado correctamente.',
      });
      navigate('/clientes');
    },
    onError: (error: Error & { response?: { data?: { detail?: string } } }) => {
      const mensaje = error.response?.data?.detail || 'No se pudo desactivar el cliente.';
      toast({
        title: 'Error',
        description: mensaje,
        variant: 'destructive',
      });
      setShowEliminarModal(false);
    },
  });

  // Mutation para crear lote directo
  const crearLoteDirectoMutation = useMutation({
    mutationFn: (data: {
      cliente_id: string;
      tipo_servicio: string;
      peso_entrada_kg?: number;
      cantidad_prendas?: number;
      monto_cobro: number;
      estado_facturacion: string;
      descripcion?: string;
    }) => produccionService.crearLoteDirecto(data),
    onSuccess: (response) => {
      toast({
        title: 'Lote creado',
        description: response.mensaje || 'El lote se creó y el cargo fue registrado en cuenta corriente.',
      });
      setShowLoteDirectoModal(false);
      setLoteDirectoForm({
        tipo_servicio: 'lavado_normal',
        peso_entrada_kg: '',
        cantidad_prendas: '',
        monto_cobro: '',
        estado_facturacion: 'sin_facturar',
        descripcion: '',
      });
      // Refrescar datos
      queryClient.invalidateQueries({ queryKey: ['cliente', id] });
      queryClient.invalidateQueries({ queryKey: ['estado-cuenta', id] });
    },
    onError: (error: Error & { response?: { data?: { detail?: string } } }) => {
      const mensaje = error.response?.data?.detail || 'No se pudo crear el lote.';
      toast({
        title: 'Error',
        description: mensaje,
        variant: 'destructive',
      });
    },
  });

  // Función para copiar al portapapeles
  const copyToClipboard = (text: string, field: string) => {
    navigator.clipboard.writeText(text);
    setCopiedField(field);
    setTimeout(() => setCopiedField(null), 2000);
  };

  // Generar contraseña aleatoria
  const generarPassword = () => {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
    let password = '';
    for (let i = 0; i < 10; i++) {
      password += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return password;
  };

  const getTipoLabel = (tipo: string) => {
    return TIPOS_CLIENTE.find((t) => t.value === tipo)?.label || tipo;
  };

  const getCondicionIVALabel = (cond: string) => {
    return CONDICIONES_IVA.find((c) => c.value === cond)?.label || cond;
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-64">
        <RefreshCw className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  if (!cliente) {
    return (
      <div className="text-center py-12">
        <p className="text-gray-500">Cliente no encontrado</p>
        <Button variant="link" onClick={() => navigate('/clientes')}>
          Volver a la lista
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4 sm:space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex items-start gap-2 sm:gap-3 min-w-0">
          <Button variant="ghost" size="icon" onClick={() => navigate(-1)} className="flex-shrink-0">
            <ArrowLeft className="h-5 w-5" />
          </Button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg sm:text-2xl font-bold text-gray-900 break-words">
                {cliente.nombre_fantasia || cliente.razon_social}
              </h1>
              <Badge variant="outline">{getTipoLabel(cliente.tipo)}</Badge>
              <Badge
                className={
                  cliente.activo ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-700'
                }
              >
                {cliente.activo ? 'Activo' : 'Inactivo'}
              </Badge>
            </div>
            <p className="text-sm text-gray-500 font-mono mt-1">{cliente.codigo}</p>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:flex sm:flex-wrap gap-2 lg:flex-shrink-0">
          {cliente.activo && (
            <Button
              variant="outline"
              className="text-red-600 border-red-300 hover:bg-red-50 w-full sm:w-auto"
              onClick={() => setShowEliminarModal(true)}
            >
              <Trash2 className="h-4 w-4 sm:mr-2" />
              <span className="ml-2 sm:ml-0">Eliminar</span>
            </Button>
          )}
          <Button
            variant="outline"
            onClick={() => navigate(`/clientes/${id}/editar`)}
            className="w-full sm:w-auto"
          >
            <Edit className="h-4 w-4 sm:mr-2" />
            <span className="ml-2 sm:ml-0">Editar</span>
          </Button>
          <Button
            onClick={() => navigate(`/pedidos/nuevo?cliente=${id}`)}
            className="w-full sm:w-auto col-span-2 sm:col-span-1"
          >
            <Plus className="h-4 w-4 sm:mr-2" />
            <span className="ml-2 sm:ml-0">Nuevo Pedido</span>
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Columna principal */}
        <div className="lg:col-span-2 space-y-6">
          {/* Info General */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <User className="h-5 w-5" />
                Información General
              </CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
              <div className="min-w-0">
                <p className="text-sm text-gray-500">Razón Social</p>
                <p className="font-medium break-words">{cliente.razon_social}</p>
              </div>
              {cliente.nombre_fantasia && (
                <div className="min-w-0">
                  <p className="text-sm text-gray-500">Nombre Fantasía</p>
                  <p className="font-medium break-words">{cliente.nombre_fantasia}</p>
                </div>
              )}
              <div>
                <p className="text-sm text-gray-500">CUIT</p>
                <p className="font-medium">{cliente.cuit || '-'}</p>
              </div>
              <div>
                <p className="text-sm text-gray-500">Condición IVA</p>
                <p className="font-medium">{getCondicionIVALabel(cliente.condicion_iva)}</p>
              </div>
            </CardContent>
          </Card>

          {/* Contacto */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Phone className="h-5 w-5" />
                Contacto
              </CardTitle>
            </CardHeader>
            <CardContent className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
              {cliente.email && (
                <div className="flex items-center gap-2 min-w-0">
                  <Mail className="h-4 w-4 text-gray-400 flex-shrink-0" />
                  <a
                    href={`mailto:${cliente.email}`}
                    className="text-primary hover:underline truncate"
                  >
                    {cliente.email}
                  </a>
                </div>
              )}
              {cliente.telefono && (
                <div className="flex items-center gap-2">
                  <Phone className="h-4 w-4 text-gray-400" />
                  <span>{cliente.telefono}</span>
                </div>
              )}
              {cliente.celular && (
                <div className="flex items-center gap-2">
                  <Phone className="h-4 w-4 text-gray-400" />
                  <span>{cliente.celular}</span>
                </div>
              )}
              {cliente.contacto_nombre && (
                <div>
                  <p className="text-sm text-gray-500">Contacto</p>
                  <p className="font-medium">
                    {cliente.contacto_nombre}
                    {cliente.contacto_cargo && ` - ${cliente.contacto_cargo}`}
                  </p>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Dirección */}
          {(cliente.direccion || cliente.ciudad) && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <MapPin className="h-5 w-5" />
                  Dirección
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p>
                  {cliente.direccion}
                  {cliente.direccion && cliente.ciudad && ', '}
                  {cliente.ciudad}
                  {cliente.provincia && `, ${cliente.provincia}`}
                  {cliente.codigo_postal && ` (${cliente.codigo_postal})`}
                </p>
              </CardContent>
            </Card>
          )}

          {/* Acceso al Sistema */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  <Shield className="h-5 w-5" />
                  Acceso al Sistema
                  {usuariosClienteList.length > 0 && (
                    <Badge variant="secondary" className="ml-1">
                      {usuariosClienteList.length}
                    </Badge>
                  )}
                </CardTitle>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    // Pre-llenar solo si es el primer usuario
                    if (usuariosClienteList.length === 0) {
                      setNuevoUsuarioEmail(cliente.email || '');
                      setNuevoUsuarioNombre(cliente.contacto_nombre?.split(' ')[0] || '');
                      setNuevoUsuarioApellido(
                        cliente.contacto_nombre?.split(' ').slice(1).join(' ') || ''
                      );
                    } else {
                      setNuevoUsuarioEmail('');
                      setNuevoUsuarioNombre('');
                      setNuevoUsuarioApellido('');
                    }
                    setNuevoUsuarioPassword(generarPassword());
                    setNuevoUsuarioVePrecios(true);
                    setShowCrearUsuarioModal(true);
                  }}
                >
                  <UserPlus className="h-4 w-4 mr-1" />
                  Nuevo
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {loadingUsuarios ? (
                <div className="flex items-center justify-center py-4">
                  <RefreshCw className="h-5 w-5 animate-spin text-gray-400" />
                </div>
              ) : usuariosClienteList.length === 0 ? (
                <p className="text-sm text-gray-500 text-center py-4">
                  Este cliente todavía no tiene usuarios de acceso.
                </p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {usuariosClienteList.map((u) => {
                    const expandido = usuarioGestionadoId === u.id;
                    const puedeVerPrecios = u.ve_precios !== false;
                    return (
                      <div key={u.id} className="border rounded-lg p-3 space-y-2">
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <code className="text-sm bg-gray-100 px-2 py-0.5 rounded break-all">
                                {u.email}
                              </code>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6"
                                onClick={() => copyToClipboard(u.email, `email-${u.id}`)}
                              >
                                {copiedField === `email-${u.id}` ? (
                                  <Check className="h-3 w-3 text-green-600" />
                                ) : (
                                  <Copy className="h-3 w-3" />
                                )}
                              </Button>
                            </div>
                            <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                              {u.activo ? (
                                <Badge className="bg-green-100 text-green-700 text-[10px]">
                                  Activo
                                </Badge>
                              ) : (
                                <Badge variant="secondary" className="text-[10px]">
                                  Inactivo
                                </Badge>
                              )}
                              <Badge
                                variant={puedeVerPrecios ? 'default' : 'outline'}
                                className="text-[10px]"
                              >
                                {puedeVerPrecios ? '$ Ve precios' : 'Sin precios'}
                              </Badge>
                            </div>
                          </div>
                          <div className="flex flex-col gap-1">
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-7 w-7"
                              title={expandido ? 'Cerrar' : 'Ver contraseña'}
                              onClick={() =>
                                setUsuarioGestionadoId(expandido ? null : u.id)
                              }
                            >
                              {expandido ? (
                                <EyeOff className="h-4 w-4" />
                              ) : (
                                <Eye className="h-4 w-4" />
                              )}
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-7 w-7"
                              title="Cambiar contraseña"
                              onClick={() => {
                                setUsuarioGestionadoId(u.id);
                                setNuevaPassword(generarPassword());
                                setShowResetPasswordModal(true);
                              }}
                            >
                              <Key className="h-4 w-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-7 w-7 text-red-500 hover:text-red-600"
                              title="Eliminar usuario"
                              onClick={() => setUsuarioEliminarId(u.id)}
                            >
                              <AlertTriangle className="h-4 w-4" />
                            </Button>
                          </div>
                        </div>

                        {/* Contraseña visible (solo si expandido) */}
                        {expandido && (
                          <div className="pt-2 border-t space-y-2">
                            <p className="text-xs text-gray-500">Contraseña</p>
                            <div className="flex items-center gap-2">
                              <code className="flex-1 bg-gray-100 px-2 py-1 rounded text-sm font-mono break-all">
                                {usuarioConCredenciales?.password_visible || '••••••••'}
                              </code>
                              {usuarioConCredenciales?.password_visible && (
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-7 w-7"
                                  onClick={() =>
                                    copyToClipboard(
                                      usuarioConCredenciales.password_visible!,
                                      `pw-${u.id}`
                                    )
                                  }
                                >
                                  {copiedField === `pw-${u.id}` ? (
                                    <Check className="h-3 w-3 text-green-600" />
                                  ) : (
                                    <Copy className="h-3 w-3" />
                                  )}
                                </Button>
                              )}
                            </div>
                            {!usuarioConCredenciales?.password_visible && (
                              <p className="text-xs text-orange-600">
                                La contraseña no está guardada. Reseteala para poder verla.
                              </p>
                            )}
                          </div>
                        )}

                        {/* Toggle ve_precios */}
                        <div className="flex items-center justify-between pt-2 border-t">
                          <span className="text-xs text-gray-600">
                            Puede ver precios y deudas
                          </span>
                          <Button
                            variant={puedeVerPrecios ? 'default' : 'outline'}
                            size="sm"
                            className="h-7 text-xs"
                            disabled={toggleVePreciosMutation.isPending}
                            onClick={() =>
                              toggleVePreciosMutation.mutate({
                                usuarioId: u.id,
                                vePrecios: !puedeVerPrecios,
                              })
                            }
                          >
                            {puedeVerPrecios ? 'Sí' : 'No'}
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

        </div>

        {/* Sidebar */}
        <div className="space-y-6">
          {/* Estado de Cuenta */}
          <Card className={cliente.tiene_deuda ? 'border-orange-300' : ''}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <DollarSign className="h-5 w-5" />
                Estado de Cuenta
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="text-center py-4">
                <p className="text-sm text-gray-500">Saldo Actual</p>
                <p
                  className={`text-2xl sm:text-3xl font-bold break-words ${
                    cliente.tiene_deuda ? 'text-red-600' : 'text-green-600'
                  }`}
                >
                  ${formatNumber(cliente.saldo_cuenta_corriente, 2)}
                </p>
              </div>

              {estadoCuenta && (
                <div className="space-y-2 text-sm">
                  {estadoCuenta.limite_credito && (
                    <div className="flex justify-between">
                      <span className="text-gray-500">Límite de crédito:</span>
                      <span>${formatNumber(estadoCuenta.limite_credito, 2)}</span>
                    </div>
                  )}
                  {estadoCuenta.credito_disponible !== null && (
                    <div className="flex justify-between">
                      <span className="text-gray-500">Crédito disponible:</span>
                      <span
                        className={estadoCuenta.credito_disponible < 0 ? 'text-red-600' : ''}
                      >
                        ${formatNumber(estadoCuenta.credito_disponible, 2)}
                      </span>
                    </div>
                  )}
                  <div className="flex justify-between">
                    <span className="text-gray-500">Facturado este mes:</span>
                    <span>${formatNumber(estadoCuenta.total_facturado_mes, 2)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-gray-500">Pagado este mes:</span>
                    <span>${formatNumber(estadoCuenta.total_pagado_mes, 2)}</span>
                  </div>
                </div>
              )}

              <div className="space-y-2">
                <Button
                  variant="default"
                  className="w-full bg-cyan-600 hover:bg-cyan-700"
                  onClick={() => setShowLoteDirectoModal(true)}
                >
                  <Shirt className="h-4 w-4 mr-2" />
                  Nuevo Lote de Lavado
                </Button>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    className="flex-1"
                    onClick={() => navigate(`/clientes/${id}/cuenta-corriente`)}
                  >
                    Ver cuenta
                  </Button>
                  <Button
                    className="flex-1"
                    onClick={() => {
                      setPagoMonto(cliente.saldo_cuenta_corriente?.toString() || '');
                      setPagoMedio('efectivo');
                      setPagoReferencia('');
                      setShowPagoModal(true);
                    }}
                  >
                    <CreditCard className="h-4 w-4 mr-2" />
                    Pagar
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Adelantos / Precompra */}
          <AdelantosPanel
            clienteId={cliente.id}
            clienteNombre={cliente.nombre_fantasia || cliente.razon_social}
          />

          {/* Lista de Precios asignada */}
          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center justify-between gap-2">
                <span>Lista de precios</span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setListaPreciosSeleccionada(cliente.lista_precios_id || 'none');
                    setShowListaPreciosModal(true);
                  }}
                >
                  {listaPreciosActual ? 'Cambiar' : 'Asignar'}
                </Button>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {listaPreciosActual ? (
                <div>
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <Badge className="bg-primary/10 text-primary">{listaPreciosActual.codigo || 'LISTA'}</Badge>
                    <span className="font-semibold break-words">{listaPreciosActual.nombre}</span>
                    {listaPreciosActual.es_lista_base && (
                      <Badge variant="outline" className="text-xs">Base</Badge>
                    )}
                  </div>
                  <p className="text-xs text-gray-500">
                    Los conteos de producción y facturas manuales del cliente usan estos precios.
                  </p>
                </div>
              ) : (
                <div>
                  <p className="text-sm text-gray-600 mb-2">
                    Este cliente todavía no tiene una lista de precios asignada.
                  </p>
                  <p className="text-xs text-gray-500">
                    Sin lista, los precios deben cargarse manualmente al crear pedidos o facturas.
                  </p>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Condiciones Comerciales */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Building className="h-5 w-5" />
                Condiciones
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {cliente.descuento_general && cliente.descuento_general > 0 && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Descuento general:</span>
                  <span className="font-medium">{cliente.descuento_general}%</span>
                </div>
              )}
              {cliente.dias_credito && cliente.dias_credito > 0 && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Días de crédito:</span>
                  <span className="font-medium">{cliente.dias_credito} días</span>
                </div>
              )}
              <div className="flex justify-between">
                <span className="text-gray-500">Requiere factura:</span>
                <span className="font-medium">{cliente.requiere_factura ? 'Sí' : 'No'}</span>
              </div>
              {cliente.dia_retiro_preferido && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Retiro preferido:</span>
                  <span className="font-medium capitalize">
                    {cliente.dia_retiro_preferido}
                    {cliente.horario_retiro_preferido && ` ${cliente.horario_retiro_preferido}`}
                  </span>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Información Adicional */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Calendar className="h-5 w-5" />
                Información
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {cliente.fecha_alta && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Fecha de alta:</span>
                  <span>{formatDate(cliente.fecha_alta)}</span>
                </div>
              )}
              {cliente.fecha_ultima_compra && (
                <div className="flex justify-between">
                  <span className="text-gray-500">Última compra:</span>
                  <span>{formatDate(cliente.fecha_ultima_compra)}</span>
                </div>
              )}
            </CardContent>
          </Card>

        </div>
      </div>

      {/* Historial: Pedidos + Movimientos, full-width abajo en 2 columnas */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        {/* Últimos Pedidos */}
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2">
              <FileText className="h-5 w-5" />
              Últimos Pedidos
            </CardTitle>
            <Button variant="ghost" size="sm" onClick={() => navigate(`/pedidos?cliente=${id}`)}>
              Ver más
              <ChevronRight className="h-4 w-4 ml-1" />
            </Button>
          </CardHeader>
          <CardContent>
            {pedidos?.items && pedidos.items.length > 0 ? (
              <div className="space-y-2">
                {pedidos.items.map((pedido) => (
                  <div
                    key={pedido.id}
                    className="flex items-center justify-between p-3 bg-gray-50 rounded-lg cursor-pointer hover:bg-gray-100"
                    onClick={() => navigate(`/pedidos/${pedido.id}`)}
                  >
                    <div>
                      <p className="font-mono font-medium">{pedido.numero}</p>
                      <p className="text-sm text-gray-500">
                        {formatDate(pedido.fecha_pedido)}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-medium">${formatNumber(pedido.total, 2)}</p>
                      <Badge variant="outline">{pedido.estado}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-center text-gray-500 py-4">Sin pedidos registrados</p>
            )}
          </CardContent>
        </Card>

        {/* Últimos Movimientos */}
        {movimientos?.items && movimientos.items.length > 0 && (
          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2">
                <DollarSign className="h-5 w-5" />
                Últimos Movimientos
              </CardTitle>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => navigate(`/clientes/${id}/cuenta-corriente`)}
              >
                Ver todos
                <ChevronRight className="h-4 w-4 ml-1" />
              </Button>
            </CardHeader>
            <CardContent>
              <div className="space-y-2">
                {movimientos.items.slice(0, 4).map((mov) => (
                  <div
                    key={mov.id}
                    className="flex justify-between text-sm p-3 bg-gray-50 rounded-lg"
                  >
                    <div>
                      <p className="font-medium">{mov.concepto}</p>
                      <p className="text-xs text-gray-500">
                        {formatDate(mov.fecha_movimiento)}
                      </p>
                    </div>
                    <span
                      className={
                        mov.tipo === 'pago' ? 'text-green-600 font-medium' : 'text-red-600 font-medium'
                      }
                    >
                      {mov.tipo === 'pago' ? '-' : '+'}${formatNumber(mov.monto, 2)}
                    </span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      {/* Modal Asignar Lista de Precios */}
      <Dialog open={showListaPreciosModal} onOpenChange={setShowListaPreciosModal}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Asignar lista de precios</DialogTitle>
          </DialogHeader>
          <div className="space-y-3">
            <Label>Lista de precios</Label>
            <Select
              value={listaPreciosSeleccionada}
              onValueChange={setListaPreciosSeleccionada}
            >
              <SelectTrigger>
                <SelectValue placeholder="Elegí una lista" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="none">Sin lista asignada</SelectItem>
                {listasPrecios.map((l: any) => (
                  <SelectItem key={l.id} value={l.id}>
                    {l.nombre} {l.es_lista_base ? ' (base)' : ''}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-gray-500">
              Al hacer un conteo final o una factura manual a este cliente,
              los precios se autocompletan desde esta lista.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setShowListaPreciosModal(false)}>
                Cancelar
              </Button>
              <Button
                onClick={() => asignarListaMutation.mutate(
                  listaPreciosSeleccionada === 'none' ? null : listaPreciosSeleccionada
                )}
                disabled={asignarListaMutation.isPending}
              >
                Guardar
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Modal de Pago */}
      {showPagoModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <Card className="w-full max-w-md m-4">
            <CardHeader>
              <CardTitle>Registrar Pago</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Monto *</Label>
                <Input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={pagoMonto}
                  onChange={(e) => setPagoMonto(e.target.value)}
                  placeholder="0.00"
                />
              </div>

              <div className="space-y-2">
                <Label>Medio de Pago *</Label>
                <Select value={pagoMedio} onValueChange={(v) => setPagoMedio(v as MedioPago)}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {MEDIOS_PAGO.map((mp) => (
                      <SelectItem key={mp.value} value={mp.value}>
                        {mp.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-2">
                <Label>Referencia (opcional)</Label>
                <Input
                  value={pagoReferencia}
                  onChange={(e) => setPagoReferencia(e.target.value)}
                  placeholder="Nro. transferencia, cheque, etc."
                />
              </div>

              {pagoMedio === 'cheque' && (
                <div className="space-y-3 rounded-md border border-gray-200 bg-gray-50 p-3">
                  <p className="text-xs font-medium text-gray-600">Datos del cheque</p>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <Label className="text-xs">Número *</Label>
                      <Input
                        value={pagoChequeNumero}
                        onChange={(e) => setPagoChequeNumero(e.target.value)}
                        placeholder="12345678"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Tipo *</Label>
                      <Select
                        value={pagoChequeTipo}
                        onValueChange={(v) => setPagoChequeTipo(v as 'fisico' | 'echeq')}
                      >
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {TIPOS_CHEQUE.map((t) => (
                            <SelectItem key={t.value} value={t.value}>
                              {t.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Banco emisor *</Label>
                    <Select value={pagoChequeBanco} onValueChange={setPagoChequeBanco}>
                      <SelectTrigger>
                        <SelectValue placeholder="Seleccionar" />
                      </SelectTrigger>
                      <SelectContent>
                        {BANCOS_ARGENTINA.map((b) => (
                          <SelectItem key={b} value={b}>
                            {b}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1">
                      <Label className="text-xs">Vencimiento *</Label>
                      <Input
                        type="date"
                        value={pagoChequeFechaVenc}
                        onChange={(e) => setPagoChequeFechaVenc(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label className="text-xs">Librador</Label>
                      <Input
                        value={pagoChequeLibrador}
                        onChange={(e) => setPagoChequeLibrador(e.target.value)}
                        placeholder="Nombre"
                      />
                    </div>
                  </div>
                </div>
              )}

              {pagoMedio === 'transferencia' && (
                <div className="space-y-3 rounded-md border border-gray-200 bg-gray-50 p-3">
                  <p className="text-xs font-medium text-gray-600">Datos de la transferencia</p>
                  <div className="space-y-1">
                    <Label className="text-xs">Banco de origen</Label>
                    <Select
                      value={pagoTransfBanco || '_none'}
                      onValueChange={(v) => setPagoTransfBanco(v === '_none' ? '' : v)}
                    >
                      <SelectTrigger>
                        <SelectValue placeholder="Seleccionar" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="_none">Sin especificar</SelectItem>
                        {BANCOS_ARGENTINA.map((b) => (
                          <SelectItem key={b} value={b}>
                            {b}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label className="text-xs">Número / comprobante</Label>
                    <Input
                      value={pagoTransfNumero}
                      onChange={(e) => setPagoTransfNumero(e.target.value)}
                      placeholder="Ej: 1234567890"
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-2 pt-4">
                <Button variant="ghost" onClick={() => setShowPagoModal(false)}>
                  Cancelar
                </Button>
                <Button
                  onClick={() => pagoMutation.mutate()}
                  disabled={!pagoMonto || parseFloat(pagoMonto) <= 0 || pagoMutation.isPending}
                >
                  {pagoMutation.isPending ? (
                    <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  ) : null}
                  Registrar Pago
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Modal de Crear Usuario */}
      {showCrearUsuarioModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <Card className="w-full max-w-md m-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <UserPlus className="h-5 w-5" />
                Crear Usuario para Cliente
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Email *</Label>
                <Input
                  type="email"
                  value={nuevoUsuarioEmail}
                  onChange={(e) => setNuevoUsuarioEmail(e.target.value)}
                  placeholder="cliente@ejemplo.com"
                />
              </div>

              <div className="space-y-2">
                <Label>Contraseña *</Label>
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={nuevoUsuarioPassword}
                    onChange={(e) => setNuevoUsuarioPassword(e.target.value)}
                    placeholder="Contraseña"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setNuevoUsuarioPassword(generarPassword())}
                  >
                    Generar
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-2">
                  <Label>Nombre</Label>
                  <Input
                    value={nuevoUsuarioNombre}
                    onChange={(e) => setNuevoUsuarioNombre(e.target.value)}
                    placeholder="Nombre"
                  />
                </div>
                <div className="space-y-2">
                  <Label>Apellido</Label>
                  <Input
                    value={nuevoUsuarioApellido}
                    onChange={(e) => setNuevoUsuarioApellido(e.target.value)}
                    placeholder="Apellido"
                  />
                </div>
              </div>

              {/* Toggle: puede ver precios */}
              <div className="flex items-center justify-between border rounded-lg p-3">
                <div className="flex-1">
                  <p className="text-sm font-medium">Puede ver precios y deudas</p>
                  <p className="text-xs text-gray-500">
                    Si lo desactivás, el usuario no verá importes, saldos ni totales en el portal.
                  </p>
                </div>
                <Button
                  type="button"
                  variant={nuevoUsuarioVePrecios ? 'default' : 'outline'}
                  size="sm"
                  onClick={() => setNuevoUsuarioVePrecios(!nuevoUsuarioVePrecios)}
                >
                  {nuevoUsuarioVePrecios ? 'Sí' : 'No'}
                </Button>
              </div>

              <div className="bg-blue-50 text-blue-700 p-3 rounded-lg text-sm">
                El usuario tendrá rol "Cliente" y solo podrá ver sus propios pedidos y datos.
              </div>

              <div className="flex justify-end gap-2 pt-4">
                <Button
                  variant="ghost"
                  onClick={() => {
                    setShowCrearUsuarioModal(false);
                    setNuevoUsuarioEmail('');
                    setNuevoUsuarioPassword('');
                    setNuevoUsuarioNombre('');
                    setNuevoUsuarioApellido('');
                    setNuevoUsuarioVePrecios(true);
                  }}
                >
                  Cancelar
                </Button>
                <Button
                  onClick={() =>
                    crearUsuarioMutation.mutate({
                      email: nuevoUsuarioEmail,
                      password: nuevoUsuarioPassword,
                      nombre: nuevoUsuarioNombre,
                      apellido: nuevoUsuarioApellido,
                      ve_precios: nuevoUsuarioVePrecios,
                    })
                  }
                  disabled={
                    !nuevoUsuarioEmail ||
                    !nuevoUsuarioPassword ||
                    crearUsuarioMutation.isPending
                  }
                >
                  {crearUsuarioMutation.isPending ? (
                    <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  ) : null}
                  Crear Usuario
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Modal de Resetear Contraseña */}
      {showResetPasswordModal && usuarioGestionado && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <Card className="w-full max-w-md m-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Key className="h-5 w-5" />
                Cambiar Contraseña
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-gray-600">
                Usuario: <span className="font-medium">{usuarioGestionado.email}</span>
              </p>

              <div className="space-y-2">
                <Label>Nueva Contraseña *</Label>
                <div className="flex gap-2">
                  <Input
                    type="text"
                    value={nuevaPassword}
                    onChange={(e) => setNuevaPassword(e.target.value)}
                    placeholder="Nueva contraseña"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setNuevaPassword(generarPassword())}
                  >
                    Generar
                  </Button>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-4">
                <Button
                  variant="ghost"
                  onClick={() => {
                    setShowResetPasswordModal(false);
                    setNuevaPassword('');
                  }}
                >
                  Cancelar
                </Button>
                <Button
                  onClick={() => resetPasswordMutation.mutate()}
                  disabled={!nuevaPassword || resetPasswordMutation.isPending}
                >
                  {resetPasswordMutation.isPending ? (
                    <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  ) : null}
                  Cambiar Contraseña
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Modal de Confirmar Eliminación de USUARIO del cliente */}
      {usuarioEliminarId && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <Card className="w-full max-w-md m-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-red-600">
                <AlertTriangle className="h-5 w-5" />
                Eliminar Usuario
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-gray-700">
                ¿Confirmás eliminar el usuario{' '}
                <span className="font-medium">
                  {usuariosClienteList.find((u) => u.id === usuarioEliminarId)?.email}
                </span>
                ? Ya no podrá acceder al portal.
              </p>
              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={() => setUsuarioEliminarId(null)}>
                  Cancelar
                </Button>
                <Button
                  variant="destructive"
                  onClick={() =>
                    usuarioEliminarId &&
                    eliminarUsuarioMutation.mutate(usuarioEliminarId)
                  }
                  disabled={eliminarUsuarioMutation.isPending}
                >
                  {eliminarUsuarioMutation.isPending ? (
                    <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  ) : null}
                  Eliminar
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Modal de Confirmar Eliminación */}
      {showEliminarModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <Card className="w-full max-w-md m-4">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-red-600">
                <AlertTriangle className="h-5 w-5" />
                Eliminar Cliente
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-gray-600">
                ¿Estás seguro de que deseas eliminar al cliente{' '}
                <span className="font-medium">
                  {cliente.nombre_fantasia || cliente.razon_social}
                </span>
                ?
              </p>

              <div className="bg-amber-50 text-amber-800 p-3 rounded-lg text-sm">
                <p className="font-medium">Esta acción desactivará el cliente.</p>
                <p className="mt-1">
                  El cliente no será eliminado permanentemente, pero no aparecerá en las listas
                  activas ni podrá realizar operaciones.
                </p>
              </div>

              {cliente.tiene_deuda && (
                <div className="bg-red-50 text-red-700 p-3 rounded-lg text-sm">
                  <p className="font-medium flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4" />
                    No se puede eliminar
                  </p>
                  <p className="mt-1">
                    Este cliente tiene deuda pendiente. Debe saldar su cuenta antes de poder
                    desactivarlo.
                  </p>
                </div>
              )}

              <div className="flex justify-end gap-2 pt-4">
                <Button variant="ghost" onClick={() => setShowEliminarModal(false)}>
                  Cancelar
                </Button>
                <Button
                  variant="destructive"
                  onClick={() => eliminarMutation.mutate()}
                  disabled={cliente.tiene_deuda || eliminarMutation.isPending}
                >
                  {eliminarMutation.isPending ? (
                    <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                  ) : (
                    <Trash2 className="h-4 w-4 mr-2" />
                  )}
                  Eliminar Cliente
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Modal Lote Directo */}
      <Dialog open={showLoteDirectoModal} onOpenChange={setShowLoteDirectoModal}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Shirt className="h-5 w-5 text-cyan-600" />
              Nuevo Lote de Lavado
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              Registra un lote de lavado directamente. El monto se cargará automáticamente a la cuenta corriente del cliente.
            </p>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label>Tipo de Servicio</Label>
                <Select
                  value={loteDirectoForm.tipo_servicio}
                  onValueChange={(v) => setLoteDirectoForm({ ...loteDirectoForm, tipo_servicio: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="lavado_normal">Lavado Normal</SelectItem>
                    <SelectItem value="lavado_delicado">Lavado Delicado</SelectItem>
                    <SelectItem value="lavado_industrial">Lavado Industrial</SelectItem>
                    <SelectItem value="tintoreria">Tintorería</SelectItem>
                    <SelectItem value="planchado">Planchado</SelectItem>
                    <SelectItem value="desmanchado">Desmanchado</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div>
                <Label>Estado Facturación</Label>
                <Select
                  value={loteDirectoForm.estado_facturacion}
                  onValueChange={(v) => setLoteDirectoForm({ ...loteDirectoForm, estado_facturacion: v })}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="sin_facturar">Sin Facturar</SelectItem>
                    <SelectItem value="factura_a">Factura A</SelectItem>
                    <SelectItem value="factura_b">Factura B</SelectItem>
                    <SelectItem value="ticket">Ticket</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label>Peso (kg)</Label>
                <Input
                  type="number"
                  step="0.1"
                  placeholder="15.5"
                  value={loteDirectoForm.peso_entrada_kg}
                  onChange={(e) => setLoteDirectoForm({ ...loteDirectoForm, peso_entrada_kg: e.target.value })}
                />
              </div>

              <div>
                <Label>Cantidad de Prendas</Label>
                <Input
                  type="number"
                  placeholder="50"
                  value={loteDirectoForm.cantidad_prendas}
                  onChange={(e) => setLoteDirectoForm({ ...loteDirectoForm, cantidad_prendas: e.target.value })}
                />
              </div>
            </div>

            <div>
              <Label>Monto a Cobrar *</Label>
              <div className="relative">
                <DollarSign className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
                <Input
                  type="number"
                  step="0.01"
                  className="pl-9"
                  placeholder="0.00"
                  value={loteDirectoForm.monto_cobro}
                  onChange={(e) => setLoteDirectoForm({ ...loteDirectoForm, monto_cobro: e.target.value })}
                />
              </div>
              <p className="text-xs text-muted-foreground mt-1">
                Este monto se agregará a la cuenta corriente del cliente
              </p>
            </div>

            <div>
              <Label>Descripción (opcional)</Label>
              <Input
                placeholder="Notas adicionales..."
                value={loteDirectoForm.descripcion}
                onChange={(e) => setLoteDirectoForm({ ...loteDirectoForm, descripcion: e.target.value })}
              />
            </div>

            <div className="flex justify-end gap-2 pt-4 border-t">
              <Button variant="ghost" onClick={() => setShowLoteDirectoModal(false)}>
                Cancelar
              </Button>
              <Button
                onClick={() => {
                  if (!loteDirectoForm.monto_cobro || parseFloat(loteDirectoForm.monto_cobro) <= 0) {
                    toast({
                      title: 'Error',
                      description: 'El monto a cobrar es requerido y debe ser mayor a 0',
                      variant: 'destructive',
                    });
                    return;
                  }
                  crearLoteDirectoMutation.mutate({
                    cliente_id: id!,
                    tipo_servicio: loteDirectoForm.tipo_servicio,
                    peso_entrada_kg: loteDirectoForm.peso_entrada_kg ? parseFloat(loteDirectoForm.peso_entrada_kg) : undefined,
                    cantidad_prendas: loteDirectoForm.cantidad_prendas ? parseInt(loteDirectoForm.cantidad_prendas) : undefined,
                    monto_cobro: parseFloat(loteDirectoForm.monto_cobro),
                    estado_facturacion: loteDirectoForm.estado_facturacion,
                    descripcion: loteDirectoForm.descripcion || undefined,
                  });
                }}
                disabled={crearLoteDirectoMutation.isPending}
                className="bg-cyan-600 hover:bg-cyan-700"
              >
                {crearLoteDirectoMutation.isPending ? (
                  <RefreshCw className="h-4 w-4 mr-2 animate-spin" />
                ) : (
                  <Plus className="h-4 w-4 mr-2" />
                )}
                Crear Lote
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
