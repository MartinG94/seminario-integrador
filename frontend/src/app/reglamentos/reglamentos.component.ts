import { ChangeDetectorRef, Component, OnDestroy, OnInit, Optional } from '@angular/core';
import { Router } from '@angular/router';
import { Subject, Subscription } from 'rxjs';
import { debounceTime, takeUntil } from 'rxjs/operators';

import { AuthService } from '../services/auth.service';
import {
  ArticuloReglamentoDTO,
  CATALOGO_CONCEPTOS_EXPEDIENTE,
  ExpedienteApiService,
  GuardarArticuloReglamentoPayload,
  JurisprudenciaDetalleDTO,
  JurisprudenciaItemDTO,
  TipoDocumentoReglamento
} from '../services/expediente-api.service';
import { httpErrorMessage, NotificationService } from '../services/notification.service';
import { ModalScrollLockService } from '../services/modal-scroll-lock.service';

export type TabReglamentos = TipoDocumentoReglamento | 'Jurisprudencia';

@Component({
  selector: 'app-reglamentos',
  templateUrl: './reglamentos.component.html',
  styleUrls: ['./reglamentos.component.scss']
})
export class ReglamentosComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private readonly jurisFiltro$ = new Subject<boolean>();
  private readonly revokeTimers = new Set<number>();
  private jurisListaSub?: Subscription;
  private detalleJurisSub?: Subscription;
  private lastFocusedElement: HTMLElement | null = null;

  tabActiva: TabReglamentos = 'Reglamento Interno';
  busqueda = '';
  articulos: ArticuloReglamentoDTO[] = [];
  cargando = false;

  // Jurisprudencia (SCRUM-125)
  readonly catalogoConceptos = CATALOGO_CONCEPTOS_EXPEDIENTE;
  jurisprudenciaItems: JurisprudenciaItemDTO[] = [];
  cargandoJurisprudencia = false;
  jurisBusqueda = '';
  jurisClasificacion = '';
  jurisTipo = '';
  jurisFechaDesde = '';
  jurisFechaHasta = '';
  jurisPuntosMin: number | null = null;
  jurisPuntosMax: number | null = null;
  jurisPage = 1;
  jurisPageSize = 10;
  jurisTotal = 0;

  modalJurisAbierto = false;
  cargandoDetalleJuris = false;
  descargandoPdfJuris = false;
  detalleJurisprudencia: JurisprudenciaDetalleDTO | null = null;

  modalAbierto = false;
  modoEdicion = false;
  articuloEnEdicionId: number | null = null;

  articulo: number | null = null;
  inciso = '';
  cuerpo = '';

  modalEliminarAbierto = false;
  articuloAEliminar: ArticuloReglamentoDTO | null = null;

  readonly trackByArticulo = (index: number, item: ArticuloReglamentoDTO): number => item?.id ?? index;
  readonly trackByJurisprudencia = (index: number, item: JurisprudenciaItemDTO): number =>
    item?.expediente_id ?? index;
  readonly trackByConcepto = (index: number, item: { codigo: string; nombre: string }): string =>
    item?.codigo ?? String(index);

  constructor(
    private expedienteService: ExpedienteApiService,
    private authService: AuthService,
    private notificationService: NotificationService,
    @Optional() private router?: Router,
    private scrollLock?: ModalScrollLockService,
    @Optional() private cdr?: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.jurisFiltro$
      .pipe(debounceTime(300), takeUntil(this.destroy$))
      .subscribe((isCancelled) => {
        if (!isCancelled && this.tabActiva === 'Jurisprudencia') {
          this.cargarJurisprudencia();
        }
      });
    this.cargarArticulos();
  }

  ngOnDestroy(): void {
    this.jurisListaSub?.unsubscribe();
    this.detalleJurisSub?.unsubscribe();
    this.scrollLock?.reset();
    this.destroy$.next();
    this.destroy$.complete();
    this.revokeTimers.forEach((id) => window.clearTimeout(id));
    this.revokeTimers.clear();
  }

  puedeGestionar(): boolean {
    return this.authService.tieneRol('TD', 'CD', 'ADMIN');
  }

  esAutoridadExpediente(): boolean {
    return this.authService.tieneRol('TD', 'CD');
  }

  seleccionarPestana(tab: TabReglamentos): void {
    if (this.tabActiva === tab) {
      return;
    }
    this.tabActiva = tab;
    this.cdr?.markForCheck();
    if (tab === 'Jurisprudencia') {
      this.cargarJurisprudencia();
    } else {
      this.cargarArticulos();
    }
  }

  seleccionarPestaña(tab: TabReglamentos): void {
    this.seleccionarPestana(tab);
  }

  cargarArticulos(): void {
    if (this.tabActiva === 'Jurisprudencia') {
      return;
    }
    this.cargando = true;
    const params = {
      titulo: this.tabActiva as TipoDocumentoReglamento,
      search: this.busqueda ? this.busqueda.trim() : undefined
    };

    this.expedienteService.listarArticulosReglamento(params).pipe(takeUntil(this.destroy$)).subscribe({
      next: (articulos) => {
        this.articulos = articulos || [];
        this.cargando = false;
      },
      error: (err) => {
        this.cargando = false;
        this.notificationService.error(httpErrorMessage(err, 'Error al cargar los artículos del reglamento.'));
      }
    });
  }

  onSearchChange(): void {
    this.cargarArticulos();
  }

  abrirModalCrear(): void {
    const estabaAbierto = this.modalAbierto;
    this.modoEdicion = false;
    this.articuloEnEdicionId = null;
    this.articulo = null;
    this.inciso = '';
    this.cuerpo = '';
    this.modalAbierto = true;
    if (!estabaAbierto) {
      this.scrollLock?.lock();
    }
  }

  abrirModalEditar(art: ArticuloReglamentoDTO): void {
    const estabaAbierto = this.modalAbierto;
    this.modoEdicion = true;
    this.articuloEnEdicionId = art.id;
    this.articulo = art.articulo;
    this.inciso = art.inciso === '-' ? '' : art.inciso;
    this.cuerpo = art.cuerpo || art.descripcion || '';
    this.modalAbierto = true;
    if (!estabaAbierto) {
      this.scrollLock?.lock();
    }
  }

  cerrarModal(): void {
    const estabaAbierto = this.modalAbierto;
    this.modalAbierto = false;
    this.modoEdicion = false;
    this.articuloEnEdicionId = null;
    this.articulo = null;
    this.inciso = '';
    this.cuerpo = '';
    if (estabaAbierto) {
      this.scrollLock?.unlock();
    }
  }

  guardarArticulo(): void {
    if (!this.articulo || this.articulo <= 0 || !this.cuerpo || !this.cuerpo.trim()) {
      this.notificationService.warning('El número de artículo (mayor a 0) y el cuerpo son obligatorios.');
      return;
    }

    const incisoVal = this.inciso ? this.inciso.trim() : '-';
    const cuerpoVal = this.cuerpo.trim();

    if (this.modoEdicion && this.articuloEnEdicionId) {
      const payload: Partial<GuardarArticuloReglamentoPayload> = {
        articulo: this.articulo,
        inciso: incisoVal,
        cuerpo: cuerpoVal
      };

      this.expedienteService.actualizarArticuloReglamento(this.articuloEnEdicionId, payload).pipe(takeUntil(this.destroy$)).subscribe({
        next: () => {
          this.notificationService.success('Artículo modificado con éxito.');
          this.cerrarModal();
          this.cargarArticulos();
        },
        error: (err) => {
          this.notificationService.error(httpErrorMessage(err, 'No se pudo guardar el artículo.'));
        }
      });
    } else {
      const payload: GuardarArticuloReglamentoPayload = {
        titulo: this.tabActiva as TipoDocumentoReglamento,
        articulo: this.articulo,
        inciso: incisoVal,
        cuerpo: cuerpoVal
      };

      this.expedienteService.crearArticuloReglamento(payload).pipe(takeUntil(this.destroy$)).subscribe({
        next: () => {
          this.notificationService.success('Artículo creado con éxito.');
          this.cerrarModal();
          this.cargarArticulos();
        },
        error: (err) => {
          this.notificationService.error(httpErrorMessage(err, 'No se pudo guardar el artículo.'));
        }
      });
    }
  }

  abrirModalEliminar(art: ArticuloReglamentoDTO): void {
    const estabaAbierto = this.modalEliminarAbierto;
    this.articuloAEliminar = art;
    this.modalEliminarAbierto = true;
    if (!estabaAbierto) {
      this.scrollLock?.lock();
    }
  }

  cerrarModalEliminar(): void {
    const estabaAbierto = this.modalEliminarAbierto;
    this.modalEliminarAbierto = false;
    this.articuloAEliminar = null;
    if (estabaAbierto) {
      this.scrollLock?.unlock();
    }
  }

  confirmarEliminar(): void {
    if (!this.articuloAEliminar) {
      return;
    }

    const id = this.articuloAEliminar.id;
    this.expedienteService.eliminarArticuloReglamento(id).pipe(takeUntil(this.destroy$)).subscribe({
      next: () => {
        this.notificationService.success('Artículo eliminado con éxito.');
        this.cerrarModalEliminar();
        this.cargarArticulos();
      },
      error: (err) => {
        this.notificationService.error(httpErrorMessage(err, 'No se pudo eliminar el artículo.'));
      }
    });
  }

  // --- Jurisprudencia Histórica (SCRUM-125) ---

  get jurisTotalPages(): number {
    return Math.max(1, Math.ceil(this.jurisTotal / this.jurisPageSize));
  }

  cargarJurisprudencia(): void {
    this.jurisListaSub?.unsubscribe();
    this.cargandoJurisprudencia = true;
    this.jurisListaSub = this.expedienteService
      .listarJurisprudencia({
        q: this.jurisBusqueda,
        clasificacion: this.jurisClasificacion || undefined,
        tipo: this.jurisTipo || undefined,
        fecha_desde: this.jurisFechaDesde || undefined,
        fecha_hasta: this.jurisFechaHasta || undefined,
        puntos_min: this.jurisPuntosMin,
        puntos_max: this.jurisPuntosMax,
        page: this.jurisPage,
        page_size: this.jurisPageSize
      })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (resp) => {
          this.jurisprudenciaItems = resp?.results || [];
          this.jurisTotal = resp?.count ?? this.jurisprudenciaItems.length;
          this.cargandoJurisprudencia = false;
          this.cdr?.markForCheck();
        },
        error: (err) => {
          this.cargandoJurisprudencia = false;
          this.cdr?.markForCheck();
          this.notificationService.error(
            httpErrorMessage(err, 'Error al cargar la jurisprudencia institucional.')
          );
        }
      });
  }

  onJurisFiltroChange(): void {
    this.jurisPage = 1;
    this.jurisFiltro$.next(false);
  }

  buscarJurisprudenciaInmediato(): void {
    this.jurisFiltro$.next(true);
    this.jurisPage = 1;
    this.cargarJurisprudencia();
  }

  obtenerConceptoJurisprudencia(
    item?: { clasificacion?: string | null; concepto?: string | null } | null
  ): string {
    if (!item) {
      return '—';
    }
    if (item.clasificacion && item.clasificacion !== 'GENERAL') {
      return item.clasificacion;
    }
    return item.concepto || item.clasificacion || '—';
  }

  formatearMedidaImpacto(medida: string | null, puntos: string | null): string {
    if (medida === 'LLAMADO_ATENCION') {
      return 'Llamado de atención';
    }
    if (medida === 'FELICITACION') {
      return 'Felicitación';
    }
    if (medida) {
      return medida;
    }
    return puntos ? `${puntos} pts` : 'Sin movimiento';
  }

  limpiarFiltrosJurisprudencia(): void {
    this.jurisFiltro$.next(true);
    this.jurisBusqueda = '';
    this.jurisClasificacion = '';
    this.jurisTipo = '';
    this.jurisFechaDesde = '';
    this.jurisFechaHasta = '';
    this.jurisPuntosMin = null;
    this.jurisPuntosMax = null;
    this.jurisPage = 1;
    this.cargarJurisprudencia();
  }

  cambiarPaginaJurisprudencia(nuevaPagina: number): void {
    if (nuevaPagina < 1 || nuevaPagina > this.jurisTotalPages || nuevaPagina === this.jurisPage) {
      return;
    }
    this.jurisPage = nuevaPagina;
    this.cargarJurisprudencia();
  }

  abrirModalJurisprudencia(item: JurisprudenciaItemDTO): void {
    this.detalleJurisSub?.unsubscribe();
    this.lastFocusedElement = document.activeElement as HTMLElement | null;
    this.modalJurisAbierto = true;
    this.cargandoDetalleJuris = true;
    this.detalleJurisprudencia = null;
    window.setTimeout(() => document.getElementById('modal-juris-dialog')?.focus(), 0);

    this.detalleJurisSub = this.expedienteService
      .obtenerJurisprudenciaDetalle(item.expediente_id)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (detalle) => {
          this.detalleJurisprudencia = detalle;
          this.cargandoDetalleJuris = false;
        },
        error: (err) => {
          this.cargandoDetalleJuris = false;
          this.modalJurisAbierto = false;
          this.notificationService.error(
            httpErrorMessage(err, 'No se pudo cargar el detalle de la resolución.')
          );
        }
      });
  }

  cerrarModalJurisprudencia(): void {
    this.detalleJurisSub?.unsubscribe();
    this.modalJurisAbierto = false;
    this.cargandoDetalleJuris = false;
    this.detalleJurisprudencia = null;
    this.lastFocusedElement?.focus?.();
    this.lastFocusedElement = null;
  }

  descargarJurisprudenciaPdf(expedienteId?: number | null): void {
    if (!expedienteId || this.descargandoPdfJuris) {
      return;
    }
    this.descargandoPdfJuris = true;
    this.expedienteService
      .descargarJurisprudenciaPdf(expedienteId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (blob) => {
          const url = URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.setAttribute('href', url);
          link.setAttribute('download', `resolucion_expediente_${expedienteId}.pdf`);
          document.body.appendChild(link);
          link.click();
          document.body.removeChild(link);
          const timerId = window.setTimeout(() => {
            this.revokeTimers.delete(timerId);
            URL.revokeObjectURL(url);
          }, 1000);
          this.revokeTimers.add(timerId);
          this.descargandoPdfJuris = false;
          this.notificationService.success('PDF oficial de la resolución descargado.');
        },
        error: (err) => {
          this.descargandoPdfJuris = false;
          this.notificationService.error(
            httpErrorMessage(err, 'No se pudo descargar el PDF oficial de la resolución.')
          );
        }
      });
  }

  formatearImpactoJurisprudencia(item: JurisprudenciaItemDTO): string {
    if (item.puntos_finales !== null && item.puntos_finales !== undefined && item.puntos_finales !== '') {
      return `${item.puntos_finales} pts`;
    }
    if (item.medidas && item.medidas.length > 0) {
      return item.medidas.join(', ');
    }
    return '—';
  }

  puedeIrAExpediente(item?: { puede_ver_expediente?: boolean } | null): boolean {
    if (!item) {
      return false;
    }
    return Boolean(item.puede_ver_expediente) || this.esAutoridadExpediente();
  }

  irAGestionarExpedientes(expedienteId: number): void {
    this.cerrarModalJurisprudencia();
    this.router?.navigate(['/gestionar-expedientes'], {
      queryParams: { expediente: expedienteId }
    });
  }
}
