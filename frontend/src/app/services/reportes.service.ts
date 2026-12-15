import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export interface KpisT01 {
  expedientes_generados: number;
  socios_alcanzados: number;
  puntos_aprobados_positivos: number;
  puntos_aprobados_negativos: number;
  tiempo_vida_promedio_dias: number;
}

export interface ClasificacionItem {
  clasificacion: string;
  label: string;
  cantidad: number;
}

export interface GrupoItem {
  grupo: string;
  porcentaje: number;
  cantidad: number;
}

export interface PuntoItem {
  puntaje: number | null;
  label?: string;
  tipo?: 'negativo' | 'neutro' | 'positivo';
  cantidad: number;
}

export interface MetricasT01DTO {
  kpis: KpisT01;
  expedientes_por_clasificacion: ClasificacionItem[];
  distribucion_por_grupo: GrupoItem[];
  distribucion_puntos: PuntoItem[];
  anios_disponibles?: number[];
}

export interface KpisReuniones {
  expedientes_generados: number;
  socios_alcanzados: number;
  puntos_por_inasistencias: number;
}

export interface CategoriaReunionItem {
  categoria: string;
  cantidad: number;
}

export interface ProporcionAprobacionItem {
  tipo: string;
  porcentaje: number;
  cantidad: number;
}

export interface SociosPorGrupoItem {
  grupo: string;
  cantidad: number;
}

export interface MetricasReunionesDTO {
  kpis: KpisReuniones;
  expedientes_por_categoria: CategoriaReunionItem[];
  proporcion_aprobacion: ProporcionAprobacionItem[];
  socios_por_grupo: SociosPorGrupoItem[];
  anios_disponibles?: number[];
}

export interface SubcomisionItemDTO {
  id: number;
  nombre: string;
}

export interface IntraVsInterItem {
  tipo: string;
  cantidad: number;
  porcentaje: number;
  color: string;
}

export interface ParticipacionSubcomisionItem {
  subcomision: string;
  porcentaje: number;
  color: string;
}

export interface SocioSubcomisionRow {
  posicion: number;
  numero_socio?: number | null;
  legajo: string;
  apellido: string;
  nombre: string;
  grupo: string;
  puntos_asignados_ciclo: number;
  puntos_totales: number;
}

export interface MetricasSubcomisionDTO {
  subcomision: {
    id: number;
    nombre: string;
    color_hex: string;
  };
  kpis: {
    puntaje_ciclo_t01: number;
    total_socios: number;
  };
  distribucion_puntos: PuntoItem[];
  intra_vs_inter: IntraVsInterItem[];
  participacion_otras_subcomisiones: ParticipacionSubcomisionItem[];
  tabla_socios: SocioSubcomisionRow[];
  anios_disponibles?: number[];
}

export interface RecordAbsoluto {
  socio_numero: number;
  nombre_completo: string;
  legajo: string;
  subcomision: string;
  grupo: string;
  puntaje_maximo: number;
  periodo: string;
  distincion: string;
}

export interface TopHistoricoItem {
  posicion: number;
  socio_numero: number;
  nombre_completo: string;
  apellido?: string;
  nombre?: string;
  subcomision: string;
  grupo?: string;
  puntaje_historico: number;
  record_destacado: boolean;
}

export interface SerieAnualItem {
  anio: number;
  cantidad: number;
}

export interface HistoricoRecordsDTO {
  record_absoluto: RecordAbsoluto | null;
  top_historico: TopHistoricoItem[];
  kpis: {
    total_expedientes_historicos: number;
    anios_registrados: string;
  };
  serie_anual: SerieAnualItem[];
  distribucion_historica_puntos: PuntoItem[];
}

export interface ResumenFiltrosParams {
  anio?: number | null;
  cuatrimestre?: string | null;
  fecha_desde?: string | null;
  fecha_hasta?: string | null;
  subcomision_id?: number | null;
  concepto?: string | null;
}

export interface ResumenBacklogUrgenciaDTO {
  total_abiertos: number;
  baja: number;
  normal: number;
  urgente: number;
  por_estado: Record<string, number>;
}

export interface ResumenDescargosDTO {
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

export interface ResumenPuntosRiesgoDTO {
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_neto: number;
  llamados_atencion_total: number;
  felicitaciones_total: number;
  socios_alerta_preventiva: number;
  socios_riesgo_estatutario: number;
}

export interface ResumenEventosDTO {
  total_eventos: number;
  eventos_finalizados: number;
  total_convocatorias: number;
  total_presentes: number;
  tasa_asistencia_pct: number;
  eventos_no_sancionables: number;
  pct_no_sancionables: number;
}

export interface ResumenKpisDTO {
  tiempo_vida_promedio_dias: number;
  total_emitidos_evaluados: number;
  total_expedientes: number;
  en_tramite: number;
  emitidos: number;
  sanciones: number;
  meritos: number;
  sin_clasificar_concepto: number;
  backlog_urgencia: ResumenBacklogUrgenciaDTO;
  descargos_resumen: ResumenDescargosDTO;
  puntos_y_riesgo: ResumenPuntosRiesgoDTO;
  eventos_resumen: ResumenEventosDTO;
}

export interface ResumenSubcomisionItemDTO {
  subcomision_id: number;
  subcomision_nombre: string;
  total_expedientes: number;
  expedientes_intra: number;
  expedientes_inter: number;
  imputaciones_intra: number;
  imputaciones_inter: number;
  desglose_por_concepto: Record<string, number>;
}

export interface ResumenConceptoItemDTO {
  concepto: string;
  nombre: string;
  total: number;
  sanciones: number;
  meritos: number;
  en_tramite: number;
  emitidos: number;
}

export interface ResumenAutoridadItemDTO {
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

export interface ResumenCategoriaBalanceDTO {
  total_socios: number;
  saldo_neto: number;
  alerta_preventiva: number;
  riesgo_estatutario: number;
}

export interface ResumenBalanceSubcomisionDTO {
  subcomision_id: number;
  subcomision_nombre: string;
  total_socios: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_neto: number;
  socios_alerta_preventiva: number;
  socios_riesgo_estatutario: number;
  desglose_categorias: {
    pasivo: ResumenCategoriaBalanceDTO;
    activo: ResumenCategoriaBalanceDTO;
  };
}

export interface ResumenCatalogoConceptoDTO {
  codigo: string;
  nombre: string;
}

export interface ReportesResumenDTO {
  filtros_aplicados: {
    anio: number | null;
    cuatrimestre: string | null;
    fecha_desde: string | null;
    fecha_hasta: string | null;
    subcomision_id: number | null;
    concepto: string | null;
  };
  kpis_resumen: ResumenKpisDTO;
  pedidos_por_subcomision: ResumenSubcomisionItemDTO[];
  agrupacion_por_concepto: ResumenConceptoItemDTO[];
  pedidos_por_autoridad: ResumenAutoridadItemDTO[];
  balance_subcomisiones_y_categorias: ResumenBalanceSubcomisionDTO[];
  catalogo_conceptos: ResumenCatalogoConceptoDTO[];
  catalogo_subcomisiones: SubcomisionItemDTO[];
}

export interface BalanceCuatrimestralKpisDTO {
  total_socios: number;
  socios_con_movimientos: number;
  total_asientos: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_periodo: number;
  saldo_acumulado: number;
  total_junior: number;
  total_senior: number;
  saldo_junior: number;
  saldo_senior: number;
}

export interface BalanceSubcomisionCategoriaDTO {
  total_socios: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_periodo: number;
  saldo_acumulado: number;
}

export interface BalanceSubcomisionRowDTO {
  subcomision_id: number | null;
  subcomision_nombre: string;
  total_socios: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_periodo: number;
  saldo_acumulado: number;
  junior: BalanceSubcomisionCategoriaDTO;
  senior: BalanceSubcomisionCategoriaDTO;
}

export interface BalanceGrupoRowDTO {
  grupo: string;
  total_socios: number;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_periodo: number;
  saldo_acumulado: number;
}

export interface BalanceSocioRowDTO {
  socio_id: number;
  numero_socio: number | null;
  apellido: string;
  nombre: string;
  grupo: string;
  categoria: string;
  categoria_display: string;
  subcomision: string;
  subcomision_id: number | null;
  puntos_positivos: number;
  puntos_negativos: number;
  saldo_periodo: number;
  saldo_acumulado: number;
}

export interface BalanceCuatrimestralDTO {
  periodo: {
    anio: number;
    cuatrimestre: number;
    label: string;
    fecha_inicio: string;
    fecha_fin: string;
    timezone: string;
  };
  filtros: {
    subcomision_id: number | null;
    subcomision_nombre: string;
  };
  sha256_hash: string;
  kpis: BalanceCuatrimestralKpisDTO;
  desglose_subcomisiones: BalanceSubcomisionRowDTO[];
  desglose_grupos: BalanceGrupoRowDTO[];
  nomina_socios: BalanceSocioRowDTO[];
}

@Injectable({
  providedIn: 'root'
})
export class ReportesService {
  private readonly baseUrl = `${environment.apiUrl}/expedientes/reportes`;

  constructor(private http: HttpClient) {}

  getMetricasT01(subcomisionId?: number, anio?: number): Observable<MetricasT01DTO> {
    let params = new HttpParams();
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    if (anio != null) {
      params = params.set('anio', anio.toString());
    }
    return this.http.get<MetricasT01DTO>(`${this.baseUrl}/t01/`, { params });
  }

  getMetricasReuniones(subcomisionId?: number, anio?: number): Observable<MetricasReunionesDTO> {
    let params = new HttpParams();
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    if (anio != null) {
      params = params.set('anio', anio.toString());
    }
    return this.http.get<MetricasReunionesDTO>(`${this.baseUrl}/reuniones/`, { params });
  }

  getSubcomisiones(): Observable<SubcomisionItemDTO[]> {
    return this.http.get<SubcomisionItemDTO[]>(`${this.baseUrl}/subcomisiones/`);
  }

  getMetricasSubcomision(subcomisionId?: number, anio?: number): Observable<MetricasSubcomisionDTO> {
    let params = new HttpParams();
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    if (anio != null) {
      params = params.set('anio', anio.toString());
    }
    return this.http.get<MetricasSubcomisionDTO>(`${this.baseUrl}/subcomision/`, { params });
  }

  getHistoricoYRecords(): Observable<HistoricoRecordsDTO> {
    return this.http.get<HistoricoRecordsDTO>(`${this.baseUrl}/historico-records/`);
  }

  getResumen(filtros?: ResumenFiltrosParams): Observable<ReportesResumenDTO> {
    let params = new HttpParams();
    if (filtros?.anio) {
      params = params.set('anio', filtros.anio.toString());
    }
    if (filtros?.cuatrimestre) {
      params = params.set('cuatrimestre', filtros.cuatrimestre);
    }
    if (filtros?.fecha_desde) {
      params = params.set('fecha_desde', filtros.fecha_desde);
    }
    if (filtros?.fecha_hasta) {
      params = params.set('fecha_hasta', filtros.fecha_hasta);
    }
    if (filtros?.subcomision_id) {
      params = params.set('subcomision_id', filtros.subcomision_id.toString());
    }
    if (filtros?.concepto) {
      params = params.set('concepto', filtros.concepto);
    }
    return this.http.get<ReportesResumenDTO>(`${this.baseUrl}/resumen/`, { params });
  }

  getBalanceCuatrimestral(
    anio: number,
    cuatrimestre: number,
    subcomisionId?: number | null
  ): Observable<BalanceCuatrimestralDTO> {
    let params = new HttpParams()
      .set('anio', anio.toString())
      .set('cuatrimestre', cuatrimestre.toString());
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    return this.http.get<BalanceCuatrimestralDTO>(`${this.baseUrl}/balance-cuatrimestral/`, { params });
  }

  descargarBalanceCuatrimestralPdf(
    anio: number,
    cuatrimestre: number,
    subcomisionId?: number | null
  ): Observable<Blob> {
    let params = new HttpParams()
      .set('anio', anio.toString())
      .set('cuatrimestre', cuatrimestre.toString());
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    return this.http.get(`${this.baseUrl}/balance-cuatrimestral/pdf/`, {
      params,
      responseType: 'blob'
    });
  }

  descargarBalanceCuatrimestralCsv(
    anio: number,
    cuatrimestre: number,
    subcomisionId?: number | null
  ): Observable<Blob> {
    let params = new HttpParams()
      .set('anio', anio.toString())
      .set('cuatrimestre', cuatrimestre.toString());
    if (subcomisionId) {
      params = params.set('subcomision_id', subcomisionId.toString());
    }
    return this.http.get(`${this.baseUrl}/balance-cuatrimestral/csv/`, {
      params,
      responseType: 'blob'
    });
  }

  actualizarClasificacion(expedienteId: number, clasificacion: string): Observable<any> {
    return this.http.patch<any>(`${environment.apiUrl}/expedientes/${expedienteId}/clasificacion/`, {
      clasificacion
    });
  }
}
