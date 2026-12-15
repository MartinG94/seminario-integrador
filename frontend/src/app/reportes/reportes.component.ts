import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  HostListener,
  OnInit,
  OnDestroy,
  Optional
} from '@angular/core';
import { Subject, Subscription } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import {
  ReportesService,
  MetricasT01DTO,
  MetricasReunionesDTO,
  MetricasSubcomisionDTO,
  HistoricoRecordsDTO,
  SubcomisionItemDTO,
  BalanceCuatrimestralDTO,
  ReportesResumenDTO,
  SocioSubcomisionRow,
  ResumenConceptoItemDTO,
  ResumenSubcomisionItemDTO,
  ResumenAutoridadItemDTO,
  TopHistoricoItem,
  BalanceSubcomisionRowDTO,
  BalanceGrupoRowDTO,
  BalanceSocioRowDTO
} from '../services/reportes.service';
import { NotificationService, httpErrorMessage } from '../services/notification.service';
import { TrackByUtils } from '../utils/track-by.util';
import { formatCategoriaLabel } from '../utils/categoria-label.util';

export interface DonutSegment {
  key: string;
  label: string;
  porcentaje: number;
  cantidad: number;
  dasharray: string;
  dashoffset: number;
  strokeClass: string;
  dotClass: string;
}

export type ReportesTab = 'resumen' | 't01' | 'reuniones' | 'subcomision' | 'historico' | 'balance';

@Component({
  selector: 'app-reportes',
  templateUrl: './reportes.component.html',
  styleUrls: ['./reportes.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class ReportesComponent implements OnInit, OnDestroy {
  public Math = Math;

  private readonly destroy$ = new Subject<void>();
  private readonly revokeTimers = new Set<number>();
  private cachedMaxClasificacion = 50;
  private cachedMaxPuntosT01 = 70;
  private cachedMaxCategoriasReuniones = 30;
  private cachedMaxSociosGrupo = 90;
  private cachedMaxPuntosSubcom = 10;
  private cachedMaxSerieAnual = 600;
  private cachedMaxPuntosHistorico = 600;

  readonly trackById = (index: number, item: any): any =>
    TrackByUtils.byId(index, item);
  readonly trackByValue = (index: number, item: any): any =>
    TrackByUtils.byValue(index, item);
  readonly trackByClasificacion = (index: number, item: any): any =>
    item?.clasificacion || item?.categoria || item?.tipo || item?.subcomision_nombre || item?.subcomision || index;
  readonly trackByGrupo = (index: number, item: any): any =>
    item?.grupo || index;
  readonly trackByPunto = (index: number, item: any): any =>
    item?.label ?? (item?.puntaje !== undefined && item?.puntaje !== null ? item.puntaje : (item?.puntos !== undefined ? item.puntos : index));
  readonly trackByAnio = (index: number, item: any): any =>
    item?.anio || index;
  readonly trackBySocio = (index: number, item: any): any =>
    item?.socio_id ?? item?.id ?? item?.numero_socio ?? item?.legajo ?? index;
  readonly trackBySegment = (index: number, item: DonutSegment): string =>
    item?.key || String(index);

  tabActiva: ReportesTab = 't01';

  subcomisiones: SubcomisionItemDTO[] = [];
  filtroSubcomisionId: number | null = null;
  filtroAnioT01: number | null = null;
  filtroAnioReuniones: number | null = null;
  filtroAnioSubcomision: number | null = null;
  selectedSubcomisionId: number = 6; // Gestión Social y Ambiental por defecto

  private readonly collatorEsAr = new Intl.Collator('es-AR', {
    numeric: true,
    sensitivity: 'base'
  });

  ordenTablas: Record<string, { col: string; dir: 'asc' | 'desc' }> = {
    subcomision: { col: 'posicion', dir: 'asc' }
  };
  sortAnnouncement = '';

  ordenSubcomisionCol:
    | 'posicion'
    | 'apellido'
    | 'nombre'
    | 'numero_socio'
    | 'grupo'
    | 'puntos_asignados_ciclo'
    | 'puntos_totales' = 'posicion';
  ordenSubcomisionDir: 'asc' | 'desc' = 'asc';

  // Filtros Resumen General (PO 7)
  resumenAnio: number | null = null;
  resumenCuatrimestre: string | null = null;
  resumenSubcomisionId: number | null = null;
  resumenConcepto: string | null = null;

  // Filtros Balance Cuatrimestral (SCRUM-124 / Art. 137)
  balanceAnio: number = new Date().getFullYear();
  balanceAniosDisponibles: number[] = Array.from(
    { length: 5 },
    (_, i) => new Date().getFullYear() - i
  );
  balanceCuatrimestre: 1 | 2 = new Date().getMonth() < 6 ? 1 : 2;
  balanceSubcomisionId: number | null = null;
  exportandoBalancePdf = false;
  exportandoBalanceCsv = false;

  cargando: boolean = false;
  errorCarga: boolean = false;

  reportesResumen: ReportesResumenDTO | null = null;
  metricasT01: MetricasT01DTO | null = null;
  metricasReuniones: MetricasReunionesDTO | null = null;
  metricasSubcomision: MetricasSubcomisionDTO | null = null;
  historicoRecords: HistoricoRecordsDTO | null = null;
  balanceCuatrimestral: BalanceCuatrimestralDTO | null = null;

  donutT01Segments: DonutSegment[] = [];
  donutReunionesSegments: DonutSegment[] = [];
  printTimestamp: string = '';

  private subs: Subscription[] = [];

  constructor(
    private reportesService: ReportesService,
    private cdr: ChangeDetectorRef,
    @Optional() private notificationService?: NotificationService
  ) {}

  ngOnInit(): void {
    this.refreshPrintMetadata();
    this.cargarSubcomisiones();
    this.cargarDatosTabActiva();
  }

  @HostListener('window:beforeprint')
  onBeforePrint(): void {
    this.refreshPrintMetadata();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.subs.forEach(s => s.unsubscribe());
    this.revokeTimers.forEach(id => window.clearTimeout(id));
    this.revokeTimers.clear();
  }

  private recomputeEscalados(): void {
    this.cachedMaxClasificacion = this.metricasT01?.expedientes_por_clasificacion?.length
      ? Math.max(...this.metricasT01.expedientes_por_clasificacion.map(c => c.cantidad), 10)
      : 50;
    this.cachedMaxPuntosT01 = this.metricasT01?.distribucion_puntos?.length
      ? Math.max(...this.metricasT01.distribucion_puntos.map(p => p.cantidad), 10)
      : 70;
    this.cachedMaxCategoriasReuniones = this.metricasReuniones?.expedientes_por_categoria?.length
      ? Math.max(...this.metricasReuniones.expedientes_por_categoria.map(c => c.cantidad), 10)
      : 30;
    this.cachedMaxSociosGrupo = this.metricasReuniones?.socios_por_grupo?.length
      ? Math.max(...this.metricasReuniones.socios_por_grupo.map(g => g.cantidad), 10)
      : 90;
    this.cachedMaxPuntosSubcom = this.metricasSubcomision?.distribucion_puntos?.length
      ? Math.max(...this.metricasSubcomision.distribucion_puntos.map(p => p.cantidad), 5)
      : 10;
    this.cachedMaxSerieAnual = this.historicoRecords?.serie_anual?.length
      ? Math.max(...this.historicoRecords.serie_anual.map(s => s.cantidad), 100)
      : 600;
    this.cachedMaxPuntosHistorico = this.historicoRecords?.distribucion_historica_puntos?.length
      ? Math.max(...this.historicoRecords.distribucion_historica_puntos.map(p => p.cantidad), 100)
      : 600;
    this.recomputeDonuts();
  }

  private recomputeDonuts(): void {
    const t01Palette: Array<{ stroke: string; dot: string }> = [
      { stroke: 'stroke-58', dot: 'dot-g58' },
      { stroke: 'stroke-59', dot: 'dot-g59' },
      { stroke: 'stroke-61', dot: 'dot-g61' },
      { stroke: 'stroke-60', dot: 'dot-g60' },
      { stroke: 'stroke-57', dot: 'dot-g57' },
    ];
    const grupoClassMap: Record<string, { stroke: string; dot: string }> = {
      '58': { stroke: 'stroke-58', dot: 'dot-g58' },
      '59': { stroke: 'stroke-59', dot: 'dot-g59' },
      '61': { stroke: 'stroke-61', dot: 'dot-g61' },
      '60': { stroke: 'stroke-60', dot: 'dot-g60' },
      '57': { stroke: 'stroke-57', dot: 'dot-g57' },
    };

    let offsetT01 = 0;
    this.donutT01Segments = (this.metricasT01?.distribucion_por_grupo ?? []).map((g, index) => {
      const pct = Math.max(0, Number(g.porcentaje) || 0);
      const colors = grupoClassMap[String(g.grupo)] ?? t01Palette[index % t01Palette.length];
      const rawGrupo = String(g.grupo);
      const labelGrupo =
        rawGrupo.startsWith('G') || rawGrupo === 'Sin Grupo' ? rawGrupo : `Grupo ${rawGrupo}`;
      const seg: DonutSegment = {
        key: rawGrupo,
        label: labelGrupo,
        porcentaje: pct,
        cantidad: g.cantidad,
        dasharray: `${pct}, 100`,
        dashoffset: offsetT01 === 0 ? 0 : Number((-offsetT01).toFixed(2)),
        strokeClass: colors.stroke,
        dotClass: colors.dot,
      };
      offsetT01 += pct;
      return seg;
    });

    const reunionesPalette: Array<{ stroke: string; dot: string }> = [
      { stroke: 'stroke-dark', dot: 'bg-dark' },
      { stroke: 'stroke-grey', dot: 'bg-secondary' },
      { stroke: 'stroke-lightgrey', dot: 'bg-light-grey' },
    ];

    let offsetReuniones = 0;
    this.donutReunionesSegments = (this.metricasReuniones?.proporcion_aprobacion ?? []).map((p, index) => {
      const pct = Math.max(0, Number(p.porcentaje) || 0);
      let colors = reunionesPalette[index % reunionesPalette.length];
      if (p.tipo.includes('Aprobado por TD')) {
        colors = reunionesPalette[0];
      } else if (p.tipo.includes('Desaprobado por Sistema')) {
        colors = reunionesPalette[1];
      } else if (p.tipo.includes('Desaprobado por TD')) {
        colors = reunionesPalette[2];
      }
      const seg: DonutSegment = {
        key: p.tipo,
        label: p.tipo,
        porcentaje: pct,
        cantidad: p.cantidad,
        dasharray: `${pct}, 100`,
        dashoffset: offsetReuniones === 0 ? 0 : Number((-offsetReuniones).toFixed(2)),
        strokeClass: colors.stroke,
        dotClass: colors.dot,
      };
      offsetReuniones += pct;
      return seg;
    });
  }

  cambiarTab(tab: ReportesTab): void {
    if (this.tabActiva === tab) return;
    this.tabActiva = tab;
    this.cargarDatosTabActiva();
  }

  esSocioRecord(socio: SocioSubcomisionRow): boolean {
    const rec = this.historicoRecords?.record_absoluto;
    if (!rec) return false;
    if (socio.numero_socio != null && rec.socio_numero != null) {
      return Number(socio.numero_socio) === Number(rec.socio_numero);
    }
    if (socio.legajo && rec.legajo) {
      return String(socio.legajo) === String(rec.legajo);
    }
    return false;
  }

  formatCategoria(value?: string | null): string {
    return formatCategoriaLabel(value, '—');
  }

  cargarSubcomisiones(): void {
    const sub = this.reportesService.getSubcomisiones().pipe(takeUntil(this.destroy$)).subscribe({
      next: data => {
        this.subcomisiones = data;
        const gsa = data.find(s => s.nombre.toLowerCase().includes('social'));
        if (gsa) {
          this.selectedSubcomisionId = gsa.id;
        }
        this.cdr?.markForCheck();
      },
      error: err => {
        this.subcomisiones = [];
        this.notificationService?.error(
          httpErrorMessage(err, 'No se pudieron cargar las subcomisiones.')
        );
        this.cdr?.markForCheck();
      }
    });
    this.subs.push(sub);
  }

  cargarDatosTabActiva(): void {
    this.cargando = true;
    this.errorCarga = false;
    this.cdr?.markForCheck();

    if (this.tabActiva === 'resumen') {
      const sub = this.reportesService
        .getResumen({
          anio: this.resumenAnio,
          cuatrimestre: this.resumenCuatrimestre,
          subcomision_id: this.resumenSubcomisionId,
          concepto: this.resumenConcepto,
        })
        .pipe(takeUntil(this.destroy$))
        .subscribe({
          next: data => {
            this.reportesResumen = data;
            this.cargando = false;
            this.cdr?.markForCheck();
          },
          error: err => {
            console.error('Error al cargar Resumen General:', err);
            this.cargando = false;
            this.errorCarga = true;
            this.notificationService?.error(
              httpErrorMessage(err, 'No se pudo cargar el Resumen General de reportes.')
            );
            this.cdr?.markForCheck();
          }
        });
      this.subs.push(sub);
    } else if (this.tabActiva === 't01') {
      const sub = this.reportesService
        .getMetricasT01(this.filtroSubcomisionId || undefined, this.filtroAnioT01 ?? undefined)
        .pipe(takeUntil(this.destroy$))
        .subscribe({
        next: data => {
          this.metricasT01 = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas T01:', err);
          this.cargando = false;
          this.errorCarga = true;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudieron cargar los datos de Gestión por Pedidos.')
          );
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'reuniones') {
      const sub = this.reportesService
        .getMetricasReuniones(
          this.filtroSubcomisionId || undefined,
          this.filtroAnioReuniones ?? undefined
        )
        .pipe(takeUntil(this.destroy$))
        .subscribe({
        next: data => {
          this.metricasReuniones = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas Reuniones:', err);
          this.cargando = false;
          this.errorCarga = true;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudieron cargar los datos de Gestión por Reuniones.')
          );
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'subcomision') {
      const sub = this.reportesService
        .getMetricasSubcomision(this.selectedSubcomisionId, this.filtroAnioSubcomision ?? undefined)
        .pipe(takeUntil(this.destroy$))
        .subscribe({
        next: data => {
          this.metricasSubcomision = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas de Subcomisión:', err);
          this.cargando = false;
          this.errorCarga = true;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudieron cargar los datos de la Subcomisión.')
          );
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'historico') {
      const sub = this.reportesService.getHistoricoYRecords().pipe(takeUntil(this.destroy$)).subscribe({
        next: data => {
          this.historicoRecords = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar Histórico y Récords:', err);
          this.cargando = false;
          this.errorCarga = true;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudieron cargar los registros históricos.')
          );
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'balance') {
      const sub = this.reportesService
        .getBalanceCuatrimestral(this.balanceAnio, this.balanceCuatrimestre, this.balanceSubcomisionId)
        .pipe(takeUntil(this.destroy$))
        .subscribe({
          next: data => {
            this.balanceCuatrimestral = data;
            this.cargando = false;
            this.cdr?.markForCheck();
          },
          error: err => {
            console.error('Error al cargar Balance Cuatrimestral:', err);
            this.cargando = false;
            this.errorCarga = true;
            this.notificationService?.error(
              httpErrorMessage(err, 'No se pudo cargar el Balance Cuatrimestral.')
            );
            this.cdr?.markForCheck();
          }
        });
      this.subs.push(sub);
    }
  }

  onResumenFiltroChange(): void {
    this.resumenAnio = this.resumenAnio ? Number(this.resumenAnio) : null;
    this.resumenSubcomisionId = this.resumenSubcomisionId ? Number(this.resumenSubcomisionId) : null;
    this.resumenCuatrimestre = this.resumenCuatrimestre || null;
    this.resumenConcepto = this.resumenConcepto || null;
    if (this.tabActiva === 'resumen') {
      this.cargarDatosTabActiva();
    }
  }

  onBalanceFiltroChange(): void {
    this.balanceAnio = Number(this.balanceAnio);
    this.balanceCuatrimestre = Number(this.balanceCuatrimestre) === 2 ? 2 : 1;
    this.balanceSubcomisionId = this.balanceSubcomisionId ? Number(this.balanceSubcomisionId) : null;
    if (this.tabActiva === 'balance') {
      this.cargarDatosTabActiva();
    }
  }

  exportarBalancePdf(): void {
    if (this.exportandoBalancePdf) return;
    this.exportandoBalancePdf = true;
    this.cdr?.markForCheck();

    const sub = this.reportesService
      .descargarBalanceCuatrimestralPdf(this.balanceAnio, this.balanceCuatrimestre, this.balanceSubcomisionId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: blob => {
          this.descargarBlob(
            blob,
            `balance_cuatrimestral_${this.balanceAnio}_C${this.balanceCuatrimestre}.pdf`
          );
          this.exportandoBalancePdf = false;
          this.notificationService?.success('PDF oficial del Balance Cuatrimestral descargado.');
          this.cdr?.markForCheck();
        },
        error: err => {
          this.exportandoBalancePdf = false;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudo descargar el PDF oficial del Balance Cuatrimestral.')
          );
          this.cdr?.markForCheck();
        }
      });
    this.subs.push(sub);
  }

  exportarBalanceCsv(): void {
    if (this.exportandoBalanceCsv) return;
    this.exportandoBalanceCsv = true;
    this.cdr?.markForCheck();

    const sub = this.reportesService
      .descargarBalanceCuatrimestralCsv(this.balanceAnio, this.balanceCuatrimestre, this.balanceSubcomisionId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: blob => {
          this.descargarBlob(
            blob,
            `balance_cuatrimestral_${this.balanceAnio}_C${this.balanceCuatrimestre}.csv`
          );
          this.exportandoBalanceCsv = false;
          this.notificationService?.success('CSV del Balance Cuatrimestral descargado.');
          this.cdr?.markForCheck();
        },
        error: err => {
          this.exportandoBalanceCsv = false;
          this.notificationService?.error(
            httpErrorMessage(err, 'No se pudo descargar el CSV del Balance Cuatrimestral.')
          );
          this.cdr?.markForCheck();
        }
      });
    this.subs.push(sub);
  }

  private descargarBlob(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    const timerId = window.setTimeout(() => {
      this.revokeTimers.delete(timerId);
      URL.revokeObjectURL(url);
    }, 1000);
    this.revokeTimers.add(timerId);
  }

  onFiltroSubcomisionChange(id: any): void {
    this.filtroSubcomisionId = id ? Number(id) : null;
    this.cargarDatosTabActiva();
  }

  onFiltroAnioT01Change(anio: any): void {
    this.filtroAnioT01 = anio !== null && anio !== undefined && anio !== '' ? Number(anio) : null;
    this.cargarDatosTabActiva();
  }

  onFiltroAnioReunionesChange(anio: any): void {
    this.filtroAnioReuniones = anio !== null && anio !== undefined && anio !== '' ? Number(anio) : null;
    this.cargarDatosTabActiva();
  }

  onFiltroAnioSubcomisionChange(anio: any): void {
    this.filtroAnioSubcomision = anio !== null && anio !== undefined && anio !== '' ? Number(anio) : null;
    this.cargarDatosTabActiva();
  }

  onSubcomisionSelect(id: any): void {
    this.selectedSubcomisionId = Number(id);
    this.cargarDatosTabActiva();
  }

  limpiarFiltros(): void {
    this.filtroSubcomisionId = null;
    this.filtroAnioT01 = null;
    this.filtroAnioReuniones = null;
    this.filtroAnioSubcomision = null;
    this.balanceSubcomisionId = null;
    this.resumenAnio = null;
    this.resumenCuatrimestre = null;
    this.resumenSubcomisionId = null;
    this.resumenConcepto = null;
    this.cargarDatosTabActiva();
  }

  formatAnioSocialOrdinal(grupo: string): string {
    const mapa: Record<string, string> = {
      '1': '1er Año',
      '2': '2do Año',
      '3': '3er Año',
      '4': '4to Año',
      '5': '5to Año',
      '6': '6to Año'
    };
    const key = String(grupo ?? '').trim();
    return mapa[key] || key || 'Sin Grupo';
  }

  alternarOrdenTabla(tabla: string, col: string, label?: string): void {
    const actual = this.ordenTablas[tabla];
    const dir: 'asc' | 'desc' =
      actual && actual.col === col && actual.dir === 'asc' ? 'desc' : 'asc';
    this.ordenTablas[tabla] = { col, dir };

    if (tabla === 'subcomision') {
      this.ordenSubcomisionCol = col as
        | 'posicion'
        | 'apellido'
        | 'nombre'
        | 'numero_socio'
        | 'grupo'
        | 'puntos_asignados_ciclo'
        | 'puntos_totales';
      this.ordenSubcomisionDir = dir;
    }

    const colLabel = label || col;
    const dirLabel = dir === 'asc' ? 'ascendente' : 'descendente';
    this.sortAnnouncement = `Ordenado por ${colLabel} en orden ${dirLabel}.`;
  }

  getAriaSort(tabla: string, col: string): 'ascending' | 'descending' | null {
    const actual = this.ordenTablas[tabla];
    if (!actual || actual.col !== col) {
      return null;
    }
    return actual.dir === 'asc' ? 'ascending' : 'descending';
  }

  getIconoOrdenTabla(tabla: string, col: string): string {
    const actual = this.ordenTablas[tabla];
    if (!actual || actual.col !== col) {
      return 'unfold_more';
    }
    return actual.dir === 'asc' ? 'arrow_upward' : 'arrow_downward';
  }

  ordenarFilas<T>(
    tabla: string,
    rows: readonly T[] | null | undefined,
    getters: Record<string, (row: T) => string | number | null | undefined>
  ): T[] {
    if (!rows || rows.length === 0) {
      return [];
    }
    const orden = this.ordenTablas[tabla];
    if (!orden) {
      return [...rows];
    }
    const getter = getters[orden.col];
    if (!getter) {
      return [...rows];
    }
    const dir = orden.dir === 'asc' ? 1 : -1;
    return [...rows].sort((a, b) => {
      const valA = getter(a);
      const valB = getter(b);

      if (valA == null && valB == null) return 0;
      if (valA == null) return 1;
      if (valB == null) return -1;

      if (typeof valA === 'number' && typeof valB === 'number') {
        return (valA - valB) * dir;
      }

      const strA = String(valA).trim();
      const strB = String(valB).trim();
      const numA = typeof valA === 'number' ? valA : Number(strA);
      const numB = typeof valB === 'number' ? valB : Number(strB);
      if (strA !== '' && strB !== '' && Number.isFinite(numA) && Number.isFinite(numB)) {
        return (numA - numB) * dir;
      }

      return this.collatorEsAr.compare(strA, strB) * dir;
    });
  }

  alternarOrdenSubcomision(
    col: 'posicion' | 'apellido' | 'nombre' | 'numero_socio' | 'grupo' | 'puntos_asignados_ciclo' | 'puntos_totales'
  ): void {
    this.alternarOrdenTabla('subcomision', col);
  }

  getIconoOrdenSubcomision(
    col: 'posicion' | 'apellido' | 'nombre' | 'numero_socio' | 'grupo' | 'puntos_asignados_ciclo' | 'puntos_totales'
  ): string {
    return this.getIconoOrdenTabla('subcomision', col);
  }

  get resumenConceptosOrdenados(): ResumenConceptoItemDTO[] {
    return this.ordenarFilas('resumen_concepto', this.reportesResumen?.agrupacion_por_concepto, {
      concepto: c => c.nombre,
      total: c => c.total,
      sanciones: c => c.sanciones,
      meritos: c => c.meritos,
      emitidos: c => c.emitidos
    });
  }

  get resumenSubcomisionesOrdenadas(): ResumenSubcomisionItemDTO[] {
    return this.ordenarFilas('resumen_subcomision', this.reportesResumen?.pedidos_por_subcomision, {
      subcomision: s => s.subcomision_nombre,
      total: s => s.total_expedientes,
      intra: s => s.expedientes_intra,
      inter: s => s.expedientes_inter
    });
  }

  get resumenAutoridadesOrdenadas(): ResumenAutoridadItemDTO[] {
    return this.ordenarFilas('resumen_autoridad', this.reportesResumen?.pedidos_por_autoridad, {
      autoridad: a => a.nombre_completo,
      subcomision: a => a.subcomision,
      rol: a => a.rol_display,
      total: a => a.total_pedidos,
      sanciones: a => a.sanciones,
      meritos: a => a.meritos,
      tasa_emision: a => a.tasa_emision_pct
    });
  }

  get tablaSociosOrdenada(): SocioSubcomisionRow[] {
    return this.ordenarFilas('subcomision', this.metricasSubcomision?.tabla_socios, {
      posicion: s => s.posicion,
      apellido: s => s.apellido,
      nombre: s => s.nombre,
      numero_socio: s => s.numero_socio ?? s.legajo ?? '',
      grupo: s => s.grupo,
      puntos_asignados_ciclo: s => s.puntos_asignados_ciclo,
      puntos_totales: s => s.puntos_totales
    });
  }

  get historicoTopOrdenado(): TopHistoricoItem[] {
    return this.ordenarFilas('historico', this.historicoRecords?.top_historico, {
      posicion: t => t.posicion,
      socio_numero: t => t.socio_numero,
      apellido: t => t.apellido || t.nombre_completo,
      nombre: t => t.nombre || '',
      subcomision: t => t.subcomision,
      grupo: t => {
        const num = Number(t.grupo);
        return Number.isNaN(num) ? (t.grupo || '') : num;
      },
      puntaje_historico: t => t.puntaje_historico
    });
  }

  get balanceSubcomisionesOrdenadas(): BalanceSubcomisionRowDTO[] {
    return this.ordenarFilas('balance_subcomision', this.balanceCuatrimestral?.desglose_subcomisiones, {
      subcomision: r => r.subcomision_nombre,
      total_socios: r => r.total_socios,
      junior_socios: r => r.junior.total_socios,
      junior_saldo: r => r.junior.saldo_acumulado,
      senior_socios: r => r.senior.total_socios,
      senior_saldo: r => r.senior.saldo_acumulado,
      puntos_positivos: r => r.puntos_positivos,
      puntos_negativos: r => r.puntos_negativos,
      saldo_periodo: r => r.saldo_periodo
    });
  }

  get balanceGruposOrdenados(): BalanceGrupoRowDTO[] {
    return this.ordenarFilas('balance_grupo', this.balanceCuatrimestral?.desglose_grupos, {
      grupo: g => g.grupo,
      total_socios: g => g.total_socios,
      puntos_positivos: g => g.puntos_positivos,
      puntos_negativos: g => g.puntos_negativos,
      saldo_periodo: g => g.saldo_periodo
    });
  }

  get balanceNominaOrdenada(): BalanceSocioRowDTO[] {
    return this.ordenarFilas('balance_nomina', this.balanceCuatrimestral?.nomina_socios, {
      numero_socio: s => s.numero_socio ?? '',
      apellido: s => s.apellido,
      nombre: s => s.nombre,
      grupo: s => s.grupo || '',
      categoria: s => this.formatCategoria(s.categoria_display || s.categoria),
      subcomision: s => s.subcomision || '',
      saldo_periodo: s => s.saldo_periodo,
      saldo_acumulado: s => s.saldo_acumulado
    });
  }

  getPrintReportTitle(): string {
    switch (this.tabActiva) {
      case 'resumen':
        return 'Resumen General de Reportes';
      case 't01':
        return 'Gestión de Expedientes por Pedidos';
      case 'reuniones':
        return 'Gestión de Expedientes por Reuniones';
      case 'subcomision':
        if (this.metricasSubcomision?.subcomision?.nombre) {
          return `Balance por Subcomisión: ${this.metricasSubcomision.subcomision.nombre}`;
        }
        return 'Balance por Subcomisión';
      case 'historico':
        return 'Récords e Histórico Institucional';
      case 'balance':
        return 'Balance Cuatrimestral de Auditoría Interna';
    }
  }

  getPrintFiltersSummary(): string {
    const parts: string[] = [];
    const resolveSubcomision = (id: number | null | undefined): string | null => {
      if (id == null) return null;
      const found = this.subcomisiones.find(s => Number(s.id) === Number(id));
      return found ? found.nombre : `#${id}`;
    };

    if (this.tabActiva === 'resumen') {
      if (this.resumenAnio != null) {
        parts.push(`Año: ${this.resumenAnio}`);
      }
      if (this.resumenCuatrimestre) {
        const periodoLabel =
          this.resumenCuatrimestre === '1'
            ? '1.º Cuatrimestre'
            : this.resumenCuatrimestre === '2'
              ? '2.º Cuatrimestre'
              : this.resumenCuatrimestre === 'anual'
                ? 'Anual'
                : this.resumenCuatrimestre;
        parts.push(`Período: ${periodoLabel}`);
      }
      const subcom = resolveSubcomision(this.resumenSubcomisionId);
      if (subcom) {
        parts.push(`Subcomisión: ${subcom}`);
      }
      if (this.resumenConcepto) {
        const conceptoLabel =
          this.resumenConcepto === 'SIN_CLASIFICAR'
            ? 'Sin clasificar'
            : this.reportesResumen?.catalogo_conceptos?.find(c => c.codigo === this.resumenConcepto)?.nombre ||
              this.resumenConcepto;
        parts.push(`Concepto: ${conceptoLabel}`);
      }
    } else if (this.tabActiva === 't01' || this.tabActiva === 'reuniones') {
      const subcom = resolveSubcomision(this.filtroSubcomisionId);
      if (subcom) {
        parts.push(`Subcomisión: ${subcom}`);
      }
      const anio = this.tabActiva === 't01' ? this.filtroAnioT01 : this.filtroAnioReuniones;
      if (anio != null) {
        parts.push(`Año: ${anio}`);
      }
    } else if (this.tabActiva === 'subcomision') {
      const subcomNombre =
        this.metricasSubcomision?.subcomision?.nombre || resolveSubcomision(this.selectedSubcomisionId);
      if (subcomNombre) {
        parts.push(`Subcomisión: ${subcomNombre}`);
      }
      if (this.filtroAnioSubcomision != null) {
        parts.push(`Año: ${this.filtroAnioSubcomision}`);
      }
    } else if (this.tabActiva === 'balance') {
      parts.push(`Año: ${this.balanceAnio}`);
      parts.push(`Cuatrimestre: ${this.balanceCuatrimestre}.º Cuatrimestre`);
      const subcom =
        this.balanceSubcomisionId != null
          ? this.balanceCuatrimestral?.filtros?.subcomision_nombre ||
            resolveSubcomision(this.balanceSubcomisionId)
          : null;
      if (subcom) {
        parts.push(`Subcomisión: ${subcom}`);
      }
    }

    return parts.length > 0 ? parts.join(' · ') : 'Sin filtros adicionales aplicados';
  }

  private refreshPrintMetadata(): void {
    this.printTimestamp = new Intl.DateTimeFormat('es-AR', {
      dateStyle: 'short',
      timeStyle: 'short',
    }).format(new Date());
    this.cdr?.markForCheck();
  }

  imprimir(): void {
    this.refreshPrintMetadata();
    const mainPanel = document.querySelector('.main-panel');
    if (mainPanel) {
      mainPanel.scrollTop = 0;
    }
    window.print();
  }

  // --- Funciones de escalado para gráficos visuales SVG/HTML ---

  getMaxClasificacion(): number {
    return this.cachedMaxClasificacion;
  }

  getMaxPuntosT01(): number {
    return this.cachedMaxPuntosT01;
  }

  getMaxCategoriasReuniones(): number {
    return this.cachedMaxCategoriasReuniones;
  }

  getMaxSociosGrupo(): number {
    return this.cachedMaxSociosGrupo;
  }

  getMaxPuntosSubcom(): number {
    return this.cachedMaxPuntosSubcom;
  }

  getMaxSerieAnual(): number {
    return this.cachedMaxSerieAnual;
  }

  getMaxPuntosHistorico(): number {
    return this.cachedMaxPuntosHistorico;
  }

  // Gradiente de color semafórico para tabla de socios con contraste WCAG AA
  getGradientePuntos(puntos: number): string {
    if (puntos >= 20) return '#15803D'; // Verde oscuro destacado
    if (puntos >= 10) return '#16A34A'; // Verde medio
    if (puntos >= 4) return '#DCFCE7';  // Verde claro
    if (puntos >= 2) return '#ECFCCB';  // Verde tenue
    if (puntos >= 0) return '#FEF9C3';  // Amarillo neutro
    return '#FEE2E2';                   // Rojizo para saldo negativo
  }

  getGradientePuntosTexto(puntos: number): string {
    if (puntos >= 10) return '#FFFFFF';
    if (puntos >= 4) return '#14532D';
    if (puntos >= 2) return '#365314';
    if (puntos >= 0) return '#713F12';
    return '#991B1B';
  }

  // --- Exportación a CSV compatible con Excel en UTF-8 puro con BOM ---

  exportarCSV(): void {
    if (this.tabActiva === 'balance') {
      this.exportarBalanceCsv();
      return;
    }
    let csvContent = '\uFEFF'; // BOM para que Excel respete caracteres UTF-8 (tildes, eñes)
    let nombreArchivo = `reporte_aveit_${this.tabActiva}`;

    if (this.tabActiva === 'resumen' && this.reportesResumen) {
      const k = this.reportesResumen.kpis_resumen;
      csvContent += 'RESUMEN GENERAL DE REPORTES - A.V.E.I.T.\r\n\r\n';
      csvContent += `Total Expedientes;${k.total_expedientes}\r\n`;
      csvContent += `En Trámite;${k.en_tramite}\r\n`;
      csvContent += `Emitidos;${k.emitidos}\r\n`;
      csvContent += `Sanciones;${k.sanciones}\r\n`;
      csvContent += `Méritos;${k.meritos}\r\n`;
      csvContent += `Tiempo de Vida Promedio (días);${k.tiempo_vida_promedio_dias}\r\n`;
      csvContent += `Saldo Neto Total;${k.puntos_y_riesgo.saldo_neto}\r\n`;
      csvContent += `Socios en Alerta Preventiva (-7);${k.puntos_y_riesgo.socios_alerta_preventiva}\r\n`;
      csvContent += `Socios en Riesgo Estatutario (-10);${k.puntos_y_riesgo.socios_riesgo_estatutario}\r\n`;
      csvContent += `Tasa de Asistencia Eventos (%);${k.eventos_resumen.tasa_asistencia_pct}%\r\n\r\n`;

      csvContent += 'AGRUPACIÓN POR CONCEPTO DEL TD\r\n';
      csvContent += 'Concepto;Total;Sanciones;Méritos;En Trámite;Emitidos\r\n';
      for (const c of this.reportesResumen.agrupacion_por_concepto) {
        csvContent += `${c.nombre};${c.total};${c.sanciones};${c.meritos};${c.en_tramite};${c.emitidos}\r\n`;
      }

      csvContent += '\r\nPEDIDOS POR SUBCOMISIÓN\r\n';
      csvContent += 'Subcomisión;Total Expedientes;Intra;Inter\r\n';
      for (const s of this.reportesResumen.pedidos_por_subcomision) {
        csvContent += `${s.subcomision_nombre};${s.total_expedientes};${s.expedientes_intra};${s.expedientes_inter}\r\n`;
      }
    } else if (this.tabActiva === 't01' && this.metricasT01) {
      csvContent += 'GESTIÓN DE EXPEDIENTES POR PEDIDOS - A.V.E.I.T.\r\n\r\n';
      csvContent += `Expedientes Generados;${this.metricasT01.kpis.expedientes_generados}\r\n`;
      csvContent += `Socios Alcanzados;${this.metricasT01.kpis.socios_alcanzados}\r\n`;
      csvContent += `Puntos Aprobados Positivos;${this.metricasT01.kpis.puntos_aprobados_positivos}\r\n`;
      csvContent += `Puntos Aprobados Negativos;${this.metricasT01.kpis.puntos_aprobados_negativos}\r\n`;
      csvContent += `Tiempo de Vida Promedio (días);${this.metricasT01.kpis.tiempo_vida_promedio_dias}\r\n\r\n`;

      csvContent += 'EXPEDIENTES POR CLASIFICACIÓN / CONCEPTO\r\n';
      csvContent += 'Clasificación;Concepto / Área;Cantidad\r\n';
      for (const item of this.metricasT01.expedientes_por_clasificacion) {
        csvContent += `${item.clasificacion};${item.label};${item.cantidad}\r\n`;
      }

      csvContent += '\r\nDISTRIBUCIÓN POR GRUPO SOCIAL\r\n';
      csvContent += 'Grupo;Porcentaje (%);Cantidad Estimada\r\n';
      for (const item of this.metricasT01.distribucion_por_grupo) {
        csvContent += `Grupo ${item.grupo};${item.porcentaje}%;${item.cantidad}\r\n`;
      }

      csvContent += '\r\nDISTRIBUCIÓN DE ASIGNACIÓN DE PUNTOS\r\n';
      csvContent += 'Puntaje;Cantidad de Expedientes\r\n';
      for (const item of this.metricasT01.distribucion_puntos) {
        csvContent += `${item.puntaje};${item.cantidad}\r\n`;
      }
    } else if (this.tabActiva === 'reuniones' && this.metricasReuniones) {
      csvContent += 'GESTIÓN DE EXPEDIENTES POR REUNIONES / INASISTENCIAS - A.V.E.I.T.\r\n\r\n';
      csvContent += `Expedientes Generados;${this.metricasReuniones.kpis.expedientes_generados}\r\n`;
      csvContent += `Socios Alcanzados;${this.metricasReuniones.kpis.socios_alcanzados}\r\n`;
      csvContent += `Puntos por Inasistencias;${this.metricasReuniones.kpis.puntos_por_inasistencias}\r\n\r\n`;

      csvContent += 'EXPEDIENTES POR CATEGORÍA DE EVENTO\r\n';
      csvContent += 'Categoría;Cantidad\r\n';
      for (const item of this.metricasReuniones.expedientes_por_categoria) {
        csvContent += `${item.categoria};${item.cantidad}\r\n`;
      }

      csvContent += '\r\nPROPORCIÓN DE APROBACIÓN\r\n';
      csvContent += 'Dictamen / Resolución;Porcentaje;Cantidad\r\n';
      for (const item of this.metricasReuniones.proporcion_aprobacion) {
        csvContent += `${item.tipo};${item.porcentaje}%;${item.cantidad}\r\n`;
      }
    } else if (this.tabActiva === 'subcomision' && this.metricasSubcomision) {
      const sub = this.metricasSubcomision.subcomision;
      csvContent += `BALANCE DE SUBCOMISIÓN: ${sub.nombre.toUpperCase()} - A.V.E.I.T.\r\n\r\n`;
      csvContent += `Puntaje Ciclo 2026 Pedidos;${this.metricasSubcomision.kpis.puntaje_ciclo_t01}\r\n`;
      csvContent += `Total de Socios Nómina;${this.metricasSubcomision.kpis.total_socios}\r\n\r\n`;

      csvContent += 'ANÁLISIS INTRA VS INTER SUBCOMISIÓN\r\n';
      csvContent += 'Ámbito;Cantidad;Porcentaje (%)\r\n';
      for (const b of this.metricasSubcomision.intra_vs_inter) {
        csvContent += `${b.tipo};${b.cantidad};${b.porcentaje}%\r\n`;
      }

      csvContent += '\r\nNÓMINA DE SOCIOS Y PUNTOS\r\n';
      csvContent += 'Posición;N.º de Socio;Apellido;Nombre;Grupo;Puntos Asignados 2026;Puntos Totales\r\n';
      for (const s of this.metricasSubcomision.tabla_socios) {
        csvContent += `${s.posicion};${s.numero_socio ?? s.legajo ?? ''};${s.apellido};${s.nombre};${s.grupo};${s.puntos_asignados_ciclo};${s.puntos_totales}\r\n`;
      }
      nombreArchivo = `subcomision_${sub.nombre.toLowerCase().replace(/\\s+/g, '_')}`;
    } else if (this.tabActiva === 'historico' && this.historicoRecords) {
      const rec = this.historicoRecords.record_absoluto;
      csvContent += 'CUADRO DE HONOR Y RÉCORDS HISTÓRICOS - A.V.E.I.T.\r\n\r\n';
      if (rec) {
        csvContent += `RÉCORD HISTÓRICO ABSOLUTO:;${rec.nombre_completo} (N.º de Socio ${rec.socio_numero ?? rec.legajo})\r\n`;
        csvContent += `Puntaje Máximo Histórico:;${rec.puntaje_maximo} pts\r\n`;
        csvContent += `Subcomisión:;${rec.subcomision}\r\n`;
        csvContent += `Período:;${rec.periodo}\r\n\r\n`;
      }

      csvContent += 'TOP 10 HISTÓRICO GENERAL DE PUNTOS\r\n';
      csvContent += 'Posición;N.º de Socio;Nombre y Apellido;Subcomisión;Puntaje Histórico\r\n';
      for (const t of this.historicoRecords.top_historico) {
        csvContent += `${t.posicion};${t.socio_numero};${t.nombre_completo};${t.subcomision};${t.puntaje_historico}\r\n`;
      }

      csvContent += '\r\nEVOLUCIÓN ANUAL DE EXPEDIENTES (2013 - 2026)\r\n';
      csvContent += 'Año;Cantidad de Expedientes\r\n';
      for (const a of this.historicoRecords.serie_anual) {
        csvContent += `${a.anio};${a.cantidad}\r\n`;
      }
    }

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `${nombreArchivo}_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    const timerId = window.setTimeout(() => {
      this.revokeTimers.delete(timerId);
      URL.revokeObjectURL(url);
    }, 1000);
    this.revokeTimers.add(timerId);
  }
}
