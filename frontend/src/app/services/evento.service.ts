import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable } from '@angular/core';
import { Observable, Subject } from 'rxjs';
import { map } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import {
  ActualizarConvocadosResponse,
  AsistenciaEvento,
  CrearEventoPayload,
  EventoFiltros,
  EventoInstitucional,
  EventosPaginadosResponse,
  GrupoConvocableDTO,
  ImportarLectorAplicarResponse,
  ImportarLectorPreviewResponse,
  MapaColumnasLector,
  MiConvocatoriaDTO,
  NotificacionCorreoResumen,
  ReportarAsistenciaPayload,
  ReportarAsistenciaResponse,
  SocioBusquedaEventoDTO,
  SubcomisionConvocableDTO,
  VerificarPreavisoResponse,
  VistaPreviaConvocadosPayload,
  VistaPreviaConvocadosResponse
} from '../models/evento.model';
import { PaginatedResponse } from '../models/paginated-response.model';

@Injectable({
  providedIn: 'root'
})
export class EventoService {
  private readonly baseUrl = `${environment.apiUrl}/expedientes/eventos`;
  private readonly misConvocatoriasUrl = `${environment.apiUrl}/expedientes/mis-convocatorias`;
  private readonly volverAlListadoSubject = new Subject<void>();
  readonly volverAlListadoSolicitud$ = this.volverAlListadoSubject.asObservable();

  constructor(private http: HttpClient) {}

  solicitarVolverAlListado(): void {
    this.volverAlListadoSubject.next();
  }

  /**
   * Obtiene la lista de eventos institucionales con filtros opcionales y envolvente paginada.
   */
  getEventos(filtros?: EventoFiltros): Observable<EventosPaginadosResponse> {
    let params = new HttpParams();
    if (filtros) {
      if (filtros.categoria) {
        params = params.set('categoria', filtros.categoria);
      }
      if (filtros.tipo) {
        params = params.set('tipo', filtros.tipo);
      }
      if (filtros.estado) {
        params = params.set('estado', filtros.estado);
      }
      if (filtros.modo_convocatoria) {
        params = params.set('modo_convocatoria', filtros.modo_convocatoria);
      }
      if (filtros.mis_eventos) {
        params = params.set('mis_eventos', 'true');
      }
      if (filtros.search) {
        params = params.set('search', filtros.search.trim());
      }
      if (filtros.page != null) {
        params = params.set('page', filtros.page.toString());
      }
      if (filtros.page_size != null) {
        params = params.set('page_size', filtros.page_size.toString());
      }
    }
    return this.http
      .get<EventosPaginadosResponse | EventoInstitucional[]>(`${this.baseUrl}/`, { params })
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
              pendientes_hora_fin: 0,
            };
          }
          return response;
        })
      );
  }

  /**
   * Notifica formalmente un evento en estado CREADO y despacha avisos por correo.
   */
  notificarEvento(id: number | string): Observable<{
    detail: string;
    enviados?: number;
    perdio_obligatoriedad?: boolean;
    notificacion_correo?: NotificacionCorreoResumen | null;
    evento: EventoInstitucional;
  }> {
    return this.http.post<{
      detail: string;
      enviados?: number;
      perdio_obligatoriedad?: boolean;
      notificacion_correo?: NotificacionCorreoResumen | null;
      evento: EventoInstitucional;
    }>(
      `${this.baseUrl}/${id}/notificar/`,
      {}
    );
  }

  /**
   * Anula un evento. Si estaba notificado, despacha aviso formal pidiendo disculpas a convocados.
   */
  anularEvento(
    id: number | string,
    motivo?: string
  ): Observable<{
    detail: string;
    notificacion_correo?: NotificacionCorreoResumen | null;
    evento: EventoInstitucional;
  }> {
    return this.http.post<{
      detail: string;
      notificacion_correo?: NotificacionCorreoResumen | null;
      evento: EventoInstitucional;
    }>(
      `${this.baseUrl}/${id}/anular/`,
      { motivo }
    );
  }

  /**
   * Registra la fecha y hora de finalización para eventos en estado ABIERTO o sin fin.
   */
  fijarHoraFin(
    id: number | string,
    fechaFin: string
  ): Observable<{ detail: string; recalculos_aplicados?: number; evento: EventoInstitucional }> {
    return this.http.post<{
      detail: string;
      recalculos_aplicados?: number;
      evento: EventoInstitucional;
    }>(
      `${this.baseUrl}/${id}/fijar-hora-fin/`,
      { fecha_fin: fechaFin }
    );
  }

  /**
   * Obtiene un evento institucional por su identificador único.
   */
  getEventoById(id: number | string): Observable<EventoInstitucional> {
    return this.http.get<EventoInstitucional>(`${this.baseUrl}/${id}/`);
  }

  /**
   * Crea y publica un nuevo evento o reunión institucional.
   */
  crearEvento(payload: CrearEventoPayload): Observable<EventoInstitucional> {
    return this.http.post<EventoInstitucional>(`${this.baseUrl}/`, payload);
  }

  /**
   * Obtiene la nómina de asistencias y convocados de un evento.
   */
  getAsistencias(eventoId: number | string): Observable<AsistenciaEvento[]> {
    return this.http.get<AsistenciaEvento[]>(`${this.baseUrl}/${eventoId}/asistencias/`);
  }

  /**
   * Guarda o actualiza masivamente las asistencias de un evento (con motivos circunstanciados).
   */
  registrarAsistenciasBulk(
    eventoId: number | string,
    payload: ReportarAsistenciaPayload
  ): Observable<ReportarAsistenciaResponse> {
    return this.http.post<ReportarAsistenciaResponse>(
      `${this.baseUrl}/${eventoId}/reportar-asistencia/`,
      payload
    );
  }

  /**
   * Subcomisiones convocables, con la cantidad de socios habilitados de cada una (R1/R21).
   */
  subcomisionesConvocables(): Observable<SubcomisionConvocableDTO[]> {
    return this.http.get<SubcomisionConvocableDTO[]>(`${this.baseUrl}/subcomisiones-convocables/`);
  }

  /**
   * Grupos convocables, con la cantidad de socios habilitados de cada uno (R9).
   */
  gruposConvocables(): Observable<GrupoConvocableDTO[]> {
    return this.http.get<GrupoConvocableDTO[]>(`${this.baseUrl}/grupos-convocables/`);
  }

  /**
   * Consulta días hábiles de anticipación desde ahora hasta fecha_programada.
   */
  verificarPreaviso(fechaProgramada: string): Observable<VerificarPreavisoResponse> {
    const params = new HttpParams().set('fecha_programada', fechaProgramada);
    return this.http.get<VerificarPreavisoResponse>(
      `${this.baseUrl}/verificar-preaviso/`,
      { params }
    );
  }

  /**
   * Calcula la nómina de convocados en vista previa sin persistir el evento.
   */
  vistaPreviaConvocados(
    payload: VistaPreviaConvocadosPayload
  ): Observable<VistaPreviaConvocadosResponse> {
    return this.http.post<VistaPreviaConvocadosResponse>(
      `${this.baseUrl}/vista-previa-convocados/`,
      payload
    );
  }

  /**
   * Quita convocados de un evento mientras permanezca en estado CREADO.
   */
  actualizarConvocados(
    eventoId: number | string,
    excluidosIds: number[]
  ): Observable<ActualizarConvocadosResponse> {
    return this.http.put<ActualizarConvocadosResponse>(
      `${this.baseUrl}/${eventoId}/convocados/`,
      { excluidos_ids: excluidosIds }
    );
  }

  /**
   * Busca socios habilitados para convocatoria personalizada en eventos.
   */
  buscarSocios(
    query: string,
    page: number = 1
  ): Observable<PaginatedResponse<SocioBusquedaEventoDTO>> {
    const params = new HttpParams()
      .set('q', query.trim())
      .set('page', page.toString());
    return this.http.get<PaginatedResponse<SocioBusquedaEventoDTO>>(
      `${this.baseUrl}/buscar-socios/`,
      { params }
    );
  }

  /**
   * Envía el archivo del reloj biométrico para vista previa sin persistir cambios.
   */
  vistaPreviaImportacionLector(
    eventoId: number | string,
    archivo: File,
    mapaColumnas?: Partial<MapaColumnasLector>
  ): Observable<ImportarLectorPreviewResponse> {
    const formData = new FormData();
    formData.append('archivo', archivo);
    if (mapaColumnas) {
      formData.append('mapa_columnas', JSON.stringify(mapaColumnas));
    }
    return this.http.post<ImportarLectorPreviewResponse>(
      `${this.baseUrl}/${eventoId}/importar-lector/vista-previa/`,
      formData
    );
  }

  /**
   * Re-envía archivo y mapa confirmado para persistir fichajes biométricos válidos.
   */
  aplicarImportacionLector(
    eventoId: number | string,
    archivo: File,
    mapaColumnas: MapaColumnasLector
  ): Observable<ImportarLectorAplicarResponse> {
    const formData = new FormData();
    formData.append('archivo', archivo);
    formData.append('mapa_columnas', JSON.stringify(mapaColumnas));
    return this.http.post<ImportarLectorAplicarResponse>(
      `${this.baseUrl}/${eventoId}/importar-lector/aplicar/`,
      formData
    );
  }

  /**
   * Lista las convocatorias notificadas dirigidas al socio autenticado.
   */
  getMisConvocatorias(): Observable<MiConvocatoriaDTO[]> {
    return this.http.get<MiConvocatoriaDTO[]>(`${this.misConvocatoriasUrl}/`);
  }
}
