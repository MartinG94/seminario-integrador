import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  OnDestroy,
  OnInit,
} from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { PageEvent } from '@angular/material/paginator';
import { Subject } from 'rxjs';
import { debounceTime, distinctUntilChanged, takeUntil } from 'rxjs/operators';
import { RankingService } from '../services/ranking.service';
import { NotificationService } from '../services/notification.service';
import { RankingSocio } from './ranking-socio.model';
import {
  UMBRALES_INICIALES,
  UmbralesVigentes,
  formatearPuntos,
  nivelSaldo,
  umbralAlerta
} from './ranking-thresholds';
import { ParametrosVigentesService } from '../services/parametros-vigentes.service';
import { TrackByUtils } from '../utils/track-by.util';
import { formatCategoriaLabel } from '../utils/categoria-label.util';
import { RankingPaginationParams } from '../models/paginated-response.model';
import { ExpedientesSocioDialogComponent } from './expedientes-socio-dialog/expedientes-socio-dialog.component';

export type RankingColumnaOrden =
  | 'posicion'
  | 'socio'
  | 'numero_socio'
  | 'categoria'
  | 'grupo'
  | 'subcomision'
  | 'saldo';

@Component({
  selector: 'app-ranking-socios',
  templateUrl: './ranking-socios.component.html',
  styleUrls: ['./ranking-socios.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RankingSociosComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private readonly search$ = new Subject<string>();
  private searchDebounceSubInitialized = false;
  private subcomisionesAcumuladas = new Set<string>();
  private gruposAcumulados = new Set<string>();
  private subcomisionesCargadasDesdeApi = false;
  private gruposCargadosDesdeApi = false;

  totalEnAlertas: number | null = null;

  private _socios: RankingSocio[] = [];
  get socios(): RankingSocio[] {
    return this._socios;
  }
  set socios(val: RankingSocio[]) {
    this._socios = val;
    this.markDirty();
  }

  private _sortKey: RankingColumnaOrden | null = null;
  get sortKey(): RankingColumnaOrden | null {
    return this._sortKey;
  }
  set sortKey(val: RankingColumnaOrden | null) {
    this._sortKey = val;
    this.markDirty();
  }

  private _sortDir: 'asc' | 'desc' = 'asc';
  get sortDir(): 'asc' | 'desc' {
    return this._sortDir;
  }
  set sortDir(val: 'asc' | 'desc') {
    this._sortDir = val;
    this.markDirty();
  }

  private _filtroTexto = '';
  get filtroTexto(): string {
    return this._filtroTexto;
  }
  set filtroTexto(val: string) {
    this._filtroTexto = val;
    this.markDirty();
  }

  private _filtroCategoria: 'ACTIVO' | 'PASIVO' | '' = '';
  get filtroCategoria(): 'ACTIVO' | 'PASIVO' | '' {
    return this._filtroCategoria;
  }
  set filtroCategoria(val: 'ACTIVO' | 'PASIVO' | '') {
    this._filtroCategoria = val;
    this.markDirty();
  }

  private _filtroSubcomision = '';
  get filtroSubcomision(): string {
    return this._filtroSubcomision;
  }
  set filtroSubcomision(val: string) {
    this._filtroSubcomision = val;
    this.markDirty();
  }

  private _filtroGrupo = '';
  get filtroGrupo(): string {
    return this._filtroGrupo;
  }
  set filtroGrupo(val: string) {
    this._filtroGrupo = val;
    this.markDirty();
  }

  subcomisiones: string[] = [];
  grupos: string[] = [];

  private _paginaActual = 1;
  get paginaActual(): number {
    return this._paginaActual;
  }
  set paginaActual(val: number) {
    this._paginaActual = val;
    this.cdr.markForCheck();
  }

  private _tamanoPagina = 10;
  get tamanoPagina(): number {
    return this._tamanoPagina;
  }
  set tamanoPagina(val: number) {
    this._tamanoPagina = val;
    this.markDirty();
  }

  readonly pageSizeOptions = [10, 20, 50, 100];
  totalRegistros = 0;

  private _soloAlertas = false;
  get soloAlertas(): boolean {
    return this._soloAlertas;
  }
  set soloAlertas(val: boolean) {
    this._soloAlertas = val;
    this.markDirty();
  }

  get tabActiva(): 'general' | 'alertas' {
    return this.soloAlertas ? 'alertas' : 'general';
  }
  set tabActiva(val: 'general' | 'alertas') {
    this.soloAlertas = val === 'alertas';
  }

  cargando = false;
  error: string | null = null;

  /** Umbrales vigentes del panel de administración (Spec 011). */
  umbrales: UmbralesVigentes = { ...UMBRALES_INICIALES };

  get umbralAlertaVigente(): number {
    return umbralAlerta(this.umbrales);
  }

  get umbralAlertaTexto(): string {
    return formatearPuntos(this.umbralAlertaVigente);
  }

  readonly trackBySocioId = (index: number, item: RankingSocio): string =>
    TrackByUtils.bySocio(index, item);

  readonly trackByValue = (_index: number, item: string): string => item;

  formatCategoria(categoria?: string | null): string {
    return formatCategoriaLabel(categoria, 'Sin categoría');
  }

  constructor(
    public rankingService: RankingService,
    public dialog: MatDialog,
    private notifications: NotificationService,
    private cdr: ChangeDetectorRef,
    private parametros: ParametrosVigentesService
  ) {}

  private markDirty(): void {
    this.cdr?.markForCheck();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  // Ficha Institucional reemplazada por Detalle de expedientes (mejora UX ranking); se conserva sin uso.
  /*
  abrirLegajoSocio(socio: RankingSocio): void {
    if (!socio) return;
    this.dialog.open(SocioLegajoDialogComponent, {
      width: '100%',
      maxWidth: '600px',
      data: {
        socioId: socio.id,
        nombreSocio: `${socio.nombre} ${socio.apellido}`.trim(),
        saldo: socio.saldo
      }
    });
  }
  */

  abrirExpedientesSocio(socio: RankingSocio): void {
    if (!socio) return;

    this.dialog.open(ExpedientesSocioDialogComponent, {
      width: '100%',
      maxWidth: '700px',
      maxHeight: '90vh',
      panelClass: ['aveit-dialog-panel', 'expedientes-socio-dialog-panel'],
      data: {
        numeroSocio: socio.numero_socio === null || socio.numero_socio === undefined
          ? ''
          : String(socio.numero_socio),
        nombreSocio: `${socio.nombre} ${socio.apellido}`.trim(),
        saldo: socio.saldo
      }
    });
  }

  onRowKeyDown(event: KeyboardEvent, socio: RankingSocio): void {
    if (!event) return;

    if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
      event.preventDefault();
      this.abrirExpedientesSocio(socio);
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

  ngOnInit(): void {
    if (!this.searchDebounceSubInitialized) {
      this.searchDebounceSubInitialized = true;
      this.search$
        .pipe(debounceTime(300), distinctUntilChanged(), takeUntil(this.destroy$))
        .subscribe(() => {
          this.paginaActual = 1;
          this.cargarRanking();
        });
    }
    this.parametros
      .umbrales()
      .pipe(takeUntil(this.destroy$))
      .subscribe(umbrales => {
        this.umbrales = umbrales;
        this.markDirty();
      });

    this.rankingService
      .obtenerRanking({ solo_alertas: true, page: 1, page_size: 1 })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (response) => {
          if (!Array.isArray(response) && typeof response?.count === 'number') {
            this.totalEnAlertas = response.count;
            this.markDirty();
          }
        },
        error: () => {
          // Silencioso: conserva fallback local si falla la consulta global
        }
      });

    if (typeof this.rankingService.obtenerFiltrosRanking === 'function') {
      const filtros$ = this.rankingService.obtenerFiltrosRanking();
      if (filtros$) {
        filtros$.pipe(takeUntil(this.destroy$)).subscribe({
          next: (filtros) => {
            if (Array.isArray(filtros?.subcomisiones) && filtros.subcomisiones.length > 0) {
              this.subcomisiones = [...filtros.subcomisiones].sort((a, b) =>
                a.localeCompare(b, 'es')
              );
              this.subcomisionesCargadasDesdeApi = true;
            }
            if (Array.isArray(filtros?.grupos) && filtros.grupos.length > 0) {
              this.grupos = [...filtros.grupos].sort((a, b) => {
                const numA = parseInt(a.replace(/\D/g, '') || '0', 10);
                const numB = parseInt(b.replace(/\D/g, '') || '0', 10);
                return numA - numB;
              });
              this.gruposCargadosDesdeApi = true;
            }
            this.markDirty();
          },
          error: () => {
            // Fallback silencioso a los sets acumulados desde los resultados paginados
          }
        });
      }
    }

    this.cargarRanking();
  }

  private buildServerOrdering(): string {
    if (!this.sortKey) {
      return 'grupo,apellido,nombre';
    }
    const prefix = this.sortDir === 'desc' ? '-' : '';
    switch (this.sortKey) {
      case 'posicion':
        return this.sortDir === 'desc' ? 'saldo' : '-saldo';
      case 'socio':
        return `${prefix}apellido,${prefix}nombre`;
      case 'numero_socio':
        return `${prefix}id`;
      case 'categoria':
        return `${prefix}categoria`;
      case 'grupo':
        return `${prefix}grupo`;
      case 'subcomision':
        return `${prefix}subcomision`;
      case 'saldo':
        return `${prefix}saldo`;
      default:
        return 'grupo,apellido,nombre';
    }
  }

  cargarRanking(): void {
    this.cargando = true;
    this.error = null;
    this.cdr?.markForCheck();

    const params: RankingPaginationParams = {
      ordering: this.buildServerOrdering(),
      search: this.filtroTexto.trim() || undefined,
      categoria: this.filtroCategoria || undefined,
      subcomision: this.filtroSubcomision || undefined,
      grupo: this.filtroGrupo || undefined,
      solo_alertas: this.soloAlertas ? true : undefined,
      page: this.paginaActual,
      page_size: this.tamanoPagina,
    };

    this.rankingService
      .obtenerRanking(params)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (response) => {
          const socios = Array.isArray(response) ? response : (response?.results ?? []);
          const countVal =
            !Array.isArray(response) && typeof response?.count === 'number'
              ? response.count
              : socios.length;

          this.totalRegistros = countVal;

          const sinOtrosFiltros =
            !this.filtroTexto.trim() &&
            !this.filtroCategoria &&
            !this.filtroSubcomision &&
            !this.filtroGrupo;
          if (this.soloAlertas && sinOtrosFiltros) {
            this.totalEnAlertas = countVal;
          }

          const offset = (this.paginaActual - 1) * this.tamanoPagina;
          socios.forEach((socio, index) => {
            if (socio.posicion === undefined || socio.posicion === null) {
              socio.posicion = offset + index + 1;
            }
          });

          this.socios = socios;

          socios.forEach((s) => {
            if (s.subcomision && s.subcomision !== 'Sin Subcomisión') {
              this.subcomisionesAcumuladas.add(s.subcomision);
            }
            if (s.grupo && s.grupo.trim() !== '' && s.grupo !== 'Sin grupo') {
              this.gruposAcumulados.add(s.grupo);
            }
          });

          if (!this.subcomisionesCargadasDesdeApi) {
            this.subcomisiones = [...this.subcomisionesAcumuladas].sort((a, b) =>
              a.localeCompare(b, 'es')
            );
          }
          if (!this.gruposCargadosDesdeApi) {
            this.grupos = [...this.gruposAcumulados].sort((a, b) => {
              const numA = parseInt(a.replace(/\D/g, '') || '0', 10);
              const numB = parseInt(b.replace(/\D/g, '') || '0', 10);
              return numA - numB;
            });
          }

          this.cargando = false;
          this.markDirty();
        },
        error: () => {
          this.socios = [];
          this.totalRegistros = 0;
          this.error = 'No se pudo cargar el ranking. Intentá nuevamente.';
          this.notifications.error(this.error);
          this.cargando = false;
          this.markDirty();
        }
      });
  }

  onFiltroSelectChange(): void {
    this.paginaActual = 1;
    this.cargarRanking();
  }

  onFiltroChange(texto: string): void {
    this.filtroTexto = texto;
    this.paginaActual = 1;
    this.search$.next(texto);
  }

  limpiarFiltros(): void {
    this.filtroTexto = '';
    this.filtroCategoria = '';
    this.filtroSubcomision = '';
    this.filtroGrupo = '';
    this.soloAlertas = false;
    this.paginaActual = 1;
    this.cargarRanking();
  }

  get ordenSaldo(): 'asc' | 'desc' | null {
    return this.sortKey === 'saldo' ? this.sortDir : null;
  }

  set ordenSaldo(val: 'asc' | 'desc' | null) {
    if (val) {
      this.sortKey = 'saldo';
      this.sortDir = val;
    } else {
      if (this.sortKey === 'saldo') {
        this.sortKey = null;
      }
    }
  }

  alternarOrden(columna: RankingColumnaOrden): void {
    if (this.sortKey !== columna) {
      this.sortKey = columna;
      this.sortDir = columna === 'saldo' ? 'desc' : 'asc';
    } else {
      if (columna === 'saldo') {
        if (this.sortDir === 'desc') {
          this.sortDir = 'asc';
        } else {
          this.sortKey = null;
          this.sortDir = 'asc';
        }
      } else {
        if (this.sortDir === 'asc') {
          this.sortDir = 'desc';
        } else {
          this.sortKey = null;
          this.sortDir = 'asc';
        }
      }
    }
    this.paginaActual = 1;
    this.cargarRanking();
  }

  alternarOrdenSaldo(): void {
    this.alternarOrden('saldo');
  }

  getIconoOrden(columna: RankingColumnaOrden): string {
    if (this.sortKey !== columna) return 'swap_vert';
    return this.sortDir === 'asc' ? 'arrow_upward' : 'arrow_downward';
  }

  getNivel(s: RankingSocio): 'critico' | 'preventivo' | 'regular' {
    return nivelSaldo(s.saldo, this.umbrales);
  }

  getRowClass(s: RankingSocio): string {
    const nivel = this.getNivel(s);
    if (nivel === 'critico') return 'row-cese';
    if (nivel === 'preventivo') return 'row-alerta';
    return '';
  }

  getBadgeClase(socio: RankingSocio): string {
    const nivel = this.getNivel(socio);
    if (nivel === 'critico') return 'badge-mat-danger';
    if (nivel === 'preventivo') return 'badge-mat-warning';
    return 'badge-mat-success';
  }

  getEstadoDescripcion(socio: RankingSocio): string {
    const nivel = this.getNivel(socio);
    if (nivel === 'critico') return 'Límite Crítico: Cese Estatutario';
    if (nivel === 'preventivo') return 'Alerta Preventiva';
    return 'Habilitado Regular';
  }

  toggleFiltroAlerta(): void {
    this.soloAlertas = !this.soloAlertas;
    this.paginaActual = 1;
    this.cargarRanking();
  }

  setTab(tab: 'general' | 'alertas'): void {
    this.soloAlertas = tab === 'alertas';
    this.paginaActual = 1;
    this.cargarRanking();
  }

  get cantidadSociosEnAlerta(): number {
    if (this.totalEnAlertas !== null) {
      return this.totalEnAlertas;
    }
    const umbral = this.umbralAlertaVigente;
    return this.socios.filter((s) => s.saldo <= umbral).length;
  }

  get sociosOrdenados(): RankingSocio[] {
    return this.socios;
  }

  get sociosPaginados(): RankingSocio[] {
    return this.socios;
  }

  get totalPaginas(): number {
    return Math.max(1, Math.ceil(this.totalRegistros / this.tamanoPagina));
  }

  onMatPageChange(event: PageEvent): void {
    const sizeChanged = event.pageSize !== this.tamanoPagina;
    this.tamanoPagina = event.pageSize;
    this.paginaActual = sizeChanged ? 1 : event.pageIndex + 1;
    this.cargarRanking();
  }

  cambiarPagina(pagina: number): void {
    if (pagina >= 1 && pagina <= this.totalPaginas) {
      this.paginaActual = pagina;
      this.cargarRanking();
    }
  }

  irAPrimera(): void {
    this.cambiarPagina(1);
  }

  irAUltima(): void {
    this.cambiarPagina(this.totalPaginas);
  }

  cambiarTamanoPagina(tamano: number): void {
    const parsed = Number(tamano);
    this.tamanoPagina = parsed > 0 ? parsed : 10;
    this.paginaActual = 1;
    this.cargarRanking();
  }

  get textoContador(): string {
    const total = this.totalRegistros;
    if (total === 0) {
      return 'Mostrando 0 de 0 socios';
    }
    const inicio = (this.paginaActual - 1) * this.tamanoPagina + 1;
    const fin = Math.min(this.paginaActual * this.tamanoPagina, total);
    return `Mostrando ${inicio}–${fin} de ${total} socios`;
  }
}
