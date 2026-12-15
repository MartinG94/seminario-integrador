import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable } from 'rxjs';
import { map, tap } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { PaginatedResponse, PaginationParams } from '../models/paginated-response.model';
import { AuthService } from './auth.service';
import { ParametrosVigentesService } from './parametros-vigentes.service';
import { nivelSaldo } from '../ranking-socios/ranking-thresholds';
import type { AntecedenteT03DTO } from './expediente-api.service';

export type EstadoExpediente = 
  | 'creado' 
  | 'justificando' 
  | 'revision_resolucion' 
  | 'espera_resolucion'
  | 'pendiente_firma'
  | 'pendiente_correos' 
  | 'emitido';

export type NivelUrgencia = 'baja' | 'normal' | 'urgente';

export interface SocioInvolucrado {
  id: number | string;
  numero_socio?: number | null;
  legajo: string;
  nombre: string;
  grupo?: string;
  estado?: string;
}

export interface BoardCaseDTO {
  id: number;
  numero: string;
  socio: number;
  socio_nombre: string;
  socio_legajo: string;
  socio_numero_socio?: number | null;
  subcomision: string;
  estado: EstadoExpediente;
  estado_display: string;
  urgencia?: NivelUrgencia;
  urgencia_display?: string;
  clasificacion?: string;
  clasificacion_display?: string;
  puntos: number;
  es_felicitacion?: boolean;
  es_llamado?: boolean;
  puntaje_solicitado?: 'LLAMADO_ATENCION' | 'FELICITACION' | null;
  puntajeSolicitado?: 'LLAMADO_ATENCION' | 'FELICITACION' | null;
  motivo: string;
  titulo?: string;
  razon?: string;
  anexoFecha?: string | null;
  anexoLugar?: string;
  anexoRelato?: string;
  anexoTestigos?: string;
  anexo_fecha?: string | null;
  anexo_lugar?: string;
  anexo_relato?: string;
  anexo_testigos?: string;
  creador?: string;
  solicitante?: string;
  reglamento_asociado?: string;
  reglamentos_respaldantes?: string[];
  created_at: string;
  plazo_limite_at: string | null;
  transiciones_permitidas: EstadoExpediente[];
  cantidad_socios?: number;
  socios?: SocioInvolucrado[];
  resolucion_estado?: string;
  firmantes_td?: any[];
  vistos?: string;
  considerandos?: string;
  articulos_resolutivos?: string;
  contenido_hash?: string;
  issued_at?: string;
}

export type BoardCaseDto = BoardCaseDTO;

export interface BoardColumnDTO {
  key: EstadoExpediente;
  label: string;
  cases: BoardCaseDTO[];
  total_count?: number;
  has_more?: boolean;
}

export interface BoardResponseDTO {
  columns: BoardColumnDTO[];
}

export type RolUsuario = 'socio' | 'tribunal' | 'presidente_cd';

export interface LogJustificativo {
  operacion: 'CREACION' | 'EDICION' | 'ELIMINACION';
  accionLabel: string;
  usuario: string;
  legajo?: string;
  timestamp: string;
  detalle: string;
}

export interface Expediente {
  id: string;
  numero: string;
  socio: string;
  legajo: string;
  numero_socio?: number | null;
  subcomision: string;
  motivo: string;
  titulo?: string;
  razon?: string;
  anexoFecha?: string | null;
  anexoLugar?: string;
  anexoRelato?: string;
  anexoTestigos?: string;
  anexo_fecha?: string | null;
  anexo_lugar?: string;
  anexo_relato?: string;
  anexo_testigos?: string;
  creador?: string;
  solicitante?: string;
  reglamento_asociado?: string;
  reglamentoAsociado?: string;
  reglamentos_respaldantes?: string[];
  reglamentosRespaldantes?: string[];
  expedientesReferenciados?: number[];
  expedientes_referenciados?: number[];
  expedientesReferenciadosDetalle?: AntecedenteT03DTO[];
  expedientes_referenciados_detalle?: AntecedenteT03DTO[];
  fechaCreacion: string;
  estado: EstadoExpediente;
  estadoDisplay?: string;
  urgencia?: NivelUrgencia;
  urgenciaDisplay?: string;
  clasificacion?: string;
  clasificacionDisplay?: string;
  transicionesPermitidas?: EstadoExpediente[];
  horasRestantes: number;
  tipo: 'falta' | 'merito';
  puntos: number;
  esFelicitacion?: boolean;
  esLlamado?: boolean;
  /** Puntos que el libro mayor aplicó al socio en sesión por la resolución emitida (Spec 011). */
  puntosAplicados?: number | null;
  medidaAplicada?: 'LLAMADO_ATENCION' | 'FELICITACION' | null;
  justificacionAprobada?: boolean;
  puntaje_solicitado?: 'LLAMADO_ATENCION' | 'FELICITACION' | null;
  puntajeSolicitado?: 'LLAMADO_ATENCION' | 'FELICITACION' | null;

  cantidadSocios?: number;
  sociosInvolucrados?: SocioInvolucrado[];
  plazoInicioAt?: string;
  plazoLimiteAt?: string;
  /** Originado en un T01: se apela en lugar de presentar T02/T03 (PB-02). */
  esT01?: boolean;
  estaExcluido?: boolean;
  motivoExclusion?: string;
  descargoPresentado?: boolean;
  descargo?: {
    tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO';
    causal?: string;
    archivo?: string;
    texto: string;
    fecha: string;
    evidencias?: any[];
  };
  evidencias?: any[];
  logsDescargo?: LogJustificativo[];
  vistos?: string;
  considerandos?: string;
  seResuelve?: string;
  numeroResolucion?: string;
  fechaResolucion?: string;
  votacion?: {
    votos?: { [juez: string]: 'FAVORABLE' | 'DESFAVORABLE' | 'ABSTENCION' };
    vistos?: string;
    considerandos?: string;
    seResuelve?: string;
    numeroResolucion?: string;
    fechaResolucion?: string;
    aprobado?: boolean;
  };
  resolucion?: {
    vistos?: string;
    considerandos?: string;
    seResuelve?: string;
    numeroResolucion?: string;
    fechaResolucion?: string;
    emitida?: boolean;
    hashCriptografico?: string;
    firmantes?: string[];
  };
  articulosResolutivos?: string;
  firmas?: {
    juecesFirmantes: string[];
    firmantesDetalle?: any[];
    hashCriptografico?: string;
    timestamp?: string;
    fechaSellado?: string;
  };
}

export interface Socio {
  id: string;
  nombre: string;
  legajo: string;
  email: string;
  subcomision: string;
  saldo: number;
  estado: 'HABILITADO' | 'ADVERTENCIA' | 'CESE_ESTATUTARIO';
  felicitaciones: number;
  sanciones: number;
}

export interface EventoAsistencia {
  id: string;
  titulo: string;
  fecha: string;
  tipo: string;
  convocados: number;
  presentes: number;
  ausentes: number;
  estado: 'EN_CURSO' | 'CERRADO';
  logAsistencia: { socio: string; hora: string }[];
}

export interface SubcomisionReporte {
  nombre: string;
  totalExpedientes: number;
  sanciones: number;
  reconocimientos: number;
  saldoNeto: number;
  cumplimiento: number;
}

@Injectable({
  providedIn: 'root'
})
export class TribunalDataService {
  private currentRoleSubject = new BehaviorSubject<RolUsuario>('tribunal');
  public currentRole$ = this.currentRoleSubject.asObservable();

  private darkModeSubject = new BehaviorSubject<boolean>(false);
  public darkMode$ = this.darkModeSubject.asObservable();

  private expedientesSubject = new BehaviorSubject<Expediente[]>([]);
  public expedientes$ = this.expedientesSubject.asObservable();

  private sociosSubject = new BehaviorSubject<Socio[]>([
    { id: '1', nombre: 'Lucas Gastiaburu', legajo: '74907', email: '74907@aveit.test', subcomision: 'Cómputos', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '2', nombre: 'Lucas Martín Guillén', legajo: '85194', email: '85194@aveit.test', subcomision: 'Recursos Humanos', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '3', nombre: 'Diego Gabriel Sánchez', legajo: '87414', email: '87414@aveit.test', subcomision: 'Comisión Directiva', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '4', nombre: 'Nicolás Rosales', legajo: '408917', email: '408917@aveit.test', subcomision: 'Tribunal de Disciplina', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '5', nombre: 'Axel René Villegas', legajo: '403655', email: '403655@aveit.test', subcomision: 'Cómputos', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '6', nombre: 'Luis Urviola', legajo: '409953', email: '409953@aveit.test', subcomision: 'Cómputos', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 },
    { id: '7', nombre: 'Tomas Augusto Quiroz', legajo: '415327', email: '415327@aveit.test', subcomision: 'Cómputos', saldo: 0.0, estado: 'HABILITADO', felicitaciones: 0, sanciones: 0 }
  ]);
  public socios$ = this.sociosSubject.asObservable();

  private eventosSubject = new BehaviorSubject<EventoAsistencia[]>([
    {
      id: 'EVT-01',
      titulo: 'Asamblea Ordinaria Primer Cuatrimestre',
      fecha: '2026-03-05',
      tipo: 'Asamblea Obligatoria',
      convocados: 48,
      presentes: 41,
      ausentes: 7,
      estado: 'EN_CURSO',
      logAsistencia: [
        { socio: 'Ignacio Morales', hora: '19:04:12' },
        { socio: 'Florencia Herrera', hora: '19:06:45' },
        { socio: 'Lucas Benítez', hora: '19:10:02' }
      ]
    },
    {
      id: 'EVT-02',
      titulo: 'Jornada Integral de Voluntariado Comunitario',
      fecha: '2026-02-20',
      tipo: 'Actividad Institucional',
      convocados: 35,
      presentes: 33,
      ausentes: 2,
      estado: 'CERRADO',
      logAsistencia: []
    }
  ]);
  public eventos$ = this.eventosSubject.asObservable();

  constructor(
    private auth: AuthService,
    private http: HttpClient,
    private parametros: ParametrosVigentesService
  ) {
    const savedDark = localStorage.getItem('aveit_dark_mode') === 'true';
    if (savedDark) {
      this.setDarkMode(true);
    }
    this.auth.perfil$.subscribe(perfil => {
      if (!perfil) {
        this.currentRoleSubject.next('socio');
      } else if (perfil.role === 'TD') {
        this.currentRoleSubject.next('tribunal');
      } else if (perfil.role === 'CD') {
        this.currentRoleSubject.next('presidente_cd');
      } else {
        this.currentRoleSubject.next('socio');
      }
    });
  }

  setRole(role: RolUsuario): void {
    this.currentRoleSubject.next(role);
  }

  getRole(): RolUsuario {
    return this.currentRoleSubject.value;
  }

  setDarkMode(isDark: boolean): void {
    this.darkModeSubject.next(isDark);
    localStorage.setItem('aveit_dark_mode', String(isDark));
    if (isDark) {
      document.body.classList.add('dark-edition');
      document.documentElement.classList.add('dark');
    } else {
      document.body.classList.remove('dark-edition');
      document.documentElement.classList.remove('dark');
    }
  }

  toggleDarkMode(): void {
    this.setDarkMode(!this.darkModeSubject.value);
  }

  // --- Integración API Tablero de Seis Estados (S2-05) ---

  obtenerTablero(filtros?: {
    socio?: string;
    estado?: string;
    urgencia?: string;
    fecha_desde?: string;
    fecha_hasta?: string;
    preview_limit?: number;
  }): Observable<BoardResponseDTO> {
    let params = new HttpParams();
    if (filtros) {
      if (filtros.socio && filtros.socio.trim()) {
        params = params.set('socio', filtros.socio.trim());
      }
      if (filtros.estado && filtros.estado.trim()) {
        params = params.set('estado', filtros.estado.trim());
      }
      if (filtros.urgencia && filtros.urgencia.trim()) {
        params = params.set('urgencia', filtros.urgencia.trim());
      }
      if (filtros.fecha_desde) {
        params = params.set('fecha_desde', filtros.fecha_desde);
      }
      if (filtros.fecha_hasta) {
        params = params.set('fecha_hasta', filtros.fecha_hasta);
      }
    }
    const previewLimit = filtros?.preview_limit === undefined ? 5 : filtros.preview_limit;
    if (typeof previewLimit === 'number' && previewLimit > 0) {
      params = params.set('preview_limit', String(previewLimit));
    }

    return this.http.get<BoardResponseDTO>(`${environment.apiUrl}/expedientes/board/`, { params }).pipe(
      tap(res => {
        // Mapear los casos de todas las columnas al formato Expediente para mantener expedientesSubject actualizado
        const todosLosExpedientes: Expediente[] = [];
        res.columns.forEach(col => {
          col.cases.forEach(c => {
            todosLosExpedientes.push(this.mapearBoardCaseAExpediente(c));
          });
        });
        this.expedientesSubject.next(todosLosExpedientes);
      })
    );
  }

  /**
   * Paginación server-side de expedientes (SCRUM-118 / T-87.13).
   * Consulta GET /api/v1/expedientes/gestion/ con page, page_size y filtros.
   */
  listarExpedientes(params?: PaginationParams): Observable<PaginatedResponse<Expediente>> {
    let httpParams = new HttpParams();
    if (params) {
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
        const val = params[key];
        if (val !== undefined && val !== null && val !== '') {
          httpParams = httpParams.set(key, String(val));
        }
      }
    }
    return this.http
      .get<PaginatedResponse<any> | any[]>(`${environment.apiUrl}/expedientes/gestion/`, {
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
              results: response.map((c: any) => this.mapearBoardCaseAExpediente(c)),
            };
          }
          return {
            ...response,
            results: (response.results || []).map((c: any) =>
              this.mapearBoardCaseAExpediente(c)
            ),
          };
        })
      );
  }

  despacharNotificacionApertura(
    expedienteId: number | string
  ): Observable<any> {
    return this.http.post<any>(
      `${environment.apiUrl}/expedientes/${expedienteId}/despachar-notificacion/`,
      {}
    );
  }

  transicionarExpediente(
    expedienteId: number | string,
    toStatus: EstadoExpediente,
    justificacion: string = ''
  ): Observable<any> {
    if (toStatus === 'justificando') {
      return this.despacharNotificacionApertura(expedienteId);
    }
    const payload = {
      to_status: toStatus,
      justificacion: justificacion || `Transición a ${toStatus}`
    };
    return this.http.post<any>(
      `${environment.apiUrl}/expedientes/${expedienteId}/transicionar/`,
      payload
    );
  }

  actualizarUrgencia(
    expedienteId: number | string,
    urgencia: NivelUrgencia
  ): Observable<any> {
    return this.http.patch<any>(
      `${environment.apiUrl}/expedientes/${expedienteId}/`,
      { urgencia }
    ).pipe(
      tap(() => {
        const current = this.expedientesSubject.value;
        const index = current.findIndex(e => String(e.id) === String(expedienteId));
        if (index !== -1) {
          const updated = [...current];
          const display = urgencia === 'urgente' ? 'Urgente' : urgencia === 'baja' ? 'Baja' : 'Normal';
          updated[index] = {
            ...updated[index],
            urgencia,
            urgenciaDisplay: display
          };
          this.expedientesSubject.next(updated);
        }
      })
    );
  }

  actualizarClasificacion(
    expedienteId: number | string,
    clasificacion: string,
    clasificacionDisplay?: string
  ): Observable<any> {
    return this.http.patch<any>(
      `${environment.apiUrl}/expedientes/${expedienteId}/clasificacion/`,
      { clasificacion }
    ).pipe(
      tap((res) => {
        const current = this.expedientesSubject.value;
        const index = current.findIndex(e => String(e.id) === String(expedienteId));
        if (index !== -1) {
          const updated = [...current];
          const finalClasificacion = res?.clasificacion ?? clasificacion;
          const finalDisplay = res?.clasificacion_display ?? clasificacionDisplay ?? finalClasificacion;
          updated[index] = {
            ...updated[index],
            clasificacion: finalClasificacion,
            clasificacionDisplay: finalDisplay
          };
          this.expedientesSubject.next(updated);
        }
      })
    );
  }

  private mapearBoardCaseAExpediente(c: BoardCaseDTO): Expediente {
    let horasRestantes = 0;
    if (c.plazo_limite_at && c.estado === 'justificando') {
      const diff = new Date(c.plazo_limite_at).getTime() - Date.now();
      horasRestantes = Math.max(0, Math.floor(diff / (1000 * 3600)));
    }

    const urgencia: NivelUrgencia = c.urgencia || 'normal';
    const urgenciaDisplay = c.urgencia_display || (
      urgencia === 'urgente' ? 'Urgente' : urgencia === 'baja' ? 'Baja' : 'Normal'
    );

    const firmantesReales: string[] = Array.isArray(c.firmantes_td)
      ? c.firmantes_td.map((f: any) => {
          if (typeof f === 'string') return f;
          if (f && typeof f === 'object') {
            return f.etiqueta || `${f.legajo} - ${f.full_name} - ${f.grupo}`;
          }
          return String(f);
        })
      : [];

    let estado = c.estado;
    let estadoDisplay = c.estado_display;
    if (c.estado === 'pendiente_correos' && firmantesReales.length < 3 && c.resolucion_estado !== 'ISSUED') {
      estado = 'pendiente_firma';
      estadoDisplay = 'Pendiente de Firma';
    }

    const pts = Number(c.puntos);
    const esFelicitacion = Boolean(
      c.es_felicitacion ||
      c.puntaje_solicitado === 'FELICITACION' ||
      c.puntajeSolicitado === 'FELICITACION' ||
      (!Number.isNaN(pts) && (Math.abs(pts - 0.25) < 0.01 || Math.abs(pts - 0.33) < 0.01))
    );
    const esLlamado = Boolean(
      c.es_llamado ||
      c.puntaje_solicitado === 'LLAMADO_ATENCION' ||
      c.puntajeSolicitado === 'LLAMADO_ATENCION' ||
      (!Number.isNaN(pts) && (Math.abs(pts - (-0.25)) < 0.01 || Math.abs(pts - (-0.33)) < 0.01))
    );
    const puntajeSolicitadoFinal =
      c.puntaje_solicitado ||
      c.puntajeSolicitado ||
      (esLlamado ? 'LLAMADO_ATENCION' : esFelicitacion ? 'FELICITACION' : null);

    return {
      id: String(c.id),
      numero: c.numero,
      socio: c.socio_nombre,
      legajo: c.socio_legajo,
      subcomision: c.subcomision,
      motivo: c.motivo,
      titulo: c.titulo || c.motivo,
      razon: c.razon || c.motivo,
      anexoFecha: c.anexo_fecha ?? c.anexoFecha ?? null,
      anexoLugar: c.anexo_lugar ?? c.anexoLugar ?? '',
      anexoRelato: c.anexo_relato ?? c.anexoRelato ?? '',
      anexoTestigos: c.anexo_testigos ?? c.anexoTestigos ?? '',
      creador: c.creador || '',
      solicitante: c.solicitante || c.creador || '',
      reglamento_asociado: c.reglamento_asociado || '',
      reglamentoAsociado: c.reglamento_asociado || '',
      reglamentos_respaldantes: c.reglamentos_respaldantes || (c.reglamento_asociado ? [c.reglamento_asociado] : []),
      reglamentosRespaldantes: c.reglamentos_respaldantes || (c.reglamento_asociado ? [c.reglamento_asociado] : []),
      vistos: c.vistos,
      considerandos: c.considerandos,
      seResuelve: c.articulos_resolutivos,
      articulosResolutivos: c.articulos_resolutivos,
      fechaCreacion: c.created_at || '',
      estado,
      estadoDisplay,
      urgencia,
      urgenciaDisplay,
      clasificacion: c.clasificacion || 'GENERAL',
      clasificacionDisplay: c.clasificacion_display || c.clasificacion || 'General',
      transicionesPermitidas: c.transiciones_permitidas || [],
      horasRestantes,
      tipo: c.puntos >= 0 ? 'merito' : 'falta',
      puntos: pts,
      esFelicitacion,
      esLlamado,
      puntaje_solicitado: puntajeSolicitadoFinal,
      puntajeSolicitado: puntajeSolicitadoFinal,
      cantidadSocios: c.cantidad_socios || (c.socios ? c.socios.length : 1),
      sociosInvolucrados: c.socios || (c.socio_legajo ? [{ id: c.socio, numero_socio: c.socio_numero_socio ?? null, legajo: c.socio_legajo, nombre: c.socio_nombre }] : []),
      numero_socio: c.socio_numero_socio ?? null,
      plazoLimiteAt: c.plazo_limite_at || undefined,
      firmas: {
        juecesFirmantes: firmantesReales,
        firmantesDetalle: Array.isArray(c.firmantes_td) ? c.firmantes_td : [],
        hashCriptografico: c.contenido_hash || '',
        timestamp: c.issued_at || '',
        fechaSellado: c.issued_at || ''
      }
    };
  }

  // --- Operaciones de Dominio de Expedientes ---

  enviarDescargo(
    expedienteId: string, 
    tipo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO', 
    datos: { causal?: string; archivo?: string; archivos?: string[]; texto: string; evidencias?: any[] },
    usuarioInfo?: { nombre: string; legajo?: string; esEdicion?: boolean }
  ): boolean {
    const current = this.expedientesSubject.value;
    const index = current.findIndex(e => e.id === expedienteId);
    if (index === -1) return false;

    const updated = { ...current[index] };
    const esEdicion = usuarioInfo?.esEdicion !== undefined ? usuarioInfo.esEdicion : !!updated.descargo;
    updated.descargoPresentado = true;
    updated.descargo = {
      tipo,
      causal: datos.causal,
      archivo: datos.archivo,
      texto: datos.texto,
      fecha: new Date().toISOString().split('T')[0]
    };
    if (datos.evidencias) {
      updated.evidencias = datos.evidencias;
      updated.descargo.evidencias = datos.evidencias;
    }

    const usuarioStr = usuarioInfo?.nombre || updated.socio;
    const legajoStr = usuarioInfo?.legajo || updated.legajo;
    const operacion: 'CREACION' | 'EDICION' = esEdicion ? 'EDICION' : 'CREACION';
    const accionLabel = esEdicion ? 'Edición de Justificativo' : 'Añadir Justificativo';
    const detalle = tipo === 'T02_CERTIFICADO'
      ? `Descargo: ${datos.causal || 'Causal tipificada'}${datos.archivo ? ' • Archivo: ' + datos.archivo : ''}${datos.texto && !datos.texto.startsWith('Justificación presentada') ? ' • Fundamento: ' + datos.texto.slice(0, 50) : ''}`
      : `Descargo (Otros): ${datos.texto ? datos.texto.slice(0, 60) + '...' : 'Fundamentación expuesta'}`;

    const now = new Date();
    const timestamp = now.toLocaleDateString('es-AR', {
      day: '2-digit', month: '2-digit', year: 'numeric',
      hour: '2-digit', minute: '2-digit'
    }) + ' hs';

    const nuevoLog: LogJustificativo = {
      operacion,
      accionLabel,
      usuario: `${usuarioStr}${legajoStr ? ' (Legajo ' + legajoStr + ')' : ''}`,
      legajo: legajoStr,
      timestamp,
      detalle
    };

    updated.logsDescargo = [nuevoLog, ...(updated.logsDescargo || [])];

    const newArr = [...current];
    newArr[index] = updated;
    this.expedientesSubject.next(newArr);
    return true;
  }

  eliminarDescargo(
    expedienteId: string, 
    usuarioInfo?: { nombre: string; legajo?: string }
  ): boolean {
    const current = this.expedientesSubject.value;
    const index = current.findIndex(e => e.id === expedienteId);
    if (index === -1) return false;

    const updated = { ...current[index] };
    const descargoAnterior = updated.descargo;
    delete updated.descargo;
    delete updated.evidencias;
    delete (updated as any).descargo_tipo;
    delete (updated as any).descargo_causal;
    delete (updated as any).descargo_archivo;
    delete (updated as any).descargo_texto;
    delete (updated as any).descargo_presentado_at;
    updated.descargoPresentado = false;
    updated.estado = 'justificando';

    const usuarioStr = usuarioInfo?.nombre || updated.socio;
    const legajoStr = usuarioInfo?.legajo || updated.legajo;
    const now = new Date();
    const timestamp = now.toLocaleDateString('es-AR', {
      day: '2-digit', month: '2-digit', year: 'numeric',
      hour: '2-digit', minute: '2-digit'
    }) + ' hs';

    const nuevoLog: LogJustificativo = {
      operacion: 'ELIMINACION',
      accionLabel: 'Eliminación de Justificativo',
      usuario: `${usuarioStr}${legajoStr ? ' (Legajo ' + legajoStr + ')' : ''}`,
      legajo: legajoStr,
      timestamp,
      detalle: descargoAnterior ? `Se eliminó el justificativo previo (${descargoAnterior.tipo === 'T02_CERTIFICADO' ? 'T02' : 'T03'})` : 'Justificativo eliminado'
    };

    updated.logsDescargo = [nuevoLog, ...(updated.logsDescargo || [])];

    const newArr = [...current];
    newArr[index] = updated;
    this.expedientesSubject.next(newArr);
    return true;
  }

  votarDictamen(
    expedienteId: string, 
    votos: { [juez: string]: 'FAVORABLE' | 'DESFAVORABLE' | 'ABSTENCION' }, 
    considerandos: string,
    resolucionData?: {
      vistos?: string;
      considerandos?: string;
      seResuelve?: string;
      numeroResolucion?: string;
      fechaResolucion?: string;
    }
  ): boolean {
    const current = this.expedientesSubject.value;
    const index = current.findIndex(e => e.id === expedienteId);
    if (index === -1) return false;

    const exp = { ...current[index] };
    const quorumn = Object.keys(votos).length;
    const favorables = Object.values(votos).filter(v => v === 'FAVORABLE').length;
    // Si no hay votos nominales (nueva resolución oficial colegiada) o quorum alcanzado, aprobado es true
    const aprobado = quorumn === 0 ? true : (quorumn >= 2 && favorables >= 2);

    const vistos = resolucionData?.vistos || exp.vistos || '';
    const considerandosFinal = resolucionData?.considerandos || considerandos || exp.considerandos || '';
    const seResuelve = resolucionData?.seResuelve || exp.seResuelve || '';
    const numeroResolucion = resolucionData?.numeroResolucion || exp.numeroResolucion || exp.numero;
    const fechaResolucion = resolucionData?.fechaResolucion || exp.fechaResolucion || new Date().toISOString();

    exp.vistos = vistos;
    exp.considerandos = considerandosFinal;
    exp.seResuelve = seResuelve;
    exp.numeroResolucion = numeroResolucion;
    exp.fechaResolucion = fechaResolucion;

    exp.votacion = {
      votos,
      considerandos: considerandosFinal,
      vistos,
      seResuelve,
      numeroResolucion,
      fechaResolucion,
      aprobado
    };

    if (aprobado) {
      exp.estado = 'pendiente_firma';
      exp.firmas = {
        juecesFirmantes: [],
        hashCriptografico: '',
        timestamp: ''
      };
    }

    const newArr = [...current];
    newArr[index] = exp;
    this.expedientesSubject.next(newArr);
    return true;
  }

  generarResolucionOficial(
    expedienteId: string,
    datos: {
      vistos: string;
      considerandos: string;
      seResuelve: string;
      numeroResolucion?: string;
      fechaResolucion?: string;
    }
  ): boolean {
    return this.votarDictamen(expedienteId, {}, datos.considerandos, datos);
  }

  firmarResolucion(expedienteId: string, juezFirmante: string): { completo: boolean; exp?: Expediente } {
    const current = this.expedientesSubject.value;
    const index = current.findIndex(e => e.id === expedienteId);
    if (index === -1) return { completo: false };

    const exp = { ...current[index] };
    if (!exp.firmas) {
      exp.firmas = { juecesFirmantes: [], hashCriptografico: '', timestamp: '' };
    }

    if (!exp.firmas.juecesFirmantes.includes(juezFirmante)) {
      exp.firmas.juecesFirmantes.push(juezFirmante);
    }

    let completo = false;
    if (exp.firmas.juecesFirmantes.length >= 3) {
      completo = true;
      exp.estado = 'emitido';
      exp.firmas.hashCriptografico = 'sha256-' + Math.random().toString(36).substring(2) + Date.now().toString(36);
      exp.firmas.timestamp = new Date().toISOString().replace('T', ' ').substring(0, 19);

      // Impactar en el saldo del socio
      this.actualizarSaldoSocio(exp.socio, exp.puntos);
    }

    const newArr = [...current];
    newArr[index] = exp;
    this.expedientesSubject.next(newArr);
    return { completo, exp };
  }

  private actualizarSaldoSocio(nombreSocio: string, deltaPuntos: number): void {
    const socios = this.sociosSubject.value;
    const idx = socios.findIndex(s => s.nombre.toLowerCase() === nombreSocio.toLowerCase());
    if (idx !== -1) {
      const socio = { ...socios[idx] };
      socio.saldo = Math.round((socio.saldo + deltaPuntos) * 10) / 10;
      if (deltaPuntos > 0) socio.felicitaciones++;
      if (deltaPuntos < 0) socio.sanciones++;

      const nivel = nivelSaldo(socio.saldo, this.parametros.umbralesActuales);
      if (nivel === 'critico') {
        socio.estado = 'CESE_ESTATUTARIO';
      } else if (nivel === 'preventivo') {
        socio.estado = 'ADVERTENCIA';
      } else {
        socio.estado = 'HABILITADO';
      }

      const newSocios = [...socios];
      newSocios[idx] = socio;
      this.sociosSubject.next(newSocios);
    }
  }

  solicitarPuntos(solicitud: {
    socio: string;
    subcomision: string;
    tipo: 'falta' | 'merito';
    puntos: number;
    motivo: string;
    anexoRelato: string;
    anexoFecha: string;
    anexoTestigos: string;
  }): Expediente {
    const current = this.expedientesSubject.value;
    const num = (current.length + 1).toString().padStart(3, '0');
    const newExp: Expediente = {
      id: `EXP-2026-${num}`,
      numero: `EXP-${num}/2026`,
      socio: solicitud.socio,
      legajo: 'LEG-' + Math.floor(1000 + Math.random() * 9000),
      subcomision: solicitud.subcomision,
      motivo: `${solicitud.motivo} (Anexo: ${solicitud.anexoRelato.substring(0, 50)}...)`,
      fechaCreacion: new Date().toISOString().split('T')[0],
      estado: 'creado',
      horasRestantes: 120,
      tipo: solicitud.tipo,
      puntos: solicitud.puntos
    };

    this.expedientesSubject.next([newExp, ...current]);
    return newExp;
  }

  // --- Operaciones de Asistencia y Biometría ---

  registrarAsistenciaBiometrica(eventoId: string, nombreSocio: string): boolean {
    const eventos = this.eventosSubject.value;
    const idx = eventos.findIndex(e => e.id === eventoId);
    if (idx === -1) return false;

    const evento = { ...eventos[idx] };
    if (evento.estado === 'CERRADO') return false;

    evento.presentes++;
    if (evento.ausentes > 0) evento.ausentes--;

    const hora = new Date().toTimeString().split(' ')[0];
    evento.logAsistencia = [{ socio: nombreSocio, hora }, ...evento.logAsistencia];

    this.reproducirBeepBiometrico();

    const newEventos = [...eventos];
    newEventos[idx] = evento;
    this.eventosSubject.next(newEventos);
    return true;
  }

  reproducirBeepBiometrico(): void {
    try {
      const AudioContextClass = window.AudioContext || (window as any).webkitAudioContext;
      if (!AudioContextClass) return;
      const ctx = new AudioContextClass();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();

      osc.type = 'sine';
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(1320, ctx.currentTime + 0.12);

      gain.gain.setValueAtTime(0.15, ctx.currentTime);
      gain.gain.linearRampToValueAtTime(0.01, ctx.currentTime + 0.12);

      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.12);
    } catch (e) {
      console.warn('AudioContext feedback not supported', e);
    }
  }

  cerrarEvento(eventoId: string): { expedientesGenerados: number } {
    const eventos = this.eventosSubject.value;
    const idx = eventos.findIndex(e => e.id === eventoId);
    if (idx === -1) return { expedientesGenerados: 0 };

    const evt = { ...eventos[idx] };
    evt.estado = 'CERRADO';
    const newEventos = [...eventos];
    newEventos[idx] = evt;
    this.eventosSubject.next(newEventos);

    // Generar expedientes por ausencia injustificada
    const ausentes = evt.ausentes;
    for (let i = 1; i <= ausentes; i++) {
      this.solicitarPuntos({
        socio: `Miembro Ausente #${i}`,
        subcomision: 'Comunicaciones',
        tipo: 'falta',
        puntos: -1.0,
        motivo: `Inasistencia no justificada a evento institucional: ${evt.titulo}`,
        anexoRelato: `Ausente registrado en el cierre formal de la asistencia digital sin descargo previo.`,
        anexoFecha: evt.fecha,
        anexoTestigos: 'Autoridades de Mesa de Entrada y Registro Digital'
      });
    }

    return { expedientesGenerados: ausentes };
  }

  // --- Reportes & Balances Cuatrimestrales ---

  obtenerBalancePorSubcomision(): SubcomisionReporte[] {
    const exps = this.expedientesSubject.value;
    const subcomisiones = [
      'Comunicaciones', 'Deportes', 'Extensión Universitaria', 
      'Finanzas', 'Prensa y Difusión', 'Relaciones Públicas', 'Tesorería'
    ];

    return subcomisiones.map(sub => {
      const subExps = exps.filter(e => e.subcomision.toLowerCase().includes(sub.toLowerCase()));
      const sanciones = subExps.filter(e => e.tipo === 'falta').length;
      const reconocimientos = subExps.filter(e => e.tipo === 'merito').length;
      const saldoNeto = subExps.reduce((acc, curr) => acc + curr.puntos, 0);
      const cumplimiento = subExps.length > 0 ? Math.round((reconocimientos / subExps.length) * 100) : 100;

      return {
        nombre: sub,
        totalExpedientes: subExps.length,
        sanciones,
        reconocimientos,
        saldoNeto: Math.round(saldoNeto * 10) / 10,
        cumplimiento
      };
    });
  }

  exportarCSV(nombreArchivo: string, datos: any[]): void {
    if (!datos || !datos.length) return;
    const headers = Object.keys(datos[0]).join(',');
    const rows = datos.map(obj => Object.values(obj).map(val => `"${val}"`).join(','));
    const csvContent = 'data:text/csv;charset=utf-8,' + [headers, ...rows].join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `${nombreArchivo}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }
}
