import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  Input,
  NgZone,
  OnInit,
  OnDestroy,
  Optional,
  Renderer2,
  ViewChild
} from '@angular/core';
import { PageEvent } from '@angular/material/paginator';
import { TribunalDataService, Expediente, LogJustificativo } from '../services/tribunal-data.service';
import { AuthService } from '../services/auth.service';
import { NotificationService, httpErrorMessage } from '../services/notification.service';
import {
  AntecedenteT03DTO,
  ExpedienteApiService,
  EvidenciaMetadata,
  DescargoVersionDto,
  HistorialT01DTO,
  MiSaldoDTO,
  OperacionDescargo,
  PeriodoApelacionDTO,
  ResolucionPublicadaDTO
} from '../services/expediente-api.service';
import { Subject, Subscription, interval } from 'rxjs';
import { distinctUntilChanged, takeUntil } from 'rxjs/operators';
import { formatCaseNumber, humanizeEstado } from '../utils/case-number.util';
import {
  parseReglamentoCite,
  parseReglamentosList,
  ReglamentoCiteView
} from '../utils/reglamento-format.util';
import { ModalScrollLockService } from '../services/modal-scroll-lock.service';
import { AdminApiService } from '../services/admin-api.service';
import {
  PLAZO_DESCARGO_INICIAL,
  ParametrosVigentesService
} from '../services/parametros-vigentes.service';
import { UMBRALES_INICIALES, UmbralesVigentes, nivelSaldo } from '../ranking-socios/ranking-thresholds';
import { TrackByUtils } from '../utils/track-by.util';

const DEADLINE_DATE_FORMATTER = new Intl.DateTimeFormat('es-AR', {
  timeZone: 'America/Argentina/Buenos_Aires',
  weekday: 'long',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false
});

/** Expediente que «Ver expediente» de Mis convocatorias pide resaltar (RF-71). */
export interface ExpedienteAResaltar {
  id: number | string;
  numero: string | null;
}

@Component({
  selector: 'app-mis-expedientes',
  templateUrl: './mis-expedientes.component.html',
  styleUrls: ['./mis-expedientes.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class MisExpedientesComponent implements OnInit, OnDestroy {
  /**
   * Expediente a resaltar al llegar desde «Ver expediente» de Mis convocatorias (RF-71, prototipo PR-3).
   * Es opcional: sin él, la pantalla funciona igual que siempre (RF-74).
   */
  @Input() set resaltarExpediente(valor: ExpedienteAResaltar | null) {
    this.resaltadoPendiente = valor;
    if (valor && this.listaCargada) {
      this.aplicarResaltado();
    }
  }
  get resaltarExpediente(): ExpedienteAResaltar | null {
    return this.resaltadoPendiente;
  }
  expedienteResaltadoId: string | null = null;
  private resaltadoPendiente: ExpedienteAResaltar | null = null;
  private listaCargada = false;

  private readonly destroy$ = new Subject<void>();
  private readonly activeTimers = new Set<number>();
  private _expedientesOrdenadosCache: Expediente[] | null = null;

  private scheduleTimer(fn: () => void, delayMs: number): void {
    const id = window.setTimeout(() => {
      this.activeTimers.delete(id);
      fn();
    }, delayMs);
    this.activeTimers.add(id);
  }

  markOrdenadosDirty(): void {
    this._expedientesOrdenadosCache = null;
  }

  readonly trackByExpediente = (index: number, item: Expediente): string =>
    TrackByUtils.byExpediente(index, item);
  readonly trackById = (index: number, item: any): string =>
    TrackByUtils.byId(index, item);
  readonly trackByValue = (index: number, item: any): string =>
    TrackByUtils.byValue(index, item);
  readonly trackByAdecuacion = (index: number, a: any): string =>
    a?.version ? String(a.version) : TrackByUtils.byId(index, a);
  readonly trackByEvidencia = (index: number, ev: any): string =>
    ev?.id ? String(ev.id) : (ev?.nombre_original || ev?.name || String(index));
  readonly trackByLog = (index: number, log: any): string =>
    log?.id ? String(log.id) : `${log?.timestamp || ''}_${log?.operacion || ''}_${index}`;
  readonly trackByTexto = (_index: number, texto: string): string => texto;
  readonly trackByImpacto = (index: number, impacto: { numero_socio: string }): string =>
    impacto.numero_socio || String(index);
  readonly trackByFirmante = (index: number, firmante: { etiqueta: string }): string =>
    firmante.etiqueta || String(index);
  readonly trackByFile = (index: number, file: any): string =>
    file ? (file.name + '_' + file.size) : String(index);

  private _misExpedientes: Expediente[] = [];
  get misExpedientes(): Expediente[] {
    return this._misExpedientes;
  }
  set misExpedientes(v: Expediente[]) {
    this._misExpedientes = v;
    this.markOrdenadosDirty();
  }

  socioActual = '';
  saldoNeto = 0;
  felicitaciones = 0;
  llamadosAtencion = 0;

  // Publicación oficial protegida de la resolución (Spec 011, S5-02.3)
  modalResolucionAbierto = false;
  @ViewChild('dialogoResolucion') dialogoResolucion?: ElementRef<HTMLElement>;
  private readonly cancelarResolucion$ = new Subject<void>();
  private focoPrevioResolucion: HTMLElement | null = null;
  resolucionPublicada: ResolucionPublicadaDTO | null = null;
  cargandoResolucion = false;
  descargandoResolucionPdf = false;

  // Ordenamiento y paginación server-side de tabla
  columnaOrden = 'numero';
  ordenAscendente = true;
  filtroTab: 'todos' | 'en_tramite' | 'resueltos' = 'todos';
  paginaActual = 1;
  tamanoPagina = 20;
  totalRegistros = 0;
  readonly pageSizeOptions = [10, 20, 50, 100];
  serverPaginated = false;

  setFiltroTab(tab: 'todos' | 'en_tramite' | 'resueltos'): void {
    this.filtroTab = tab;
    this.paginaActual = 1;
    this.markOrdenadosDirty();
    if (this.serverPaginated) {
      this.cargarMisExpedientes();
    }
  }

  get cantidadEnTramite(): number {
    return this.misExpedientes.filter((e) => e.estado !== 'emitido').length;
  }

  get cantidadResueltos(): number {
    return this.misExpedientes.filter((e) => e.estado === 'emitido').length;
  }

  // Modal T02/T03
  modalAbierto = false;
  expedienteSeleccionado: Expediente | null = null;
  tipoDescargo: 'T02_CERTIFICADO' | 'T03_EXTRAORDINARIO' = 'T02_CERTIFICADO';
  causalSeleccionada = 'Examen Académico Universitario en UTN FRC';
  nombreArchivo = '';
  archivosSeleccionados: File[] = [];
  evidenciasExistentes: any[] = [];
  subiendoArchivos = false;
  // Límites vigentes del panel de administración (Spec 010); 5 y 5 MB hasta que respondan.
  LIMITE_DOCUMENTOS = 5;
  MAX_MB = 5;
  /** Parámetros vigentes (Spec 012): umbrales de saldo y plazo de descargo. */
  umbrales: UmbralesVigentes = { ...UMBRALES_INICIALES };
  plazoDescargoDias = PLAZO_DESCARGO_INICIAL;
  get MAX_BYTES(): number { return this.MAX_MB * 1024 * 1024; }
  readonly MAX_CARACTERES_JUSTIFICACION = 5000; // Igual al límite del T01 (decisión del PO)
  relatoTexto = '';
  esEdicion = false;
  expedientesReferenciadosDescargo: AntecedenteT03DTO[] = [];
  modalExpedientesDescargoAbierto = false;
  catalogoExpedientesDescargo: AntecedenteT03DTO[] = [];
  cargandoCatalogoExpedientesDescargo = false;
  catalogoExpedientesDescargoCargado = false;

  isDragging = false;

  // Modal propio de Confirmación
  modalConfirmacionAbierto = false;
  modalConfirmacionTitulo = '';
  modalConfirmacionMensaje = '';
  modalConfirmacionAccion: (() => void) | null = null;

  // Temporizador dinámico para cuenta regresiva (CA3)
  private tickerSub: Subscription | null = null;
  ahoraMs: number = Date.now();

  private subs: Subscription[] = [];
  private _reglamentosCitasKey = '';
  private _reglamentosCitasCache: ReglamentoCiteView[] = [];
  private scrollBloqueadoLocal = false;

  constructor(
    public dataService: TribunalDataService,
    private auth: AuthService,
    private renderer: Renderer2,
    private notifications: NotificationService,
    private expedienteApi: ExpedienteApiService,
    private scrollLock: ModalScrollLockService,
    private adminApi: AdminApiService,
    private parametros: ParametrosVigentesService,
    private cdr: ChangeDetectorRef,
    @Optional() private ngZone?: NgZone
  ) {}

  cargarParametrosVigentes(): void {
    this.parametros
      .umbrales()
      .pipe(takeUntil(this.destroy$))
      .subscribe(umbrales => {
        this.umbrales = umbrales;
        this.cdr?.markForCheck();
      });
    this.parametros
      .plazoDescargoDiasHabiles()
      .pipe(takeUntil(this.destroy$))
      .subscribe(dias => {
        this.plazoDescargoDias = dias;
        this.cdr?.markForCheck();
      });
  }

  cargarLimitesAdjuntos(): void {
    this.adminApi.obtenerLimitesAdjuntos().pipe(takeUntil(this.destroy$)).subscribe({
      next: limites => {
        this.LIMITE_DOCUMENTOS = limites.cantidad_maxima;
        this.MAX_MB = limites.tamano_maximo_mb;
        this.cdr?.markForCheck();
      },
      error: () => { /* Rigen los valores iniciales; el servidor valida igual. */ }
    });
  }

  ngOnInit(): void {
    this.cargarLimitesAdjuntos();
    this.cargarParametrosVigentes();
    const subPerfil = this.auth.perfil$
      .pipe(
        distinctUntilChanged((a, b) =>
          (a?.legajo ?? '') === (b?.legajo ?? '') &&
          (a?.first_name ?? '') === (b?.first_name ?? '') &&
          (a?.last_name ?? '') === (b?.last_name ?? '') &&
          (a?.role ?? '') === (b?.role ?? '')
        ),
        takeUntil(this.destroy$)
      )
      .subscribe(perfil => {
        this.socioActual = perfil ? `${perfil.first_name} ${perfil.last_name}` : '';
        this.cargarMisExpedientes();
        this.cargarSaldo();
        this.cdr?.markForCheck();
      });
    this.subs.push(subPerfil);

    // Actualizador dinámico del reloj fuera de NgZone para evitar detección global cada 1s sin plazos activos
    const startTicker = () => {
      this.tickerSub = interval(1000).pipe(takeUntil(this.destroy$)).subscribe(() => {
        if (this.modalAbierto || this.modalResolucionAbierto) {
          return;
        }
        const hayPlazoActivo =
          this.modalDetalleAbierto ||
          this.misExpedientes.some(
            e => (e.estado === 'justificando' && !this.esPlazoVencido(e)) || (e.esT01 && e.estado !== 'emitido')
          );
        if (!hayPlazoActivo) {
          return;
        }
        const actualizar = () => {
          this.ahoraMs = Date.now();
          this.cdr?.markForCheck();
        };
        if (this.ngZone) {
          this.ngZone.run(actualizar);
        } else {
          actualizar();
        }
      });
    };
    if (this.ngZone) {
      this.ngZone.runOutsideAngular(startTicker);
    } else {
      startTicker();
    }
  }

  private buildServerOrdering(): string {
    const campoMap: Record<string, string> = {
      numero: 'numero',
      titulo: 'titulo',
      fechaCreacion: 'created_at',
      fecha: 'created_at',
      puntos: 'puntos',
      urgencia: 'urgencia',
      estado: 'estado',
      involucrados: 'created_at',
    };
    const campo = campoMap[this.columnaOrden] || 'created_at';
    return this.ordenAscendente ? campo : `-${campo}`;
  }

  onPageChange(event: PageEvent): void {
    const sizeChanged = event.pageSize !== this.tamanoPagina;
    this.tamanoPagina = event.pageSize;
    this.paginaActual = sizeChanged ? 1 : event.pageIndex + 1;
    this.markOrdenadosDirty();
    if (this.serverPaginated || sizeChanged || this.totalRegistros > this.misExpedientes.length) {
      this.cargarMisExpedientes();
    }
  }

  /**
   * Solo el backend decide qué causas son del socio (aislamiento, Spec 011 RF-09):
   * una respuesta vacía o fallida nunca se reemplaza por otra lista local.
   */
  cargarMisExpedientes(): void {
    this.expedienteApi
      .listarMisExpedientes({
        page: this.paginaActual,
        page_size: this.tamanoPagina,
        ordering: this.buildServerOrdering(),
        estado: this.filtroTab === 'resueltos' ? 'emitido' : undefined,
        estado_ne: this.filtroTab === 'en_tramite' ? 'emitido' : undefined,
      })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (expedientesApi: any) => {
          const isArrayResp = Array.isArray(expedientesApi);
          const items = isArrayResp
            ? expedientesApi
            : (expedientesApi?.results ?? []);
          const countVal =
            !isArrayResp && typeof expedientesApi?.count === 'number'
              ? expedientesApi.count
              : items.length;
          this.totalRegistros = countVal;
          this.serverPaginated =
            !isArrayResp && typeof expedientesApi?.count === 'number';

          this.misExpedientes = Array.isArray(items)
            ? items.map((e: any) => this.mapearExpedienteApi(e))
            : [];
          this.sincronizarDetalleAbierto();
          this.listaCargada = true;
          this.aplicarResaltado();
          this.cdr?.markForCheck();
        },
        error: err => {
          this.serverPaginated = false;
          this.misExpedientes = [];
          this.totalRegistros = 0;
          this.notifications.error(httpErrorMessage(err, 'No se pudieron cargar tus expedientes.'));
          this.cdr?.markForCheck();
        }
      });
  }

  /** Resalta una sola vez el expediente indicado, lo lleva a la vista y lo explica (RF-71). */
  private aplicarResaltado(): void {
    const destino = this.resaltadoPendiente;
    if (!destino) {
      return;
    }
    this.resaltadoPendiente = null;
    const id = String(destino.id);
    const numero = formatCaseNumber(destino.numero) || 'indicado';
    if (!this.expedientesPaginados.some(e => e.id === id)) {
      this.notifications.info(
        `El expediente ${numero} está en otra página de tu lista. Usá la paginación o el orden para encontrarlo.`
      );
      return;
    }
    this.expedienteResaltadoId = id;
    this.cdr?.markForCheck();
    this.notifications.info(
      `Este es el expediente ${numero}, generado por la convocatoria. Abrí su detalle para ver el estado o presentar el descargo.`
    );
    // Después del render: la fila recibe el foco (lectores de pantalla) y queda centrada.
    this.scheduleTimer(() => {
      const fila = document.querySelector<HTMLElement>(`tr[data-expediente-id="${CSS.escape(id)}"]`);
      if (!fila) {
        return;
      }
      const reducirMovimiento = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
      fila.focus({ preventScroll: true });
      fila.scrollIntoView({ block: 'center', behavior: reducirMovimiento ? 'auto' : 'smooth' });
    }, 0);
    // El recuadro dura lo mismo que el aviso; el foco queda en la fila.
    this.scheduleTimer(() => {
      if (this.expedienteResaltadoId === id) {
        this.quitarResaltado();
      }
    }, this.notifications.duration ?? 10000);
  }

  private quitarResaltado(): void {
    if (this.expedienteResaltadoId === null) {
      return;
    }
    this.expedienteResaltadoId = null;
    this.cdr?.markForCheck();
  }

  /** Saldo y llamados/felicitaciones pendientes del libro mayor (Spec 011, RF-12). */
  cargarSaldo(): void {
    this.expedienteApi.obtenerMiSaldo().pipe(takeUntil(this.destroy$)).subscribe({
      next: saldo => {
        this.aplicarSaldo(saldo);
        this.cdr?.markForCheck();
      },
      error: err => this.notifications.error(httpErrorMessage(err, 'No se pudo cargar tu saldo de puntos.'))
    });
  }

  aplicarSaldo(saldo: MiSaldoDTO): void {
    const valor = Number(saldo.saldo);
    this.saldoNeto = isNaN(valor) ? 0 : valor;
    this.felicitaciones = saldo.felicitaciones_pendientes ?? 0;
    this.llamadosAtencion = saldo.llamados_pendientes ?? 0;
  }

  /** Puntos que se muestran en la columna: los aplicados si la causa está emitida, si no los pedidos. */
  puntosVisibles(exp: Expediente): number {
    if (exp.estado === 'emitido' && exp.puntosAplicados !== null && exp.puntosAplicados !== undefined) {
      return exp.puntosAplicados;
    }
    return Number(exp.puntos || 0);
  }

  tieneImpactoAplicado(exp: Expediente): boolean {
    return exp.estado === 'emitido' && exp.puntosAplicados !== null && exp.puntosAplicados !== undefined;
  }

  abrirResolucionPublicada(exp: Expediente, disparador?: EventTarget | null): void {
    // Una nueva apertura descarta cualquier respuesta anterior aún en vuelo.
    this.cancelarResolucion$.next();
    this.focoPrevioResolucion = (disparador instanceof HTMLElement ? disparador : null)
      ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    this.modalResolucionAbierto = true;
    this.resolucionPublicada = null;
    this.cargandoResolucion = true;
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
    this.programarFocoResolucion();
    this.expedienteApi.obtenerResolucionPublicada(exp.id)
      .pipe(takeUntil(this.cancelarResolucion$), takeUntil(this.destroy$))
      .subscribe({
        next: publicacion => {
          this.resolucionPublicada = publicacion;
          this.cargandoResolucion = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          this.cerrarResolucionPublicada();
          this.notifications.error(httpErrorMessage(err, 'No se pudo abrir la resolución.'));
        }
      });
  }

  cerrarResolucionPublicada(): void {
    this.cancelarResolucion$.next();
    this.modalResolucionAbierto = false;
    this.resolucionPublicada = null;
    this.cargandoResolucion = false;
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
    const foco = this.focoPrevioResolucion;
    this.focoPrevioResolucion = null;
    if (foco && document.contains(foco)) {
      this.scheduleTimer(() => foco.focus(), 0);
    }
  }

  /** Esc cierra sólo la publicación, no el modal de detalle que queda debajo. */
  onEscapeResolucion(event: Event): void {
    event.stopPropagation();
    this.cerrarResolucionPublicada();
  }

  private programarFocoResolucion(): void {
    this.scheduleTimer(() => this.dialogoResolucion?.nativeElement.focus(), 0);
  }

  descargarResolucionPdf(): void {
    const publicacion = this.resolucionPublicada;
    if (!publicacion || this.descargandoResolucionPdf) return;
    this.descargandoResolucionPdf = true;
    this.cdr?.markForCheck();
    this.expedienteApi.descargarResolucionPublicadaPdf(publicacion.expediente_id).pipe(takeUntil(this.destroy$)).subscribe({
      next: blob => {
        this.descargandoResolucionPdf = false;
        this.cdr?.markForCheck();
        const url = URL.createObjectURL(blob);
        const enlace = document.createElement('a');
        enlace.href = url;
        enlace.download = nombreArchivoResolucion(publicacion.expediente_numero);
        enlace.rel = 'noopener';
        enlace.style.display = 'none';
        document.body.appendChild(enlace);
        enlace.click();
        enlace.remove();
        // Se libera la URL después de que el navegador tomó la descarga.
        this.scheduleTimer(() => URL.revokeObjectURL(url), 30000);
      },
      error: err => {
        this.descargandoResolucionPdf = false;
        this.cdr?.markForCheck();
        void mensajeErrorDescarga(err).then(mensaje => this.notifications.error(mensaje));
      }
    });
  }

  getMedidaLabel(medida: string | null | undefined): string {
    if (medida === 'LLAMADO_ATENCION') return 'Llamado de atención';
    if (medida === 'FELICITACION') return 'Felicitación';
    return '';
  }

  formatPuntos(valor: string | number | null | undefined): string {
    const numero = Number(valor ?? 0);
    if (isNaN(numero)) return '0 pts';
    return `${numero > 0 ? '+' : ''}${numero} pts`;
  }

  /** El detalle abierto es una copia: se reapunta a la lista recién recibida para que botones y avisos reflejen el backend. */
  private sincronizarDetalleAbierto(): void {
    if (!this.expedienteDetalle) return;
    const actualizado = this.misExpedientes.find(e => e.id === this.expedienteDetalle!.id);
    if (actualizado) {
      this.expedienteDetalle = actualizado;
    }
  }

  private mapearExpedienteApi(raw: any): Expediente {
    const tieneDescargoReal = Boolean(
      raw.descargo_presentado && (
        (raw.descargo_texto && raw.descargo_texto.trim().length > 0) ||
        raw.descargo_causal ||
        raw.descargo_archivo ||
        (raw.evidencias && raw.evidencias.length > 0)
      )
    );

    const descargoObj = tieneDescargoReal ? {
      tipo: raw.descargo_tipo || 'T02_CERTIFICADO',
      causal: raw.descargo_causal,
      archivo: raw.descargo_archivo,
      texto: raw.descargo_texto || '',
      fecha: raw.descargo_presentado_at || raw.created_at || '',
      evidencias: raw.evidencias || [],
      expedientes_referenciados: Array.isArray(raw.descargo_expedientes_referenciados)
        ? raw.descargo_expedientes_referenciados
        : (Array.isArray(raw.descargo?.expedientes_referenciados) ? raw.descargo.expedientes_referenciados : []),
      expedientes_referenciados_detalle: Array.isArray(raw.descargo_expedientes_referenciados_detalle)
        ? raw.descargo_expedientes_referenciados_detalle
        : (Array.isArray(raw.descargo?.expedientes_referenciados_detalle) ? raw.descargo.expedientes_referenciados_detalle : [])
    } : undefined;

    const justificacionAprobada = Boolean(
      raw.justificacion_aprobada ||
      (raw.descargo_presentado && (raw.estado === 'emitido' || raw.descargo?.puntaje_ratificado === 0)) ||
      (raw.descargos && raw.descargos.some((d: any) => d.puntaje_ratificado === 0))
    );

    const perfilActual = this.auth.getCurrentUser();
    const legajoActual = perfilActual?.legajo ? String(perfilActual.legajo).trim() : '';
    const nroSocioActual = perfilActual?.numero_socio ?? null;
    const descargoExcluido = Array.isArray(raw.descargos)
      ? raw.descargos.find((d: any) => d?.esta_excluido && (
          raw.descargos.length === 1 ||
          (legajoActual && String(d?.socio_legajo || '').trim() === legajoActual)
        ))
      : null;
    const socioExcluido = Array.isArray(raw.socios)
      ? raw.socios.find((s: any) => s?.esta_excluido && (
          (nroSocioActual != null && s?.numero_socio === nroSocioActual) ||
          (legajoActual && String(s?.legajo || '').trim() === legajoActual)
        ))
      : null;
    const estaExcluido = Boolean(raw.esta_excluido || descargoExcluido?.esta_excluido || socioExcluido?.esta_excluido);
    const motivoExclusion = String(
      raw.motivo_exclusion ||
      descargoExcluido?.motivo_exclusion ||
      socioExcluido?.motivo_exclusion ||
      ''
    ).trim();

    return {
      id: String(raw.id),
      numero: raw.numero,
      socio: raw.socio_nombre || '',
      legajo: raw.socio_legajo || '',
      subcomision: raw.subcomision || 'General',
      motivo: raw.motivo || '',
      titulo: raw.titulo || raw.motivo || '',
      razon: raw.razon || raw.motivo || '',
      solicitante: raw.solicitante || raw.creador || '',
      creador: raw.creador || raw.solicitante || '',
      fechaCreacion: raw.created_at || '',
      estado: (() => {
        const limiteMs = raw.plazo_limite_at ? new Date(raw.plazo_limite_at).getTime() : 0;
        const vencido = (limiteMs > 0 && !isNaN(limiteMs))
          ? Date.now() > limiteMs
          : (raw.horas_restantes !== undefined && raw.horas_restantes <= 0 && raw.plazo_limite_at);
        return ((raw.estado || '').toLowerCase().trim() === 'justificando' && vencido)
          ? 'revision_resolucion'
          : raw.estado;
      })(),
      urgencia: raw.urgencia,
      horasRestantes: raw.horas_restantes ?? 0,
      tipo: (raw.puntos || 0) < 0 ? 'falta' : 'merito',
      puntos: raw.puntos || 0,
      esFelicitacion: this.esExpedienteFelicitacion(raw),
      esLlamado: this.esExpedienteLlamado(raw),
      puntaje_solicitado: raw.puntaje_solicitado || null,
      puntajeSolicitado: raw.puntaje_solicitado || null,
      puntosAplicados: raw.puntos_aplicados !== null && raw.puntos_aplicados !== undefined
        ? Number(raw.puntos_aplicados)
        : null,
      medidaAplicada: raw.medida_aplicada ?? null,
      justificacionAprobada: justificacionAprobada,
      plazoInicioAt: raw.plazo_inicio_at,
      plazoLimiteAt: raw.plazo_limite_at,
      esT01: !!raw.es_t01,
      estaExcluido,
      motivoExclusion,
      descargoPresentado: raw.descargo_presentado,
      descargo: descargoObj,
      evidencias: raw.evidencias || [],
      cantidadSocios: raw.socios ? raw.socios.length : 1,
      sociosInvolucrados: raw.socios || [],
      reglamento_asociado: raw.reglamento_asociado || raw.reglamentoAsociado || '',
      reglamentoAsociado: raw.reglamento_asociado || raw.reglamentoAsociado || '',
      reglamentos_respaldantes: Array.isArray(raw.reglamentos_respaldantes)
        ? raw.reglamentos_respaldantes
        : Array.isArray(raw.reglamentosRespaldantes)
        ? raw.reglamentosRespaldantes
        : [],
      reglamentosRespaldantes: Array.isArray(raw.reglamentos_respaldantes)
        ? raw.reglamentos_respaldantes
        : Array.isArray(raw.reglamentosRespaldantes)
        ? raw.reglamentosRespaldantes
        : []
    };
  }

  private esExpedienteFelicitacion(rawOrExp: any): boolean {
    if (!rawOrExp) return false;
    if (rawOrExp.esFelicitacion || rawOrExp.es_felicitacion) return true;
    const solicitado = rawOrExp.puntaje_solicitado ?? rawOrExp.puntajeSolicitado;
    if (solicitado === 'FELICITACION') return true;
    const pts = Number(rawOrExp.puntos);
    return !Number.isNaN(pts) && (Math.abs(pts - 0.25) < 0.01 || Math.abs(pts - 0.33) < 0.01);
  }

  private esExpedienteLlamado(rawOrExp: any): boolean {
    if (!rawOrExp) return false;
    if (rawOrExp.esLlamado || rawOrExp.es_llamado) return true;
    const solicitado = rawOrExp.puntaje_solicitado ?? rawOrExp.puntajeSolicitado;
    if (solicitado === 'LLAMADO_ATENCION') return true;
    const pts = Number(rawOrExp.puntos);
    return !Number.isNaN(pts) && (Math.abs(pts - (-0.25)) < 0.01 || Math.abs(pts - (-0.33)) < 0.01);
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.cancelarResolucion$.next();
    this.cancelarResolucion$.complete();
    this.activeTimers.forEach(id => window.clearTimeout(id));
    this.activeTimers.clear();
    if (this.tickerSub) {
      this.tickerSub.unsubscribe();
      this.tickerSub = null;
    }
    this.subs.forEach(s => s.unsubscribe());
    this.scrollBloqueadoLocal = false;
    this.scrollLock.reset();
    this.removerScrollBloqueo();
  }

  /**
   * Determina si el expediente tiene su plazo vencido según el timestamp del límite.
   */
  esPlazoVencido(exp: Expediente): boolean {
    if (!exp.plazoLimiteAt) {
      return exp.horasRestantes <= 0;
    }
    const limiteMs = new Date(exp.plazoLimiteAt).getTime();
    return this.ahoraMs > limiteMs;
  }

  /**
   * Formato de fecha exacta de vencimiento: "Vence: Jueves 15/10/2026 - 18:00 hs".
   */
  getDeadlineLabel(exp: Expediente): string {
    if (!exp.plazoLimiteAt) {
      return 'Vencimiento no fijado';
    }
    const d = new Date(exp.plazoLimiteAt);
    if (isNaN(d.getTime())) {
      return 'Fecha inválida';
    }
    const parts = DEADLINE_DATE_FORMATTER.formatToParts(d);
    const map: { [key: string]: string } = {};
    parts.forEach(p => (map[p.type] = p.value));
    const rawWeekday = map['weekday'] || '';
    const diaNom = rawWeekday.charAt(0).toUpperCase() + rawWeekday.slice(1);

    return `Vence: ${diaNom} ${map['day']}/${map['month']}/${map['year']} - ${map['hour']}:${map['minute']} hs`;
  }

  // Modal Detalle
  private _modalDetalleAbierto = false;
  get modalDetalleAbierto(): boolean {
    return this._modalDetalleAbierto;
  }
  set modalDetalleAbierto(val: boolean) {
    this._modalDetalleAbierto = val;
    this.cdr?.markForCheck();
  }

  private _expedienteDetalle: Expediente | null = null;
  get expedienteDetalle(): Expediente | null {
    return this._expedienteDetalle;
  }
  set expedienteDetalle(val: Expediente | null) {
    this._expedienteDetalle = val;
    this.cdr?.markForCheck();
  }
  reglamentoExpandidoModal: string | null = null;

  /** Historial inmutable del descargo, proveniente del backend (no del estado local). */
  historialDescargo: LogJustificativo[] = [];

  getReglamentosCitas(exp: Expediente | null | undefined): ReglamentoCiteView[] {
    if (!exp) return [];
    const list =
      exp.reglamentos_respaldantes && exp.reglamentos_respaldantes.length > 0
        ? exp.reglamentos_respaldantes
        : exp.reglamentosRespaldantes;
    const single = exp.reglamento_asociado || exp.reglamentoAsociado;
    const key = `${exp.id ?? ''}|${(list || []).join('||')}|${single ?? ''}`;
    if (key !== this._reglamentosCitasKey) {
      this._reglamentosCitasKey = key;
      this._reglamentosCitasCache = parseReglamentosList(list, single);
    }
    return this._reglamentosCitasCache;
  }

  toggleReglamentoExpandido(raw: string): void {
    this.reglamentoExpandidoModal = this.reglamentoExpandidoModal === raw ? null : raw;
  }

  get reglamentoExpandidoDetalle(): ReglamentoCiteView | null {
    if (!this.reglamentoExpandidoModal) return null;
    return parseReglamentoCite(this.reglamentoExpandidoModal);
  }

  abrirModalDetalle(exp: Expediente): void {
    this.quitarResaltado();
    this.expedienteDetalle = exp;
    this.modalDetalleAbierto = true;
    this.reglamentoExpandidoModal = null;
    this.actualizarScrollBloqueo();
    this.limpiarApelacion();
    if (exp.esT01) {
      this.cargarHistorialT01(exp.id);
    }
    this.cargarHistorialDescargo(exp.id);
    this.expedienteApi.obtenerDetalleExpediente(exp.id, 'mis_expedientes')
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (detalle) => {
          if (this.modalDetalleAbierto && this.expedienteDetalle?.id === String(detalle.id)) {
            this.expedienteDetalle = this.mapearExpedienteApi(detalle);
          }
          this.cdr?.markForCheck();
        },
        error: () => {
          this.cdr?.markForCheck();
        }
      });
    this.scheduleTimer(() => {
      const modalBody = (document.querySelector('.modal-dialog-tribunal .modal-detalle-body') ||
                         document.querySelector('.modal-dialog-custom .card-body') ||
                         document.querySelector('.modal-dialog-custom')) as HTMLElement;
      if (modalBody) {
        modalBody.focus({ preventScroll: true });
      }
    }, 50);
  }

  cerrarModalDetalle(): void {
    this.modalDetalleAbierto = false;
    this.expedienteDetalle = null;
    this.reglamentoExpandidoModal = null;
    this.historialDescargo = [];
    this.limpiarApelacion();
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
  }

  // --- Apelación del T01 (PB-02): reemplaza al descargo T02/T03 ---

  readonly MIN_CARACTERES_APELACION = 20;
  historialT01: HistorialT01DTO | null = null;
  apelacionAbierta = false;
  textoApelacion = '';
  enviandoApelacion = false;

  /** Período de apelación vigente del socio en sesión (el backend devuelve sólo los propios). */
  get miPeriodoApelacion(): PeriodoApelacionDTO | null {
    const periodos = this.historialT01?.periodos || [];
    return periodos.length ? periodos[periodos.length - 1] : null;
  }

  get ultimaApelacion() {
    const apelaciones = this.historialT01?.apelaciones || [];
    return apelaciones.length ? apelaciones[apelaciones.length - 1] : null;
  }

  get puedeApelar(): boolean {
    if (this.expedienteDetalle?.estaExcluido) return false;
    const periodo = this.miPeriodoApelacion;
    return !!periodo && periodo.abierto && this.ahoraMs <= new Date(periodo.limite_at).getTime();
  }

  private limpiarApelacion(): void {
    this.historialT01 = null;
    this.apelacionAbierta = false;
    this.textoApelacion = '';
    this.enviandoApelacion = false;
  }

  private cargarHistorialT01(expedienteId: string): void {
    this.expedienteApi.obtenerHistorialT01(expedienteId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: historial => {
          if (this.expedienteDetalle?.id === expedienteId) {
            this.historialT01 = historial;
          }
          this.cdr?.markForCheck();
        },
        error: err => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo cargar la apelación.'));
          this.cdr?.markForCheck();
        }
      });
  }

  abrirApelacion(): void {
    this.textoApelacion = this.ultimaApelacion?.texto || '';
    this.apelacionAbierta = true;
    this.cdr?.markForCheck();
  }

  enviarApelacion(): void {
    const exp = this.expedienteDetalle;
    if (!exp || this.enviandoApelacion) return;
    const texto = this.textoApelacion.trim();
    if (texto.length < this.MIN_CARACTERES_APELACION) {
      this.notifications.error(`Escribí tu apelación con al menos ${this.MIN_CARACTERES_APELACION} caracteres.`);
      return;
    }
    if (texto.length > this.MAX_CARACTERES_JUSTIFICACION) {
      this.notifications.error(`La apelación no puede superar los ${this.MAX_CARACTERES_JUSTIFICACION} caracteres.`);
      return;
    }
    this.enviandoApelacion = true;
    this.cdr?.markForCheck();
    this.expedienteApi.apelarT01(exp.id, texto)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: historial => {
          this.enviandoApelacion = false;
          this.apelacionAbierta = false;
          this.historialT01 = historial;
          this.notifications.success('Apelación registrada. Te enviamos la constancia por mail.');
          this.cdr?.markForCheck();
        },
        error: err => {
          this.enviandoApelacion = false;
          this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la apelación.'));
          this.cdr?.markForCheck();
        }
      });
  }

  /** Consulta las versiones del descargo y las mapea a las filas de la tabla de auditoría. */
  private cargarHistorialDescargo(expedienteId: string): void {
    this.expedienteApi.obtenerVersionesDescargo(expedienteId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (versiones) => {
          if (this.expedienteDetalle?.id !== expedienteId) {
            this.cdr?.markForCheck();
            return;
          }
          this.historialDescargo = versiones.map(v => this.mapearVersionAFila(v));
          this.cdr?.markForCheck();
        },
        error: () => {
          this.historialDescargo = [];
          this.notifications.error('No se pudo cargar el historial del descargo.');
          this.cdr?.markForCheck();
        }
      });
  }

  private refrescarHistorialSiEstaAbierto(expedienteId: string): void {
    if (this.modalDetalleAbierto && this.expedienteDetalle?.id === expedienteId) {
      this.cargarHistorialDescargo(expedienteId);
    }
  }

  private mapearVersionAFila(v: DescargoVersionDto): LogJustificativo {
    const operaciones: { [op in OperacionDescargo]: LogJustificativo['operacion'] } = {
      PRESENTADO: 'CREACION',
      CORREGIDO: 'EDICION',
      RETIRADO: 'ELIMINACION'
    };
    const modalidad = v.tipo === 'T02_CERTIFICADO' ? 'Con Certificado' : 'Otros';
    const cantidad = (v.evidencias || []).length;
    const comprobantes = `${cantidad} ${cantidad === 1 ? 'comprobante' : 'comprobantes'}`;
    const partes = [`v${v.numero}`, modalidad];
    if (v.causal && v.causal !== 'Otro' && v.causal !== 'Otros') {
      partes.push(v.causal);
    }
    partes.push(comprobantes);

    return {
      operacion: operaciones[v.operacion],
      accionLabel: v.operacion_display,
      usuario: `${v.socio_nombre} (N.º de Socio ${v.socio_numero ?? '—'})`,
      legajo: v.socio_legajo,
      timestamp: this.formatearMarcaDeTiempo(v.created_at),
      detalle: partes.join(' · ')
    };
  }

  private formatearMarcaDeTiempo(iso: string): string {
    const d = new Date(iso);
    if (isNaN(d.getTime())) {
      return '';
    }
    const partes = new Intl.DateTimeFormat('es-AR', {
      timeZone: 'America/Argentina/Buenos_Aires',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    }).formatToParts(d);
    const mapa: { [key: string]: string } = {};
    partes.forEach(p => (mapa[p.type] = p.value));
    return `${mapa['day']}/${mapa['month']}/${mapa['year']} ${mapa['hour']}:${mapa['minute']} hs`;
  }

  /** Extrae el mensaje legible de una respuesta de error de la API (detail o primer error de campo). */
  private extraerMensajeError(err: any, porDefecto: string): string {
    const cuerpo = err?.error;
    if (cuerpo?.detail) {
      return String(cuerpo.detail);
    }
    if (cuerpo && typeof cuerpo === 'object') {
      const primero = Object.values(cuerpo)[0];
      const mensaje = Array.isArray(primero) ? primero[0] : primero;
      if (typeof mensaje === 'string' && mensaje) {
        return mensaje;
      }
    }
    return porDefecto;
  }

  /**
   * Formato dinámico compacto para el badge: "14d 17h" o "04h 12m" o "Plazo expirado".
   */
  getCompactCountdownLabel(exp: Expediente): string {
    if (!exp.plazoLimiteAt) {
      return exp.horasRestantes > 0 ? `${exp.horasRestantes}h` : '';
    }
    const limiteMs = new Date(exp.plazoLimiteAt).getTime();
    const diffMs = limiteMs - this.ahoraMs;

    if (diffMs <= 0) {
      return 'Expirado';
    }

    const segundosTotales = Math.floor(diffMs / 1000);
    const dias = Math.floor(segundosTotales / 86400);
    const horas = Math.floor((segundosTotales % 86400) / 3600);
    const minutos = Math.floor((segundosTotales % 3600) / 60);

    const horasStr = String(horas).padStart(2, '0');
    const minsStr = String(minutos).padStart(2, '0');

    if (dias > 0) {
      return `${dias}d ${horasStr}h`;
    }
    return `${horasStr}h ${minsStr}m`;
  }

  /**
   * Formato dinámico del contador: "2d 04h 15m restantes" o "Plazo expirado".
   */
  getCountdownLabel(exp: Expediente): string {
    if (!exp.plazoLimiteAt) {
      return `${exp.horasRestantes}h restantes`;
    }
    const limiteMs = new Date(exp.plazoLimiteAt).getTime();
    const diffMs = limiteMs - this.ahoraMs;

    if (diffMs <= 0) {
      return 'Plazo expirado';
    }

    const segundosTotales = Math.floor(diffMs / 1000);
    const dias = Math.floor(segundosTotales / 86400);
    const horas = Math.floor((segundosTotales % 86400) / 3600);
    const minutos = Math.floor((segundosTotales % 3600) / 60);

    const horasStr = String(horas).padStart(2, '0');
    const minsStr = String(minutos).padStart(2, '0');

    if (dias > 0) {
      return `${dias}d ${horasStr}h ${minsStr}m restantes`;
    }
    const segs = segundosTotales % 60;
    const segsStr = String(segs).padStart(2, '0');
    return `${horasStr}h ${minsStr}m ${segsStr}s restantes`;
  }

  abrirModalDescargo(exp: Expediente): void {
    this.expedienteSeleccionado = exp;
    this.esEdicion = false;
    this.tipoDescargo = 'T02_CERTIFICADO';
    this.causalSeleccionada = 'Examen Académico Universitario en UTN FRC';
    this.nombreArchivo = '';
    this.archivosSeleccionados = [];
    this.evidenciasExistentes = [];
    this.relatoTexto = '';
    this.expedientesReferenciadosDescargo = [];
    this.modalExpedientesDescargoAbierto = false;
    this.modalAbierto = true;
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
    this.scheduleTimer(() => {
      (document.querySelector('.modal-dialog-descargo') as HTMLElement | null)?.focus({ preventScroll: true });
    }, 50);
  }

  abrirModalEditarDescargo(exp: Expediente): void {
    if (!exp.descargo) return;
    this.expedienteSeleccionado = exp;
    this.esEdicion = true;
    this.tipoDescargo = exp.descargo.tipo;
    if (this.tipoDescargo === 'T03_EXTRAORDINARIO') {
      this.causalSeleccionada = 'Otro';
    } else {
      this.causalSeleccionada = exp.descargo.causal || 'Examen Académico Universitario en UTN FRC';
    }
    this.nombreArchivo = exp.descargo.archivo || '';
    this.archivosSeleccionados = [];
    this.evidenciasExistentes = exp.descargo.evidencias ? [...exp.descargo.evidencias] : [];
    this.relatoTexto = exp.descargo.texto || '';
    const descargoExt = exp.descargo as {
      expedientes_referenciados?: number[];
      expedientes_referenciados_detalle?: AntecedenteT03DTO[];
    };
    const detalleRefs = Array.isArray(descargoExt.expedientes_referenciados_detalle)
      ? descargoExt.expedientes_referenciados_detalle
      : [];
    const idsRefs = Array.isArray(descargoExt.expedientes_referenciados)
      ? descargoExt.expedientes_referenciados
      : [];
    if (detalleRefs.length > 0) {
      this.expedientesReferenciadosDescargo = [...detalleRefs];
    } else if (idsRefs.length > 0) {
      this.expedientesReferenciadosDescargo = idsRefs.map(id => ({
        id,
        numero: `EXP-${id}`,
        fecha_emision: '',
        motivo: '',
        reglamento_invocado: ''
      }));
      this.hidratarReferenciasDesdeCatalogo(idsRefs);
    } else {
      this.expedientesReferenciadosDescargo = [];
    }
    this.modalExpedientesDescargoAbierto = false;
    this.modalAbierto = true;
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
    this.scheduleTimer(() => {
      (document.querySelector('.modal-dialog-descargo') as HTMLElement | null)?.focus({ preventScroll: true });
    }, 50);
  }

  private mapearJurisprudenciaAAntecedente(item: any): AntecedenteT03DTO {
    const puntosNum =
      item?.puntos_finales !== null && item?.puntos_finales !== undefined
        ? Number(item.puntos_finales)
        : null;
    const reglamentoInvocado = item?.reglamento_invocado
      || (Array.isArray(item?.reglamentos_respaldantes)
        ? item.reglamentos_respaldantes.filter(Boolean).join(' · ')
        : '');
    const tipoAccion =
      item?.tipo === 'sancion' || (puntosNum !== null && puntosNum < 0)
        ? 'SANCTION'
        : 'MERIT';
    return {
      id: item.expediente_id,
      numero: item.expediente_numero,
      titulo: item.titulo || '',
      fecha_emision: item.fecha_emision || '',
      motivo: '',
      reglamento_invocado: reglamentoInvocado,
      puntos: puntosNum !== null && !Number.isNaN(puntosNum) ? puntosNum : null,
      tipo_accion: tipoAccion,
    };
  }

  private hidratarReferenciasDesdeCatalogo(ids: number[]): void {
    const idSet = new Set(ids);
    const excludeId = Number(this.expedienteSeleccionado?.id);
    this.expedienteApi.listarJurisprudencia({
      page_size: 100,
      exclude_id: !Number.isNaN(excludeId) && excludeId > 0 ? excludeId : undefined
    }).pipe(takeUntil(this.destroy$)).subscribe({
      next: resp => {
        const items = Array.isArray(resp?.results) ? resp.results : [];
        this.catalogoExpedientesDescargo = items.map(item => this.mapearJurisprudenciaAAntecedente(item));
        this.catalogoExpedientesDescargoCargado = true;
        const encontrados = this.catalogoExpedientesDescargo.filter(item => idSet.has(item.id));
        if (encontrados.length > 0) {
          this.expedientesReferenciadosDescargo = encontrados;
        }
        this.cdr?.markForCheck();
      },
      error: () => {
        // Conserva las referencias mínimas precargadas si el catálogo no responde.
      }
    });
  }

  abrirModalExpedientesDescargo(): void {
    this.modalExpedientesDescargoAbierto = true;
    this.cargarCatalogoExpedientesDescargo();
    this.cdr?.markForCheck();
  }

  cerrarModalExpedientesDescargo(): void {
    this.modalExpedientesDescargoAbierto = false;
    this.cdr?.markForCheck();
  }

  onExpedientesReferenciadosDescargoChange(seleccionados: AntecedenteT03DTO[]): void {
    this.expedientesReferenciadosDescargo = [...(seleccionados || [])];
    this.cdr?.markForCheck();
  }

  removerExpedienteReferenciadoDescargo(id: number): void {
    this.expedientesReferenciadosDescargo = this.expedientesReferenciadosDescargo.filter(e => e.id !== id);
    this.cdr?.markForCheck();
  }

  limpiarExpedientesReferenciadosDescargo(): void {
    this.expedientesReferenciadosDescargo = [];
    this.cdr?.markForCheck();
  }

  cargarCatalogoExpedientesDescargo(): void {
    this.cargandoCatalogoExpedientesDescargo = true;
    const excludeId = Number(this.expedienteSeleccionado?.id);
    this.expedienteApi.listarJurisprudencia({
      page_size: 100,
      exclude_id: !Number.isNaN(excludeId) && excludeId > 0 ? excludeId : undefined
    }).pipe(takeUntil(this.destroy$)).subscribe({
      next: resp => {
        const items = Array.isArray(resp?.results) ? resp.results : [];
        this.catalogoExpedientesDescargo = items.map(item => this.mapearJurisprudenciaAAntecedente(item));
        this.cargandoCatalogoExpedientesDescargo = false;
        this.catalogoExpedientesDescargoCargado = true;
        this.cdr?.markForCheck();
      },
      error: err => {
        this.cargandoCatalogoExpedientesDescargo = false;
        this.notifications.error(httpErrorMessage(err, 'No se pudo cargar el catálogo de expedientes emitidos.'));
        this.cdr?.markForCheck();
      }
    });
  }

  eliminarDescargo(exp: Expediente): void {
    if (!exp.descargo) return;
    this.abrirConfirmacion(
      'Retirar descargo',
      `¿Confirmas el retiro del descargo del expediente ${this.formatCaseNumber(exp.numero)}? Tu escrito y sus comprobantes quedan registrados en el historial y podrás presentar uno nuevo mientras el plazo siga abierto.`,
      () => {
        const perfil = this.auth.getPerfil();
        const nombre = perfil ? `${perfil.first_name} ${perfil.last_name}` : this.socioActual;
        const legajo = perfil?.legajo || '';

        // El retiro es una baja lógica en el backend: solo se refleja en pantalla si el servidor lo acepta.
        this.expedienteApi.eliminarDescargo(exp.id)
          .pipe(takeUntil(this.destroy$))
          .subscribe({
            next: () => {
              this.dataService.eliminarDescargo(exp.id, { nombre, legajo });
              this.cargarMisExpedientes();
              this.refrescarHistorialSiEstaAbierto(exp.id);
              this.notifications.info(
                `Descargo del expediente ${this.formatCaseNumber(exp.numero)} retirado. Queda registrado en el historial.`
              );
              this.cdr?.markForCheck();
            },
            error: (err) => {
              this.notifications.error(
                this.extraerMensajeError(err, 'No se pudo retirar el descargo. Intenta nuevamente.')
              );
              this.cdr?.markForCheck();
            }
          });
      }
    );
  }

  cerrarModal(): void {
    this.modalAbierto = false;
    this.modalExpedientesDescargoAbierto = false;
    this.expedienteSeleccionado = null;
    this.archivosSeleccionados = [];
    this.evidenciasExistentes = [];
    this.expedientesReferenciadosDescargo = [];
    this.actualizarScrollBloqueo();
    this.cdr?.markForCheck();
    if (this.modalDetalleAbierto) {
      this.scheduleTimer(() => {
        const detalleBody = (document.querySelector('.modal-dialog-tribunal .modal-detalle-body') ||
                             document.querySelector('.modal-dialog-tribunal')) as HTMLElement | null;
        detalleBody?.focus({ preventScroll: true });
      }, 50);
    }
  }

  private actualizarScrollBloqueo(): void {
    const estaAbierto = this.modalDetalleAbierto || this.modalAbierto || this.modalConfirmacionAbierto
      || this.modalResolucionAbierto;

    if (estaAbierto && !this.scrollBloqueadoLocal) {
      this.scrollBloqueadoLocal = true;
      const body = document.body;
      const docElem = document.documentElement;
      const mainPanel = document.querySelector('.main-panel') as HTMLElement | null;

      this.renderer.addClass(body, 'modal-open');
      this.renderer.setStyle(body, 'overflow', 'hidden');
      this.renderer.setStyle(docElem, 'overflow', 'hidden');
      if (mainPanel) {
        this.renderer.setStyle(mainPanel, 'overflow', 'hidden');
      }
      this.scrollLock.lock();
    } else if (!estaAbierto && this.scrollBloqueadoLocal) {
      this.scrollBloqueadoLocal = false;
      this.scrollLock.unlock();
      this.removerScrollBloqueo();
    }
  }

  private removerScrollBloqueo(): void {
    const body = document.body;
    const docElem = document.documentElement;
    const mainPanel = document.querySelector('.main-panel') as HTMLElement | null;

    this.renderer.removeClass(body, 'modal-open');
    this.renderer.removeStyle(body, 'overflow');
    this.renderer.removeStyle(docElem, 'overflow');
    if (mainPanel) {
      this.renderer.removeStyle(mainPanel, 'overflow');
    }
  }

  abrirConfirmacion(titulo: string, mensaje: string, onConfirm: () => void): void {
    this.modalConfirmacionTitulo = titulo;
    this.modalConfirmacionMensaje = mensaje;
    this.modalConfirmacionAccion = onConfirm;
    this.modalConfirmacionAbierto = true;
    this.actualizarScrollBloqueo();
  }

  cerrarConfirmacion(): void {
    this.modalConfirmacionAbierto = false;
    this.modalConfirmacionAccion = null;
    this.actualizarScrollBloqueo();
  }

  confirmarAccion(): void {
    if (this.modalConfirmacionAccion) {
      this.modalConfirmacionAccion();
    }
    this.cerrarConfirmacion();
  }

  get totalComprobantes(): number {
    return this.evidenciasExistentes.length + this.archivosSeleccionados.length;
  }

  get limiteActual(): number {
    // El tope de 3 para descargos tipificados no cambia (Spec 010, decisión 3).
    return this.tipoDescargo === 'T03_EXTRAORDINARIO'
      ? this.LIMITE_DOCUMENTOS
      : Math.min(3, this.LIMITE_DOCUMENTOS);
  }

  get puedeSubirMas(): boolean {
    return this.totalComprobantes < this.limiteActual;
  }

  onCausalChange(): void {
    if (this.causalSeleccionada === 'Otro') {
      this.tipoDescargo = 'T03_EXTRAORDINARIO';
    } else {
      this.tipoDescargo = 'T02_CERTIFICADO';
    }
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    event.stopPropagation();
    this.isDragging = true;
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    event.stopPropagation();
    this.isDragging = false;
  }

  onFileDropped(event: DragEvent): void {
    event.preventDefault();
    event.stopPropagation();
    this.isDragging = false;
    if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length > 0) {
      this.procesarArchivos(Array.from(event.dataTransfer.files));
    }
  }

  onFileSelected(event: any): void {
    const input = event.target as HTMLInputElement;
    if (!input.files || input.files.length === 0) return;
    this.procesarArchivos(Array.from(input.files));
    input.value = '';
  }

  procesarArchivos(nuevos: File[]): void {
    if (!nuevos || nuevos.length === 0) return;
    const limite = this.limiteActual;
    const totalComprobantes = this.evidenciasExistentes.length + this.archivosSeleccionados.length + nuevos.length;

    if (totalComprobantes > limite) {
      this.notifications.error(`Solo se admite un máximo de ${limite} documentos en total.`);
      return;
    }

    for (const f of nuevos) {
      if (f.size > this.MAX_BYTES) {
        this.notifications.error(`El archivo "${f.name}" supera el límite de ${this.MAX_MB} MB.`);
        return;
      }
      const ext = f.name.substring(f.name.lastIndexOf('.')).toLowerCase();
      if (!['.pdf', '.jpg', '.jpeg', '.png'].includes(ext)) {
        this.notifications.error(`El archivo "${f.name}" no tiene un formato válido (PDF, JPG, PNG).`);
        return;
      }

      // Validación de duplicados: chequear contra archivos ya guardados
      const yaExisteEnCustodia = this.evidenciasExistentes.some(
        ev => (ev.nombre_original || ev.name || '').toLowerCase() === f.name.toLowerCase()
      );
      if (yaExisteEnCustodia) {
        this.notifications.error(`El documento "${f.name}" ya se encuentra adjunto.`);
        return;
      }

      // Validación de duplicados: chequear contra archivos ya seleccionados en esta tanda
      const yaSeleccionado = this.archivosSeleccionados.some(
        sel => sel.name.toLowerCase() === f.name.toLowerCase() && sel.size === f.size
      );
      if (yaSeleccionado) {
        this.notifications.error(`El archivo "${f.name}" ya está seleccionado.`);
        return;
      }

      this.archivosSeleccionados.push(f);
    }
    this.nombreArchivo = this.archivosSeleccionados.map(f => f.name).join(', ');
  }

  removerArchivo(index: number): void {
    const archivo = this.archivosSeleccionados[index];
    const nombre = archivo ? archivo.name : 'este archivo';
    this.abrirConfirmacion(
      'Quitar archivo',
      `¿Confirmas que deseas quitar el archivo "${nombre}" de la selección?`,
      () => {
        this.archivosSeleccionados.splice(index, 1);
        this.nombreArchivo = this.archivosSeleccionados.map(f => f.name).join(', ');
      }
    );
  }

  removerEvidenciaExistente(index: number): void {
    const ev = this.evidenciasExistentes[index];
    const nombre = ev ? (ev.nombre_original || ev.name) : 'este documento';
    this.abrirConfirmacion(
      'Eliminar documento',
      `¿Confirmas que deseas eliminar el documento "${nombre}"?`,
      () => {
        this.evidenciasExistentes.splice(index, 1);
        this.notifications.info(`Documento "${nombre}" eliminado del justificativo.`);
      }
    );
  }

  formatFileSize(bytes: number): string {
    if (!bytes) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  descargarEvidencia(ev: any): void {
    if (!this.expedienteDetalle) return;
    this.expedienteApi.descargarEvidencia(this.expedienteDetalle.id, ev.id)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (blob) => {
          const url = window.URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = ev.nombre_original || 'comprobante';
          document.body.appendChild(a);
          a.click();
          document.body.removeChild(a);
          window.URL.revokeObjectURL(url);
          this.notifications.info(`Descargando comprobante: ${ev.nombre_original}`);
        },
        error: () => {
          this.notifications.error('Error al descargar el comprobante probatorio.');
        }
      });
  }

  enviarDescargo(): void {
    if (!this.expedienteSeleccionado) return;

    const totalComprobantes = this.evidenciasExistentes.length + this.archivosSeleccionados.length;

    if (totalComprobantes > this.limiteActual) {
      this.notifications.error(`Solo se permite un máximo de ${this.limiteActual} documentos.`);
      return;
    }

    if (this.tipoDescargo === 'T02_CERTIFICADO') {
      if (totalComprobantes === 0 && !this.nombreArchivo) {
        this.notifications.error('Debe adjuntar al menos un documento.');
        return;
      }
    } else {
      if (!this.relatoTexto.trim()) {
        this.notifications.error('Por favor ingrese el motivo de la justificación.');
        return;
      }
    }

    if (this.relatoTexto && this.relatoTexto.length > this.MAX_CARACTERES_JUSTIFICACION) {
      this.notifications.error(
        `El motivo o justificación no puede superar los ${this.MAX_CARACTERES_JUSTIFICACION} caracteres.`
      );
      return;
    }

    const perfil = this.auth.getPerfil();
    const nombre = perfil ? `${perfil.first_name} ${perfil.last_name}` : this.socioActual;
    const legajo = perfil?.legajo || '';
    const expId = this.expedienteSeleccionado.id;
    const textoAEnviar = this.relatoTexto ? this.relatoTexto.trim() : '';

    const guardarEnDataService = (todasLasEvidencias: any[]) => {
      this.dataService.enviarDescargo(
        expId,
        this.tipoDescargo,
        {
          causal: this.tipoDescargo === 'T02_CERTIFICADO' ? this.causalSeleccionada : 'Otro',
          archivo: this.nombreArchivo || (todasLasEvidencias.length > 0 ? todasLasEvidencias[0].nombre_original : undefined),
          archivos: todasLasEvidencias.map(e => e.nombre_original || e.name || 'documento'),
          texto: textoAEnviar || (this.tipoDescargo === 'T02_CERTIFICADO' ? `Justificación presentada bajo causal: ${this.causalSeleccionada}.` : ''),
          evidencias: todasLasEvidencias
        },
        {
          nombre,
          legajo,
          esEdicion: this.esEdicion
        }
      );
      this.notifications.success('Justificación y documentos registrados correctamente.');
      this.subiendoArchivos = false;
      this.cerrarModal();
      this.cargarMisExpedientes();
      this.refrescarHistorialSiEstaAbierto(expId);
    };

    // Un rechazo del servidor (plazo vencido, validación) no se presenta como éxito ni cierra el modal.
    const manejarRechazo = (err: any) => {
      this.subiendoArchivos = false;
      this.notifications.error(
        this.extraerMensajeError(err, 'No se pudo registrar el descargo. Intenta nuevamente.')
      );
      this.cdr?.markForCheck();
    };

    const expedientesReferenciadosIds = this.expedientesReferenciadosDescargo.map(e => e.id);

    if (this.archivosSeleccionados.length > 0) {
      this.subiendoArchivos = true;
      this.cdr?.markForCheck();
      this.expedienteApi.subirEvidencias(expId, this.archivosSeleccionados, this.tipoDescargo)
        .pipe(takeUntil(this.destroy$))
        .subscribe({
          next: (nuevasEvidencias) => {
            const todasLasEvidencias = [...this.evidenciasExistentes, ...nuevasEvidencias];
            const ids = todasLasEvidencias.map(e => e.id);
            this.expedienteApi.presentarDescargo(expId, {
              tipo: this.tipoDescargo,
              causal: this.tipoDescargo === 'T02_CERTIFICADO' ? this.causalSeleccionada : undefined,
              texto: textoAEnviar,
              evidencia_ids: ids,
              expedientes_referenciados: expedientesReferenciadosIds
            })
              .pipe(takeUntil(this.destroy$))
              .subscribe({
                next: () => {
                  guardarEnDataService(todasLasEvidencias);
                  this.cdr?.markForCheck();
                },
                error: manejarRechazo
              });
          },
          error: (err) => {
            this.subiendoArchivos = false;
            const msg = err?.error?.detail || 'Error al guardar los documentos.';
            this.notifications.error(msg);
            this.cdr?.markForCheck();
          }
        });
    } else {
      const ids = this.evidenciasExistentes.map(e => e.id);
      this.expedienteApi.presentarDescargo(expId, {
        tipo: this.tipoDescargo,
        causal: this.tipoDescargo === 'T02_CERTIFICADO' ? this.causalSeleccionada : undefined,
        texto: textoAEnviar,
        evidencia_ids: ids,
        expedientes_referenciados: expedientesReferenciadosIds
      })
        .pipe(takeUntil(this.destroy$))
        .subscribe({
          next: () => {
            guardarEnDataService(this.evidenciasExistentes);
            this.cdr?.markForCheck();
          },
          error: manejarRechazo
        });
    }
  }

  getBadgeClaseOperacion(operacion: string): string {
    switch (operacion) {
      case 'CREACION': return 'badge-success';
      case 'EDICION': return 'badge-info';
      case 'ELIMINACION': return 'badge-danger';
      default: return 'badge-secondary';
    }
  }

  formatCaseNumber(numero: string | null | undefined): string {
    return formatCaseNumber(numero);
  }

  formatSolicitante(exp: Expediente | null | undefined): string {
    if (!exp) return 'Comisión Directiva';
    const creador = (exp.solicitante || exp.creador || '').trim();
    if (creador) {
      const match = /^(.+?)\s*\((.+?)\)$/.exec(creador);
      if (match) {
        const nombrePart = match[1].trim();
        const legajoPart = match[2].trim();
        return `${legajoPart} - ${nombrePart}`;
      }
      return creador;
    }
    return 'Comisión Directiva';
  }

  getEstadoLabel(estado: string, exp?: Expediente): string {
    const normalizado = (estado || '').toLowerCase().trim();
    if (normalizado === 'justificando' && exp) {
      if (this.esPlazoVencido(exp)) {
        return 'En Revisión';
      }
      const tiempo = this.getCompactCountdownLabel(exp);
      return tiempo ? `Justificando ${tiempo}` : 'Justificando';
    }
    if (normalizado === 'revision_resolucion') {
      return 'En Revisión';
    }

    switch (normalizado) {
      case 'creado': return 'Creado';
      case 'justificando': return 'Justificando';
      case 'revision_resolucion':
      case 'espera_resolucion': return 'En Revisión';
      case 'pendiente_firma': return 'Pendiente de Firma';
      case 'pendiente_correos': return 'Pendiente de Envío';
      case 'emitido': return 'Emitido';
      default: return humanizeEstado(estado);
    }
  }

  getEstadoBadgeClass(estado: string, exp?: Expediente): string {
    const normalizado = (estado || '').toLowerCase().trim();
    if (normalizado === 'justificando' && exp && this.esPlazoVencido(exp)) {
      return 'badge-mat-info';
    }
    switch (normalizado) {
      case 'creado': return 'badge-mat-primary';
      case 'justificando': return 'badge-mat-warning';
      case 'revision_resolucion':
      case 'espera_resolucion': return 'badge-mat-info';
      case 'pendiente_firma': return 'badge-mat-primary';
      case 'pendiente_correos': return 'badge-mat-rose';
      case 'emitido': return 'badge-mat-success';
      default: return 'badge-mat-primary';
    }
  }


  onTableKeyDown(event: KeyboardEvent, exp: Expediente): void {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      this.abrirModalDetalle(exp);
    }
  }

  getCantidadInvolucrados(exp: Expediente): number {
    if (typeof exp.cantidadSocios === 'number' && exp.cantidadSocios > 0) {
      return exp.cantidadSocios;
    }
    if (exp.sociosInvolucrados && exp.sociosInvolucrados.length > 0) {
      return exp.sociosInvolucrados.length;
    }
    const raw = (exp as any).involucrados;
    if (Array.isArray(raw) && raw.length > 0) {
      return raw.length;
    }
    return 1;
  }

  getUrgenciaLabel(urgencia?: string): string {
    switch ((urgencia || '').toLowerCase()) {
      case 'urgente': return 'URGENTE';
      case 'baja': return 'BAJA';
      case 'normal':
      default:
        return 'NORMAL';
    }
  }

  getUrgenciaBadgeClass(urgencia?: string): string {
    switch ((urgencia || '').toLowerCase()) {
      case 'urgente': return 'badge-urgencia-urgente badge-mat-danger';
      case 'baja': return 'badge-urgencia-baja badge-mat-info';
      case 'normal':
      default:
        return 'badge-urgencia-normal badge-mat-info';
    }
  }

  getUrgenciaIcon(urgencia?: string): string {
    switch ((urgencia || '').toLowerCase()) {
      case 'urgente': return 'priority_high';
      case 'baja': return 'arrow_downward';
      case 'normal':
      default:
        return 'remove';
    }
  }

  get expedientesOrdenados(): Expediente[] {
    if (this.serverPaginated) {
      return this.misExpedientes;
    }
    if (this._expedientesOrdenadosCache) {
      return this._expedientesOrdenadosCache;
    }
    let lista = [...this.misExpedientes];
    if (this.filtroTab === 'en_tramite') {
      lista = lista.filter((e) => e.estado !== 'emitido');
    } else if (this.filtroTab === 'resueltos') {
      lista = lista.filter((e) => e.estado === 'emitido');
    }
    lista.sort((a, b) => {
      let valA: any = (a as any)[this.columnaOrden];
      let valB: any = (b as any)[this.columnaOrden];
      if (this.columnaOrden === 'titulo') {
        valA = a.titulo || a.motivo || '';
        valB = b.titulo || b.motivo || '';
      }
      if (this.columnaOrden === 'numero') {
        const parseNum = (str: string) => {
          const s = str || '';
          let m = s.match(/(?:EXP-)?0*(\d+)\/(\d{4})/i);
          if (m) {
            return { num: parseInt(m[1], 10), year: parseInt(m[2], 10) };
          }
          m = s.match(/(?:EXP-)?(\d{4})-(\d+)/i);
          if (m) {
            return { num: parseInt(m[2], 10), year: parseInt(m[1], 10) };
          }
          return null;
        };
        const pA = parseNum(a.numero || '');
        const pB = parseNum(b.numero || '');
        if (pA && pB) {
          if (pA.year !== pB.year) {
            return this.ordenAscendente ? pB.year - pA.year : pA.year - pB.year;
          }
          return this.ordenAscendente ? pA.num - pB.num : pB.num - pA.num;
        }
        valA = a.numero || '';
        valB = b.numero || '';
      }
      if (this.columnaOrden === 'involucrados') {
        valA = this.getCantidadInvolucrados(a);
        valB = this.getCantidadInvolucrados(b);
      }
      if (this.columnaOrden === 'urgencia') {
        valA = (a.urgencia || 'normal').toLowerCase();
        valB = (b.urgencia || 'normal').toLowerCase();
      }
      if (this.columnaOrden === 'fechaCreacion' || this.columnaOrden === 'fecha') {
        valA = new Date(a.fechaCreacion || 0).getTime();
        valB = new Date(b.fechaCreacion || 0).getTime();
      }
      if (this.columnaOrden === 'puntos') {
        valA = this.puntosVisibles(a);
        valB = this.puntosVisibles(b);
      }
      if (typeof valA === 'string') valA = valA.toLowerCase();
      if (typeof valB === 'string') valB = valB.toLowerCase();

      if (valA < valB) return this.ordenAscendente ? -1 : 1;
      if (valA > valB) return this.ordenAscendente ? 1 : -1;
      return 0;
    });
    this._expedientesOrdenadosCache = lista;
    return lista;
  }

  get expedientesPaginados(): Expediente[] {
    if (this.serverPaginated) {
      return this.misExpedientes;
    }
    const lista = this.expedientesOrdenados;
    if (lista.length <= this.tamanoPagina && this.paginaActual === 1) {
      return lista;
    }
    const inicio = (this.paginaActual - 1) * this.tamanoPagina;
    return lista.slice(inicio, inicio + this.tamanoPagina);
  }

  get descargoExpedientesReferenciados(): AntecedenteT03DTO[] {
    const descargo = this.expedienteDetalle?.descargo as
      | { expedientes_referenciados_detalle?: AntecedenteT03DTO[] }
      | undefined;
    return descargo?.expedientes_referenciados_detalle ?? [];
  }

  getAriaSort(col: string): 'ascending' | 'descending' | 'none' {
    if (this.columnaOrden !== col) {
      return 'none';
    }
    return this.ordenAscendente ? 'ascending' : 'descending';
  }

  cambiarOrden(col: string): void {
    if (this.columnaOrden === col) {
      this.ordenAscendente = !this.ordenAscendente;
    } else {
      this.columnaOrden = col;
      this.ordenAscendente = true;
    }
    this.paginaActual = 1;
    this.markOrdenadosDirty();
    if (this.serverPaginated) {
      this.cargarMisExpedientes();
    }
  }

  getIconoOrden(col: string): string {
    if (this.columnaOrden !== col) return 'swap_vert';
    return this.ordenAscendente ? 'arrow_upward' : 'arrow_downward';
  }

  getColorClasePuntos(puntos: number): string {
    const nivel = nivelSaldo(puntos, this.umbrales);
    if (nivel === 'critico') {
      return 'puntos-rojo';
    }
    if (nivel === 'preventivo') {
      return 'puntos-amarillo';
    }
    if (puntos < 0) {
      return 'puntos-gris';
    }
    return 'puntos-verde';
  }

  getHeaderClassPuntos(puntos: number): string {
    const nivel = nivelSaldo(puntos, this.umbrales);
    if (nivel === 'critico') {
      return 'card-header-danger';
    }
    if (nivel === 'preventivo') {
      return 'card-header-warning';
    }
    if (puntos < 0) {
      return 'card-header-secondary';
    }
    return 'card-header-success';
  }
}

/** Nombre de archivo seguro para el PDF de la resolución: reemplaza toda barra y símbolo. */
export function nombreArchivoResolucion(numeroExpediente: string | null | undefined): string {
  const seguro = (numeroExpediente || '').replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '');
  return `resolucion-${seguro || 'expediente'}.pdf`;
}

/** Mensaje de error de una descarga: el `detail` JSON del servidor aunque llegue como Blob. */
export async function mensajeErrorDescarga(err: unknown): Promise<string> {
  const respaldo = 'No se pudo descargar la resolución.';
  const cuerpo = (err as { error?: unknown } | null)?.error;
  if (cuerpo instanceof Blob) {
    try {
      const datos = JSON.parse(await cuerpo.text()) as { detail?: unknown };
      if (typeof datos.detail === 'string' && datos.detail.trim()) {
        return datos.detail;
      }
    } catch {
      return respaldo;
    }
    return respaldo;
  }
  return httpErrorMessage(err, respaldo);
}
