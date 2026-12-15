/**
 * Tipos y modelos para Gestión de Eventos Institucionales,
 * Marcación de Asistencia y Apercibimientos Reglamentarios (Spec 005 / SCRUM-50 / S3-06).
 */

export type CategoriaEvento = 'REUNION' | 'ACTIVIDAD';

type SubtipoReunion =
  | 'INSTITUCIONAL'
  | 'DE_SUBCOMISION'
  | 'DE_GRUPO'
  | 'ESPECIAL'
  | 'ASAMBLEA_ORDINARIA'
  | 'ASAMBLEA_EXTRAORDINARIA'
  | 'ORDINARIA'
  | 'EXTRAORDINARIA'
  | 'ASAMBLEA'
  | 'PLENARIO';

type SubtipoActividad =
  | 'MANTENIMIENTO_GENERAL'
  | 'LIMPIEZA_GENERAL'
  | 'LIMPIEZA_EVENTOS_ESPECIALES'
  | 'ACTIVIDAD_INSTITUCIONAL'
  | 'EVENTO_INSTITUCIONAL'
  | 'EVENTO_SOLIDARIO'
  | 'EVENTO_RECREATIVO'
  | 'MANTENIMIENTO'
  | 'VOLUNTARIADO'
  | 'JORNADA'
  | 'EVENTO_SOCIAL'
  | 'GUARDIA';

export interface ParametrosEventosDTO {
  puntaje_falta_reunion_institucional: string;
  puntaje_falta_reunion_grupo: string;
  puntaje_falta_reunion_subcomision: string;
  puntaje_falta_reunion_especial: string;
  puntaje_falta_asamblea_ordinaria: string;
  puntaje_falta_asamblea_extraordinaria: string;
  puntaje_falta_actividad_mantenimiento_general: string;
  puntaje_falta_actividad_default: string;
}

export interface SubtipoCatalogoItem<T extends SubtipoEvento = SubtipoEvento> {
  value: T;
  label: string;
  parameterKey: keyof ParametrosEventosDTO;
}

export const REUNION_SUBTIPOS_RI: ReadonlyArray<SubtipoCatalogoItem> = [
  {
    value: 'INSTITUCIONAL',
    label: 'Reunión Institucional',
    parameterKey: 'puntaje_falta_reunion_institucional',
  },
  {
    value: 'DE_SUBCOMISION',
    label: 'Reunión de Subcomisión',
    parameterKey: 'puntaje_falta_reunion_subcomision',
  },
  {
    value: 'DE_GRUPO',
    label: 'Reunión de Grupo',
    parameterKey: 'puntaje_falta_reunion_grupo',
  },
  {
    value: 'ESPECIAL',
    label: 'Reunión Especial',
    parameterKey: 'puntaje_falta_reunion_especial',
  },
  {
    value: 'ASAMBLEA_ORDINARIA',
    label: 'Asamblea General Ordinaria',
    parameterKey: 'puntaje_falta_asamblea_ordinaria',
  },
  {
    value: 'ASAMBLEA_EXTRAORDINARIA',
    label: 'Asamblea General Extraordinaria',
    parameterKey: 'puntaje_falta_asamblea_extraordinaria',
  },
];

export const ACTIVIDAD_SUBTIPOS_RI: ReadonlyArray<SubtipoCatalogoItem> = [
  {
    value: 'MANTENIMIENTO_GENERAL',
    label: 'Mantenimiento General',
    parameterKey: 'puntaje_falta_actividad_mantenimiento_general',
  },
  {
    value: 'LIMPIEZA_GENERAL',
    label: 'Limpieza General',
    parameterKey: 'puntaje_falta_actividad_default',
  },
  {
    value: 'LIMPIEZA_EVENTOS_ESPECIALES',
    label: 'Limpieza de Eventos Especiales',
    parameterKey: 'puntaje_falta_actividad_default',
  },
  {
    value: 'ACTIVIDAD_INSTITUCIONAL',
    label: 'Actividad Institucional',
    parameterKey: 'puntaje_falta_actividad_default',
  },
  {
    value: 'EVENTO_INSTITUCIONAL',
    label: 'Evento Institucional',
    parameterKey: 'puntaje_falta_actividad_default',
  },
  {
    value: 'EVENTO_SOLIDARIO',
    label: 'Evento Solidario',
    parameterKey: 'puntaje_falta_actividad_default',
  },
  {
    value: 'EVENTO_RECREATIVO',
    label: 'Evento Recreativo',
    parameterKey: 'puntaje_falta_actividad_default',
  },
];

export type SubtipoEvento = SubtipoReunion | SubtipoActividad;

export type ModalidadEvento =
  | 'PRESENCIAL_SEDE'
  | 'PRESENCIAL_EXTERNA'
  | 'VIRTUAL';

export type ModoConvocatoria =
  | 'GRUPO'
  | 'SUBCOMISION'
  | 'ESTADO_SOCIAL'
  | 'PERSONALIZADA';

export type EstadoEvento =
  | 'CREADO'
  | 'NOTIFICADO'
  | 'EN_CURSO'
  | 'ABIERTO'
  | 'FINALIZADO'
  | 'ANULADO'
  | 'PROGRAMADA'
  | 'CERRADA'
  | 'CANCELADA';

export type EstadoAsistenciaEvento =
  | 'SIN_REGISTRO'
  | 'PRESENTE'
  | 'AUSENTE'
  | 'AUSENTE_INJUSTIFICADO'
  | 'TARDE_LEVE'
  | 'TARDANZA_LEVE'
  | 'TARDE_GRAVE'
  | 'TARDANZA_GRAVE'
  | 'RETIRO_ANTICIPADO'
  | 'RETIRO_ANTICIPADO_LEVE'
  | 'RETIRO_ANTICIPADO_GRAVE'
  | 'JUSTIFICADO';

export interface EstadoAsistenciaElegibleOption {
  value: EstadoAsistenciaEvento;
  label: string;
}

export const ESTADOS_ASISTENCIA_ELEGIBLES: ReadonlyArray<EstadoAsistenciaElegibleOption> = [
  { value: 'PRESENTE', label: 'Presente' },
  { value: 'TARDE_LEVE', label: 'Llegada tarde leve' },
  { value: 'TARDE_GRAVE', label: 'Llegada tarde grave' },
  { value: 'RETIRO_ANTICIPADO_LEVE', label: 'Retiro anticipado leve' },
  { value: 'RETIRO_ANTICIPADO_GRAVE', label: 'Retiro anticipado grave' },
  { value: 'AUSENTE', label: 'Ausente' },
  { value: 'JUSTIFICADO', label: 'Justificado' },
];

export type MetodoCapturaAsistencia = 'MANUAL' | 'BIOMETRICO';

export interface AsistenciaEvento {
  id?: number | string | null;
  evento?: number | string;
  evento_id?: number;
  evento_titulo?: string;
  socio_id: number;
  socio_nombre?: string;
  /** SCRUM-138 A-15: apellido, nombre y grupo por separado para la planilla. */
  socio_apellido?: string;
  socio_nombre_pila?: string;
  socio_grupo?: string | null;
  socio_numero_socio?: number | null;
  socio_legajo?: string;
  socio_subcomision?: string;
  estado_asistencia: EstadoAsistenciaEvento;
  estado_asistencia_display?: string;
  hora_registro?: string | null;
  hora_salida?: string | null;
  minutos_tardanza?: number;
  minutos_retiro_anticipado?: number;
  metodo_captura?: MetodoCapturaAsistencia;
  metodo_captura_display?: string;
  dispositivo_id?: string | null;
  motivo: string;
  motivo_reservado?: boolean;
  observaciones?: string;
  procesado_disciplinario?: boolean;
  expediente_generado?: number | null;
  expediente_generado_numero?: string | null;
  apercibimiento_generado_id?: number | null;
  created_at?: string | null;
}

export interface NotificacionCorreoResumen {
  total: number;
  enviados: number;
  pendientes: number;
  fallidos: number;
  hubo_error: boolean;
  nivel: 'success' | 'warning' | 'error';
  motivo: string;
  mensaje: string;
}

export interface EventoInstitucional {
  id: number | string;
  titulo: string;
  descripcion?: string;
  categoria: CategoriaEvento;
  categoria_display?: string;
  tipo: SubtipoEvento;
  tipo_display?: string;
  modalidad: ModalidadEvento;
  modalidad_display?: string;
  ubicacion?: string | null;
  lugar?: string;
  fecha_publicacion?: string;
  fecha_programada: string; // inicio obligatoria
  fecha_fin?: string | null; // estrictamente opcional
  fecha_hora_cierre_efectivo?: string | null;
  fecha_reporte?: string | null;
  tolerancia_tardanza_minutos?: number;
  tolerancia_grave_minutos?: number;
  tolerancia_retiro_minutos?: number;
  estado: EstadoEvento;
  estado_display?: string;
  modo_convocatoria: ModoConvocatoria;
  modo_convocatoria_display?: string;
  grupo_convocado?: string | null;
  subcomision?: number | null;
  subcomision_nombre?: string | null;
  es_obligatoria?: boolean;
  es_sancionable?: boolean;
  motivo_no_sancionable?: string | null;
  detalle_tarea?: string | null;
  puntos_sancion?: number | string | null;
  motivo_cancelacion?: string | null;
  estado_social_convocado?: string | null;
  convocante?: number | null;
  convocante_nombre?: string | null;
  convocante_numero_socio?: number | null;
  convocante_legajo?: string | null;
  reportado_por_nombre?: string | null;
  puede_tomar_asistencia?: boolean;
  asistencias?: AsistenciaEvento[];
  total_convocados?: number;
  total_presentes?: number;
  total_ausentes?: number;
  total_tardanzas_retiros?: number;
  total_justificados?: number;
  total_sin_registro?: number;
  notificacion_correo?: NotificacionCorreoResumen | null;
  created_at?: string;
  updated_at?: string;
}

export interface CrearEventoPayload {
  titulo: string;
  descripcion?: string;
  categoria: CategoriaEvento;
  tipo: SubtipoEvento;
  modalidad: ModalidadEvento;
  ubicacion?: string;
  lugar?: string;
  fecha_programada: string;
  fecha_fin?: string | null;
  modo_convocatoria: ModoConvocatoria;
  grupo_convocado?: string;
  subcomision?: number | null;
  estado_social_convocado?: string;
  detalle_tarea?: string;
  puntos_sancion?: number | string;
  es_obligatoria?: boolean;
  notificar?: boolean;
  socios_ids?: number[];
  excluidos_ids?: number[];
  tolerancia_tardanza_minutos?: number;
  tolerancia_grave_minutos?: number;
  tolerancia_retiro_minutos?: number;
}

export interface ReportarAsistenciaItemPayload {
  socio_id: number;
  estado_asistencia: EstadoAsistenciaEvento;
  motivo: string;
  minutos_tardanza?: number;
  minutos_retiro_anticipado?: number;
  metodo_captura?: MetodoCapturaAsistencia;
  hora_registro?: string | null;
}

export interface ReportarAsistenciaPayload {
  estrategia?: MetodoCapturaAsistencia;
  metodo_captura?: MetodoCapturaAsistencia;
  asistencias: ReportarAsistenciaItemPayload[];
  cerrar_evento?: boolean;
}

export interface ReportarAsistenciaResponse {
  mensaje?: string;
  evento_id: number | string;
  estado_evento?: EstadoEvento;
  es_sancionable?: boolean;
  motivo_no_sancionable?: string | null;
  total_asistencias?: number;
  asistencias_procesadas?: number;
  expedientes_generados?: number;
  apercibimientos_generados?: number;
  expedientes_creados?: Array<{ socio_id: number; numero: string; puntos: number; tipo: string }>;
  apercibimientos_creados?: Array<{ socio_id: number; id: number; origen_tipo: string; motivo: string }>;
  apercibimientos_consolidados?: number;
}

export interface EventoFiltros {
  categoria?: CategoriaEvento;
  tipo?: SubtipoEvento;
  estado?: EstadoEvento;
  modo_convocatoria?: ModoConvocatoria;
  mis_eventos?: boolean;
  search?: string;
  page?: number;
  page_size?: number;
}

export interface EventosPaginadosResponse {
  count: number;
  total_pages: number;
  current_page: number;
  page_size: number;
  next: string | null;
  previous: string | null;
  results: EventoInstitucional[];
  pendientes_hora_fin?: number;
}

export interface VerificarPreavisoResponse {
  dias_habiles: number;
  permite_obligatoria: boolean;
  mensaje: string;
}

export interface ConvocadoPreviewDTO {
  socio_id: number;
  numero_socio: number | null;
  apellido: string;
  nombre: string;
  grupo: string | null;
  anio_social: number | null;
  subcomision: string | null;
}

/** Catálogo del criterio «Por subcomisión» del asistente (R1/R21). */
/** R9: grupo convocable (año social 1 a 7) con su cantidad de socios habilitados. */
export interface GrupoConvocableDTO {
  grupo: number;
  anio_social: number;
  cantidad_socios: number;
}

export interface SubcomisionConvocableDTO {
  id: number;
  nombre: string;
  cantidad_socios: number;
}

export interface VistaPreviaConvocadosPayload {
  tipo?: SubtipoEvento;
  modo_convocatoria?: ModoConvocatoria;
  grupo_convocado?: string;
  subcomision?: number | null;
  socios_ids?: number[];
  excluidos_ids?: number[];
}

export interface VistaPreviaConvocadosResponse {
  total: number;
  omitidos_sin_grupo: number;
  convocados: ConvocadoPreviewDTO[];
}

export interface ActualizarConvocadosResponse {
  total: number;
  convocados_ids: number[];
}

export interface SocioBusquedaEventoDTO {
  id: number;
  numero_socio: number | null;
  first_name: string;
  last_name: string;
  grupo: string | null;
  social_year: number | null;
  subcomision: string | null;
}

export interface MapaColumnasLector {
  numero: string;
  entrada: string;
  salida?: string | null;
  equipo?: string | null;
}

export interface ImportarLectorFilaDTO {
  ubicacion: string;
  numero_socio: number | string | null;
  socio_id: number | null;
  socio_nombre: string | null;
  llegada: string | null;
  salida: string | null;
  dispositivo: string | null;
  estado_calculado: EstadoAsistenciaEvento | null;
  minutos_tardanza: number;
  minutos_retiro: number;
  error: string | null;
}

export interface ImportarLectorPreviewResponse {
  nombre_archivo: string;
  columnas: string[];
  unidad: string;
  mapa_sugerido: Partial<MapaColumnasLector>;
  mapa_aplicado: Partial<MapaColumnasLector>;
  requiere_mapeo_manual?: boolean;
  total_filas?: number;
  filas_validas: number;
  filas_con_error: number;
  resultados: ImportarLectorFilaDTO[];
}

export interface ImportarLectorAplicarResponse {
  aplicadas: number;
  ignoradas: number;
  /** Convocados que no figuraban en el archivo y quedaron Ausentes por el lector. */
  ausentes_por_lector?: number;
  asistencias: AsistenciaEvento[];
}

export interface MiConvocatoriaDTO {
  id: number;
  evento_id: number;
  titulo: string;
  categoria: CategoriaEvento;
  categoria_display: string;
  tipo: SubtipoEvento;
  tipo_display: string;
  modalidad: ModalidadEvento;
  modalidad_display: string;
  lugar: string;
  ubicacion: string;
  enlace_virtual: string | null;
  descripcion: string;
  detalle_tarea: string;
  fecha_programada: string;
  fecha_fin: string | null;
  es_obligatoria: boolean;
  estado: EstadoEvento;
  estado_display: string;
  motivo_cancelacion: string;
  mi_asistencia: EstadoAsistenciaEvento;
  mi_asistencia_display: string;
  mi_motivo: string;
  expediente_generado_id: number | null;
  expediente_generado_numero: string | null;
}
