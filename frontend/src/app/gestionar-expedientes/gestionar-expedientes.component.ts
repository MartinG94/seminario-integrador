import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  OnDestroy,
  OnInit,
} from '@angular/core';
import { Router } from '@angular/router';
import { PageEvent } from '@angular/material/paginator';
import { 
  TribunalDataService, 
  BoardResponseDTO,
  Expediente, 
  EstadoExpediente, 
  NivelUrgencia
} from '../services/tribunal-data.service';
import { TrackByUtils } from '../utils/track-by.util';
import { formatCategoriaLabel } from '../utils/categoria-label.util';
import { AuthService, PerfilSocio } from '../services/auth.service';
import { NotificationService, httpErrorMessage } from '../services/notification.service';
import { ClasificacionExpedienteItem } from '../services/admin-api.service';
import { ParametrosVigentesService } from '../services/parametros-vigentes.service';
import {
  AntecedenteT03DTO,
  ComposicionTribunalDTO,
  ApelacionT01DTO,
  ArticuloReglamentoDTO,
  DecisionCausal,
  DescargoDetalleDTO,
  EvidenciaMetadata,
  ExpedienteApiService,
  ExpedienteDetalleDTO,
  GuardarResolucionPayload,
  HistorialT01DTO,
  RegistrarDecisionCausalPayload,
  RegistrarValoracionT03Payload,
  ResolucionOficialDTO,
  SocioT01DTO
} from '../services/expediente-api.service';
import { SocioApiService, SocioListItemDTO } from '../services/socio-api.service';
import { Subject, Subscription, of } from 'rxjs';
import { catchError, debounceTime, distinctUntilChanged, finalize, map, switchMap, takeUntil } from 'rxjs/operators';
import { formatCaseNumber as formatCaseNumberUtil } from '../utils/case-number.util';
import {
  parseReglamentoCite,
  parseReglamentosList,
  ReglamentoCiteView
} from '../utils/reglamento-format.util';
import { CatalogoReglamentoItem } from '../components/modal-selector-reglamentos/modal-selector-reglamentos.component';
import { ModalScrollLockService } from '../services/modal-scroll-lock.service';

// Registro de decisiones: sólo en la etapa de resolución (Spec 006, EARS 7).
const ESTADOS_DECISION_CAUSAL = ['revision_resolucion', 'espera_resolucion'];
// Consulta: desde la revisión y también después de emitida la resolución (EARS 8).
const ESTADOS_CONSULTA_CAUSAL = [
  ...ESTADOS_DECISION_CAUSAL, 'pendiente_firma', 'pendiente_correos', 'emitido'
];
export const MIN_FUNDAMENTO_CAUSAL = 20;
export const MAX_FUNDAMENTO_CAUSAL = 5000;
export const MIN_MOTIVOS_ADECUACION = 20;

export { CatalogoReglamentoItem };

/** Borrador de la adecuación de puntos e involucrados del T01 (PB-02). */
interface BorradorAdecuacion {
  puntos: number | null;
  socios: SocioT01DTO[];
  motivos: string;
  reabrirPlazo: boolean;
}

interface BorradorDecisionCausal {
  decision: DecisionCausal | '';
  fundamento: string;
}

/** Fila de la Tabla de Involucrados del detalle (notasPO §4). */
export interface InvolucradoJustificacion {
  socioId: number;
  numero_socio?: number | null;
  legajo: string;
  grupo: string;
  nombre: string;
  apellido: string;
  descargo: DescargoDetalleDTO | null;
  esta_excluido?: boolean;
  motivo_exclusion?: string;
  excluido_at?: string | null;
}

export interface OpcionPuntajeEscala {
  valor: string;
  label: string;
  rank: number;
  badgeClass: string;
}

export const ESCALA_PUNTAJES: OpcionPuntajeEscala[] = [
  { valor: '-3.0', label: '-3.0 pts', rank: -3.0, badgeClass: 'badge-sancion' },
  { valor: '-2.5', label: '-2.5 pts', rank: -2.5, badgeClass: 'badge-sancion' },
  { valor: '-2.0', label: '-2.0 pts', rank: -2.0, badgeClass: 'badge-sancion' },
  { valor: '-1.5', label: '-1.5 pts', rank: -1.5, badgeClass: 'badge-sancion' },
  { valor: '-1.0', label: '-1.0 pt', rank: -1.0, badgeClass: 'badge-sancion' },
  { valor: '-0.5', label: '-0.5 pt', rank: -0.5, badgeClass: 'badge-sancion' },
  { valor: 'LLAMADO_ATENCION', label: 'Llamado de Atención', rank: -0.25, badgeClass: 'badge-advertencia' },
  { valor: '0.0', label: '0.0 pts (Eximición)', rank: 0.0, badgeClass: 'badge-neutro' },
  { valor: 'FELICITACION', label: 'Felicitación', rank: 0.25, badgeClass: 'badge-felicitacion' },
  { valor: '0.5', label: '+0.5 pt', rank: 0.5, badgeClass: 'badge-premio' },
  { valor: '1.0', label: '+1.0 pt', rank: 1.0, badgeClass: 'badge-premio' },
  { valor: '1.5', label: '+1.5 pts', rank: 1.5, badgeClass: 'badge-premio' },
  { valor: '2.0', label: '+2.0 pts', rank: 2.0, badgeClass: 'badge-premio' },
  { valor: '2.5', label: '+2.5 pts', rank: 2.5, badgeClass: 'badge-premio' },
  { valor: '3.0', label: '+3.0 pts', rank: 3.0, badgeClass: 'badge-premio' }
];

@Component({
  selector: 'app-gestionar-expedientes',
  templateUrl: './gestionar-expedientes.component.html',
  styleUrls: ['./gestionar-expedientes.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class GestionarExpedientesComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private readonly activeTimers = new Set<number>();
  private readonly activeObjectUrls = new Set<string>();

  private scheduleTimer(fn: () => void, delayMs: number): void {
    const id = window.setTimeout(() => {
      this.activeTimers.delete(id);
      fn();
    }, delayMs);
    this.activeTimers.add(id);
  }

  private createTrackedObjectUrl(blob: Blob): string {
    const url = URL.createObjectURL(blob);
    this.activeObjectUrls.add(url);
    return url;
  }

  private revokeTrackedObjectUrl(url: string): void {
    if (this.activeObjectUrls.has(url)) {
      this.activeObjectUrls.delete(url);
    }
    URL.revokeObjectURL(url);
  }

  private _expedientesFiltradosCache: Expediente[] | null = null;
  private _expedientesPorEstadoCache: { [estado: string]: Expediente[] } | null = null;
  private _expedientesVisiblesPorEstadoCache: { [estado: string]: Expediente[] } | null = null;
  private readonly reglamentosSustentoCache = new WeakMap<
    Expediente,
    { signature: string; citas: ReglamentoCiteView[] }
  >();
  private readonly reglamentosSustentoDefaultCitas: ReglamentoCiteView[] =
    parseReglamentosList(['Reglamento Procesal Disciplinario 2026']);

  readonly trackByExpediente = (index: number, item: Expediente): string =>
    TrackByUtils.byExpediente(index, item);
  readonly trackById = (index: number, item: any): string =>
    TrackByUtils.byId(index, item);
  readonly trackByValue = (index: number, item: any): string =>
    TrackByUtils.byValue(index, item);
  readonly trackBySocioInvolucrado = (index: number, item: any): string =>
    item?.socioId ? String(item.socioId) : TrackByUtils.byValue(index, item);
  readonly trackByColumna = (index: number, item: any): string =>
    item?.estado || String(index);
  readonly trackByOpcion = (index: number, item: any): string =>
    item?.key ?? item?.valor ?? String(index);
  readonly trackByFirma = (index: number, item: any): string =>
    item?.anioSocial ? String(item.anioSocial) : String(index);
  readonly trackByArticulo = (index: number, item: any): string =>
    item?.raw || item?.citaCorta || String(index);

  markExpedientesDirty(): void {
    this._expedientesFiltradosCache = null;
    this._expedientesPorEstadoCache = null;
    this._expedientesVisiblesPorEstadoCache = null;
    this.cdr?.markForCheck();
  }

  private _expedientes: Expediente[] = [];
  get expedientes(): Expediente[] {
    return this._expedientes;
  }
  set expedientes(val: Expediente[]) {
    this._expedientes = val;
    this.markExpedientesDirty();
  }

  private _vistaActual: 'kanban' | 'tabla' = 'kanban';
  get vistaActual(): 'kanban' | 'tabla' {
    return this._vistaActual;
  }
  set vistaActual(v: 'kanban' | 'tabla') {
    this._vistaActual = v;
    this.cdr?.markForCheck();
  }
  tablaExpedientes: Expediente[] = [];
  tablaPage = 1;
  tablaPageSize = 20;
  tablaTotalRegistros = 0;
  readonly pageSizeOptions = [10, 20, 50, 100];
  usandoPaginacionTabla = false;

  // Filtros explícitos (CA2 / S3-07) con invalidación reactiva de caché
  private _filtroSocio = '';
  get filtroSocio(): string {
    return this._filtroSocio;
  }
  set filtroSocio(v: string) {
    this._filtroSocio = v;
    this.markExpedientesDirty();
  }

  private _filtroEstado = '';
  get filtroEstado(): string {
    return this._filtroEstado;
  }
  set filtroEstado(v: string) {
    this._filtroEstado = v;
    this.markExpedientesDirty();
  }

  private _filtroUrgencia = '';
  get filtroUrgencia(): string {
    return this._filtroUrgencia;
  }
  set filtroUrgencia(v: string) {
    this._filtroUrgencia = v;
    this.markExpedientesDirty();
  }

  private _filtroFechaDesde = `${new Date().getFullYear()}-01-01`;
  get filtroFechaDesde(): string {
    return this._filtroFechaDesde;
  }
  set filtroFechaDesde(v: string) {
    this._filtroFechaDesde = v;
    this.markExpedientesDirty();
  }

  private _filtroFechaHasta = '';
  get filtroFechaHasta(): string {
    return this._filtroFechaHasta;
  }
  set filtroFechaHasta(v: string) {
    this._filtroFechaHasta = v;
    this.markExpedientesDirty();
  }

  // Ordenamiento de tabla
  columnaOrden = 'numero';
  ordenAscendente = true;

  // Estados canónicos del Kanban ordenados según ciclo de vida (S2-05)
  columnasKanban: { estado: EstadoExpediente; titulo: string; icon: string; transitoria?: boolean }[] = [
    { estado: 'creado', titulo: 'Creados', icon: 'file_copy' },
    { estado: 'justificando', titulo: 'Justificando', icon: 'schedule' },
    { estado: 'revision_resolucion', titulo: 'En Revisión', icon: 'gavel' },
    { estado: 'pendiente_firma', titulo: 'Pendiente de Firma', icon: 'history_edu' },
    { estado: 'pendiente_correos', titulo: 'Pendiente de Envío', icon: 'mail_outline' },
    { estado: 'emitido', titulo: 'Emitidos', icon: 'verified' }
  ];

  estadosDisponibles: { key: string; label: string }[] = [
    { key: '', label: 'Todos' },
    { key: 'creado', label: 'Creados' },
    { key: 'justificando', label: 'Justificando' },
    { key: 'revision_resolucion', label: 'En Revisión' },
    { key: 'pendiente_firma', label: 'Pendiente de Firma' },
    { key: 'pendiente_correos', label: 'Pendiente de Envío' },
    { key: 'emitido', label: 'Emitidos' }
  ];

  urgenciasDisponibles: { key: string; label: string }[] = [
    { key: '', label: 'Todos' },
    { key: 'baja', label: 'Baja' },
    { key: 'normal', label: 'Normal' },
    { key: 'urgente', label: 'Urgente' }
  ];

  // Estado de colapso de columnas (Creados, Pendiente de Envío y Emitidos colapsados por defecto)
  columnasColapsadas: { [estado: string]: boolean } = {
    creado: true,
    pendiente_correos: true,
    emitido: true
  };

  readonly PREVIEW_COLUMN_SIZE = 5;
  private visibleLimitPorColumna: { [estado: string]: number } = {};
  private cargandoMasPorColumna: { [estado: string]: boolean } = {};
  private columnServerState: Record<string, {
    totalCount: number;
    hasMore: boolean;
    nextPage: number;
    pageSize: number;
  }> = {};
  private boardFiltersKey: string | null = null;
  private columnaScrolledBottom: { [estado: string]: boolean } = {};

  // Modales
  private _modalDetalleAbierto = false;
  get modalDetalleAbierto(): boolean { return this._modalDetalleAbierto; }
  set modalDetalleAbierto(v: boolean) { this._modalDetalleAbierto = v; this.cdr?.markForCheck(); }

  private _modalVotacionAbierto = false;
  get modalVotacionAbierto(): boolean { return this._modalVotacionAbierto; }
  set modalVotacionAbierto(v: boolean) { this._modalVotacionAbierto = v; this.cdr?.markForCheck(); }

  private _modalFirmaAbierto = false;
  get modalFirmaAbierto(): boolean { return this._modalFirmaAbierto; }
  set modalFirmaAbierto(v: boolean) { this._modalFirmaAbierto = v; this.cdr?.markForCheck(); }

  private _modalSociosAbierto = false;
  get modalSociosAbierto(): boolean { return this._modalSociosAbierto; }
  set modalSociosAbierto(v: boolean) { this._modalSociosAbierto = v; this.cdr?.markForCheck(); }

  private _modalResolucionAbierto = false;
  get modalResolucionAbierto(): boolean { return this._modalResolucionAbierto; }
  set modalResolucionAbierto(v: boolean) { this._modalResolucionAbierto = v; this.cdr?.markForCheck(); }

  private _modalDescargoAbierto = false;
  get modalDescargoAbierto(): boolean { return this._modalDescargoAbierto; }
  set modalDescargoAbierto(v: boolean) { this._modalDescargoAbierto = v; this.cdr?.markForCheck(); }

  reglamentacionExpandida = false;

  private _expedienteSeleccionado: Expediente | null = null;
  get expedienteSeleccionado(): Expediente | null { return this._expedienteSeleccionado; }
  set expedienteSeleccionado(v: Expediente | null) { this._expedienteSeleccionado = v; this.cdr?.markForCheck(); }

  private elementoFocoPrevio: HTMLElement | null = null;

  // Votación y Reglamentos Respaldantes
  reglamentosDisponibles: string[] = [];
  articulosDisponibles: ArticuloReglamentoDTO[] = [];
  reglamentosSeleccionadosResolucion: string[] = [];
  filtroReglamentosResolucion = '';

  get expedienteService(): ExpedienteApiService {
    return this.expedienteApi;
  }

  vistosTexto = '';
  considerandosTexto = '';
  seResuelveTexto = '';
  fechaResolucionTexto = '';
  fechaActualResolucion = new Date();
  guardandoResolucion = false;
  firmando = false;
  esSuplenteFirma = false;
  anioSocialFirma: number | null = null;

  // Catálogo reglamentario en Modal Generar Resolución (Sustento VISTO)
  modalCatalogoResolucionAbierto = false;
  filtroDocumentoResolucionModal: 'TODOS' | 'Estatuto' | 'Reglamento Interno' = 'TODOS';
  busquedaCatalogoResolucion = '';
  catalogoItemsModal: CatalogoReglamentoItem[] = [];

  votosJueces: { [juez: string]: 'FAVORABLE' | 'DESFAVORABLE' | 'ABSTENCION' } = {};

  get usuarioActualPerfil(): PerfilSocio | null {
    return this.auth.getCurrentUser();
  }

  private obtenerFirmaPorAnioSocial(anio: number): string | null {
    const detalle = this.expedienteSeleccionado?.firmas?.firmantesDetalle;
    if (Array.isArray(detalle) && detalle.length > 0) {
      const match = detalle.find(
        (f: any) => f && Number(f.anio_social ?? f.social_year) === anio
      );
      if (match) {
        return match.etiqueta || match.firma || `${match.legajo || ''} - ${match.full_name || ''} - ${match.grupo || ''}`.trim();
      }
      return null;
    }

    const firmas = this.expedienteSeleccionado?.firmas?.juecesFirmantes || [];
    const matchTexto = firmas.find(f => f.includes(`${anio}.°`) || f.includes(`${anio}.º`));
    return matchTexto || null;
  }

  get firmantesPieResolucion(): { anioSocial: number; etiquetaAnio: string; firma: string }[] {
    return [4, 5, 6].map(anio => {
      const match = this.obtenerFirmaPorAnioSocial(anio);
      return {
        anioSocial: anio,
        etiquetaAnio: `${anio}.º Año Social`,
        firma: match || 'Pendiente de firma'
      };
    });
  }

  get espaciosFirmaPorAnioSocial(): { anioSocial: number; etiquetaAnio: string; firma: string | null; firmado: boolean }[] {
    return [4, 5, 6].map(anio => {
      const match = this.obtenerFirmaPorAnioSocial(anio);
      return {
        anioSocial: anio,
        etiquetaAnio: `${anio}.º Año Social`,
        firma: match,
        firmado: !!match
      };
    });
  }

  get usuarioYaFirmoResolucion(): boolean {
    const perfil = this.usuarioActualPerfil;
    if (!perfil || !this.expedienteSeleccionado?.firmas) return false;

    const detalle = this.expedienteSeleccionado.firmas.firmantesDetalle;
    if (Array.isArray(detalle) && detalle.length > 0) {
      const yaEnDetalle = detalle.some((f: any) => {
        if (!f) return false;
        if (perfil.numero_socio != null && f.numero_socio != null && Number(f.numero_socio) === Number(perfil.numero_socio)) return true;
        if (perfil.legajo && f.legajo && String(f.legajo).trim() === String(perfil.legajo).trim()) return true;
        return false;
      });
      if (yaEnDetalle) return true;
    }

    const firmas = this.expedienteSeleccionado.firmas.juecesFirmantes || [];
    const legajo = String(perfil.legajo || '').trim();
    const nroSocio = perfil.numero_socio != null ? String(perfil.numero_socio).trim() : '';
    return firmas.some(f =>
      (legajo && f.includes(legajo)) || (nroSocio && f.includes(nroSocio))
    );
  }

  private _reglamentosCitasCacheKey: string | null = null;
  private _reglamentosCitasCacheArticulosRef: ArticuloReglamentoDTO[] | null = null;
  private _reglamentosCitasCache: ReglamentoCiteView[] = [];
  private _reglamentosSeleccionadosSet = new Set<string>();
  private _countEstatutoResolucion = 0;
  private _countReglamentoInternoResolucion = 0;

  private _articulosLookupRef: ArticuloReglamentoDTO[] | null = null;
  private _articulosLookupMap = new Map<string, ArticuloReglamentoDTO>();
  private _catalogoFuenteArticulosRef: ArticuloReglamentoDTO[] | null = null;
  private _catalogoFuenteReglamentosRef: string[] | null = null;
  private _articulosModalFiltradosCache: CatalogoReglamentoItem[] | null = null;
  private _articulosModalFiltroCatalogoRef: CatalogoReglamentoItem[] | null = null;
  private _articulosModalFiltroDoc = '';
  private _articulosModalFiltroQuery = '';
  private resolucionExistenteEnServidor = false;

  private asegurarArticulosLookup(): Map<string, ArticuloReglamentoDTO> {
    if (this._articulosLookupRef !== this.articulosDisponibles) {
      this._articulosLookupRef = this.articulosDisponibles;
      const mapLookup = new Map<string, ArticuloReglamentoDTO>();
      for (const art of this.articulosDisponibles || []) {
        if (art.cita_completa) mapLookup.set(art.cita_completa, art);
        if (art.cita_corta) mapLookup.set(art.cita_corta, art);
      }
      this._articulosLookupMap = mapLookup;
    }
    return this._articulosLookupMap;
  }

  private detectarDocumentoReglamento(texto: string): 'Estatuto' | 'Reglamento Interno' | 'Normativa' {
    const lower = (texto || '').toLowerCase();
    if (lower.includes('estatuto')) return 'Estatuto';
    if (lower.includes('reglamento interno')) return 'Reglamento Interno';
    return 'Normativa';
  }

  private asegurarCacheReglamentosResolucion(): void {
    const list = this.reglamentosSeleccionadosResolucion || [];
    const key = list.join('\u0000');
    if (
      this._reglamentosCitasCacheKey === key &&
      this._reglamentosCitasCacheArticulosRef === this.articulosDisponibles
    ) {
      return;
    }

    const set = new Set<string>(list);
    const lookup = this.asegurarArticulosLookup();
    const citas: ReglamentoCiteView[] = [];
    let countEstatuto = 0;
    let countReglamentoInterno = 0;

    for (const rawItem of list) {
      if (!rawItem) continue;
      const trimmed = rawItem.trim();
      const directMatch = lookup.get(trimmed);
      let cite: ReglamentoCiteView;
      if (directMatch) {
        const doc = this.detectarDocumentoReglamento(directMatch.titulo || trimmed);
        const artNum = directMatch.articulo !== undefined && directMatch.articulo !== null ? String(directMatch.articulo) : '-';
        const incVal = directMatch.inciso && directMatch.inciso.trim() !== '-' ? directMatch.inciso.trim() : '-';
        const artLabel = incVal !== '-' ? `Art. ${artNum} Inc. ${incVal}` : `Art. ${artNum}`;
        cite = {
          raw: trimmed,
          documento: doc,
          articulo: artNum,
          inciso: incVal,
          citaCorta: `${directMatch.titulo} · ${artLabel}`,
          cuerpo: (directMatch.cuerpo || directMatch.descripcion || '').trim() || trimmed
        };
      } else {
        cite = parseReglamentoCite(trimmed, this.articulosDisponibles);
      }
      citas.push(cite);
      if (cite.documento === 'Estatuto') {
        countEstatuto++;
      } else if (cite.documento === 'Reglamento Interno') {
        countReglamentoInterno++;
      }
    }

    this._reglamentosCitasCacheKey = key;
    this._reglamentosCitasCacheArticulosRef = this.articulosDisponibles;
    this._reglamentosCitasCache = citas;
    this._reglamentosSeleccionadosSet = set;
    this._countEstatutoResolucion = countEstatuto;
    this._countReglamentoInternoResolucion = countReglamentoInterno;
  }

  get reglamentosResolucionCitas(): ReglamentoCiteView[] {
    this.asegurarCacheReglamentosResolucion();
    return this._reglamentosCitasCache;
  }

  failedToLoadBoard = false;
  cargando = false;

  // Evaluación de justificaciones T02 dentro del detalle (S4-02)
  readonly maxFundamento = MAX_FUNDAMENTO_CAUSAL;
  involucradosJustificacion: InvolucradoJustificacion[] = [];
  involucradoSeleccionado: InvolucradoJustificacion | null = null;
  cargandoJustificaciones = false;
  borradorCausal: BorradorDecisionCausal = { decision: '', fundamento: '' };
  registrandoCausal = false;

  // Valoración de T03 dentro del detalle (S4-03)
  antecedentesT03: AntecedenteT03DTO[] = [];
  registrandoValoracion = false;
  private busquedasAntecedente = new Subscription();
  private busquedasEnCurso = 0;

  // Tribunal de la causa (S4-04): inhibición de involucrados y suplencia automática (Art. 95)
  composicion: ComposicionTribunalDTO | null = null;
  cargandoComposicion = false;
  private composicionExpedienteId: string | null = null;

  // Modal de Exclusión Fundada (SCRUM-102)
  mostrarModalExclusion = false;
  involucradoAExcluir: InvolucradoJustificacion | null = null;
  motivoExclusion = '';
  excluyendoInvolucrado = false;
  errorExclusion = '';

  // Modal de Enmienda Trazable (SCRUM-103)
  mostrarModalEnmienda = false;
  motivoEnmienda = '';
  considerandosEnmienda = '';
  puntajeEnmiendaInput: number | null = null;
  puntajesEnmiendaPorSocio: { [socioId: number]: string } = {};
  enmendandoResolucion = false;
  errorEnmienda = '';

  get involucradosActivosEnmienda(): InvolucradoJustificacion[] {
    return (this.involucradosJustificacion || []).filter(f => !f.esta_excluido);
  }

  // Evaluación y ratificación de puntaje en descargo individual (Modal 6)
  readonly escalaPuntajes = ESCALA_PUNTAJES;
  opcionPuntajeFinal: string = '0.0';
  puntajeFinalInput: number | null = null;
  fundamentoPuntajeInput = '';
  guardandoDescargo = false;

  // Expedientes Referenciados / Antecedentes (Resolución y Descargo)
  expedientesSeleccionadosResolucion: AntecedenteT03DTO[] = [];
  modalExpedientesResolucionAbierto = false;
  modalExpedientesDescargoAbierto = false;
  catalogoExpedientesModal: AntecedenteT03DTO[] = [];
  cargandoCatalogoExpedientes = false;
  catalogoExpedientesCargado = false;
  numeroAntecedenteInput = '';

  // Apelación y adecuación del T01 (PB-02)
  readonly minMotivosAdecuacion = MIN_MOTIVOS_ADECUACION;
  historialT01: HistorialT01DTO | null = null;
  cargandoT01 = false;
  adecuando = false;
  borradorAdecuacion: BorradorAdecuacion = { puntos: null, socios: [], motivos: '', reabrirPlazo: false };
  busquedaSocioAdecuacion = '';
  candidatosAdecuacion: SocioListItemDTO[] = [];
  private busquedaSocio$ = new Subject<string>();

  private subs: Subscription[] = [];

  clasificacionesCatalogo: ClasificacionExpedienteItem[] = [];
  clasificacionBorrador = 'GENERAL';
  guardandoClasificacion = false;

  constructor(
    public dataService: TribunalDataService,
    private auth: AuthService,
    private notifications: NotificationService,
    private expedienteApi: ExpedienteApiService,
    private socioApi: SocioApiService,
    private router: Router,
    private scrollLock: ModalScrollLockService,
    private parametrosVigentes: ParametrosVigentesService,
    private cdr: ChangeDetectorRef
  ) {}

  get buscandoAntecedente(): boolean {
    return this.busquedasEnCurso > 0;
  }

  get esMiembroTD(): boolean {
    return this.auth.tieneRol('TD');
  }

  get puedeVotarOFirmar(): boolean {
    return this.auth.tieneRol('TD');
  }

  get puedeAbrirJustificaciones(): boolean {
    return this.puedeVotarOFirmar && this.expedienteSeleccionado?.estado === 'creado';
  }

  get puedeConsultarJustificaciones(): boolean {
    const estado = this.expedienteSeleccionado?.estado;
    return !!estado && ESTADOS_CONSULTA_CAUSAL.includes(estado) && this.auth.tieneRol('TD', 'CD');
  }

  get puedeEvaluarJustificaciones(): boolean {
    const estado = this.expedienteSeleccionado?.estado;
    return !!estado && ESTADOS_DECISION_CAUSAL.includes(estado) && this.auth.tieneRol('TD');
  }

  get puedeGenerarResolucion(): boolean {
    if (!this.puedeResolverExpedienteSeleccionado || !this.expedienteSeleccionado) return false;
    const enRevision =
      this.expedienteSeleccionado.estado === 'revision_resolucion' ||
      this.expedienteSeleccionado.estado === 'espera_resolucion';
    if (!enRevision || this.cargandoJustificaciones) return false;
    return this.todosLosDescargosVistos;
  }

  get todosLosDescargosVistos(): boolean {
    const activos = (this.involucradosJustificacion || []).filter(fila => !fila.esta_excluido);
    if (activos.length === 0) {
      return false;
    }
    return activos.every(
      fila => !fila.descargo || this.getEstadoDescargo(fila) === 'Leído'
    );
  }

  get puedeFirmarResolucion(): boolean {
    if (!this.puedeResolverExpedienteSeleccionado || !this.expedienteSeleccionado) return false;
    const est = this.expedienteSeleccionado.estado;
    const firmas = this.expedienteSeleccionado.firmas?.juecesFirmantes || [];
    return (est === 'pendiente_firma' || (est === 'pendiente_correos' && firmas.length < 3)) && firmas.length < 3;
  }

  get puedeVerResolucion(): boolean {
    const estado = this.expedienteSeleccionado?.estado;
    return estado === 'emitido' || estado === 'pendiente_correos' || estado === 'pendiente_firma';
  }

  get puedeEnmendarResolucion(): boolean {
    if (!this.puedeResolverExpedienteSeleccionado || !this.expedienteSeleccionado) return false;
    if (this.usuarioInvolucrado) return false;
    return this.expedienteSeleccionado.estado === 'emitido' && this.esMiembroTD;
  }

  get mostrarConsiderandosEnDetalle(): boolean {
    const est = this.expedienteSeleccionado?.estado;
    const tieneTexto = !!this.expedienteSeleccionado?.considerandos?.trim();
    return (
      (est === 'pendiente_firma' || est === 'pendiente_correos' || est === 'emitido') &&
      tieneTexto
    );
  }

  ngOnInit(): void {
    this.cargarClasificaciones();
    const sub = this.dataService.expedientes$
      .pipe(takeUntil(this.destroy$))
      .subscribe(list => {
        this.expedientes = list;
      });
    this.subs.push(sub);

    this.subs.push(this.busquedaSocio$.pipe(
      takeUntil(this.destroy$),
      debounceTime(300),
      distinctUntilChanged(),
      switchMap(termino => {
        const query = typeof termino === 'string' ? termino.trim() : '';
        return query.length < 3
          ? of([] as SocioListItemDTO[])
          : this.socioApi.searchSocios(query).pipe(
            map(respuesta => respuesta.results || []),
            catchError(() => of([] as SocioListItemDTO[]))
          );
      })
    ).subscribe(socios => {
      const actuales = new Set(this.borradorAdecuacion.socios.map(s => s.id));
      this.candidatosAdecuacion = socios.filter(s => !actuales.has(s.id));
      this.cdr?.markForCheck();
    }));

    this.cargarDatosTablero();
    this.cargarReglamentosDisponibles();
  }

  cargarReglamentosDisponibles(): void {
    this.expedienteService.listarReglamentos().pipe(takeUntil(this.destroy$)).subscribe({
      next: res => {
        this.reglamentosDisponibles = res?.reglamentos || [];
        this.articulosDisponibles = (res as any)?.articulos || [];
        this.actualizarCatalogoItemsModal();
        this.cdr?.markForCheck();
      },
      error: err => {
        console.warn('No se pudieron cargar los reglamentos vigentes', err);
        this.cdr?.markForCheck();
      }
    });
  }

  actualizarCatalogoItemsModal(): void {
    if (
      this.catalogoItemsModal.length > 0 &&
      this._catalogoFuenteArticulosRef === this.articulosDisponibles &&
      this._catalogoFuenteReglamentosRef === this.reglamentosDisponibles
    ) {
      return;
    }

    this._catalogoFuenteArticulosRef = this.articulosDisponibles;
    this._catalogoFuenteReglamentosRef = this.reglamentosDisponibles;
    this._articulosModalFiltradosCache = null;

    if (this.articulosDisponibles && this.articulosDisponibles.length > 0) {
      this.catalogoItemsModal = this.articulosDisponibles.map(art => {
        const raw = art.cita_completa || (art.cuerpo ? `${art.cita_corta}: ${art.cuerpo}` : art.cita_corta);
        const documento = this.detectarDocumentoReglamento(art.titulo || raw);
        const artNum = art.articulo !== undefined && art.articulo !== null ? String(art.articulo) : '';
        const incVal = art.inciso && art.inciso.trim() !== '-' ? art.inciso.trim() : '';
        const artLabel = incVal ? `Art. ${artNum} Inc. ${incVal}` : `Art. ${artNum}`;
        const citaCorta = art.titulo ? `${art.titulo} · ${artLabel}` : (art.cita_corta || raw);
        const seccion = String(art.seccion ?? '');
        const cuerpo = (art.cuerpo || art.descripcion || '').trim();
        return {
          raw,
          citaCorta,
          documento,
          articulo: artNum,
          inciso: incVal,
          seccion,
          cuerpo,
          searchIndex: `${raw} ${citaCorta} ${cuerpo} ${seccion} art. ${artNum}`.toLowerCase()
        };
      });
      return;
    }
    this.catalogoItemsModal = (this.reglamentosDisponibles || []).map(raw => {
      const parsed = parseReglamentoCite(raw);
      return {
        raw,
        citaCorta: parsed.citaCorta,
        documento: parsed.documento,
        articulo: '',
        inciso: '',
        seccion: '',
        cuerpo: parsed.cuerpo,
        searchIndex: `${raw} ${parsed.citaCorta} ${parsed.cuerpo}`.toLowerCase()
      };
    });
  }

  get articulosModalResolucionFiltrados(): CatalogoReglamentoItem[] {
    const busqueda = (this.busquedaCatalogoResolucion || '').trim().toLowerCase();
    if (
      this._articulosModalFiltradosCache !== null &&
      this._articulosModalFiltroCatalogoRef === this.catalogoItemsModal &&
      this._articulosModalFiltroDoc === this.filtroDocumentoResolucionModal &&
      this._articulosModalFiltroQuery === busqueda
    ) {
      return this._articulosModalFiltradosCache;
    }

    const filtrados = this.catalogoItemsModal.filter(item => {
      if (this.filtroDocumentoResolucionModal !== 'TODOS' && item.documento !== this.filtroDocumentoResolucionModal) {
        return false;
      }
      if (!busqueda) {
        return true;
      }
      if (item.searchIndex) {
        return item.searchIndex.includes(busqueda);
      }
      return (
        item.raw.toLowerCase().includes(busqueda) ||
        item.citaCorta.toLowerCase().includes(busqueda) ||
        item.cuerpo.toLowerCase().includes(busqueda) ||
        item.seccion.toLowerCase().includes(busqueda) ||
        (`art. ${item.articulo}`).toLowerCase().includes(busqueda)
      );
    });

    this._articulosModalFiltroCatalogoRef = this.catalogoItemsModal;
    this._articulosModalFiltroDoc = this.filtroDocumentoResolucionModal;
    this._articulosModalFiltroQuery = busqueda;
    this._articulosModalFiltradosCache = filtrados;
    return filtrados;
  }

  abrirModalCatalogoResolucion(): void {
    this.busquedaCatalogoResolucion = '';
    this.filtroDocumentoResolucionModal = 'TODOS';
    this.actualizarCatalogoItemsModal();
    this.modalCatalogoResolucionAbierto = true;
    this.cdr?.markForCheck();
  }

  cerrarModalCatalogoResolucion(): void {
    this.modalCatalogoResolucionAbierto = false;
    this.cdr?.markForCheck();
  }

  onReglamentosResolucionChange(reglamentos: string[]): void {
    this.reglamentosSeleccionadosResolucion = [...(reglamentos || [])];
    this.vistosTexto = this.construirVistosPorDefecto();
    this.cdr?.markForCheck();
  }

  setFiltroDocumentoResolucionModal(doc: 'TODOS' | 'Estatuto' | 'Reglamento Interno'): void {
    this.filtroDocumentoResolucionModal = doc;
  }

  esReglamentoResolucionSeleccionado(raw: string): boolean {
    this.asegurarCacheReglamentosResolucion();
    return this._reglamentosSeleccionadosSet.has(raw);
  }

  contarSeleccionadosPorDocumentoResolucion(doc: 'Estatuto' | 'Reglamento Interno'): number {
    this.asegurarCacheReglamentosResolucion();
    return doc === 'Estatuto' ? this._countEstatutoResolucion : this._countReglamentoInternoResolucion;
  }

  get reglamentosResolucionFiltrados(): string[] {
    const busqueda = (this.filtroReglamentosResolucion || '').trim().toLowerCase();
    if (!busqueda) {
      return this.reglamentosDisponibles;
    }
    return this.reglamentosDisponibles.filter(reg =>
      reg.toLowerCase().includes(busqueda) || this.reglamentosSeleccionadosResolucion.includes(reg)
    );
  }

  toggleReglamentoResolucion(reg: string): void {
    const idx = this.reglamentosSeleccionadosResolucion.indexOf(reg);
    if (idx >= 0) {
      this.reglamentosSeleccionadosResolucion.splice(idx, 1);
    } else {
      this.reglamentosSeleccionadosResolucion.push(reg);
    }
    this.vistosTexto = this.construirVistosPorDefecto();
  }

  agregarReglamentoResolucion(reg: string): void {
    if (!reg) return;
    if (!this.reglamentosSeleccionadosResolucion.includes(reg)) {
      this.reglamentosSeleccionadosResolucion.push(reg);
      this.vistosTexto = this.construirVistosPorDefecto();
    }
  }

  quitarReglamentoResolucion(reg: string): void {
    this.reglamentosSeleccionadosResolucion = this.reglamentosSeleccionadosResolucion.filter(r => r !== reg);
    this.vistosTexto = this.construirVistosPorDefecto();
  }

  removerReglamentoResolucion(reg: string): void {
    this.quitarReglamentoResolucion(reg);
  }

  limpiarReglamentosResolucion(): void {
    this.reglamentosSeleccionadosResolucion = [];
    this.vistosTexto = this.construirVistosPorDefecto();
  }

  onModalCatalogoKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault();
      this.cerrarModalCatalogoResolucion();
    }
  }

  obtenerNumeroResolucionPreview(): string {
    return this.expedienteSeleccionado?.numero ? this.formatCaseNumber(this.expedienteSeleccionado.numero) : 'EXP-___/____';
  }

  construirVistosPorDefecto(): string {
    const num = this.expedienteSeleccionado ? this.formatCaseNumber(this.expedienteSeleccionado.numero) : 'S/N';
    const titulo = this.expedienteSeleccionado?.titulo || this.expedienteSeleccionado?.motivo || 'Expediente Disciplinario';
    const fecha = this.expedienteSeleccionado?.fechaCreacion ? new Date(this.expedienteSeleccionado.fechaCreacion).toLocaleDateString('es-AR') : 'reciente';
    const solicitante = this.expedienteSeleccionado ? this.formatSolicitante(this.expedienteSeleccionado) : 'Comisión Directiva';

    let lineasReglamentos = '';
    if (this.reglamentosSeleccionadosResolucion.length > 0) {
      lineasReglamentos = this.reglamentosSeleccionadosResolucion
        .map((r, i) => `   ${i + 1}. ${r}`)
        .join('\n');
    } else {
      lineasReglamentos = '   1. Reglamento Procesal Disciplinario 2026.';
    }

    return `VISTO:\n1. Las actuaciones obrantes en el Expediente ${num}, caratulado "${titulo}", promovido por ${solicitante} con fecha ${fecha}.\n2. Lo normado y garantizado en los siguientes artículos e instrumentos reglamentarios:\n${lineasReglamentos}\n3. Las constancias documentales, descargos tipificados y elementos probatorios aportados al expediente.`;
  }

  construirConsiderandosPorDefecto(exp?: Expediente | null): string {
    return '';
  }

  construirSeResuelvePorDefecto(exp: Expediente): string {
    const filas = this.involucradosJustificacion || [];
    let detalleInvolucrados = '';
    if (filas.length > 0) {
      detalleInvolucrados = filas.map(f => {
        const nombre = this.getNombreCompletoInvolucrado(f);
        const numeroSocio = f.numero_socio ?? 'S/D';
        const grupo = f.grupo ? ` (G${this.formatGrupoInvolucrado(f.grupo)})` : '';
        const puntaje = this.getPuntajeFinalInvolucradoDisplay(f);
        return `   - Socio N° ${numeroSocio} — ${nombre}${grupo}: ${puntaje}`;
      }).join('\n');
    } else {
      const socio = exp.socio || 'Socio';
      const numeroSocio = exp.numero_socio ?? 'S/D';
      detalleInvolucrados = `   - Socio N° ${numeroSocio} — ${socio}: ${this.getPuntajeSolicitadoDisplay(exp)}`;
    }

    return `SE RESUELVE:\nARTÍCULO 1°.- APLICAR la resolución disciplinaria correspondiente a los socios involucrados en los presentes actuados:\n${detalleInvolucrados}\n\nARTÍCULO 2°.- NOTIFICAR fehacientemente a los interesados y comunicar lo resuelto a la Comisión Directiva para su efectivo registro en el cómputo institucional de puntos.\n\nARTÍCULO 3°.- REGÍSTRESE, cúmplase con las firmas digitales colegiadas de los representantes de los años sociales y archívese en Secretaría del Tribunal de Disciplina.`;
  }

  construirFechaResolucionTexto(): string {
    const hoy = new Date();
    const meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
    const dia = hoy.getDate();
    const mes = meses[hoy.getMonth()];
    const anio = hoy.getFullYear();
    const hora = String(hoy.getHours()).padStart(2, '0');
    const min = String(hoy.getMinutes()).padStart(2, '0');
    return `Córdoba, ${dia} de ${mes} de ${anio}, ${hora}:${min} hs`;
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.activeTimers.forEach(id => window.clearTimeout(id));
    this.activeTimers.clear();
    this.activeObjectUrls.forEach(url => URL.revokeObjectURL(url));
    this.activeObjectUrls.clear();
    this.scrollLock.reset();
    this.subs.forEach(s => s.unsubscribe());
    this.busquedasAntecedente.unsubscribe();
  }

  toggleColapsar(estado: string, event?: Event): void {
    if (event) {
      event.stopPropagation();
    }
    this.columnasColapsadas[estado] = !this.columnasColapsadas[estado];
    this.cdr?.markForCheck();
  }

  isColumnaColapsada(estado: string): boolean {
    return !!this.columnasColapsadas[estado];
  }

  private getCurrentFiltersKey(): string {
    return JSON.stringify({
      socio: this.filtroSocio.trim(),
      estado: this.filtroEstado.trim(),
      urgencia: this.filtroUrgencia.trim(),
      desde: this.filtroFechaDesde || '',
      hasta: this.filtroFechaHasta || '',
    });
  }

  private getDbStatesForUiColumn(uiEstado: EstadoExpediente): EstadoExpediente[] {
    if (uiEstado === 'revision_resolucion') {
      return ['revision_resolucion', 'espera_resolucion'];
    }
    if (uiEstado === 'pendiente_firma' || uiEstado === 'pendiente_correos') {
      return ['pendiente_correos'];
    }
    return [uiEstado];
  }

  private aplicarMetadatosTablero(boardRes?: BoardResponseDTO | null): void {
    this.columnServerState = {};
    this.visibleLimitPorColumna = {};
    this._expedientesVisiblesPorEstadoCache = null;
    this.cargandoMasPorColumna = {};
    this.columnaScrolledBottom = {};
    this.boardFiltersKey = this.getCurrentFiltersKey();

    if (!boardRes || !Array.isArray(boardRes.columns)) {
      return;
    }
    for (const col of boardRes.columns) {
      const initialCases = Array.isArray(col.cases) ? col.cases.length : 0;
      const hasMore = Boolean(col.has_more);
      const totalCount = typeof col.total_count === 'number' ? col.total_count : initialCases;
      const pageSize = initialCases > 0 && hasMore
        ? Math.min(initialCases, 50)
        : this.PREVIEW_COLUMN_SIZE;
      const nextPage = initialCases > 0 && hasMore ? 2 : 1;
      this.columnServerState[col.key] = {
        totalCount,
        hasMore,
        nextPage,
        pageSize,
      };
    }
  }

  getColumnVisibleLimit(estado: EstadoExpediente): number {
    return this.visibleLimitPorColumna[estado] ?? this.PREVIEW_COLUMN_SIZE;
  }

  getExpedientesVisiblesPorEstado(estado: EstadoExpediente): Expediente[] {
    if (!this._expedientesVisiblesPorEstadoCache) {
      this._expedientesVisiblesPorEstadoCache = {};
    }
    if (!this._expedientesVisiblesPorEstadoCache[estado]) {
      this._expedientesVisiblesPorEstadoCache[estado] = this.getExpedientesPorEstado(estado).slice(
        0,
        this.getColumnVisibleLimit(estado)
      );
    }
    return this._expedientesVisiblesPorEstadoCache[estado];
  }

  getTotalColumnCount(estado: EstadoExpediente): number {
    const loaded = this.getExpedientesPorEstado(estado).length;
    if (this.boardFiltersKey !== this.getCurrentFiltersKey()) {
      return loaded;
    }
    if (estado === 'revision_resolucion') {
      const rev = this.columnServerState['revision_resolucion'];
      const esp = this.columnServerState['espera_resolucion'];
      if (rev || esp) {
        return Math.max((rev?.totalCount ?? 0) + (esp?.totalCount ?? 0), loaded);
      }
      return loaded;
    }
    if (estado === 'pendiente_firma') {
      const explicitFirma = this.columnServerState['pendiente_firma'];
      return explicitFirma ? Math.max(explicitFirma.totalCount, loaded) : loaded;
    }
    if (estado === 'pendiente_correos') {
      const correos = this.columnServerState['pendiente_correos'];
      if (!correos || !correos.hasMore) {
        return loaded;
      }
      const firmaLoaded = this.getExpedientesPorEstado('pendiente_firma').length;
      return Math.max(correos.totalCount - firmaLoaded, loaded);
    }
    const meta = this.columnServerState[estado];
    return meta ? Math.max(meta.totalCount, loaded) : loaded;
  }

  tieneMasEnColumna(estado: EstadoExpediente): boolean {
    const loaded = this.getExpedientesPorEstado(estado).length;
    if (loaded > this.getColumnVisibleLimit(estado)) {
      return true;
    }
    if (this.boardFiltersKey !== this.getCurrentFiltersKey()) {
      return false;
    }
    return this.getDbStatesForUiColumn(estado).some(
      dbEstado => Boolean(this.columnServerState[dbEstado]?.hasMore)
    );
  }

  estaCargandoMas(estado: EstadoExpediente): boolean {
    return Boolean(this.cargandoMasPorColumna[estado]);
  }

  onColumnaScroll(estado: EstadoExpediente, event: Event): void {
    const el = event?.target as HTMLElement | null;
    if (!el) return;
    const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 24;
    if (this.columnaScrolledBottom[estado] !== atBottom) {
      this.columnaScrolledBottom[estado] = atBottom;
      this.cdr?.markForCheck();
    }
  }

  onColumnaWheel(event: WheelEvent): void {
    const el = event.currentTarget as HTMLElement | null;
    if (!el) return;
    const canScroll = el.scrollHeight > el.clientHeight;
    if (!canScroll) return;
    const scrollingDown = event.deltaY > 0 && el.scrollTop + el.clientHeight < el.scrollHeight - 1;
    const scrollingUp = event.deltaY < 0 && el.scrollTop > 0;
    if (scrollingDown || scrollingUp) {
      event.stopPropagation();
    }
  }

  mostrarMasEnColumna(estado: EstadoExpediente): void {
    if (this.cargandoMasPorColumna[estado]) return;
    const loaded = this.getExpedientesPorEstado(estado);
    const currentLimit = this.getColumnVisibleLimit(estado);

    if (loaded.length > currentLimit) {
      this.visibleLimitPorColumna[estado] = currentLimit + this.PREVIEW_COLUMN_SIZE;
      if (this._expedientesVisiblesPorEstadoCache) {
        delete this._expedientesVisiblesPorEstadoCache[estado];
      }
      this.cdr?.markForCheck();
      return;
    }

    const targetDbState = this.getDbStatesForUiColumn(estado).find(
      dbEstado => Boolean(this.columnServerState[dbEstado]?.hasMore)
    );
    if (!targetDbState) return;

    const serverMeta = this.columnServerState[targetDbState];
    this.cargandoMasPorColumna[estado] = true;
    this.cdr?.markForCheck();

    this.dataService
      .listarExpedientes({
        estado: targetDbState,
        page: serverMeta.nextPage,
        page_size: serverMeta.pageSize,
        ordering: '-created_at',
        search: this.filtroSocio.trim() || undefined,
        urgencia: this.filtroUrgencia.trim() || undefined,
        fecha_desde: this.filtroFechaDesde || undefined,
        fecha_hasta: this.filtroFechaHasta || undefined,
      })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (res) => {
          const nuevos = Array.isArray(res?.results) ? res.results : [];
          const porId = new Map<string, Expediente>();
          for (const item of this.expedientes) {
            porId.set(String(item.id), item);
          }
          for (const item of nuevos) {
            porId.set(String(item.id), item);
          }
          this.expedientes = Array.from(porId.values());

          serverMeta.hasMore =
            Boolean(res?.next) ||
            (typeof res?.current_page === 'number' &&
              typeof res?.total_pages === 'number' &&
              res.current_page < res.total_pages);
          serverMeta.nextPage += 1;

          const totalCargadosAhora = this.getExpedientesPorEstado(estado).length;
          this.visibleLimitPorColumna[estado] = Math.max(
            currentLimit + this.PREVIEW_COLUMN_SIZE,
            totalCargadosAhora
          );
          if (this._expedientesVisiblesPorEstadoCache) {
            delete this._expedientesVisiblesPorEstadoCache[estado];
          }
          this.cargandoMasPorColumna[estado] = false;
          this.cdr?.markForCheck();
        },
        error: () => {
          this.cargandoMasPorColumna[estado] = false;
          this.notifications.error('No se pudieron cargar más expedientes de esta etapa.');
          this.cdr?.markForCheck();
        },
      });
  }

  // Columnas visibles del tablero Kanban según filtro
  get columnasKanbanVisibles(): { estado: EstadoExpediente; titulo: string; icon: string; transitoria?: boolean }[] {
    if (this.filtroEstado.trim()) {
      const estadoFiltro = this.filtroEstado.trim();
      // Si el filtro es revision_resolucion o espera_resolucion, apuntar a revision_resolucion
      const estadoBuscado = (estadoFiltro === 'espera_resolucion') ? 'revision_resolucion' : estadoFiltro;
      return this.columnasKanban.filter(col => col.estado === estadoBuscado);
    }

    return this.columnasKanban;
  }

  cargarDatosTablero(): void {
    this.cargando = true;
    this.failedToLoadBoard = false;
    const filtros: any = {};
    if (this.filtroSocio.trim()) filtros.socio = this.filtroSocio.trim();
    if (this.filtroEstado.trim()) filtros.estado = this.filtroEstado.trim();
    if (this.filtroUrgencia.trim()) filtros.urgencia = this.filtroUrgencia.trim();
    if (this.filtroFechaDesde) filtros.fecha_desde = this.filtroFechaDesde;
    if (this.filtroFechaHasta) filtros.fecha_hasta = this.filtroFechaHasta;

    this.dataService.obtenerTablero(filtros).pipe(takeUntil(this.destroy$)).subscribe({
      next: (boardRes) => {
        this.aplicarMetadatosTablero(boardRes);
        this.cargando = false;
        this.cdr?.markForCheck();
      },
      error: () => {
        // En caso de error o backend no disponible, se mantiene la colección local
        this.cargando = false;
        this.failedToLoadBoard = true;
        this.notifications.error('No se pudo cargar el tablero. Intentá nuevamente.');
        this.cdr?.markForCheck();
      }
    });
  }

  refrescarVistaActual(): void {
    if (this.vistaActual === 'tabla') {
      this.cargarTablaPaginada();
    } else {
      this.cargarDatosTablero();
    }
  }

  limpiarFiltros(): void {
    this.filtroSocio = '';
    this.filtroEstado = '';
    this.filtroUrgencia = '';
    this.filtroFechaDesde = '';
    this.filtroFechaHasta = '';
    this.tablaPage = 1;
    this.refrescarVistaActual();
  }

  cambiarVista(vista: 'kanban' | 'tabla'): void {
    this.vistaActual = vista;
    if (vista === 'tabla') {
      this.tablaPage = 1;
      this.cargarTablaPaginada();
    } else {
      this.cargarDatosTablero();
    }
    this.cdr?.markForCheck();
  }

  aplicarFiltros(): void {
    this.tablaPage = 1;
    this.refrescarVistaActual();
  }

  private buildServerOrdering(): string {
    const campoMap: Record<string, string> = {
      numero: 'numero',
      titulo: 'titulo',
      creador: 'created_at',
      cantidadSocios: 'created_at',
      fechaCreacion: 'created_at',
      puntos: 'puntos',
      urgencia: 'urgencia',
      estado: 'estado',
    };
    const campo = campoMap[this.columnaOrden] || 'created_at';
    return this.ordenAscendente ? campo : `-${campo}`;
  }

  cargarTablaPaginada(): void {
    this.cargando = true;
    this.cdr?.markForCheck();
    this.dataService
      .listarExpedientes({
        page: this.tablaPage,
        page_size: this.tablaPageSize,
        ordering: this.buildServerOrdering(),
        search: this.filtroSocio.trim() || undefined,
        estado: this.filtroEstado.trim() || undefined,
        urgencia: this.filtroUrgencia.trim() || undefined,
        fecha_desde: this.filtroFechaDesde || undefined,
        fecha_hasta: this.filtroFechaHasta || undefined,
      })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (res) => {
          this.tablaExpedientes = res?.results || [];
          this.tablaTotalRegistros =
            typeof res?.count === 'number' ? res.count : this.tablaExpedientes.length;
          this.usandoPaginacionTabla = true;
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: () => {
          this.usandoPaginacionTabla = false;
          this.cargando = false;
          this.cdr?.markForCheck();
        },
      });
  }

  onTablaPageChange(event: PageEvent): void {
    const sizeChanged = event.pageSize !== this.tablaPageSize;
    this.tablaPageSize = event.pageSize;
    this.tablaPage = sizeChanged ? 1 : event.pageIndex + 1;
    if (
      this.usandoPaginacionTabla ||
      sizeChanged ||
      this.expedientesFiltrados.length > this.tablaPageSize
    ) {
      this.cargarTablaPaginada();
    }
    this.cdr?.markForCheck();
  }

  get expedientesTablaPaginados(): Expediente[] {
    if (this.usandoPaginacionTabla) {
      return this.tablaExpedientes;
    }
    const lista = this.expedientesFiltrados;
    if (lista.length <= this.tablaPageSize && this.tablaPage === 1) {
      return lista;
    }
    const inicio = (this.tablaPage - 1) * this.tablaPageSize;
    return lista.slice(inicio, inicio + this.tablaPageSize);
  }

  get expedientesFiltrados(): Expediente[] {
    if (this._expedientesFiltradosCache) {
      return this._expedientesFiltradosCache;
    }
    let result = [...this.expedientes];

    // Filtro por socio/creador/título en memoria (fallback / reactivo)
    if (this.filtroSocio.trim()) {
      const q = this.filtroSocio.trim().toLowerCase();
      result = result.filter(e =>
        (e.socio && e.socio.toLowerCase().includes(q)) ||
        (e.numero_socio != null && String(e.numero_socio).includes(q)) ||
        (e.legajo && e.legajo.toLowerCase().includes(q)) ||
        (e.numero && e.numero.toLowerCase().includes(q)) ||
        (e.numero && this.formatCaseNumber(e.numero).toLowerCase().includes(q)) ||
        (e.creador && e.creador.toLowerCase().includes(q)) ||
        (e.titulo && e.titulo.toLowerCase().includes(q)) ||
        (e.motivo && e.motivo.toLowerCase().includes(q)) ||
        (e.sociosInvolucrados && e.sociosInvolucrados.some(s =>
          (s.nombre && s.nombre.toLowerCase().includes(q)) ||
          (s.numero_socio != null && String(s.numero_socio).includes(q)) ||
          (s.legajo && s.legajo.toLowerCase().includes(q))
        ))
      );
    }

    // Filtro por estado en memoria
    if (this.filtroEstado.trim()) {
      const est = this.filtroEstado.trim();
      if (est === 'revision_resolucion') {
        result = result.filter(e => e.estado === 'revision_resolucion' || e.estado === 'espera_resolucion');
      } else if (est === 'pendiente_firma') {
        result = result.filter(e => e.estado === 'pendiente_firma' || (e.estado === 'pendiente_correos' && (!e.firmas || !e.firmas.juecesFirmantes || e.firmas.juecesFirmantes.length < 3)));
      } else if (est === 'pendiente_correos') {
        result = result.filter(e => (e.estado === 'pendiente_correos' && (!!e.firmas && !!e.firmas.juecesFirmantes && e.firmas.juecesFirmantes.length >= 3)) || (e.estado as string) === 'pendiente_envio');
      } else {
        result = result.filter(e => e.estado === est);
      }
    }

    // Filtro por urgencia en memoria (S3-07)
    if (this.filtroUrgencia.trim()) {
      const urg = this.filtroUrgencia.trim();
      result = result.filter(e => (e.urgencia || 'normal') === urg);
    }

    // Filtro por rango de fechas (comparación YYYY-MM-DD ante timestamps ISO)
    if (this.filtroFechaDesde) {
      result = result.filter(e => !e.fechaCreacion || e.fechaCreacion.slice(0, 10) >= this.filtroFechaDesde);
    }
    if (this.filtroFechaHasta) {
      result = result.filter(e => !e.fechaCreacion || e.fechaCreacion.slice(0, 10) <= this.filtroFechaHasta);
    }

    result.sort((a, b) => {
      let valA: any;
      let valB: any;
      if (this.columnaOrden === 'titulo') {
        valA = a.titulo || a.motivo || '';
        valB = b.titulo || b.motivo || '';
      } else if (this.columnaOrden === 'cantidadSocios') {
        valA = this.getCantidadInvolucrados(a);
        valB = this.getCantidadInvolucrados(b);
      } else {
        valA = (a as any)[this.columnaOrden] ?? '';
        valB = (b as any)[this.columnaOrden] ?? '';
      }
      if (typeof valA === 'string') valA = valA.toLowerCase();
      if (typeof valB === 'string') valB = valB.toLowerCase();

      if (valA < valB) return this.ordenAscendente ? -1 : 1;
      if (valA > valB) return this.ordenAscendente ? 1 : -1;
      return 0;
    });

    this._expedientesFiltradosCache = result;
    return result;
  }

  getExpedientesPorEstado(estado: EstadoExpediente): Expediente[] {
    if (!this._expedientesPorEstadoCache) {
      this._expedientesPorEstadoCache = {};
    }
    if (this._expedientesPorEstadoCache[estado]) {
      return this._expedientesPorEstadoCache[estado];
    }
    let filtered: Expediente[];
    if (estado === 'revision_resolucion') {
      filtered = this.expedientesFiltrados.filter(e => e.estado === 'revision_resolucion' || e.estado === 'espera_resolucion');
    } else if (estado === 'pendiente_firma') {
      filtered = this.expedientesFiltrados.filter(e => e.estado === 'pendiente_firma' || (e.estado === 'pendiente_correos' && (!e.firmas || !e.firmas.juecesFirmantes || e.firmas.juecesFirmantes.length < 3)));
    } else if (estado === 'pendiente_correos') {
      filtered = this.expedientesFiltrados.filter(e => (e.estado === 'pendiente_correos' && (!!e.firmas && !!e.firmas.juecesFirmantes && e.firmas.juecesFirmantes.length >= 3)) || (e.estado as string) === 'pendiente_envio');
    } else {
      filtered = this.expedientesFiltrados.filter(e => e.estado === estado);
    }
    this._expedientesPorEstadoCache[estado] = filtered;
    return filtered;
  }

  cambiarOrden(col: string): void {
    if (this.columnaOrden === col) {
      this.ordenAscendente = !this.ordenAscendente;
    } else {
      this.columnaOrden = col;
      this.ordenAscendente = true;
    }
    this.tablaPage = 1;
    this.markExpedientesDirty();
    if (this.vistaActual === 'tabla' && this.usandoPaginacionTabla) {
      this.cargarTablaPaginada();
    }
  }

  getIconoOrden(col: string): string {
    if (this.columnaOrden !== col) return 'swap_vert';
    return this.ordenAscendente ? 'arrow_upward' : 'arrow_downward';
  }

  getAriaSort(col: string): 'ascending' | 'descending' | 'none' {
    if (this.columnaOrden !== col) return 'none';
    return this.ordenAscendente ? 'ascending' : 'descending';
  }

  onSortKeyDown(event: KeyboardEvent, col: string): void {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      this.cambiarOrden(col);
    }
  }

  transicionandoEstado = false;
  considerandosInvalido = false;

  // Transición accesible mediante botón con teclado (CA3 y CA4)
  transicionarEstado(exp: Expediente, nuevoEstado: EstadoExpediente, event?: Event): void {
    if (event) {
      event.stopPropagation();
    }
    if (this.transicionandoEstado) {
      return;
    }
    this.transicionandoEstado = true;
    this.cdr?.markForCheck();
    const labelDestino = this.getEstadoLabel(nuevoEstado);
    this.dataService.transicionarExpediente(exp.id, nuevoEstado).pipe(takeUntil(this.destroy$)).subscribe({
      next: (res) => {
        this.transicionandoEstado = false;
        const estadoFinal = (res?.estado as EstadoExpediente | undefined) || nuevoEstado;
        if (estadoFinal !== nuevoEstado) {
          this.notifications.warning(
            `No se pudo completar la transición del expediente ${exp.numero}; permanece en "${this.getEstadoLabel(estadoFinal)}".`
          );
        } else if (nuevoEstado === 'justificando' && res?.outbox_status) {
          // SCRUM-138 A-08: the toast reports the real delivery state of the opening email.
          const numero = this.formatCaseNumber(exp.numero);
          if (res.outbox_status === 'SENT') {
            this.notifications.success(
              `Expediente ${numero} en Justificando: se notificó la apertura al socio por correo.`
            );
          } else if (res.outbox_status === 'FAILED') {
            this.notifications.error(
              `Expediente ${numero} en Justificando, pero no se pudo enviar el correo de `
              + 'apertura. Revisá la dirección de correo del socio y reenviá la notificación.'
            );
          } else {
            this.notifications.warning(
              `Expediente ${numero} en Justificando, pero el correo de apertura quedó `
              + 'pendiente de envío. El sistema lo reintentará automáticamente.'
            );
          }
        } else {
          this.mostrarNotificacion(`Expediente ${exp.numero} transicionado a "${labelDestino}".`);
        }
        if (this.modalDetalleAbierto && this.expedienteSeleccionado?.id === exp.id) {
          this.cerrarModales();
        }
        this.refrescarVistaActual();
        this.cdr?.markForCheck();
      },
      error: (err) => {
        this.transicionandoEstado = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo realizar la transición.'));
        this.cdr?.markForCheck();
      }
    });
  }

  // Navegación por teclado accesible con flechas (WCAG 2.2 AA)
  onTableKeyDown(event: KeyboardEvent, exp: Expediente): void {
    if (!event) return;

    if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
      event.preventDefault();
      this.abrirDetalle(exp);
      return;
    }

    if (event.key === 'ArrowDown' || event.key === 'Down') {
      event.preventDefault();
      const currentTr = (event.target as HTMLElement)?.closest('tr');
      const nextTr = currentTr?.nextElementSibling as HTMLElement | null;
      if (nextTr && typeof nextTr.focus === 'function') {
        nextTr.focus();
      }
      return;
    }

    if (event.key === 'ArrowUp' || event.key === 'Up') {
      event.preventDefault();
      const currentTr = (event.target as HTMLElement)?.closest('tr');
      const prevTr = currentTr?.previousElementSibling as HTMLElement | null;
      if (prevTr && typeof prevTr.focus === 'function') {
        prevTr.focus();
      }
      return;
    }
  }

  onKanbanCardKeyDown(event: KeyboardEvent, exp: Expediente): void {
    if (!event) return;

    if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
      // Si el foco está en un botón interno de la tarjeta, dejamos que actúe el botón
      if ((event.target as HTMLElement)?.tagName === 'BUTTON') {
        return;
      }
      event.preventDefault();
      this.abrirDetalle(exp);
      return;
    }

    const currentCard = (event.target as HTMLElement)?.closest('.kanban-card-mat') as HTMLElement | null;
    if (!currentCard) return;

    if (event.key === 'ArrowDown' || event.key === 'Down') {
      event.preventDefault();
      let nextCard = currentCard.nextElementSibling as HTMLElement | null;
      while (nextCard && !nextCard.classList.contains('kanban-card-mat')) {
        nextCard = nextCard.nextElementSibling as HTMLElement | null;
      }
      if (nextCard && typeof nextCard.focus === 'function') {
        nextCard.focus();
      }
      return;
    }

    if (event.key === 'ArrowUp' || event.key === 'Up') {
      event.preventDefault();
      let prevCard = currentCard.previousElementSibling as HTMLElement | null;
      while (prevCard && !prevCard.classList.contains('kanban-card-mat')) {
        prevCard = prevCard.previousElementSibling as HTMLElement | null;
      }
      if (prevCard && typeof prevCard.focus === 'function') {
        prevCard.focus();
      }
      return;
    }

    if (event.key === 'ArrowRight' || event.key === 'Right') {
      event.preventDefault();
      const currentCol = currentCard.closest('.kanban-col-mat') as HTMLElement | null;
      let nextCol = currentCol?.nextElementSibling as HTMLElement | null;
      while (nextCol && !nextCol.classList.contains('kanban-col-mat')) {
        nextCol = nextCol.nextElementSibling as HTMLElement | null;
      }
      if (nextCol) {
        const firstCardInNextCol = nextCol.querySelector('.kanban-card-mat') as HTMLElement | null;
        if (firstCardInNextCol && typeof firstCardInNextCol.focus === 'function') {
          firstCardInNextCol.focus();
        }
      }
      return;
    }

    if (event.key === 'ArrowLeft' || event.key === 'Left') {
      event.preventDefault();
      const currentCol = currentCard.closest('.kanban-col-mat') as HTMLElement | null;
      let prevCol = currentCol?.previousElementSibling as HTMLElement | null;
      while (prevCol && !prevCol.classList.contains('kanban-col-mat')) {
        prevCol = prevCol.previousElementSibling as HTMLElement | null;
      }
      if (prevCol) {
        const firstCardInPrevCol = prevCol.querySelector('.kanban-card-mat') as HTMLElement | null;
        if (firstCardInPrevCol && typeof firstCardInPrevCol.focus === 'function') {
          firstCardInPrevCol.focus();
        }
      }
      return;
    }
  }

  abrirVisor(exp: any, event?: Event): void {
    if (event) {
      event.stopPropagation();
    }
    if (!exp?.id) return;
    this.router.navigate(['/gestionar-expedientes', exp.id, 'visor']);
  }

  abrirDetalle(exp: Expediente): void {
    this.expedienteSeleccionado = exp;
    this.clasificacionBorrador = exp.clasificacion || 'GENERAL';
    this.modalVotacionAbierto = false;
    this.modalFirmaAbierto = false;
    this.modalSociosAbierto = false;
    this.modalResolucionAbierto = false;
    this.modalDescargoAbierto = false;
    this.modalDetalleAbierto = true;
    this.scrollLock.lock();
    this.enfocarModalActivo();
    this.reglamentacionExpandida = false;
    this.reglamentoExpandidoModal = null;
    this.limpiarJustificaciones();
    this.limpiarT01();
    this.limpiarComposicion();

    if (exp.sociosInvolucrados && exp.sociosInvolucrados.length > 0) {
      this.involucradosJustificacion = exp.sociosInvolucrados.map(s => ({
        socioId: Number(s.id),
        numero_socio: s.numero_socio ?? null,
        legajo: s.legajo,
        grupo: s.grupo || '',
        nombre: s.nombre,
        apellido: '',
        descargo: null
      }));
    } else if (exp.socio) {
      this.involucradosJustificacion = [{
        socioId: 0,
        numero_socio: exp.numero_socio ?? null,
        legajo: exp.legajo || '',
        grupo: '',
        nombre: exp.socio,
        apellido: '',
        descargo: null
      }];
    }

    this.cargarJustificaciones(exp.id);

    if (this.puedeConsultarComposicion) {
      this.cargarComposicion(exp.id);
    }

    if (this.puedeConsultarT01) {
      this.cargarHistorialT01(exp.id);
    }
  }

  // --- Apelación y adecuación del T01 (PB-02, art. 14) ---

  get puedeConsultarT01(): boolean {
    return this.auth.tieneRol('TD', 'CD');
  }

  /** El debate y la adecuación (OP 30) ocurren en "Justificaciones en revisión". */
  get puedeAdecuarT01(): boolean {
    return !!this.historialT01?.es_t01
      && this.expedienteSeleccionado?.estado === 'revision_resolucion'
      && this.auth.tieneRol('TD');
  }

  cargarHistorialT01(expedienteId: number | string): void {
    this.cargandoT01 = true;
    this.cdr?.markForCheck();
    this.expedienteApi.obtenerHistorialT01(expedienteId).pipe(takeUntil(this.destroy$)).subscribe({
      next: historial => {
        this.cargandoT01 = false;
        this.aplicarHistorialT01(historial);
        this.cdr?.markForCheck();
      },
      error: err => {
        this.cargandoT01 = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo cargar el historial del T01.'));
        this.cdr?.markForCheck();
      }
    });
  }

  private aplicarHistorialT01(historial: HistorialT01DTO): void {
    this.historialT01 = historial;
    this.borradorAdecuacion = {
      puntos: Number(historial.puntos_vigentes),
      socios: [...(historial.involucrados || [])],
      motivos: '',
      reabrirPlazo: false
    };
    this.busquedaSocioAdecuacion = '';
    this.candidatosAdecuacion = [];
  }

  private limpiarT01(): void {
    this.historialT01 = null;
    this.cargandoT01 = false;
    this.adecuando = false;
    this.busquedaSocioAdecuacion = '';
    this.candidatosAdecuacion = [];
  }

  apelacionesDe(socioId: number): ApelacionT01DTO[] {
    return (this.historialT01?.apelaciones || []).filter(a => a.socio_id === socioId);
  }

  buscarSocioAdecuacion(termino: string): void {
    this.busquedaSocioAdecuacion = termino;
    this.busquedaSocio$.next(termino);
  }

  agregarSocioAdecuacion(socio: SocioListItemDTO): void {
    if (!this.borradorAdecuacion.socios.some(s => s.id === socio.id)) {
      this.borradorAdecuacion.socios.push({
        id: socio.id,
        legajo: socio.legajo,
        nombre: `${socio.first_name} ${socio.last_name} (N° ${socio.legajo})`
      });
    }
    this.busquedaSocioAdecuacion = '';
    this.candidatosAdecuacion = [];
  }

  quitarSocioAdecuacion(socioId: number): void {
    this.borradorAdecuacion.socios = this.borradorAdecuacion.socios.filter(s => s.id !== socioId);
  }

  registrarAdecuacion(): void {
    if (!this.expedienteSeleccionado || this.adecuando) return;
    const borrador = this.borradorAdecuacion;
    if (!borrador.socios.length) {
      this.notifications.error('Debe quedar al menos un involucrado en el expediente.');
      return;
    }
    if (borrador.puntos === null || isNaN(Number(borrador.puntos))) {
      this.notifications.error('Indicá los puntos adecuados.');
      return;
    }
    const motivos = borrador.motivos.trim();
    if (motivos.length < MIN_MOTIVOS_ADECUACION) {
      this.notifications.error(`Indicá los motivos de la adecuación con al menos ${MIN_MOTIVOS_ADECUACION} caracteres.`);
      return;
    }
    this.adecuando = true;
    this.cdr?.markForCheck();
    this.expedienteApi.adecuarT01(this.expedienteSeleccionado.id, {
      puntos: Number(borrador.puntos),
      socios: borrador.socios.map(s => s.id),
      motivos,
      reabrir_plazo: borrador.reabrirPlazo
    }).pipe(takeUntil(this.destroy$)).subscribe({
      next: historial => {
        this.adecuando = false;
        this.aplicarHistorialT01(historial);
        if (this.expedienteSeleccionado) {
          this.expedienteSeleccionado.puntos = Number(historial.puntos_vigentes);
          this.expedienteSeleccionado.estado = historial.estado as EstadoExpediente;
        }
        this.notifications.success(
          borrador.reabrirPlazo
            ? 'Adecuación registrada. Se abrió un nuevo plazo de apelación y se notificaron los motivos.'
            : 'Adecuación registrada. Se notificaron los motivos al solicitante y a los involucrados.'
        );
        this.refrescarVistaActual();
        this.cdr?.markForCheck();
      },
      error: err => {
        this.adecuando = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la adecuación.'));
        this.cdr?.markForCheck();
      }
    });
  }

  // --- Tribunal de la causa (S4-04) ---

  get puedeConsultarComposicion(): boolean {
    return this.auth.tieneRol('TD', 'CD');
  }

  /** Parte interesada (Art. 95 Estatuto / Art. 24 RPD): inhibe acciones de apartamiento como exclusión y enmienda. */
  get usuarioInvolucrado(): boolean {
    return Boolean(this.composicion?.usuario?.esta_involucrado);
  }

  /**
   * Cualquier usuario con rol TD puede resolver sin bloqueos adicionales.
   */
  get puedeResolverExpedienteSeleccionado(): boolean {
    return this.auth.tieneRol('TD');
  }

  cargarComposicion(expedienteId: number | string): void {
    this.cargandoComposicion = true;
    this.cdr?.markForCheck();
    this.expedienteApi.obtenerComposicionTribunal(expedienteId).pipe(takeUntil(this.destroy$)).subscribe({
      next: composicion => {
        this.cargandoComposicion = false;
        this.composicion = composicion;
        this.composicionExpedienteId = String(expedienteId);
        if (
          (this.modalFirmaAbierto || this.modalVotacionAbierto) &&
          this.expedienteSeleccionado &&
          String(this.expedienteSeleccionado.id) === String(expedienteId)
        ) {
          this.aplicarInferenciaFirmaDesdeComposicion();
        }
        this.cdr?.markForCheck();
      },
      error: err => {
        this.cargandoComposicion = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo cargar la composición del Tribunal.'));
        this.cdr?.markForCheck();
      }
    });
  }

  private limpiarComposicion(): void {
    this.composicion = null;
    this.cargandoComposicion = false;
    this.composicionExpedienteId = null;
  }

  private aplicarInferenciaFirmaDesdeComposicion(): void {
    const perfil = this.usuarioActualPerfil;
    const legajoNum = perfil?.legajo ? Number(perfil.legajo) : null;
    const asiento = this.composicion?.asientos?.find(a =>
      (legajoNum != null && !isNaN(legajoNum) && a.nro_socio === legajoNum) ||
      (perfil?.first_name && a.nombre && a.nombre.toLowerCase().includes(perfil.first_name.toLowerCase()))
    );

    if (asiento) {
      this.esSuplenteFirma = asiento.condicion === 'SUPLENTE';
      this.anioSocialFirma = asiento.anio_social || null;
    } else {
      this.esSuplenteFirma = false;
      this.anioSocialFirma = null;
    }
  }

  cargarJustificaciones(expedienteId: number | string, silencioso = false): void {
    if (!silencioso) {
      this.cargandoJustificaciones = true;
      this.cdr?.markForCheck();
    }
    this.expedienteApi.obtenerDetalleExpediente(expedienteId).pipe(takeUntil(this.destroy$)).subscribe({
      next: detalle => {
        this.involucradosJustificacion = this.construirInvolucrados(detalle);
        if (this.expedienteSeleccionado) {
          if (detalle.considerandos) {
            this.expedienteSeleccionado.considerandos = detalle.considerandos;
          }
          if (detalle.reglamentos_respaldantes && detalle.reglamentos_respaldantes.length > 0) {
            this.expedienteSeleccionado.reglamentosRespaldantes = detalle.reglamentos_respaldantes;
            this.expedienteSeleccionado.reglamentos_respaldantes = detalle.reglamentos_respaldantes;
          }
          if (detalle.expedientes_referenciados) {
            this.expedienteSeleccionado.expedientesReferenciados = detalle.expedientes_referenciados;
            this.expedienteSeleccionado.expedientes_referenciados = detalle.expedientes_referenciados;
          }
          if (detalle.expedientes_referenciados_detalle) {
            this.expedienteSeleccionado.expedientesReferenciadosDetalle = detalle.expedientes_referenciados_detalle;
            this.expedienteSeleccionado.expedientes_referenciados_detalle = detalle.expedientes_referenciados_detalle;
          }
        }
        const enLista = (this.expedientes || []).find(e => String(e.id) === String(expedienteId));
        if (enLista) {
          if (detalle.considerandos) enLista.considerandos = detalle.considerandos;
          if (detalle.reglamentos_respaldantes && detalle.reglamentos_respaldantes.length > 0) {
            enLista.reglamentosRespaldantes = detalle.reglamentos_respaldantes;
            enLista.reglamentos_respaldantes = detalle.reglamentos_respaldantes;
          }
          if (detalle.expedientes_referenciados) {
            enLista.expedientesReferenciados = detalle.expedientes_referenciados;
            enLista.expedientes_referenciados = detalle.expedientes_referenciados;
          }
          if (detalle.expedientes_referenciados_detalle) {
            enLista.expedientesReferenciadosDetalle = detalle.expedientes_referenciados_detalle;
            enLista.expedientes_referenciados_detalle = detalle.expedientes_referenciados_detalle;
          }
        }
        this.cargandoJustificaciones = false;
        if (this.mostrarModalEnmienda) {
          this.inicializarPuntajesEnmiendaPorSocio();
        }
        this.cdr?.markForCheck();
      },
      error: err => {
        this.cargandoJustificaciones = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudieron cargar las justificaciones.'));
        this.cdr?.markForCheck();
      }
    });
  }

  private construirInvolucrados(detalle: ExpedienteDetalleDTO): InvolucradoJustificacion[] {
    const descargos = detalle.descargos || [];
    const porSocio = new Map(descargos.map(d => [d.socio_id, d]));
    const filas: InvolucradoJustificacion[] = (detalle.socios || []).map(s => {
      const d = porSocio.get(s.id);
      return {
        socioId: s.id,
        numero_socio: s.numero_socio ?? null,
        legajo: s.legajo,
        grupo: s.grupo || '',
        nombre: s.first_name ?? s.nombre,
        apellido: s.last_name ?? '',
        descargo: d || null,
        esta_excluido: !!(s.esta_excluido || d?.esta_excluido),
        motivo_exclusion: s.motivo_exclusion || d?.motivo_exclusion || '',
        excluido_at: s.excluido_at || d?.excluido_at || null
      };
    });
    // Descargos de socios que no figuran en el padrón del expediente (datos previos).
    descargos
      .filter(d => !filas.some(f => f.socioId === d.socio_id))
      .forEach(d => filas.push({
        socioId: d.socio_id,
        numero_socio: null,
        legajo: d.socio_legajo,
        grupo: '',
        nombre: d.socio_first_name ?? d.socio_nombre,
        apellido: d.socio_last_name ?? '',
        descargo: d,
        esta_excluido: !!d.esta_excluido,
        motivo_exclusion: d.motivo_exclusion || '',
        excluido_at: d.excluido_at || null
      }));
    return filas;
  }

  private limpiarJustificaciones(): void {
    this.involucradosJustificacion = [];
    this.descartarBorradorT03();
    this.involucradoSeleccionado = null;
    this.borradorCausal = { decision: '', fundamento: '' };
    this.registrandoCausal = false;
  }

  esEvaluable(fila: InvolucradoJustificacion): boolean {
    return !!fila.descargo;
  }

  puedeExcluirInvolucrado(fila: InvolucradoJustificacion): boolean {
    if (!this.esMiembroTD) return false;
    if (this.usuarioInvolucrado) return false;
    if (fila.esta_excluido) return false;
    if (!this.expedienteSeleccionado) return false;
    return this.expedienteSeleccionado.estado !== 'emitido';
  }

  abrirModalExclusion(fila: InvolucradoJustificacion): void {
    const estabaAbierto = this.mostrarModalExclusion;
    this.involucradoAExcluir = fila;
    this.motivoExclusion = '';
    this.errorExclusion = '';
    this.mostrarModalExclusion = true;
    if (!estabaAbierto) {
      this.scrollLock.lock();
    }
    this.cdr?.markForCheck();
  }

  cerrarModalExclusion(): void {
    const estabaAbierto = this.mostrarModalExclusion;
    this.mostrarModalExclusion = false;
    this.involucradoAExcluir = null;
    this.motivoExclusion = '';
    this.errorExclusion = '';
    this.excluyendoInvolucrado = false;
    if (estabaAbierto) {
      this.scrollLock.unlock();
    }
    this.cdr?.markForCheck();
  }

  onMotivoExclusionInput(event: Event): void {
    const target = event.target as HTMLTextAreaElement | null;
    this.motivoExclusion = target ? target.value : '';
    this.cdr?.markForCheck();
  }

  confirmarExclusion(): void {
    if (!this.involucradoAExcluir || !this.expedienteSeleccionado) return;
    const motivo = (this.motivoExclusion || '').trim();
    if (motivo.length < 10) {
      this.errorExclusion = 'El motivo de exclusión es obligatorio y debe tener al menos 10 caracteres.';
      this.notifications.warning(this.errorExclusion);
      this.cdr?.markForCheck();
      return;
    }

    this.excluyendoInvolucrado = true;
    this.errorExclusion = '';
    this.cdr?.markForCheck();

    const expId = Number(this.expedienteSeleccionado.id);
    const socioId = this.involucradoAExcluir.socioId;

    this.expedienteApi.excluirInvolucrado(expId, socioId, motivo).pipe(takeUntil(this.destroy$)).subscribe({
      next: (resp) => {
        this.excluyendoInvolucrado = false;
        this.notifications.success(
          `Socio N° ${this.involucradoAExcluir?.numero_socio ?? this.involucradoAExcluir?.legajo} excluido fundadamente del expediente.`
        );
        this.cerrarModalExclusion();

        // Actualizar reactivamente la fila en la tabla
        const filaActualizada = this.involucradosJustificacion.find(f => f.socioId === socioId);
        if (filaActualizada) {
          filaActualizada.esta_excluido = true;
          filaActualizada.motivo_exclusion = motivo;
          filaActualizada.excluido_at = resp.excluido_at ?? null;
          if (filaActualizada.descargo) {
            filaActualizada.descargo.esta_excluido = true;
            filaActualizada.descargo.puntaje_ratificado = '0.00';
          }
        }
        this.cdr?.markForCheck();

        // Si se archivó administrativamente por exclusión de todos los involucrados
        if (resp.expediente_archivado && this.expedienteSeleccionado) {
          this.expedienteSeleccionado.estado = 'emitido';
          this.expedienteSeleccionado.estadoDisplay = 'Emitidos';
          this.expedienteSeleccionado.puntos = 0;
          const enLista = (this.expedientes || []).find(
            e => String(e.id) === String(this.expedienteSeleccionado?.id)
          );
          if (enLista) {
            enLista.estado = 'emitido';
            enLista.estadoDisplay = 'Emitidos';
            enLista.puntos = 0;
          }
          this.markExpedientesDirty();
          this.notifications.success(
            'Al no quedar imputados activos, el expediente ha sido archivado sin efecto.'
          );
          this.cerrarModales();
          this.refrescarVistaActual();
          return;
        }

        // Recargar el detalle completo en segundo plano sin desmontar la tabla
        this.cargarJustificaciones(expId, true);
        this.refrescarVistaActual();
      },
      error: (err) => {
        this.excluyendoInvolucrado = false;
        const msg = err?.error?.detail || httpErrorMessage(err, 'No se pudo registrar la exclusión del socio.');
        this.errorExclusion = msg;
        this.notifications.error(msg);
        this.cdr?.markForCheck();
      }
    });
  }

  private inicializarPuntajesEnmiendaPorSocio(): void {
    const mapa: { [socioId: number]: string } = {};
    const pedido = this.expedienteSeleccionado?.puntos ?? 0;

    for (const inv of this.involucradosActivosEnmienda) {
      let raw = '0.0';
      if (inv.descargo?.puntaje_ratificado != null) {
        raw = String(inv.descargo.puntaje_ratificado);
      } else if (inv.descargo?.decisiones_causal?.[0]?.puntaje_final != null) {
        raw = String(inv.descargo.decisiones_causal[0].puntaje_final);
      } else if (inv.descargo?.valoraciones_t03?.[0]?.puntaje_final != null) {
        raw = String(inv.descargo.valoraciones_t03[0].puntaje_final);
      } else if (inv.descargo) {
        raw = String(this.getPuntajeFinalInvolucrado(inv));
      } else if (this.expedienteSeleccionado?.puntaje_solicitado) {
        raw = this.expedienteSeleccionado.puntaje_solicitado;
      } else if (Number(pedido) === -0.25) {
        raw = 'LLAMADO_ATENCION';
      } else if (Number(pedido) === 0.25) {
        raw = 'FELICITACION';
      } else {
        raw = Number(pedido).toFixed(1);
      }

      const especial = this.normalizarPuntajeEspecialValor(raw);
      if (especial) {
        raw = especial;
      }

      const match = this.escalaPuntajes.find(
        op => op.valor === raw || (!isNaN(Number(op.valor)) && !isNaN(Number(raw)) && Number(op.valor) === Number(raw))
      );
      mapa[inv.socioId] = match ? match.valor : '0.0';
    }
    this.puntajesEnmiendaPorSocio = mapa;
  }

  abrirModalEnmienda(exp?: Expediente | null): void {
    if (exp) {
      this.expedienteSeleccionado = exp;
    }
    if (!this.expedienteSeleccionado) return;
    this.motivoEnmienda = '';
    this.considerandosEnmienda = this.expedienteSeleccionado.considerandos || '';
    this.puntajeEnmiendaInput = null;
    this.puntajesEnmiendaPorSocio = {};
    this.errorEnmienda = '';
    this.enmendandoResolucion = false;
    this.modalDetalleAbierto = false;
    this.modalResolucionAbierto = false;
    this.mostrarModalEnmienda = true;
    if (this.involucradosJustificacion.length > 0) {
      this.inicializarPuntajesEnmiendaPorSocio();
    } else if (
      this.expedienteSeleccionado.id &&
      !isNaN(Number(this.expedienteSeleccionado.id))
    ) {
      this.cargarJustificaciones(this.expedienteSeleccionado.id);
    }
    this.scrollLock.lock();
    this.enfocarModalActivo();
  }

  cerrarModalEnmienda(): void {
    this.mostrarModalEnmienda = false;
    this.motivoEnmienda = '';
    this.considerandosEnmienda = '';
    this.puntajeEnmiendaInput = null;
    this.puntajesEnmiendaPorSocio = {};
    this.errorEnmienda = '';
    this.enmendandoResolucion = false;
    if (this.expedienteSeleccionado) {
      this.modalDetalleAbierto = true;
    }
    this.enfocarModalActivo();
  }

  confirmarEnmienda(): void {
    if (!this.expedienteSeleccionado || this.enmendandoResolucion) return;
    const motivo = (this.motivoEnmienda || '').trim();
    if (motivo.length < 10) {
      this.errorEnmienda = 'El motivo de enmienda es obligatorio y debe tener al menos 10 caracteres.';
      this.notifications.warning(this.errorEnmienda);
      return;
    }

    this.enmendandoResolucion = true;
    this.errorEnmienda = '';

    const expId = Number(this.expedienteSeleccionado.id);
    const payload: {
      motivo_enmienda: string;
      considerandos?: string;
      articulos_resolutivos?: string;
      nuevos_puntajes?: Array<{ socio_id: number; puntaje: number | string }>;
    } = {
      motivo_enmienda: motivo,
      considerandos: this.considerandosEnmienda.trim() || undefined
    };

    const activosEnmienda = this.involucradosActivosEnmienda.filter(f => f.socioId > 0);
    if (activosEnmienda.length > 0 && Object.keys(this.puntajesEnmiendaPorSocio).length > 0) {
      payload.nuevos_puntajes = activosEnmienda.map(inv => {
        const val = this.puntajesEnmiendaPorSocio[inv.socioId] ?? '0.0';
        const puntaje = (val === 'LLAMADO_ATENCION' || val === 'FELICITACION') ? val : Number(val);
        return { socio_id: Number(inv.socioId), puntaje };
      });
      const lineasSocios = activosEnmienda.map(inv => {
        const val = this.puntajesEnmiendaPorSocio[inv.socioId] ?? '0.0';
        const nom = this.getNombreCompletoInvolucrado(inv);
        const grupo = inv.grupo ? ` (Grupo ${inv.grupo})` : '';
        const op = this.escalaPuntajes.find(o => o.valor === val);
        const ptsLabel = op ? op.label : val;
        return `• Socio N° ${inv.numero_socio ?? 'S/D'} - ${nom}${grupo}: Puntaje Final ${ptsLabel}.`;
      }).join('\n');
      payload.articulos_resolutivos = `ARTÍCULO 1°.- Aplicar la resolución disciplinaria rectificada conforme al siguiente detalle de puntos finales consolidados:\n${lineasSocios}\n\nARTÍCULO 2°.- Notifíquese a la Comisión Directiva y a los socios involucrados, regístrese, publíquese y archívese.`;
    } else if (
      this.puntajeEnmiendaInput !== null &&
      String(this.puntajeEnmiendaInput) !== '' &&
      !isNaN(Number(this.puntajeEnmiendaInput))
    ) {
      const puntajeNum = Number(this.puntajeEnmiendaInput);
      const socioIds = activosEnmienda.length > 0
        ? activosEnmienda.map(f => Number(f.socioId))
        : (this.expedienteSeleccionado.sociosInvolucrados || [])
            .filter((s: any) => !s.esta_excluido && Number(s.id) > 0)
            .map((s: any) => Number(s.id));
      if (socioIds.length > 0) {
        payload.nuevos_puntajes = socioIds.map(socio_id => ({
          socio_id,
          puntaje: puntajeNum
        }));
      }
    }

    this.expedienteApi.enmendarResolucion(expId, payload).subscribe({
      next: (resp) => {
        this.enmendandoResolucion = false;
        this.notifications.success(
          'Enmienda formal solicitada con éxito. El expediente retornó a Pendiente de Firma.'
        );
        this.cerrarModalEnmienda();
        if (this.expedienteSeleccionado) {
          this.expedienteSeleccionado.estado = 'pendiente_firma';
          this.expedienteSeleccionado.estadoDisplay = 'Pendiente de Firma';
          if (resp?.resolucion_nueva_detalle?.considerandos) {
            this.expedienteSeleccionado.considerandos = resp.resolucion_nueva_detalle.considerandos;
          }
          if (resp?.resolucion_nueva_detalle?.articulos_resolutivos) {
            this.expedienteSeleccionado.seResuelve = resp.resolucion_nueva_detalle.articulos_resolutivos;
            this.expedienteSeleccionado.articulosResolutivos = resp.resolucion_nueva_detalle.articulos_resolutivos;
          }
          this.expedienteSeleccionado.firmas = {
            juecesFirmantes: [],
            firmantesDetalle: [],
            hashCriptografico: '',
            timestamp: ''
          };
          const enLista = (this.expedientes || []).find(
            e => String(e.id) === String(this.expedienteSeleccionado?.id)
          );
          if (enLista) {
            enLista.estado = 'pendiente_firma';
            enLista.estadoDisplay = 'Pendiente de Firma';
            enLista.firmas = {
              juecesFirmantes: [],
              firmantesDetalle: [],
              hashCriptografico: '',
              timestamp: ''
            };
          }
          this.markExpedientesDirty();
        }
        this.cerrarModales();
        this.cargarDatosTablero();
      },
      error: (err) => {
        this.enmendandoResolucion = false;
        const msg =
          err?.error?.detail ||
          (err?.error && typeof err.error === 'object' && Object.values(err.error)[0]) ||
          httpErrorMessage(err, 'No se pudo registrar la enmienda de la resolución.');
        this.errorEnmienda = typeof msg === 'string' ? msg : JSON.stringify(msg);
        this.notifications.error(this.errorEnmienda);
      }
    });
  }

  accionDescargo(fila: InvolucradoJustificacion): string {
    return this.puedeEvaluarJustificaciones ? 'Evaluar Descargo' : 'Ver Descargo';
  }

  estadoJustificacion(fila: InvolucradoJustificacion): string {
    const descargo = fila.descargo;
    if (!descargo) return 'Sin justificación';
    if (descargo.tipo === 'T03_EXTRAORDINARIO') {
      // Sin historial en la respuesta, la valoración está reservada para este usuario (RF-24).
      if (!descargo.valoraciones_t03) return 'Descargo - Otros';
      const vigente = descargo.valoraciones_t03[0];
      return vigente ? this.etiquetaDecision(vigente.resultado) : 'Pendiente de evaluación';
    }
    const ultima = descargo.decisiones_causal?.[0];
    if (!ultima) return 'Pendiente de evaluación';
    return this.etiquetaDecision(ultima.decision);
  }

  etiquetaDecision(decision?: DecisionCausal | ''): string {
    if (decision === 'ACCEPTED') return 'Aprobada';
    if (decision === 'REJECTED') return 'Desaprobada';
    return '';
  }

  sugerenciaSistema(descargo: DescargoDetalleDTO): string {
    return descargo.regla_sugerida === 'ACCEPTED'
      ? 'Aprobar (presentó comprobante vigente)'
      : 'Desaprobar (no presentó comprobante)';
  }

  seleccionarInvolucrado(fila: InvolucradoJustificacion): void {
    if (!this.esEvaluable(fila)) return;
    this.involucradoSeleccionado = fila;
    this.descartarBorradorT03();
    this.borradorCausal = { decision: '', fundamento: '' };
  }

  volverAListadoInvolucrados(): void {
    this.descartarBorradorT03();
    this.involucradoSeleccionado = null;
    this.borradorCausal = { decision: '', fundamento: '' };
  }

  elegirDecision(decision: DecisionCausal): void {
    this.borradorCausal.decision = decision;
  }

  requiereFundamento(): boolean {
    const decision = this.borradorCausal.decision;
    const sugerida = this.involucradoSeleccionado?.descargo?.regla_sugerida;
    return decision === 'REJECTED' || (!!decision && decision !== sugerida);
  }

  verComprobante(evidencia: EvidenciaMetadata): void {
    if (!this.expedienteSeleccionado) return;
    // La ventana se abre en el gesto del usuario para que el navegador no la bloquee.
    const ventana = window.open('', '_blank');
    this.expedienteApi.descargarEvidencia(this.expedienteSeleccionado.id, evidencia.id).pipe(takeUntil(this.destroy$)).subscribe({
      next: blob => {
        const url = this.createTrackedObjectUrl(blob);
        if (ventana) {
          ventana.location.href = url;
        } else {
          const enlace = document.createElement('a');
          enlace.href = url;
          enlace.download = evidencia.nombre_original || 'comprobante';
          enlace.click();
        }
        this.scheduleTimer(() => this.revokeTrackedObjectUrl(url), 60000);
      },
      error: err => {
        ventana?.close();
        this.notifications.error(httpErrorMessage(err, 'No se pudo abrir el comprobante.'));
      }
    });
  }

  registrarDecisionCausal(): void {
    const descargo = this.involucradoSeleccionado?.descargo;
    if (!this.expedienteSeleccionado || !descargo || this.registrandoCausal) return;
    const borrador = this.borradorCausal;
    if (!borrador.decision) {
      this.notifications.error('Elegí si aprobás o desaprobás la justificación.');
      return;
    }
    const fundamento = borrador.fundamento.trim();
    if (this.requiereFundamento() && fundamento.length < MIN_FUNDAMENTO_CAUSAL) {
      this.notifications.error(`Escribí un fundamento de al menos ${MIN_FUNDAMENTO_CAUSAL} caracteres.`);
      return;
    }

    this.registrandoCausal = true;
    this.cdr?.markForCheck();
    this.expedienteApi.registrarDecisionCausal(this.expedienteSeleccionado.id, descargo.id, {
      decision: borrador.decision,
      fundamento,
      // Se valoran los comprobantes vigentes que el miembro del TD puede inspeccionar en el panel.
      evidencia_ids: (descargo.evidencias || []).map(ev => ev.id)
    }).pipe(takeUntil(this.destroy$)).subscribe({
      next: decision => {
        this.registrandoCausal = false;
        descargo.decisiones_causal = [decision, ...(descargo.decisiones_causal || [])];
        this.borradorCausal = { decision: '', fundamento: '' };
        this.notifications.success(`Decisión registrada (versión ${decision.version}).`);
        this.cdr?.markForCheck();
      },
      error: err => {
        this.registrandoCausal = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la decisión.'));
        this.cdr?.markForCheck();
      }
    });
  }

  /** La valoración es inmutable: una búsqueda en curso no puede llegar a otro borrador. */
  private descartarBorradorT03(): void {
    this.busquedasAntecedente.unsubscribe();
    this.busquedasAntecedente = new Subscription();
    this.antecedentesT03 = [];
  }

  buscarAntecedenteT03(numero: string): void {
    this.busquedasEnCurso++;
    this.cdr?.markForCheck();
    const busqueda = this.expedienteApi.buscarAntecedente(numero).pipe(
      takeUntil(this.destroy$),
      finalize(() => {
        this.busquedasEnCurso--;
        this.cdr?.markForCheck();
      })
    ).subscribe({
      next: antecedente => {
        // El número admite varias escrituras: el repetido sólo se detecta con la ficha.
        if (this.antecedentesT03.some(a => a.id === antecedente.id)) {
          this.notifications.error('Ese antecedente ya está vinculado.');
          return;
        }
        this.antecedentesT03 = [...this.antecedentesT03, antecedente];
        this.cdr?.markForCheck();
      },
      error: err => {
        this.notifications.error(httpErrorMessage(err, 'No se pudo consultar el antecedente.'));
      }
    });
    this.busquedasAntecedente.add(busqueda);
  }

  quitarAntecedenteT03(id: number): void {
    this.antecedentesT03 = this.antecedentesT03.filter(a => a.id !== id);
  }

  registrarValoracionT03(payload: RegistrarValoracionT03Payload): void {
    const descargo = this.involucradoSeleccionado?.descargo;
    if (!this.expedienteSeleccionado || !descargo || this.registrandoValoracion) return;

    this.registrandoValoracion = true;
    this.cdr?.markForCheck();
    this.expedienteApi.registrarValoracionT03(this.expedienteSeleccionado.id, descargo.id, payload).pipe(takeUntil(this.destroy$)).subscribe({
      next: valoracion => {
        this.registrandoValoracion = false;
        descargo.valoraciones_t03 = [valoracion, ...(descargo.valoraciones_t03 || [])];
        // Si el miembro ya pasó a otro involucrado, ese borrador no se toca.
        if (this.involucradoSeleccionado?.descargo === descargo) {
          this.descartarBorradorT03();
        }
        this.notifications.success(`Valoración registrada (versión ${valoracion.version}).`);
        this.cdr?.markForCheck();
      },
      error: err => {
        this.registrandoValoracion = false;
        // El 503 trae un mensaje pensado para el miembro; el resto de los 5xx sigue siendo genérico.
        const motivo = err?.status === 503 ? err.error?.detail : null;
        this.notifications.error(motivo || httpErrorMessage(err, 'No se pudo registrar la valoración.'));
        this.cdr?.markForCheck();
      }
    });
  }

  abrirVotacion(exp: Expediente): void {
    this.expedienteSeleccionado = exp;
    this.modalDetalleAbierto = false;
    this.modalFirmaAbierto = false;
    this.modalSociosAbierto = false;
    this.modalDescargoAbierto = false;
    this.modalResolucionAbierto = false;
    this.modalCatalogoResolucionAbierto = false;
    this.modalVotacionAbierto = true;
    this.fechaActualResolucion = new Date();
    this.aplicarInferenciaFirmaDesdeComposicion();
    if (
      this.puedeConsultarComposicion &&
      (!this.composicion || this.composicionExpedienteId !== String(exp.id))
    ) {
      this.cargarComposicion(exp.id);
    }
    this.scrollLock.lock();
    this.enfocarModalActivo();
    this.filtroReglamentosResolucion = '';
    this.busquedaCatalogoResolucion = '';
    this.filtroDocumentoResolucionModal = 'TODOS';
    const previos = exp.reglamentosRespaldantes || exp.reglamentos_respaldantes || [];
    this.reglamentosSeleccionadosResolucion = [...previos];
    this.actualizarCatalogoItemsModal();

    // Precargar expedientes de referencia para VISTO
    const mapaExpedientes = new Map<number, AntecedenteT03DTO>();

    // 1. Antecedentes del expediente / Solicitud T01
    (exp.expedientesReferenciadosDetalle || exp.expedientes_referenciados_detalle || []).forEach(e => {
      if (e && e.id) mapaExpedientes.set(e.id, e);
    });

    // 2. Antecedentes citados en valoraciones vigentes de los involucrados
    (this.involucradosJustificacion || []).forEach(inv => {
      (inv.descargo?.valoraciones_t03 || []).forEach(val => {
        (val.antecedentes || []).forEach(ant => {
          if (ant && ant.expediente_id && !mapaExpedientes.has(ant.expediente_id)) {
            mapaExpedientes.set(ant.expediente_id, {
              id: ant.expediente_id,
              numero: ant.numero,
              fecha_emision: '',
              motivo: 'Antecedente citado en valoración de descargo',
              reglamento_invocado: ''
            });
          }
        });
      });
    });

    this.expedientesSeleccionadosResolucion = Array.from(mapaExpedientes.values());

    this.fechaResolucionTexto = exp.fechaResolucion || this.construirFechaResolucionTexto();
    this.vistosTexto = exp.vistos || exp.votacion?.vistos || this.construirVistosPorDefecto();
    this.considerandosTexto = exp.considerandos || exp.votacion?.considerandos || '';
    this.seResuelveTexto = exp.seResuelve || exp.votacion?.seResuelve || this.construirSeResuelvePorDefecto(exp);

    this.resolucionExistenteEnServidor = false;
    if (exp.id && !isNaN(Number(exp.id))) {
      this.expedienteApi.obtenerResolucion(exp.id).pipe(takeUntil(this.destroy$)).subscribe({
        next: res => {
          if (res) {
            this.resolucionExistenteEnServidor = true;
            if (res.vistos) this.vistosTexto = res.vistos;
            if (res.considerandos) this.considerandosTexto = res.considerandos;
            if (res.articulos_resolutivos) this.seResuelveTexto = res.articulos_resolutivos;
            if (res.reglamentos_respaldantes && res.reglamentos_respaldantes.length > 0) {
              this.reglamentosSeleccionadosResolucion = [...res.reglamentos_respaldantes];
              this.actualizarCatalogoItemsModal();
            }
            if (res.expedientes_referenciados_detalle && res.expedientes_referenciados_detalle.length > 0) {
              this.expedientesSeleccionadosResolucion = [...res.expedientes_referenciados_detalle];
            }
          }
          this.cdr?.markForCheck();
        },
        error: () => {
          this.cdr?.markForCheck();
        }
      });
    }
  }

  abrirModalExpedientesResolucion(): void {
    this.modalExpedientesResolucionAbierto = true;
    if (!this.catalogoExpedientesCargado) {
      this.cargarCatalogoExpedientes();
    }
  }

  cerrarModalExpedientesResolucion(): void {
    this.modalExpedientesResolucionAbierto = false;
  }

  onExpedientesResolucionChange(seleccionados: AntecedenteT03DTO[]): void {
    this.expedientesSeleccionadosResolucion = [...seleccionados];
  }

  quitarExpedienteResolucion(id: number): void {
    this.expedientesSeleccionadosResolucion = this.expedientesSeleccionadosResolucion.filter(e => e.id !== id);
  }

  abrirModalAntecedentesDescargo(): void {
    this.modalExpedientesDescargoAbierto = true;
    if (!this.catalogoExpedientesCargado) {
      this.cargarCatalogoExpedientes();
    }
  }

  cerrarModalAntecedentesDescargo(): void {
    this.modalExpedientesDescargoAbierto = false;
  }

  onAntecedentesDescargoChange(seleccionados: AntecedenteT03DTO[]): void {
    this.antecedentesT03 = [...seleccionados];
  }

  agregarAntecedenteDescargoPorNumero(): void {
    const num = (this.numeroAntecedenteInput || '').trim();
    if (!num) return;
    this.buscarAntecedenteT03(num);
    this.numeroAntecedenteInput = '';
  }

  cargarCatalogoExpedientes(): void {
    this.cargandoCatalogoExpedientes = true;
    this.cdr?.markForCheck();
    const excludeId = this.expedienteSeleccionado?.id ? Number(this.expedienteSeleccionado.id) : undefined;
    this.expedienteApi.listarCatalogoAntecedentes({ exclude_id: excludeId }).pipe(takeUntil(this.destroy$)).subscribe({
      next: catalogo => {
        this.catalogoExpedientesModal = catalogo;
        this.cargandoCatalogoExpedientes = false;
        this.catalogoExpedientesCargado = true;
        this.cdr?.markForCheck();
      },
      error: err => {
        this.cargandoCatalogoExpedientes = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo cargar el catálogo de expedientes.'));
        this.cdr?.markForCheck();
      }
    });
  }

  abrirModalVotacion(exp: Expediente): void {
    this.abrirVotacion(exp);
  }

  abrirFirma(exp: Expediente): void {
    this.expedienteSeleccionado = exp;
    this.modalDetalleAbierto = false;
    this.modalVotacionAbierto = false;
    this.modalSociosAbierto = false;
    this.modalDescargoAbierto = false;
    this.modalCatalogoResolucionAbierto = false;
    this.modalFirmaAbierto = true;
    this.firmando = false;

    // Inferencia de condición y año desde composición o perfil (EARS-99.2)
    this.aplicarInferenciaFirmaDesdeComposicion();
    if (
      this.puedeConsultarComposicion &&
      (!this.composicion || this.composicionExpedienteId !== String(exp.id))
    ) {
      this.cargarComposicion(exp.id);
    }

    this.scrollLock.lock();
    this.enfocarModalActivo();
  }

  abrirModalSocios(exp: Expediente, event?: Event): void {
    if (event) {
      event.stopPropagation();
    }
    this.expedienteSeleccionado = exp;
    this.modalDetalleAbierto = false;
    this.modalVotacionAbierto = false;
    this.modalFirmaAbierto = false;
    this.modalDescargoAbierto = false;
    this.modalSociosAbierto = true;
    this.scrollLock.lock();
    this.enfocarModalActivo();
  }

  volverADetalle(): void {
    this.modalSociosAbierto = false;
    if (this.expedienteSeleccionado) {
      this.abrirDetalle(this.expedienteSeleccionado);
    }
  }

  cerrarModales(): void {
    this.scrollLock.reset();
    this.modalDetalleAbierto = false;
    this.modalVotacionAbierto = false;
    this.modalFirmaAbierto = false;
    this.modalSociosAbierto = false;
    this.modalResolucionAbierto = false;
    this.modalDescargoAbierto = false;
    this.modalCatalogoResolucionAbierto = false;
    this.modalExpedientesResolucionAbierto = false;
    this.modalExpedientesDescargoAbierto = false;
    this.mostrarModalExclusion = false;
    this.mostrarModalEnmienda = false;
    this.motivoEnmienda = '';
    this.considerandosEnmienda = '';
    this.puntajeEnmiendaInput = null;
    this.puntajesEnmiendaPorSocio = {};
    this.errorEnmienda = '';
    this.enmendandoResolucion = false;
    this.reglamentacionExpandida = false;
    this.expedienteSeleccionado = null;
    this.reglamentosSeleccionadosResolucion = [];
    this.expedientesSeleccionadosResolucion = [];
    this.filtroReglamentosResolucion = '';
    this.busquedaCatalogoResolucion = '';
    this.guardandoResolucion = false;
    this.considerandosInvalido = false;
    this.firmando = false;
    this.limpiarJustificaciones();
    this.limpiarComposicion();
    this.limpiarT01();
    if (this.elementoFocoPrevio && typeof this.elementoFocoPrevio.focus === 'function') {
      this.elementoFocoPrevio.focus({ preventScroll: true });
    }
    this.elementoFocoPrevio = null;
  }

  private enfocarModalActivo(): void {
    this.cdr?.markForCheck();
    if (!this.elementoFocoPrevio && typeof document !== 'undefined') {
      this.elementoFocoPrevio = document.activeElement as HTMLElement;
    }
    this.scheduleTimer(() => {
      if (typeof document === 'undefined') return;
      const activeDialog = document.querySelector(
        '.modal-backdrop-custom .modal-dialog-custom'
      ) as HTMLElement | null;
      const cardBody = document.querySelector(
        '.modal-backdrop-custom .modal-detalle-body, .modal-backdrop-custom .card-body'
      ) as HTMLElement | null;

      if (cardBody) {
        cardBody.scrollTop = 0;
      }
      if (activeDialog && typeof activeDialog.focus === 'function') {
        activeDialog.focus({ preventScroll: true });
      } else if (cardBody && typeof cardBody.focus === 'function') {
        cardBody.focus({ preventScroll: true });
      }
    }, 0);
  }

  onModalKeydown(event: KeyboardEvent): void {
    if (!event) return;

    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      this.cerrarModales();
      return;
    }

    const target = event.target as HTMLElement | null;
    const tag = target?.tagName?.toUpperCase();
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      return;
    }

    if (['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp'].includes(event.key)) {
      const delta = (event.key === 'ArrowDown' ? 40 : event.key === 'ArrowUp' ? -40 : event.key === 'PageDown' ? 200 : -200);
      const cardBody = document.querySelector(
        '.modal-backdrop-custom .modal-detalle-body, .modal-backdrop-custom .card-body'
      ) as HTMLElement | null;
      if (cardBody) {
        cardBody.scrollTop += delta;
      }
      event.preventDefault();
      event.stopPropagation();
    }
  }

  confirmarVotacion(): void {
    if (!this.expedienteSeleccionado) return;
    const exp = this.expedienteSeleccionado;

    if (this.reglamentosSeleccionadosResolucion.length === 0) {
      this.notifications.warning('Seleccioná al menos un artículo reglamentario en VISTO.');
      return;
    }

    const considerandos = (this.considerandosTexto || '').trim();
    if (!considerandos) {
      this.considerandosInvalido = true;
      this.notifications.warning('El campo CONSIDERANDO es obligatorio.');
      return;
    }
    this.considerandosInvalido = false;

    // Generación automática y estructurada de VISTO
    const citas = this.reglamentosResolucionCitas
      .map(c => c.citaCorta || c.raw)
      .join('; ');
    const numExp = this.formatCaseNumber(exp.numero);

    let vistosRef = '';
    if (this.expedientesSeleccionadosResolucion.length > 0) {
      const expsCitas = this.expedientesSeleccionadosResolucion
        .map(e => `Expediente ${this.formatCaseNumber(e.numero)}`)
        .join(', ');
      vistosRef = ` y los antecedentes e informes obrantes en ${expsCitas}`;
    }

    const vistos = `VISTO: Las actuaciones obrantes en el Expediente ${numExp}${vistosRef} y lo normado en las disposiciones institucionales de A.V.E.I.T.: ${citas}.`;

    // Generación automática y estructurada de SE RESUELVE
    const lineasSocios = (this.involucradosJustificacion || []).map(inv => {
      const nom = this.getNombreCompletoInvolucrado(inv);
      const grupo = inv.grupo ? ` (Grupo ${inv.grupo})` : '';
      const pts = this.getPuntajeFinalInvolucradoDisplay(inv);
      return `• Socio N° ${inv.numero_socio ?? 'S/D'} - ${nom}${grupo}: Puntaje Final ${pts}.`;
    }).join('\n');

    const detalleSocios = lineasSocios || `• Socio ${exp.socio || 'involucrado'}: Puntaje Final ${this.getPuntajeSolicitadoDisplay(exp)}.`;
    const seResuelve = `ARTÍCULO 1°.- Aplicar la resolución disciplinaria correspondiente a los socios involucrados conforme al siguiente detalle de puntos finales consolidados:\n${detalleSocios}\n\nARTÍCULO 2°.- Notifíquese a la Comisión Directiva y a los socios involucrados, regístrese, publíquese y archívese.`;

    const reglamentos = [...this.reglamentosSeleccionadosResolucion];
    exp.reglamentosRespaldantes = reglamentos;
    exp.reglamentos_respaldantes = reglamentos;
    const refIds = this.expedientesSeleccionadosResolucion.map(e => e.id);
    exp.expedientesReferenciados = refIds;
    exp.expedientes_referenciados = refIds;
    exp.expedientesReferenciadosDetalle = [...this.expedientesSeleccionadosResolucion];
    exp.expedientes_referenciados_detalle = [...this.expedientesSeleccionadosResolucion];

    const enLista = (this.expedientes || []).find(e => e.id === exp.id);
    if (enLista) {
      enLista.reglamentosRespaldantes = reglamentos;
      enLista.reglamentos_respaldantes = reglamentos;
      enLista.expedientesReferenciados = refIds;
      enLista.expedientes_referenciados = refIds;
      enLista.expedientesReferenciadosDetalle = [...this.expedientesSeleccionadosResolucion];
      enLista.expedientes_referenciados_detalle = [...this.expedientesSeleccionadosResolucion];
    }

    this.guardandoResolucion = true;

    const payload: GuardarResolucionPayload = {
      plantilla_version: 'v1',
      vistos,
      considerandos,
      articulos_resolutivos: seResuelve,
      reglamentos_respaldantes: reglamentos,
      expedientes_referenciados: refIds
    };

    const actualizarLocalYFinalizar = (hash?: string, firmantesTd?: any[]) => {
      this.dataService.votarDictamen(exp.id, this.votosJueces, considerandos, {
        vistos,
        considerandos,
        seResuelve,
        fechaResolucion: this.fechaResolucionTexto,
        numeroResolucion: exp.numero
      });
      exp.estado = 'pendiente_firma';
      exp.estadoDisplay = 'Pendiente de Firma';
      exp.vistos = vistos;
      exp.considerandos = considerandos;
      exp.seResuelve = seResuelve;
      exp.reglamentosRespaldantes = reglamentos;
      exp.reglamentos_respaldantes = reglamentos;
      exp.expedientesReferenciados = refIds;
      exp.expedientes_referenciados = refIds;
      exp.expedientesReferenciadosDetalle = [...this.expedientesSeleccionadosResolucion];
      exp.expedientes_referenciados_detalle = [...this.expedientesSeleccionadosResolucion];
      exp.fechaResolucion = this.fechaResolucionTexto;
      exp.numeroResolucion = exp.numero;
      exp.votacion = {
        votos: this.votosJueces,
        vistos,
        considerandos,
        seResuelve,
        fechaResolucion: this.fechaResolucionTexto,
        numeroResolucion: exp.numero,
        aprobado: true
      };
      const firmantesList = Array.isArray(firmantesTd)
        ? firmantesTd.map(f => typeof f === 'string' ? f : (f.etiqueta || `${f.legajo} - ${f.full_name} - ${f.grupo}`))
        : [];
      exp.firmas = {
        juecesFirmantes: firmantesList,
        firmantesDetalle: Array.isArray(firmantesTd) ? firmantesTd : [],
        hashCriptografico: hash || '',
        timestamp: ''
      };
      this.guardandoResolucion = false;
      this.mostrarNotificacion('Resolución oficial generada con éxito. Expediente pasa a Pendiente de Firma.');
      this.cerrarModales();
      this.refrescarVistaActual();
    };

    if (exp.id && !isNaN(Number(exp.id))) {
      const guardarPatch = (): void => {
        this.expedienteApi.actualizarResolucion(exp.id, payload).pipe(takeUntil(this.destroy$)).subscribe({
          next: res => {
            actualizarLocalYFinalizar(res?.contenido_hash, res?.firmantes_td);
            this.cdr?.markForCheck();
          },
          error: (errPatch) => {
            this.guardandoResolucion = false;
            this.notifications.error(httpErrorMessage(errPatch, 'Error al actualizar la resolución oficial.'));
            this.cdr?.markForCheck();
          }
        });
      };

      if (this.resolucionExistenteEnServidor) {
        guardarPatch();
        return;
      }

      this.expedienteApi.crearResolucion(exp.id, payload).pipe(takeUntil(this.destroy$)).subscribe({
        next: res => {
          this.resolucionExistenteEnServidor = true;
          actualizarLocalYFinalizar(res?.contenido_hash, res?.firmantes_td);
          this.cdr?.markForCheck();
        },
        error: (errCrear) => {
          // Si ya existe borrador previo (409 Conflict), actualizar mediante PATCH
          if (errCrear?.status === 409) {
            this.resolucionExistenteEnServidor = true;
            guardarPatch();
          } else {
            this.guardandoResolucion = false;
            this.notifications.error(httpErrorMessage(errCrear, 'Error al generar la resolución oficial en el servidor.'));
            this.cdr?.markForCheck();
          }
        }
      });
    } else {
      actualizarLocalYFinalizar();
      this.cdr?.markForCheck();
    }
  }

  descargarPdfResolucion(): void {
    if (!this.expedienteSeleccionado) return;
    const expId = this.expedienteSeleccionado.id;
    // La ventana se abre en el gesto del usuario para que el navegador no la bloquee.
    const ventana = window.open('', '_blank');
    this.expedienteApi.descargarPreviewResolucionPdf(expId).pipe(takeUntil(this.destroy$)).subscribe({
      next: blob => {
        const pdfBlob = blob.type === 'application/pdf' ? blob : new Blob([blob], { type: 'application/pdf' });
        const url = this.createTrackedObjectUrl(pdfBlob);
        if (ventana) {
          ventana.location.href = url;
        } else {
          const a = document.createElement('a');
          a.href = url;
          a.download = `resolucion-${expId}.pdf`;
          a.click();
        }
        this.scheduleTimer(() => this.revokeTrackedObjectUrl(url), 60000);
      },
      error: err => {
        ventana?.close();
        this.notifications.error(httpErrorMessage(err, 'No se pudo abrir la vista previa de la resolución en PDF.'));
      }
    });
  }

  confirmarFirma(): void {
    if (!this.expedienteSeleccionado || this.firmando) return;
    const exp = this.expedienteSeleccionado;
    this.firmando = true;
    this.cdr?.markForCheck();

    const finalizarExito = (
      firmasActualizadas: string[],
      estadoRes?: string,
      hash?: string,
      issuedAt?: string,
      firmantesDetalle?: any[]
    ) => {
      exp.firmas = {
        juecesFirmantes: firmasActualizadas,
        firmantesDetalle: firmantesDetalle ?? exp.firmas?.firmantesDetalle ?? [],
        hashCriptografico: hash || exp.firmas?.hashCriptografico || '',
        timestamp: issuedAt || exp.firmas?.timestamp || ''
      };
      if (firmasActualizadas.length >= 3 || estadoRes === 'ISSUED') {
        exp.estado = 'emitido';
        exp.estadoDisplay = 'Emitidos';
        this.mostrarNotificacion('Resolución perfeccionada con las 3 firmas digitales e impacto en saldo de socios.');
      } else {
        this.mostrarNotificacion(`Firma digital estampada exitosamente (${firmasActualizadas.length}/3 firmas recolectadas).`);
      }
      this.firmando = false;
      this.cerrarModales();
      this.refrescarVistaActual();
      this.cdr?.markForCheck();
    };

    if (exp.id && !isNaN(Number(exp.id))) {
      this.expedienteApi.firmarResolucionOficial(exp.id, {}).pipe(takeUntil(this.destroy$)).subscribe({
        next: res => {
          const firmas = Array.isArray(res.firmantes_td)
            ? res.firmantes_td.map(f => typeof f === 'string' ? f : (f.etiqueta || `${f.legajo} - ${f.full_name} - ${f.grupo}`))
            : [];
          finalizarExito(
            firmas,
            res.estado,
            res.contenido_hash,
            res.issued_at ?? undefined,
            Array.isArray(res.firmantes_td) ? res.firmantes_td : undefined
          );
        },
        error: err => {
          this.firmando = false;
          this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la firma digital en el servidor.'));
          this.cdr?.markForCheck();
        }
      });
    } else {
      const perfil = this.auth.getCurrentUser();
      const nombre = perfil ? `${perfil.legajo || ''} - ${perfil.first_name || ''} ${perfil.last_name || ''} - ${perfil.category || 'G58'}`.replace(/\s+/g, ' ').trim() : 'Firma TD';
      const resLocal = this.dataService.firmarResolucion(exp.id, nombre);
      finalizarExito(exp.firmas?.juecesFirmantes || [nombre], resLocal.completo ? 'ISSUED' : 'DRAFT');
    }
  }

  mostrarNotificacion(msg: string): void {
    this.notifications.success(msg);
  }

  getEstadoLabel(estado: string): string {
    switch (estado) {
      case 'creado': return 'Creados';
      case 'justificando': return 'Justificando';
      case 'revision_resolucion': return 'En Revisión';
      case 'espera_resolucion': return 'En Revisión';
      case 'pendiente_firma': return 'Pendiente de Firma';
      case 'pendiente_correos': return 'Pendiente de Envío';
      case 'emitido': return 'Emitidos';
      default: return estado;
    }
  }

  getEstadoBadgeClass(estado: string): string {
    switch (estado) {
      case 'creado': return 'badge-mat-primary';
      case 'justificando': return 'badge-mat-warning';
      case 'revision_resolucion': return 'badge-mat-info';
      case 'espera_resolucion': return 'badge-mat-info';
      case 'pendiente_firma': return 'badge-mat-primary';
      case 'pendiente_correos': return 'badge-mat-rose';
      case 'emitido': return 'badge-mat-success';
      default: return 'badge-mat-primary';
    }
  }

  getCantidadInvolucrados(exp: Expediente | null | undefined): number {
    if (!exp) return 1;
    if (exp.cantidadSocios && exp.cantidadSocios > 0) {
      return exp.cantidadSocios;
    }
    if (exp.sociosInvolucrados && exp.sociosInvolucrados.length > 0) {
      return exp.sociosInvolucrados.length;
    }
    return 1;
  }

  formatCaseNumber(caseNumber: string): string {
    return formatCaseNumberUtil(caseNumber);
  }

  formatCategoria(value?: string | null): string {
    return formatCategoriaLabel(value, 'Senior');
  }

  getUrgenciaLabel(urgencia?: string): string {
    switch (urgencia) {
      case 'urgente': return 'Urgente';
      case 'baja': return 'Baja';
      default: return 'Normal';
    }
  }

  getUrgenciaBadgeClass(urgencia?: string): string {
    switch (urgencia) {
      case 'urgente': return 'badge-mat-danger';
      case 'baja': return 'badge-mat-success';
      default: return 'badge-mat-info';
    }
  }

  getUrgenciaIcon(urgencia?: string): string {
    switch (urgencia) {
      case 'urgente': return 'priority_high';
      case 'baja': return 'arrow_downward';
      default: return 'horizontal_rule';
    }
  }

  readonly ordenUrgencias: NivelUrgencia[] = ['baja', 'normal', 'urgente'];

  decrementarUrgencia(): void {
    if (!this.expedienteSeleccionado) return;
    const actual = this.expedienteSeleccionado.urgencia || 'normal';
    const idx = this.ordenUrgencias.indexOf(actual);
    if (idx > 0) {
      this.cambiarUrgenciaExpediente(this.ordenUrgencias[idx - 1]);
    }
  }

  incrementarUrgencia(): void {
    if (!this.expedienteSeleccionado) return;
    const actual = this.expedienteSeleccionado.urgencia || 'normal';
    const idx = this.ordenUrgencias.indexOf(actual);
    if (idx !== -1 && idx < this.ordenUrgencias.length - 1) {
      this.cambiarUrgenciaExpediente(this.ordenUrgencias[idx + 1]);
    }
  }

  cargarClasificaciones(): void {
    this.parametrosVigentes
      .obtenerClasificaciones()
      .pipe(takeUntil(this.destroy$))
      .subscribe((items) => {
        this.clasificacionesCatalogo = items || [];
        this.cdr?.markForCheck();
      });
  }

  get opcionesClasificacionModal(): ClasificacionExpedienteItem[] {
    const actual = this.expedienteSeleccionado?.clasificacion || 'GENERAL';
    const activas = this.clasificacionesCatalogo.filter(c => c.activo);
    const existeActual = this.clasificacionesCatalogo.find(c => c.codigo === actual);
    if (existeActual && !existeActual.activo) {
      return [...activas, existeActual];
    }
    if (!existeActual && actual) {
      return [
        ...activas,
        {
          codigo: actual,
          etiqueta: this.expedienteSeleccionado?.clasificacionDisplay || actual,
          activo: true
        }
      ];
    }
    return activas;
  }

  onClasificacionChange(nuevaClasificacion: string): void {
    this.clasificacionBorrador = nuevaClasificacion;
    this.actualizarClasificacionExpediente();
  }

  actualizarClasificacionExpediente(): void {
    if (!this.expedienteSeleccionado || !this.puedeVotarOFirmar || this.guardandoClasificacion) return;
    const nueva = this.clasificacionBorrador;
    if (!nueva || nueva === (this.expedienteSeleccionado.clasificacion || 'GENERAL')) return;

    this.guardandoClasificacion = true;
    this.cdr?.markForCheck();
    const match = this.clasificacionesCatalogo.find(c => c.codigo === nueva);
    const etiqueta = match ? match.etiqueta : nueva;

    this.dataService
      .actualizarClasificacion(this.expedienteSeleccionado.id, nueva, etiqueta)
      .pipe(
        takeUntil(this.destroy$),
        finalize(() => {
          this.guardandoClasificacion = false;
          this.cdr?.markForCheck();
        })
      )
      .subscribe({
        next: (res) => {
          const finalCodigo = res?.clasificacion ?? nueva;
          const finalDisplay = res?.clasificacion_display ?? etiqueta;
          if (this.expedienteSeleccionado) {
            this.expedienteSeleccionado.clasificacion = finalCodigo;
            this.expedienteSeleccionado.clasificacionDisplay = finalDisplay;
            this.clasificacionBorrador = finalCodigo;
          }
          this.mostrarNotificacion(`Clasificación actualizada a "${finalDisplay}" exitosamente.`);
          this.refrescarVistaActual();
        },
        error: (err) => {
          this.clasificacionBorrador = this.expedienteSeleccionado?.clasificacion || 'GENERAL';
          this.notifications.error(httpErrorMessage(err, 'No se pudo actualizar la clasificación del expediente.'));
        }
      });
  }

  cambiarUrgenciaExpediente(nuevaUrgencia: NivelUrgencia): void {
    if (!this.expedienteSeleccionado) return;
    const label = this.getUrgenciaLabel(nuevaUrgencia);
    this.dataService.actualizarUrgencia(this.expedienteSeleccionado.id, nuevaUrgencia).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => {
        if (this.expedienteSeleccionado) {
          this.expedienteSeleccionado.urgencia = nuevaUrgencia;
          this.expedienteSeleccionado.urgenciaDisplay = label;
        }
        this.mostrarNotificacion(`Urgencia actualizada a "${label}" exitosamente.`);
        this.refrescarVistaActual();
        this.cdr?.markForCheck();
      },
      error: (err) => {
        this.notifications.error(httpErrorMessage(err, 'No se pudo actualizar la urgencia.'));
        this.cdr?.markForCheck();
      }
    });
  }

  // --- Métodos de apoyo formato canónico Tribunal (S3-10 / SCRUM-81) ---

  getReglamentoAsociado(exp: Expediente | null): string {
    if (!exp) return 'Reglamento Procesal Disciplinario 2026';
    const reg = exp.reglamento_asociado || exp.reglamentoAsociado;
    return reg || 'Reglamento Procesal Disciplinario 2026';
  }

  getReglamentosSustento(exp: Expediente | null): string[] {
    if (!exp) return ['Reglamento Procesal Disciplinario 2026'];
    if (exp.reglamentosRespaldantes && exp.reglamentosRespaldantes.length > 0) {
      return exp.reglamentosRespaldantes;
    }
    if (exp.reglamentos_respaldantes && exp.reglamentos_respaldantes.length > 0) {
      return exp.reglamentos_respaldantes;
    }
    const reg = exp.reglamento_asociado || exp.reglamentoAsociado;
    return reg ? [reg] : ['Reglamento Procesal Disciplinario 2026'];
  }

  reglamentoExpandidoModal: string | null = null;

  getReglamentosSustentoCitas(exp: Expediente | null): ReglamentoCiteView[] {
    if (!exp) {
      return this.reglamentosSustentoDefaultCitas;
    }
    const list = this.getReglamentosSustento(exp);
    const signature = list.join('\u0001');
    const cached = this.reglamentosSustentoCache.get(exp);
    if (cached && cached.signature === signature) {
      return cached.citas;
    }
    const citas = parseReglamentosList(list);
    this.reglamentosSustentoCache.set(exp, { signature, citas });
    return citas;
  }

  toggleExpandirChipReglamento(raw: string): void {
    this.reglamentoExpandidoModal = this.reglamentoExpandidoModal === raw ? null : raw;
  }

  get reglamentoExpandidoDetalle(): ReglamentoCiteView | null {
    if (!this.reglamentoExpandidoModal) return null;
    return parseReglamentoCite(this.reglamentoExpandidoModal);
  }

  toggleReglamentacion(): void {
    this.reglamentacionExpandida = !this.reglamentacionExpandida;
  }

  getNombreCompletoInvolucrado(fila: InvolucradoJustificacion): string {
    const parts = [fila.nombre, fila.apellido].filter(Boolean).map(p => p.trim());
    return parts.join(' ').trim() || fila.nombre || '—';
  }

  formatGrupoInvolucrado(grupo: string | undefined): string {
    if (!grupo || !grupo.trim()) return '—';
    return grupo.trim().replace(/^[Gg]/, '');
  }

  esSocioActual(fila: InvolucradoJustificacion): boolean {
    const perfil = this.auth.getPerfil();
    if (!perfil) return false;
    const legajoActual = perfil.legajo ? String(perfil.legajo).trim() : '';
    const legajoFila = fila.legajo ? String(fila.legajo).trim() : '';
    return !!(legajoActual && legajoFila && legajoActual === legajoFila);
  }

  irAMisExpedientesParaDescargo(): void {
    this.cerrarModales();
    this.router.navigate(['/mis-expedientes']);
  }

  getEstadoDescargo(fila: InvolucradoJustificacion): 'Leído' | 'No Leído' | 'Sin descargo' {
    if (!fila.descargo) return 'Sin descargo';
    if (
      fila.descargo.leido === true ||
      (fila.descargo.decisiones_causal && fila.descargo.decisiones_causal.length > 0) ||
      (fila.descargo.valoraciones_t03 && fila.descargo.valoraciones_t03.length > 0)
    ) {
      return 'Leído';
    }
    return 'No Leído';
  }

  get puedeModificarPuntaje(): boolean {
    if (!this.expedienteSeleccionado || !this.auth.tieneRol('TD')) return false;
    const estado = this.expedienteSeleccionado.estado;
    return estado === 'revision_resolucion' || estado === 'espera_resolucion';
  }

  getOpcionPuntajeActual(): OpcionPuntajeEscala {
    return this.escalaPuntajes.find(op => op.valor === this.opcionPuntajeFinal) || {
      valor: this.opcionPuntajeFinal,
      label: this.opcionPuntajeFinal,
      rank: 0,
      badgeClass: 'badge-neutro'
    };
  }

  getCategoriaPuntajeLabel(): string {
    const actual = this.getOpcionPuntajeActual();
    if (actual.valor === 'LLAMADO_ATENCION') return 'Llamado de Atención';
    if (actual.valor === 'FELICITACION') return 'Reconocimiento';
    if (actual.rank === 0) return 'Eximición';
    return actual.rank < 0 ? 'Sanción' : 'Mérito';
  }

  isLlamadoAtencion(exp: Expediente | null | undefined): boolean {
    if (!exp) return false;
    if (exp.esLlamado) return true;
    const solicitado = exp.puntaje_solicitado ?? exp.puntajeSolicitado;
    if (solicitado === 'LLAMADO_ATENCION') return true;
    const p = Number(exp.puntos);
    return !Number.isNaN(p) && (Math.abs(p - (-0.25)) < 0.01 || Math.abs(p - (-0.33)) < 0.01);
  }

  isFelicitacion(exp: Expediente | null | undefined): boolean {
    if (!exp) return false;
    if (exp.esFelicitacion) return true;
    const solicitado = exp.puntaje_solicitado ?? exp.puntajeSolicitado;
    if (solicitado === 'FELICITACION') return true;
    const p = Number(exp.puntos);
    return !Number.isNaN(p) && (Math.abs(p - 0.25) < 0.01 || Math.abs(p - 0.33) < 0.01);
  }

  getClasePuntajeExpediente(exp: Expediente | null | undefined): string {
    if (this.isFelicitacion(exp) || (exp?.puntos ?? 0) > 0) return 'text-success';
    if (this.isLlamadoAtencion(exp)) return 'text-warning';
    return 'text-danger';
  }

  getPuntajeSolicitadoDisplay(exp: Expediente | null | undefined): string {
    if (!exp) return '0 pts';
    if (this.isLlamadoAtencion(exp)) {
      return 'Llamado de atención';
    }
    if (this.isFelicitacion(exp)) {
      return 'Felicitación';
    }
    const p = exp.puntos ?? 0;
    return `${p > 0 ? '+' : ''}${p} pts`;
  }

  onOpcionPuntajeFinalChange(valor: string): void {
    this.opcionPuntajeFinal = valor;
    this.puntajeFinalInput = this.getOpcionPuntajeActual().rank;
  }

  fijarPuntajeCero(): void {
    if (!this.puedeModificarPuntaje) return;
    this.onOpcionPuntajeFinalChange('0.0');
  }

  decrementarPuntaje(): void {
    if (!this.puedeModificarPuntaje) return;
    const idx = this.escalaPuntajes.findIndex(op => op.valor === this.opcionPuntajeFinal);
    if (idx > 0) {
      this.onOpcionPuntajeFinalChange(this.escalaPuntajes[idx - 1].valor);
    }
  }

  incrementarPuntaje(): void {
    if (!this.puedeModificarPuntaje) return;
    const idx = this.escalaPuntajes.findIndex(op => op.valor === this.opcionPuntajeFinal);
    if (idx !== -1 && idx < this.escalaPuntajes.length - 1) {
      this.onOpcionPuntajeFinalChange(this.escalaPuntajes[idx + 1].valor);
    }
  }

  getTipoDescargoDisplay(desc: DescargoDetalleDTO | null | undefined): string {
    if (!desc) return '—';
    if (desc.causal && desc.causal.trim() && desc.causal.trim() !== 'Otro') {
      return desc.causal.trim();
    }
    if (desc.causal === 'Otro' || desc.tipo === 'T03_EXTRAORDINARIO') return 'Otros';
    if (desc.tipo === 'T02_CERTIFICADO') return 'Descargo con Certificado';
    return desc.tipo || '—';
  }

  private normalizarPuntajeEspecialValor(
    valor: string | number | null | undefined
  ): 'LLAMADO_ATENCION' | 'FELICITACION' | null {
    if (valor === null || valor === undefined || valor === '') return null;
    if (valor === 'LLAMADO_ATENCION') return 'LLAMADO_ATENCION';
    if (valor === 'FELICITACION') return 'FELICITACION';
    const num = Number(valor);
    if (!Number.isNaN(num)) {
      if (Math.abs(num - (-0.25)) < 0.01 || Math.abs(num - (-0.33)) < 0.01) {
        return 'LLAMADO_ATENCION';
      }
      if (Math.abs(num - 0.25) < 0.01 || Math.abs(num - 0.33) < 0.01) {
        return 'FELICITACION';
      }
    }
    return null;
  }

  getPuntajeFinalInvolucradoDisplay(fila: InvolucradoJustificacion): string {
    const val =
      fila.descargo?.puntaje_ratificado ??
      fila.descargo?.decisiones_causal?.[0]?.puntaje_final ??
      fila.descargo?.valoraciones_t03?.[0]?.puntaje_final;
    if (val != null) {
      const especial = this.normalizarPuntajeEspecialValor(val);
      if (especial === 'LLAMADO_ATENCION') return 'Llamado de Atención';
      if (especial === 'FELICITACION') return 'Felicitación';
      const num = Number(val);
      if (!isNaN(num)) {
        return num > 0 ? `+${num}` : `${num}`;
      }
      return String(val);
    }
    const pts = this.getPuntajeFinalInvolucrado(fila);
    const especialFallback = this.normalizarPuntajeEspecialValor(pts);
    if (especialFallback === 'LLAMADO_ATENCION') return 'Llamado de Atención';
    if (especialFallback === 'FELICITACION') return 'Felicitación';
    if (pts === 0 && !fila.descargo) {
      if (this.isLlamadoAtencion(this.expedienteSeleccionado)) return 'Llamado de Atención';
      if (this.isFelicitacion(this.expedienteSeleccionado)) return 'Felicitación';
    }
    return pts > 0 ? `+${pts}` : `${pts}`;
  }

  getPuntajeFinalInvolucrado(fila: InvolucradoJustificacion): number {
    const val = fila.descargo?.puntaje_ratificado ?? fila.descargo?.decisiones_causal?.[0]?.puntaje_final;
    if (val != null) {
      if (val === 'LLAMADO_ATENCION') return 0;
      if (val === 'FELICITACION') return 0;
      const num = Number(val);
      if (!isNaN(num)) return num;
    }
    if (fila.descargo?.decisiones_causal && fila.descargo.decisiones_causal.length > 0) {
      const ultima = fila.descargo.decisiones_causal[0];
      if (ultima.decision === 'ACCEPTED') {
        return 0;
      }
      if (ultima.decision === 'REJECTED') {
        return this.expedienteSeleccionado?.puntos ?? 0;
      }
    }
    if (fila.descargo?.valoraciones_t03 && fila.descargo.valoraciones_t03.length > 0) {
      const valT03 = fila.descargo.valoraciones_t03[0];
      if (valT03.puntaje_final != null) {
        if (valT03.puntaje_final === 'LLAMADO_ATENCION' || valT03.puntaje_final === 'FELICITACION') return 0;
        const num = Number(valT03.puntaje_final);
        if (!isNaN(num)) return num;
      }
      if (valT03.resultado === 'ACCEPTED') return 0;
      if (valT03.resultado === 'REJECTED') return this.expedienteSeleccionado?.puntos ?? 0;
    }
    return this.expedienteSeleccionado?.puntos ?? 0;
  }

  verDescargo(fila: InvolucradoJustificacion): void {
    if (!this.expedienteSeleccionado || !fila.descargo) return;
    this.involucradoSeleccionado = fila;
    this.descartarBorradorT03();

    // Inicializar puntaje final y fundamento del descargo
    const pedido = this.expedienteSeleccionado.puntos ?? 0;
    let valorInicial = '0.0';
    if (fila.descargo.puntaje_ratificado != null) {
      valorInicial = String(fila.descargo.puntaje_ratificado);
    } else if (fila.descargo.decisiones_causal?.[0]) {
      valorInicial = String(this.getPuntajeFinalInvolucrado(fila));
    } else if (fila.descargo.valoraciones_t03?.[0]) {
      const valT03 = fila.descargo.valoraciones_t03[0];
      if (valT03.puntaje_final != null) {
        valorInicial = String(valT03.puntaje_final);
      } else if (valT03.resultado === 'ACCEPTED') {
        valorInicial = '0.0';
      } else {
        valorInicial =
          this.normalizarPuntajeEspecialValor(pedido) ??
          this.expedienteSeleccionado?.puntaje_solicitado ??
          Number(pedido).toFixed(1);
      }
    } else {
      if (this.expedienteSeleccionado?.puntaje_solicitado) {
        valorInicial = this.expedienteSeleccionado.puntaje_solicitado;
      } else if (Number(pedido) === -0.25) {
        valorInicial = 'LLAMADO_ATENCION';
      } else if (Number(pedido) === 0.25) {
        valorInicial = 'FELICITACION';
      } else {
        valorInicial =
          this.normalizarPuntajeEspecialValor(pedido) ??
          this.expedienteSeleccionado?.puntaje_solicitado ??
          Number(pedido).toFixed(1);
      }
    }

    const especialInicial = this.normalizarPuntajeEspecialValor(valorInicial);
    if (especialInicial) {
      valorInicial = especialInicial;
    } else if (valorInicial === '0.0' || valorInicial === '0') {
      // mantiene '0.0' / '0'
    }

    const match = this.escalaPuntajes.find(
      op => op.valor === valorInicial || (!isNaN(Number(op.valor)) && !isNaN(Number(valorInicial)) && Number(op.valor) === Number(valorInicial))
    );
    this.opcionPuntajeFinal = match ? match.valor : valorInicial;
    const num = Number(this.opcionPuntajeFinal);
    this.puntajeFinalInput = isNaN(num) ? 0 : num;

    const ultimaDecision = fila.descargo.decisiones_causal?.[0];
    const ultimaValT03 = fila.descargo.valoraciones_t03?.[0];
    this.fundamentoPuntajeInput = ultimaDecision?.fundamento || ultimaValT03?.fundamento || '';

    if (ultimaValT03?.antecedentes && ultimaValT03.antecedentes.length > 0) {
      this.antecedentesT03 = ultimaValT03.antecedentes.map(a => {
        const found = this.catalogoExpedientesModal.find(cat => cat.id === a.expediente_id);
        return found || {
          id: a.expediente_id,
          numero: a.numero,
          fecha_emision: '',
          motivo: 'Expediente antecedente',
          reglamento_invocado: '—'
        };
      });
    }

    this.modalDetalleAbierto = false;
    this.modalDescargoAbierto = true;
    this.scrollLock.lock();
    this.enfocarModalActivo();
  }

  getEncabezadoModalDescargo(): string {
    if (!this.expedienteSeleccionado || !this.involucradoSeleccionado) {
      return 'Descargo';
    }
    const expId = this.expedienteSeleccionado.id ?? this.expedienteSeleccionado.numero;
    const nroSocio = this.involucradoSeleccionado.numero_socio ?? 'S/D';
    const nombre = this.getNombreCompletoInvolucrado(this.involucradoSeleccionado);
    return `Descargo exp ${expId} y ${nroSocio}, ${nombre}`;
  }

  /** SCRUM-53 CA1: la valoración de un descargo T03 siempre exige fundamento explícito. */
  esDescargoT03(): boolean {
    return this.involucradoSeleccionado?.descargo?.tipo === 'T03_EXTRAORDINARIO';
  }

  /** Mínimo del fundamento: 20 caracteres en T03 (SCRUM-53) y 10 en T02 (spec 006). */
  minimoFundamento(): number {
    return this.esDescargoT03() ? 20 : 10;
  }

  esFundamentoObligatorio(): boolean {
    if (this.esDescargoT03()) return true;
    const pedido = Number(this.expedienteSeleccionado?.puntos || 0);
    const actual = this.getOpcionPuntajeActual();
    if (this.puntajeFinalInput !== null && Number(this.puntajeFinalInput) !== actual.rank &&
        actual.valor !== 'LLAMADO_ATENCION' && actual.valor !== 'FELICITACION') {
      return Number(this.puntajeFinalInput) < pedido;
    }
    return actual.rank < pedido;
  }

  puedeGuardarDescargo(): boolean {
    if (this.guardandoDescargo) return false;
    if (this.esFundamentoObligatorio()) {
      return !!this.fundamentoPuntajeInput && this.fundamentoPuntajeInput.trim().length >= this.minimoFundamento();
    }
    return true;
  }

  guardarYVolverDescargo(): void {
    const descargo = this.involucradoSeleccionado?.descargo;
    const exp = this.expedienteSeleccionado;
    if (!exp || !descargo || this.guardandoDescargo) return;

    const pedido = Number(exp.puntos ?? 0);
    const actual = this.getOpcionPuntajeActual();
    const puntajeFinalPayload: string | number =
      actual.valor === 'LLAMADO_ATENCION' || actual.valor === 'FELICITACION'
        ? actual.valor
        : (this.puntajeFinalInput !== null && Number(this.puntajeFinalInput) !== actual.rank
            ? Number(this.puntajeFinalInput)
            : Number(actual.valor));

    const fundamento = (this.fundamentoPuntajeInput || '').trim();

    if (this.esFundamentoObligatorio() && fundamento.length < this.minimoFundamento()) {
      this.notifications.warning(this.esDescargoT03()
        ? 'La fundamentación escrita es obligatoria (mínimo 20 caracteres) para valorar un descargo T03.'
        : 'La fundamentación escrita es obligatoria (mínimo 10 caracteres) cuando el puntaje final es menor al pedido original.'
      );
      return;
    }

    this.guardandoDescargo = true;
    this.cdr?.markForCheck();
    const decision: DecisionCausal =
      actual.rank >= pedido && actual.rank >= 0 ? 'ACCEPTED' : (descargo.regla_sugerida || 'ACCEPTED');

    const payload: RegistrarDecisionCausalPayload = {
      decision,
      fundamento,
      puntaje_final: puntajeFinalPayload,
      evidencia_ids: (descargo.evidencias || []).map(ev => ev.id)
    };
    if (this.esDescargoT03()) {
      // SCRUM-53 CA2 (SCRUM-138 R53-1): los antecedentes citados se guardan con la valoración.
      payload.antecedente_ids = this.antecedentesT03.map(a => a.id);
    }

    this.expedienteApi.registrarDecisionCausal(exp.id, descargo.id, payload).pipe(takeUntil(this.destroy$)).subscribe({
      next: (resp) => {
        this.guardandoDescargo = false;
        descargo.leido = true;
        descargo.puntaje_ratificado = puntajeFinalPayload;
        if (resp) {
          const { valoracion_t03, ...decisionRegistrada } = resp;
          descargo.decisiones_causal = [decisionRegistrada, ...(descargo.decisiones_causal || [])];
          if (valoracion_t03) {
            descargo.valoraciones_t03 = [valoracion_t03, ...(descargo.valoraciones_t03 || [])];
          }
        }
        this.notifications.success('Evaluación del descargo guardada con éxito.');
        this.volverADetalleDesdeDescargo();
        this.cdr?.markForCheck();
      },
      error: (err) => {
        this.guardandoDescargo = false;
        // Ante cualquier falla la evaluación no quedó registrada: se informa el error
        // y el modal sigue abierto para reintentar (SCRUM-138 R53-2).
        this.notifications.error(
          httpErrorMessage(err, 'No se pudo guardar la evaluación del descargo. Intentá nuevamente.')
        );
        this.cdr?.markForCheck();
      }
    });
  }

  volverADetalleDesdeDescargo(): void {
    this.descartarBorradorT03();
    this.modalDescargoAbierto = false;
    this.involucradoSeleccionado = null;
    this.modalDetalleAbierto = true;
    this.enfocarModalActivo();
  }

  abrirResolucion(exp: Expediente): void {
    this.expedienteSeleccionado = exp;
    this.modalDescargoAbierto = false;
    this.modalResolucionAbierto = true;
    this.scrollLock.lock();
    this.enfocarModalActivo();
  }

  formatSolicitante(exp: Expediente | null): string {
    if (!exp) return 'Comisión Directiva';
    const creador = (exp.creador || '').trim();
    if (creador) {
      // Si ya viene en formato "Apellido, Nombre (Legajo)" o "Nombre (Legajo)"
      const match = /^(.+?)\s*\((.+?)\)$/.exec(creador);
      if (match) {
        const nombrePart = match[1].trim();
        const legajoPart = match[2].trim();
        return `${legajoPart} - ${nombrePart}`;
      }
      return creador;
    }
    return exp.solicitante || 'Comisión Directiva';
  }
}
