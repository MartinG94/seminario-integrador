import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';

import { environment } from '../../environments/environment';
import { PaginatedResponse, PaginationParams } from '../models/paginated-response.model';
import type { NivelUrgencia } from './tribunal-data.service';

export type TipoAccionT01 = 'SANCTION' | 'MERIT';
export type EstadoT01 = 'DRAFT' | 'ISSUED';
export type PuntajeEspecialT01 = 'LLAMADO_ATENCION' | 'FELICITACION' | 'EXPULSION' | '';

export interface AdjuntoSolicitudT01DTO {
  id: string;
  solicitud?: string;
  nombre_original: string;
  content_type: string;
  size_bytes: number;
  sha256_hash?: string;
  created_at: string;
}

export const CATALOGO_CONCEPTOS_EXPEDIENTE = [
  { codigo: 'CD', nombre: 'CD — Comisión Directiva' },
  { codigo: 'TD', nombre: 'TD — Tribunal de Disciplina' },
  { codigo: 'GSA', nombre: 'GSA — Gestión Social y Ambiental' },
  { codigo: 'GVP', nombre: 'GVP — Grupo de Viaje / Gestión de Viaje' },
  { codigo: 'COMP', nombre: 'COMP — Cómputos' },
  { codigo: 'RRHH', nombre: 'RRHH — Recursos Humanos' },
  { codigo: 'RRII', nombre: 'RRII — Relaciones Institucionales' },
  { codigo: 'PRENSA', nombre: 'PRENSA — Prensa y Difusión' },
  { codigo: 'MANT', nombre: 'MANT — Mantenimiento' },
  { codigo: 'EVENTOS', nombre: 'EVENTOS — Organización y Eventos' },
  { codigo: 'RIFAS', nombre: 'RIFAS — Rifas' },
  { codigo: 'ASAMBLEA', nombre: 'ASAMBLEA — Asamblea General' },
  { codigo: 'OTROS', nombre: 'OTROS — Otros Conceptos Institucionales' },
];

export interface SocioInvolucrado {
  socio_id?: number;
  numero_socio?: number | null;
  legajo?: string;
  first_name?: string;
  last_name?: string;
  subcomision?: string;
  grupo?: string | null;
}

export interface ResolucionFinalInfo {
  emitido: boolean;
  fecha?: string;
  dictamen?: string;
}

export interface SolicitudMonitoreo {
  id: string;
  numero: string;
  numero_expediente: string | null;
  fecha: string;
  estado: EstadoT01;
  tipo_accion: TipoAccionT01;
  puntos: number | null;
  puntaje_especial?: PuntajeEspecialT01;
  adjuntos?: AdjuntoSolicitudT01DTO[];
  titulo: string;
  motivo: string;
  causal: string;
  razon: string;
  reglamentos_respaldantes: string[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  anexo_fecha: string | null;
  anexo_lugar: string;
  anexo_relato: string;
  anexo_testigos: string;
  destinatarios_socios_ids: number[];
  estado_procesal: string;
  estado_procesal_display: string;
  urgencia?: NivelUrgencia;
  urgencia_display?: string;
  involucrados: SocioInvolucrado[];
  resolucion_final: ResolucionFinalInfo | null;
  created_at: string;
  issued_at: string | null;
}

export interface SolicitudT01 {
  id: string;
  estado: EstadoT01;
  solicitante: number;
  destinatario_socio_id: number | null;
  destinatarios_socios_ids: number[];
  tipo_accion: TipoAccionT01;
  urgencia?: NivelUrgencia;
  titulo: string;
  causal: string;
  puntos: number | string | null;
  puntaje_especial?: PuntajeEspecialT01;
  adjuntos?: AdjuntoSolicitudT01DTO[];
  motivo: string;
  razon: string;
  reglamentos_respaldantes: string[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  anexo_fecha: string | null;
  anexo_lugar: string;
  anexo_relato: string;
  anexo_testigos: string;
  snapshot_destinatario: unknown;
  snapshots_destinatarios: unknown[];
  snapshot_emitido: unknown;
  numero_expediente: string | null;
  created_at: string;
  updated_at: string;
  issued_at: string | null;
}

export interface ExpedienteRankingDetalle {
  id: number;
  numero: string;
  titulo?: string;
  motivo: string;
  puntos: number | string;
  puntaje_solicitado?: string | null;
  puntajeSolicitado?: string | null;
  estado: string;
  urgencia: string;
  urgencia_display: string;
  created_at: string;
}

export interface SolicitudT01Payload {
  destinatario_socio_id?: number | null;
  destinatarios_socios_ids?: number[];
  tipo_accion: TipoAccionT01;
  urgencia?: NivelUrgencia;
  titulo?: string;
  causal?: string;
  puntos?: number | null;
  puntaje_especial?: PuntajeEspecialT01;
  motivo?: string;
  razon?: string;
  reglamentos_respaldantes?: string[];
  expedientes_referenciados?: number[];
  anexo_fecha?: string | null;
  anexo_lugar?: string;
  anexo_relato?: string;
  anexo_testigos?: string;
}

type T01MonitoringResponse = Omit<SolicitudMonitoreo, 'puntos'> & Pick<SolicitudT01, 'puntos'>;

export interface EvidenciaMetadata {
  id: string;
  nombre_original: string;
  extension: string;
  mime_type: string;
  tamanio_bytes: number;
  sha256_hash: string;
  es_vigente: boolean;
  created_at: string;
}

export type OperacionDescargo = 'PRESENTADO' | 'CORREGIDO' | 'RETIRADO';

/** Versión inmutable de un descargo, tal como la devuelve el historial del backend. */
export interface DescargoVersionDto {
  id: number;
  numero: number;
  operacion: OperacionDescargo;
  operacion_display: string;
  tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO';
  causal: string;
  texto: string;
  archivo: string;
  evidencias: Partial<EvidenciaMetadata>[];
  actor: string;
  socio_id: number;
  socio_legajo: string;
  /** N.º de socio del padrón; `null` si el socio no lo tiene cargado. */
  socio_numero: number | null;
  socio_nombre: string;
  created_at: string;
}

export interface PresentarDescargoPayload {
  tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO';
  causal?: string;
  archivo?: string;
  texto?: string;
  evidencia_ids?: string[];
  expedientes_referenciados?: number[];
}

export type DecisionCausal = 'ACCEPTED' | 'REJECTED';

export interface EvidenciaValorada {
  id: string;
  nombre_original: string;
  sha256_hash: string;
}

export interface DecisionCausalDTO {
  id: number;
  descargo: number;
  version: number;
  decision: DecisionCausal;
  decision_display: string;
  regla_sugerida: DecisionCausal;
  regla_sugerida_display: string;
  se_aparta_de_regla: boolean;
  fundamento: string;
  evidencias_valoradas: EvidenciaValorada[];
  puntaje_final?: number | string | null;
  autor: string;
  autor_legajo: string;
  autor_numero_socio?: number | null;
  autor_rol: string;
  created_at: string;
}

/** Respuesta al registrar una decisión: incluye la valoración T03 creada, si el descargo es T03. */
export interface DecisionCausalRegistradaDTO extends DecisionCausalDTO {
  valoracion_t03?: ValoracionT03DTO | null;
}

export interface RegistrarDecisionCausalPayload {
  decision: DecisionCausal;
  fundamento?: string;
  evidencia_ids?: string[];
  puntaje_final?: number | string | null;
  /** SCRUM-53 CA2: antecedentes emitidos citados al valorar un T03. */
  antecedente_ids?: number[];
}

/** Expediente emitido citado en una valoración T03: solo su id y su número. */
export interface AntecedenteCitadoDTO {
  expediente_id: number;
  numero: string;
}

export interface ValoracionT03DTO {
  id: number;
  descargo: number;
  version: number;
  resultado: DecisionCausal;
  resultado_display: string;
  fundamento: string;
  puntaje_final?: string | number | null;
  antecedentes: AntecedenteCitadoDTO[];
  autor: string;
  autor_legajo: string;
  autor_numero_socio?: number | null;
  autor_rol: string;
  autor_condicion: string;
  autor_condicion_display: string;
  created_at: string;
}

export interface RegistrarValoracionT03Payload {
  resultado: DecisionCausal;
  fundamento: string;
  antecedente_ids: number[];
  puntaje_final?: number | string | null;
}

/** Ficha mínima de un antecedente emitido (S4-03, RF-16). */
export interface AntecedenteT03DTO {
  id: number;
  numero: string;
  fecha_emision: string;
  motivo: string;
  reglamento_invocado: string;
  titulo?: string;
  puntos?: number | null;
  tipo_accion?: 'SANCTION' | 'MERIT' | string;
}

export interface FirmanteTdDTO {
  user_id?: number;
  legajo: string;
  full_name: string;
  social_year: number;
  grupo: string;
  etiqueta: string;
  signed_at?: string;
}

export interface ResolucionOficialDTO {
  id: number;
  expediente: number;
  version: number;
  plantilla_version: string;
  estado: 'DRAFT' | 'ISSUED';
  numero_expediente_snapshot?: string;
  identificador_resolucion?: string;
  vistos: string;
  considerandos: string;
  articulos_resolutivos: string;
  reglamentos_respaldantes?: string[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  puntos_finales?: Record<string, unknown> | null;
  medidas?: unknown[] | null;
  firmantes_td?: Array<FirmanteTdDTO | string>;
  created_by?: number;
  created_at?: string;
  updated_at?: string;
  issued_by?: number;
  issued_at?: string | null;
  contenido_hash?: string;
}

export type ResolucionDto = ResolucionOficialDTO;
export type ResolucionDTO = ResolucionOficialDTO;

export interface GuardarResolucionPayload {
  plantilla_version?: string;
  vistos: string;
  considerandos: string;
  articulos_resolutivos: string;
  reglamentos_respaldantes?: string[];
  expedientes_referenciados?: number[];
  es_suplente?: boolean;
  anio_social?: number | null;
}

export interface DescargoDetalleDTO {
  id: number;
  socio_id: number;
  socio_legajo: string;
  socio_nombre: string;
  socio_first_name?: string;
  socio_last_name?: string;
  tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO';
  causal: string;
  texto: string;
  presentado_at: string | null;
  evidencias: EvidenciaMetadata[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  regla_sugerida?: DecisionCausal;
  decisiones_causal?: DecisionCausalDTO[];
  valoraciones_t03?: ValoracionT03DTO[];
  leido?: boolean;
  puntaje_ratificado?: number | string | null;
  esta_excluido?: boolean;
  motivo_exclusion?: string;
  excluido_at?: string | null;
}

export interface SocioInvolucradoDetalleDTO {
  id: number;
  numero_socio?: number | null;
  legajo: string;
  nombre: string;
  first_name?: string;
  last_name?: string;
  grupo?: string;
  estado?: string;
  esta_excluido?: boolean;
  motivo_exclusion?: string;
  excluido_at?: string | null;
}


export interface ResponsableTdDTO {
  titulo: string;
  numero_socio?: number | null;
  legajo: string;
  nombre: string;
  grupo: string;
  es_suplente?: boolean;
  display: string;
}

export interface EvidenciaVisorDTO {
  id: string;
  nombre_original: string;
  extension: string;
  mime_type: string;
  tamanio_bytes: number;
  sha256_hash: string;
  sha256_valido: boolean;
  archivo_danado: boolean;
  es_vigente: boolean;
  created_at: string;
}

export interface DescargoVisorDTO {
  id: number;
  socio_id: number;
  socio_legajo: string;
  socio_nombre: string;
  tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO';
  tipo_display: string;
  causal: string;
  texto: string;
  archivo: string;
  presentado_at: string | null;
  contiene_datos_medicos?: boolean;
  datos_medicos_restringidos?: boolean;
  evidencias: EvidenciaVisorDTO[];
  regla_sugerida?: DecisionCausal;
  decisiones_causal?: DecisionCausalDTO[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
}

export interface InvolucradoVisorDTO {
  id: number;
  numero_socio?: number | null;
  legajo: string;
  nombre: string;
  first_name?: string;
  last_name?: string;
  grupo?: string;
  estado?: string;
  tiene_descargo: boolean;
  estado_descargo: 'PRESENTADO' | 'PLAZO_VENCIDO_SIN_DESCARGO' | 'PENDIENTE' | 'NO_INICIADO' | 'EXCLUIDO';
  estado_descargo_display: string;
  descargo?: DescargoVisorDTO | null;
  esta_excluido?: boolean;
  motivo_exclusion?: string;
  excluido_at?: string | null;
}

export interface TimelineHitoDTO {
  id: string | number;
  fecha_hora: string;
  tipo: string;
  tipo_display: string;
  titulo: string;
  descripcion: string;
  actor: string;
  icono?: string;
  color?: string;
  es_secundario?: boolean;
}

export interface ExpedienteVisorData {
  id: number;
  numero: string;
  anio: number;
  titulo: string;
  motivo: string;
  razon: string;
  causal: string;
  reglamento_asociado: string;
  reglamentos_respaldantes: string[];
  concepto?: string | null;
  concepto_display?: string | null;
  clasificacion?: string | null;
  clasificacion_display?: string | null;
  puntos: number | string;
  estado: string;
  estado_display: string;
  urgencia: NivelUrgencia;
  urgencia_display: string;
  fecha_solicitud: string;
  created_at: string;
  solicitante: {
    legajo: string;
    nombre: string;
    grupo?: string;
    display: string;
  };
  anexo: {
    anexo_fecha: string | null;
    anexo_lugar: string;
    anexo_relato: string;
    anexo_testigos: string;
  };
  plazo_inicio_at: string | null;
  plazo_limite_at: string | null;
  esta_en_plazo: boolean;
  horas_restantes: number;
  responsables_td: ResponsableTdDTO[];
  involucrados: InvolucradoVisorDTO[];
  timeline: TimelineHitoDTO[];
  puede_resolver_causal?: boolean;
  puede_dictar_resolucion?: boolean;
  solicitud_t01_id?: string | null;
  solicitud_t01_adjuntos?: AdjuntoSolicitudT01DTO[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
}

export interface ExpedienteDetalleDTO {
  id: number;
  numero: string;
  estado: string;
  concepto?: string | null;
  concepto_display?: string | null;
  clasificacion?: string | null;
  clasificacion_display?: string | null;
  socios?: SocioInvolucradoDetalleDTO[];
  descargos: DescargoDetalleDTO[];
  reglamentos_respaldantes?: string[];
  expedientes_referenciados?: number[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  considerandos?: string;
  vistos?: string;
  articulos_resolutivos?: string;
}

// --- Apelación y adecuación del T01 (PB-02, Spec 008) ---

export interface SocioT01DTO {
  id: number;
  numero_socio?: number | null;
  legajo: string;
  nombre: string;
}

export interface PeriodoApelacionDTO {
  socio_id: number;
  socio: string;
  origen: 'APERTURA' | 'ADECUACION';
  dias_habiles: number;
  inicio_at: string;
  limite_at: string;
  abierto: boolean;
}

export interface ApelacionT01DTO {
  socio_id: number;
  socio: string;
  numero: number;
  texto: string;
  created_at: string;
}

export interface AdecuacionT01DTO {
  version: number;
  puntos_anteriores: string;
  puntos_nuevos: string;
  socios_anteriores: SocioT01DTO[];
  socios_nuevos: SocioT01DTO[];
  motivos: string;
  reabre_plazo: boolean;
  socios_con_nuevo_plazo: number[];
  autor_legajo: string;
  created_at: string;
}

export interface HistorialT01DTO {
  es_t01: boolean;
  estado: string;
  plazo_dias_vigente: number;
  puntos_vigentes: string;
  involucrados: SocioT01DTO[];
  original: {
    numero_t01: string;
    tipo_accion: 'SANCTION' | 'MERIT';
    emitido_at: string | null;
    solicitante: string;
    snapshot: { puntos?: string; titulo?: string } | null;
  } | null;
  periodos: PeriodoApelacionDTO[];
  apelaciones: ApelacionT01DTO[];
  adecuaciones: AdecuacionT01DTO[];
}

export interface AdecuarT01Payload {
  puntos: number;
  socios: number[];
  motivos: string;
  reabrir_plazo: boolean;
}

export interface PlazoApelacionDTO {
  dias_habiles: number;
  actualizado_at: string | null;
  actualizado_por: string;
}

export type TipoDocumentoReglamento = 'Reglamento Interno' | 'Estatuto';

export interface ArticuloReglamentoDTO {
  id: number;
  titulo: TipoDocumentoReglamento;
  seccion: number;
  articulo: number;
  inciso: string;
  cuerpo: string;
  descripcion: string;
  cita_corta: string;
  cita_completa: string;
  activo: boolean;
  created_at: string;
  updated_at: string;
  created_by_display?: string;
  updated_by_display?: string;
}

export interface GuardarArticuloReglamentoPayload {
  titulo: TipoDocumentoReglamento;
  articulo: number;
  inciso?: string;
  cuerpo: string;
  seccion?: number;
}

// --- Tribunal de la causa (S4-04, Spec 007) ---

export type CondicionIntegrante = 'TITULAR' | 'SUPLENTE';

export interface AsientoTribunalDTO {
  anio_social: number;
  socio_id: number | null;
  nro_socio: number | null;
  nombre: string;
  grupo: string;
  condicion: CondicionIntegrante | '';
  firma: string;
  reemplaza_a: string;
}

export interface IntegranteApartadoDTO {
  socio_id: number;
  nro_socio: number;
  nombre: string;
  anio_social: number;
  condicion: CondicionIntegrante;
}

export interface ComposicionTribunalDTO {
  estampada: boolean;
  estampada_at: string | null;
  asientos: AsientoTribunalDTO[];
  apartados: IntegranteApartadoDTO[];
  requiere_ad_hoc: boolean;
  motivos_ad_hoc: string[];
  usuario: { esta_involucrado: boolean };
}

// --- Reportes e Informes Institucionales (SCRUM-63) ---

export interface FiltrosReporteDTO {
  anio?: number | null;
  cuatrimestre?: string | null;
  fecha_desde?: string | null;
  fecha_hasta?: string | null;
  subcomision_id?: number | null;
  concepto?: string | null;
}

export interface BacklogUrgenciaDTO {
  total_abiertos: number;
  baja: number;
  normal: number;
  urgente: number;
  por_estado: Record<string, number>;
}

export interface DescargosResumenDTO {
  total_imputaciones: number;
  total_descargos: number;
  descargos_t02: number;
  descargos_t03: number;
  tasa_presentacion_pct: number;
  decisiones_t02_total: number;
  decisiones_t02_aceptadas: number;
  decisiones_t02_rechazadas: number;
  tasa_aceptacion_t02_pct: number;
  apelaciones_t01: number;
  adecuaciones_t01: number;
}

export interface PuntosYRiesgoDTO {
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_neto: number;
  llamados_atencion_total: number;
  felicitaciones_total: number;
  socios_alerta_preventiva: number;
  socios_riesgo_estatutario: number;
}

export interface EventosResumenDTO {
  total_eventos: number;
  eventos_finalizados: number;
  total_convocatorias: number;
  total_presentes: number;
  tasa_asistencia_pct: number;
  eventos_no_sancionables: number;
  pct_no_sancionables: number;
}

export interface KpisResumenDTO {
  tiempo_vida_promedio_dias: number;
  total_emitidos_evaluados: number;
  total_expedientes: number;
  en_tramite: number;
  emitidos: number;
  sanciones: number;
  meritos: number;
  sin_clasificar_concepto: number;
  backlog_urgencia: BacklogUrgenciaDTO;
  descargos_resumen: DescargosResumenDTO;
  puntos_y_riesgo: PuntosYRiesgoDTO;
  eventos_resumen: EventosResumenDTO;
}

export interface PedidoSubcomisionReporteDTO {
  subcomision_id: number;
  subcomision_nombre: string;
  total_expedientes: number;
  expedientes_intra: number;
  expedientes_inter: number;
  imputaciones_intra: number;
  imputaciones_inter: number;
  desglose_por_concepto: Record<string, number>;
}

export interface AgrupacionConceptoReporteDTO {
  concepto: string;
  nombre: string;
  total: number;
  sanciones: number;
  meritos: number;
  en_tramite: number;
  emitidos: number;
}

export interface PedidoAutoridadReporteDTO {
  socio_id: number;
  nombre_completo: string;
  legajo: string;
  subcomision: string;
  rol_display: string;
  total_pedidos: number;
  sanciones: number;
  meritos: number;
  en_tramite: number;
  emitidos: number;
  tasa_emision_pct: number;
}

export interface CategoriaBalanceDTO {
  total_socios: number;
  saldo_neto: number;
  alerta_preventiva: number;
  riesgo_estatutario: number;
}

export interface BalanceSubcomisionYCategoriasDTO {
  subcomision_id: number;
  subcomision_nombre: string;
  total_socios: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_neto: number;
  socios_alerta_preventiva: number;
  socios_riesgo_estatutario: number;
  desglose_categorias: {
    pasivo: CategoriaBalanceDTO;
    activo: CategoriaBalanceDTO;
  };
}

export interface ReporteResumenResponseDTO {
  filtros_aplicados: {
    anio: number | null;
    cuatrimestre: string | null;
    fecha_desde: string | null;
    fecha_hasta: string | null;
    subcomision_id: number | null;
    concepto: string | null;
  };
  kpis_resumen: KpisResumenDTO;
  pedidos_por_subcomision: PedidoSubcomisionReporteDTO[];
  agrupacion_por_concepto: AgrupacionConceptoReporteDTO[];
  pedidos_por_autoridad: PedidoAutoridadReporteDTO[];
  balance_subcomisiones_y_categorias: BalanceSubcomisionYCategoriasDTO[];
  catalogo_conceptos: Array<{ codigo: string; nombre: string }>;
  catalogo_subcomisiones: Array<{ id: number; nombre: string }>;}

/** Libro mayor del socio autenticado (Spec 011, S5-02.2). */
export type TipoAsientoLibroMayor =
  | 'PUNTOS_DIRECTOS'
  | 'SIN_IMPACTO'
  | 'LLAMADO_ATENCION'
  | 'FELICITACION'
  | 'CONSOLIDACION_LLAMADOS'
  | 'CONSOLIDACION_FELICITACIONES';

export interface MovimientoLibroMayorDTO {
  id: number;
  fecha: string;
  expediente_id: number;
  expediente_numero: string;
  tipo: TipoAsientoLibroMayor;
  tipo_display: string;
  puntos: string;
  contador_resultante: number | null;
}

export interface MiSaldoDTO {
  saldo: string;
  llamados_pendientes: number;
  felicitaciones_pendientes: number;
  movimientos: MovimientoLibroMayorDTO[];
}

/** Publicación oficial protegida de una resolución emitida (Spec 011, S5-02.3). */
export interface FirmantePublicoDTO {
  numero_socio: string;
  nombre: string;
  grupo: string;
  social_year: number | null;
  condicion: string;
  etiqueta: string;
  firmado_at: string | null;
}

export interface ImpactoPublicadoDTO {
  numero_socio: string;
  nombre: string;
  apellido: string;
  puntos: string | null;
  medida: 'LLAMADO_ATENCION' | 'FELICITACION' | null;
}

export interface ResolucionPublicadaDTO {
  identificador: string;
  expediente_id: number;
  expediente_numero: string;
  titulo: string;
  version: number;
  fecha_emision: string | null;
  vistos: string;
  considerandos: string;
  articulos_resolutivos: string;
  reglamentos_respaldantes: string[];
  medidas: string[];
  firmantes: FirmantePublicoDTO[];
  impactos: ImpactoPublicadoDTO[];
  contiene_datos_reservados: boolean;
  contenido_hash: string;
  integridad_verificada: boolean;
}

export interface JurisprudenciaItemDTO {
  expediente_id: number;
  expediente_numero: string;
  resolucion_identificador: string;
  version?: number;
  fecha_emision: string | null;
  clasificacion?: string;
  concepto?: string;
  titulo: string;
  reglamentos_respaldantes?: string[];
  reglamento_invocado?: string;
  puntos_finales?: string | null;
  medidas?: string[];
  tipo?: string;
  contenido_hash?: string;
  puede_ver_expediente?: boolean;
}

export interface JurisprudenciaDetalleDTO {
  identificador: string;
  expediente_id: number;
  expediente_numero: string;
  titulo: string;
  version?: number;
  fecha_emision: string | null;
  vistos: string;
  considerandos: string;
  articulos_resolutivos: string;
  reglamentos_respaldantes?: string[];
  medidas?: string[];
  firmantes?: FirmantePublicoDTO[];
  impactos?: ImpactoPublicadoDTO[];
  contiene_datos_reservados?: boolean;
  contenido_hash: string;
  integridad_verificada?: boolean;
  puede_ver_expediente?: boolean;
  clasificacion?: string;
  concepto?: string;
  puntos_finales?: string | null;
  tipo?: string;
}

export interface JurisprudenciaFiltros {
  q?: string;
  clasificacion?: string;
  tipo?: string;
  fecha_desde?: string;
  fecha_hasta?: string;
  puntos_min?: number | null;
  puntos_max?: number | null;
  exclude_id?: number;
  page?: number;
  page_size?: number;
}

export interface JurisprudenciaPaginatedResponse {
  count: number;
  page?: number;
  page_size?: number;
  next?: string | null;
  previous?: string | null;
  results: JurisprudenciaItemDTO[];
}

@Injectable({ providedIn: 'root' })
export class ExpedienteApiService {
  private readonly apiUrl = `${environment.apiUrl}/expedientes`;

  constructor(private http: HttpClient) {}

  crearBorrador(payload: SolicitudT01Payload): Observable<SolicitudT01> {
    return this.http.post<SolicitudT01>(`${this.apiUrl}/`, payload);
  }

  actualizarBorrador(id: string, payload: Partial<SolicitudT01Payload>): Observable<SolicitudT01> {
    return this.http.patch<SolicitudT01>(`${this.apiUrl}/${id}/`, payload);
  }

  emitir(id: string): Observable<SolicitudT01> {
    return this.http.post<SolicitudT01>(`${this.apiUrl}/${id}/emitir/`, {});
  }

  obtener(id: string): Observable<SolicitudT01> {
    return this.http.get<SolicitudT01>(`${this.apiUrl}/${id}/`);
  }

  listarAdjuntosT01(solicitudId: string): Observable<AdjuntoSolicitudT01DTO[]> {
    return this.http.get<AdjuntoSolicitudT01DTO[]>(`${this.apiUrl}/${solicitudId}/adjuntos/`);
  }

  subirAdjuntosT01(solicitudId: string, files: File[]): Observable<AdjuntoSolicitudT01DTO[]> {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('archivos', file, file.name);
    });
    return this.http.post<AdjuntoSolicitudT01DTO[]>(`${this.apiUrl}/${solicitudId}/adjuntos/`, formData);
  }

  descargarAdjuntoT01(solicitudId: string, adjuntoId: string): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/${solicitudId}/adjuntos/${adjuntoId}/`, {
      responseType: 'blob'
    });
  }

  eliminarAdjuntoT01(solicitudId: string, adjuntoId: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${solicitudId}/adjuntos/${adjuntoId}/`);
  }

  listarReglamentos(): Observable<{ reglamentos: string[] }> {
    return this.http.get<{ reglamentos: string[] }>(`${this.apiUrl}/reglamentos/`);
  }

  listarArticulosReglamento(params?: { titulo?: TipoDocumentoReglamento; search?: string }): Observable<ArticuloReglamentoDTO[]> {
    let httpParams = new HttpParams();
    if (params?.titulo) {
      httpParams = httpParams.set('titulo', params.titulo);
    }
    if (params?.search) {
      httpParams = httpParams.set('search', params.search);
    }
    return this.http.get<ArticuloReglamentoDTO[]>(`${this.apiUrl}/reglamentos/articulos/`, { params: httpParams });
  }

  crearArticuloReglamento(payload: GuardarArticuloReglamentoPayload): Observable<ArticuloReglamentoDTO> {
    return this.http.post<ArticuloReglamentoDTO>(`${this.apiUrl}/reglamentos/articulos/`, payload);
  }

  actualizarArticuloReglamento(id: number, payload: Partial<GuardarArticuloReglamentoPayload>): Observable<ArticuloReglamentoDTO> {
    return this.http.patch<ArticuloReglamentoDTO>(`${this.apiUrl}/reglamentos/articulos/${id}/`, payload);
  }

  eliminarArticuloReglamento(id: number): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/reglamentos/articulos/${id}/`);
  }

  private appendPaginationParams(httpParams: HttpParams, params?: PaginationParams): HttpParams {
    if (!params) {
      return httpParams;
    }
    const keys: (keyof PaginationParams)[] = [
      'page',
      'page_size',
      'ordering',
      'search',
      'estado',
      'estado_ne',
      'urgencia',
      'concepto',
      'socio',
      'socio_legajo',
      'fecha_desde',
      'fecha_hasta',
    ];
    for (const key of keys) {
      const value = params[key];
      if (value !== undefined && value !== null && value !== '') {
        httpParams = httpParams.set(key, String(value));
      }
    }
    return httpParams;
  }

  listarPorLegajo(
    legajo: string,
    params?: PaginationParams
  ): Observable<PaginatedResponse<ExpedienteRankingDetalle>> {
    const httpParams = this.appendPaginationParams(new HttpParams().set('legajo', legajo), params);
    return this.http
      .get<PaginatedResponse<ExpedienteRankingDetalle> | ExpedienteRankingDetalle[]>(
        `${this.apiUrl}/gestion/`,
        { params: httpParams }
      )
      .pipe(
        map((response) => {
          if (Array.isArray(response)) {
            return {
              count: response.length,
              total_pages: 1,
              current_page: 1,
              page_size: response.length,
              next: null,
              previous: null,
              results: response,
            };
          }
          return response;
        })
      );
  }

  listarPorSocio(numeroSocio: string): Observable<ExpedienteRankingDetalle[]> {
    const params = new HttpParams().set('numero_socio', numeroSocio);
    return this.http.get<ExpedienteRankingDetalle[]>(`${this.apiUrl}/por-socio/`, { params });
  }

  listarMisSolicitudes(params?: { search?: string; estado?: string }): Observable<SolicitudMonitoreo[]> {
    let httpParams = new HttpParams();
    if (params?.search) {
      httpParams = httpParams.set('search', params.search);
    }
    if (params?.estado) {
      httpParams = httpParams.set('estado', params.estado);
    }
    return this.http.get<T01MonitoringResponse[]>(`${this.apiUrl}/mis-solicitudes/`, { params: httpParams }).pipe(
      map(solicitudes => solicitudes.map(solicitud => ({
        ...solicitud,
        puntos: solicitud.puntos == null ? null : Number(solicitud.puntos)
      })))
    );
  }

  eliminarBorrador(id: string): Observable<void> {
    return this.http.delete<void>(`${this.apiUrl}/${id}/`);
  }

  // --- Endpoints de Eventos, Asistencias y Apercibimientos (Spec 005) ---

  getEventos(params?: Record<string, string>): Observable<any[]> {
    let httpParams = new HttpParams();
    if (params) {
      Object.keys(params).forEach(k => {
        if (params[k]) {
          httpParams = httpParams.set(k, params[k]);
        }
      });
    }
    return this.http.get<any[]>(`${this.apiUrl}/eventos/`, { params: httpParams });
  }

  getEvento(id: number | string): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/eventos/${id}/`);
  }

  crearEvento(payload: any): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/eventos/`, payload);
  }

  reportarAsistencia(eventoId: number | string, payload: any): Observable<any> {
    return this.http.post<any>(`${this.apiUrl}/eventos/${eventoId}/reportar-asistencia/`, payload);
  }

  obtenerApercibimientosSocio(socioId: number | string): Observable<any[]> {
    return this.http.get<any[]>(`${this.apiUrl}/socios/${socioId}/apercibimientos/`);
  }

  subirEvidencias(expedienteId: number | string, files: File[], tipoDescargo?: string): Observable<EvidenciaMetadata[]> {
    const formData = new FormData();
    files.forEach(file => {
      formData.append('archivos', file, file.name);
    });
    if (tipoDescargo) {
      formData.append('tipo_descargo', tipoDescargo);
    }
    return this.http.post<EvidenciaMetadata[]>(`${this.apiUrl}/${expedienteId}/evidencia/`, formData);
  }

  descargarEvidencia(expedienteId: number | string, evidenciaId: string, accion: 'descarga' | 'ver' = 'descarga'): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/${expedienteId}/evidencia/${evidenciaId}/`, {
      params: { accion },
      responseType: 'blob'
    });
  }

  presentarDescargo(expedienteId: number | string, payload: PresentarDescargoPayload): Observable<any> {
    return this.http.post(`${this.apiUrl}/${expedienteId}/descargo/`, payload);
  }

  listarMisExpedientes(
    params?: PaginationParams
  ): Observable<PaginatedResponse<any>> {
    const httpParams = this.appendPaginationParams(new HttpParams(), params);
    return this.http
      .get<PaginatedResponse<any> | any[]>(`${this.apiUrl}/mis-expedientes/`, {
        params: httpParams,
      })
      .pipe(
        map((response) => {
          if (Array.isArray(response)) {
            return {
              count: response.length,
              total_pages: 1,
              current_page: 1,
              page_size: response.length,
              next: null,
              previous: null,
              results: response,
            };
          }
          return response;
        })
      );
  }

  obtenerMiSaldo(): Observable<MiSaldoDTO> {
    return this.http.get<MiSaldoDTO>(`${this.apiUrl}/mis-expedientes/saldo/`);
  }

  obtenerResolucionPublicada(expedienteId: number | string): Observable<ResolucionPublicadaDTO> {
    return this.http.get<ResolucionPublicadaDTO>(`${this.apiUrl}/${expedienteId}/resolucion/publicada/`);
  }

  descargarResolucionPublicadaPdf(expedienteId: number | string): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/${expedienteId}/resolucion/publicada/pdf/`, {
      responseType: 'blob'
    });
  }

  eliminarDescargo(expedienteId: number | string): Observable<any> {
    return this.http.delete(`${this.apiUrl}/${expedienteId}/descargo/`);
  }

  obtenerDetalleExpediente(expedienteId: number | string, origen?: string): Observable<ExpedienteDetalleDTO> {
    const params = origen ? `?origen=${encodeURIComponent(origen)}` : '';
    return this.http.get<ExpedienteDetalleDTO>(`${this.apiUrl}/${expedienteId}/${params}`);
  }

  listarDecisionesCausal(expedienteId: number | string, descargoId: number): Observable<DecisionCausalDTO[]> {
    return this.http.get<DecisionCausalDTO[]>(
      `${this.apiUrl}/${expedienteId}/descargos/${descargoId}/decisiones/`
    );
  }

  registrarDecisionCausal(
    expedienteId: number | string,
    descargoId: number,
    payload: RegistrarDecisionCausalPayload
  ): Observable<DecisionCausalRegistradaDTO> {
    return this.http.post<DecisionCausalRegistradaDTO>(
      `${this.apiUrl}/${expedienteId}/descargos/${descargoId}/decisiones/`,
      payload
    );
  }

  obtenerVersionesDescargo(expedienteId: number | string): Observable<DescargoVersionDto[]> {
    return this.http.get<DescargoVersionDto[]>(`${this.apiUrl}/${expedienteId}/descargo/versiones/`);
  }

  listarValoracionesT03(expedienteId: number | string, descargoId: number): Observable<ValoracionT03DTO[]> {
    return this.http.get<ValoracionT03DTO[]>(
      `${this.apiUrl}/${expedienteId}/descargos/${descargoId}/valoraciones-t03/`
    );
  }

  registrarValoracionT03(
    expedienteId: number | string,
    descargoId: number,
    payload: RegistrarValoracionT03Payload
  ): Observable<ValoracionT03DTO> {
    return this.http.post<ValoracionT03DTO>(
      `${this.apiUrl}/${expedienteId}/descargos/${descargoId}/valoraciones-t03/`,
      payload
    );
  }

  buscarAntecedente(numero: string): Observable<AntecedenteT03DTO> {
    const params = new HttpParams().set('numero', numero.trim());
    return this.http.get<AntecedenteT03DTO>(`${this.apiUrl}/antecedentes/`, { params });
  }


  listarCatalogoAntecedentes(params?: { search?: string; tipo?: 'TODOS' | 'SANCTION' | 'MERIT' | string; exclude_id?: number }): Observable<AntecedenteT03DTO[]> {
    let httpParams = new HttpParams().set('catalogo', '1');
    if (params?.search) {
      httpParams = httpParams.set('search', params.search.trim());
    }
    if (params?.tipo && params.tipo !== 'TODOS') {
      httpParams = httpParams.set('tipo', params.tipo);
    }
    if (params?.exclude_id !== undefined && params.exclude_id !== null) {
      httpParams = httpParams.set('exclude_id', String(params.exclude_id));
    }
    return this.http.get<AntecedenteT03DTO[]>(`${this.apiUrl}/antecedentes/`, { params: httpParams });
  }
  obtenerHistorialT01(expedienteId: number | string): Observable<HistorialT01DTO> {
    return this.http.get<HistorialT01DTO>(`${this.apiUrl}/${expedienteId}/t01/historial/`);
  }

  apelarT01(expedienteId: number | string, texto: string): Observable<HistorialT01DTO> {
    return this.http.post<HistorialT01DTO>(`${this.apiUrl}/${expedienteId}/apelacion/`, { texto });
  }

  adecuarT01(expedienteId: number | string, payload: AdecuarT01Payload): Observable<HistorialT01DTO> {
    return this.http.post<HistorialT01DTO>(`${this.apiUrl}/${expedienteId}/adecuaciones/`, payload);
  }

  obtenerPlazoApelacion(): Observable<PlazoApelacionDTO> {
    return this.http.get<PlazoApelacionDTO>(`${this.apiUrl}/parametros/plazo-apelacion/`);
  }

  actualizarPlazoApelacion(diasHabiles: number): Observable<PlazoApelacionDTO> {
    return this.http.put<PlazoApelacionDTO>(`${this.apiUrl}/parametros/plazo-apelacion/`, {
      dias_habiles: diasHabiles
    });
  }

  obtenerComposicionTribunal(expedienteId: number | string): Observable<ComposicionTribunalDTO> {
    return this.http.get<ComposicionTribunalDTO>(`${this.apiUrl}/${expedienteId}/composicion/`);
  }

  obtenerVisorExpediente(expedienteId: number | string): Observable<ExpedienteVisorData> {
    return this.http.get<ExpedienteVisorData>(`${this.apiUrl}/${expedienteId}/visor/`);
  }

  obtenerResolucion(expedienteId: number | string): Observable<ResolucionOficialDTO> {
    return this.http.get<ResolucionOficialDTO>(`${this.apiUrl}/${expedienteId}/resolucion/`);
  }

  crearResolucion(expedienteId: number | string, payload: GuardarResolucionPayload): Observable<ResolucionOficialDTO> {
    return this.http.post<ResolucionOficialDTO>(`${this.apiUrl}/${expedienteId}/resolucion/`, payload);
  }

  actualizarResolucion(expedienteId: number | string, payload: Partial<GuardarResolucionPayload>): Observable<ResolucionOficialDTO> {
    return this.http.patch<ResolucionOficialDTO>(`${this.apiUrl}/${expedienteId}/resolucion/`, payload);
  }

  emitirResolucionOficial(expedienteId: number | string): Observable<ResolucionOficialDTO> {
    return this.http.post<ResolucionOficialDTO>(`${this.apiUrl}/${expedienteId}/resolucion/emitir/`, {});
  }

  firmarResolucionOficial(
    expedienteId: number | string,
    payload?: { es_suplente?: boolean; anio_social?: number }
  ): Observable<ResolucionOficialDTO> {
    return this.http.post<ResolucionOficialDTO>(
      `${this.apiUrl}/${expedienteId}/resolucion/firmar/`,
      payload || {}
    );
  }

  descargarPreviewResolucionPdf(expedienteId: number | string): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/${expedienteId}/resolucion/preview/`, { responseType: 'blob' });
  }

  actualizarClasificacionExpediente(expedienteId: number | string, clasificacion: string): Observable<any> {
    return this.http.patch<any>(`${this.apiUrl}/${expedienteId}/clasificacion/`, { clasificacion });
  }

  actualizarConceptoExpediente(expedienteId: number | string, concepto: string | null): Observable<any> {
    return this.actualizarClasificacionExpediente(expedienteId, concepto || 'GENERAL');
  }

  obtenerResumenReportes(filtros?: FiltrosReporteDTO): Observable<ReporteResumenResponseDTO> {
    let params = new HttpParams();
    if (filtros) {
      if (filtros.anio != null) {
        params = params.set('anio', filtros.anio.toString());
      }
      if (filtros.cuatrimestre) {
        params = params.set('cuatrimestre', filtros.cuatrimestre);
      }
      if (filtros.fecha_desde) {
        params = params.set('fecha_desde', filtros.fecha_desde);
      }
      if (filtros.fecha_hasta) {
        params = params.set('fecha_hasta', filtros.fecha_hasta);
      }
      if (filtros.subcomision_id != null) {
        params = params.set('subcomision_id', filtros.subcomision_id.toString());
      }
      if (filtros.concepto) {
        params = params.set('concepto', filtros.concepto);
      }
    }
    return this.http.get<ReporteResumenResponseDTO>(`${this.apiUrl}/reportes/resumen/`, { params });
  }

  descargarReporteCsv(filtros?: FiltrosReporteDTO, seccion: string = 'subcomisiones'): Observable<Blob> {
    let params = new HttpParams().set('seccion', seccion);
    if (filtros) {
      if (filtros.anio != null) {
        params = params.set('anio', filtros.anio.toString());
      }
      if (filtros.cuatrimestre) {
        params = params.set('cuatrimestre', filtros.cuatrimestre);
      }
      if (filtros.fecha_desde) {
        params = params.set('fecha_desde', filtros.fecha_desde);
      }
      if (filtros.fecha_hasta) {
        params = params.set('fecha_hasta', filtros.fecha_hasta);
      }
      if (filtros.subcomision_id != null) {
        params = params.set('subcomision_id', filtros.subcomision_id.toString());
      }
      if (filtros.concepto) {
        params = params.set('concepto', filtros.concepto);
      }
    }
    return this.http.get(`${this.apiUrl}/reportes/exportar-csv/`, {
      params,
      responseType: 'blob'
    });
  }

  excluirInvolucrado(
    expedienteId: number,
    socioId: number,
    motivo: string
  ): Observable<{
    success: boolean;
    mensaje: string;
    expediente_id: number;
    expediente_estado: string;
    expediente_archivado: boolean;
    activos_restantes_count: number;
    socio_id: number;
    socio_legajo: string;
    esta_excluido: boolean;
    motivo_exclusion: string;
    excluido_at: string | null;
  }> {
    return this.http.post<any>(
      `${this.apiUrl}/${expedienteId}/involucrados/${socioId}/excluir/`,
      { motivo }
    );
  }

  enmendarResolucion(
    expedienteId: number | string,
    payload: {
      motivo_enmienda: string;
      considerandos?: string;
      articulos_resolutivos?: string;
      nuevos_puntajes?: Array<{ socio_id: number; puntaje: number | string }>;
    }
  ): Observable<any> {
    return this.http.post<any>(
      `${this.apiUrl}/${expedienteId}/enmendar/`,
      payload
    );
  }

  listarJurisprudencia(filtros?: JurisprudenciaFiltros): Observable<JurisprudenciaPaginatedResponse> {
    let params = new HttpParams();
    if (filtros) {
      if (filtros.q && filtros.q.trim()) {
        params = params.set('q', filtros.q.trim());
      }
      if (filtros.clasificacion) {
        params = params.set('clasificacion', filtros.clasificacion);
      }
      if (filtros.tipo) {
        params = params.set('tipo', filtros.tipo);
      }
      if (filtros.fecha_desde) {
        params = params.set('fecha_desde', filtros.fecha_desde);
      }
      if (filtros.fecha_hasta) {
        params = params.set('fecha_hasta', filtros.fecha_hasta);
      }
      if (filtros.puntos_min !== undefined && filtros.puntos_min !== null) {
        params = params.set('puntos_min', filtros.puntos_min.toString());
      }
      if (filtros.puntos_max !== undefined && filtros.puntos_max !== null) {
        params = params.set('puntos_max', filtros.puntos_max.toString());
      }
      if (filtros.exclude_id !== undefined && filtros.exclude_id !== null) {
        params = params.set('exclude_id', filtros.exclude_id.toString());
      }
      if (filtros.page !== undefined && filtros.page !== null) {
        params = params.set('page', filtros.page.toString());
      }
      if (filtros.page_size !== undefined && filtros.page_size !== null) {
        params = params.set('page_size', filtros.page_size.toString());
      }
    }
    return this.http.get<JurisprudenciaPaginatedResponse>(`${this.apiUrl}/jurisprudencia/`, { params });
  }

  obtenerJurisprudenciaDetalle(expedienteId: number): Observable<JurisprudenciaDetalleDTO> {
    return this.http.get<JurisprudenciaDetalleDTO>(`${this.apiUrl}/jurisprudencia/${expedienteId}/`);
  }

  descargarJurisprudenciaPdf(expedienteId: number): Observable<Blob> {
    return this.http.get(`${this.apiUrl}/jurisprudencia/${expedienteId}/pdf/`, {
      responseType: 'blob'
    });
  }
}

