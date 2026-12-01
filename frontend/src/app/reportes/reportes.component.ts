import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  OnInit,
  OnDestroy
} from '@angular/core';
import { Subject, Subscription } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import {
  ReportesService,
  MetricasT01DTO,
  MetricasReunionesDTO,
  MetricasSubcomisionDTO,
  HistoricoRecordsDTO,
  SubcomisionItemDTO
} from '../services/reportes.service';
import { TrackByUtils } from '../utils/track-by.util';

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

  readonly aniosBalance: number[] = Array.from(
    { length: Math.max(1, new Date().getFullYear() - 2012) },
    (_, index) => new Date().getFullYear() - index
  );
  private readonly periodoInicialBalance = this.ultimoCuatrimestreCerrado();
  balanceAnio = this.periodoInicialBalance.anio;
  balanceCuatrimestre: 1 | 2 = this.periodoInicialBalance.cuatrimestre;
  descargandoBalance = false;

  readonly trackById = (index: number, item: any): any =>
    TrackByUtils.byId(index, item);
  readonly trackByValue = (index: number, item: any): any =>
    TrackByUtils.byValue(index, item);
  readonly trackByClasificacion = (index: number, item: any): any =>
    item?.clasificacion || item?.categoria || item?.tipo || item?.subcomision_nombre || item?.subcomision || index;
  readonly trackByGrupo = (index: number, item: any): any =>
    item?.grupo || index;
  readonly trackByPunto = (index: number, item: any): any =>
    item?.puntos !== undefined ? item.puntos : (item?.etiqueta || index);
  readonly trackByAnio = (index: number, item: any): any =>
    item?.anio || index;
  readonly trackBySocio = (index: number, item: any): any =>
    item?.socio_id ?? item?.id ?? item?.legajo ?? index;

  tabActiva: 't01' | 'reuniones' | 'subcomision' | 'historico' = 't01';

  subcomisiones: SubcomisionItemDTO[] = [];
  filtroSubcomisionId: number | null = null;
  selectedSubcomisionId: number = 6; // Gestión Social y Ambiental por defecto

  cargando: boolean = false;
  errorMensaje: string | null = null;

  metricasT01: MetricasT01DTO | null = null;
  metricasReuniones: MetricasReunionesDTO | null = null;
  metricasSubcomision: MetricasSubcomisionDTO | null = null;
  historicoRecords: HistoricoRecordsDTO | null = null;

  private subs: Subscription[] = [];

  constructor(
    private reportesService: ReportesService,
    private cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.cargarSubcomisiones();
    this.cargarDatosTabActiva();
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
  }

  cambiarTab(tab: 't01' | 'reuniones' | 'subcomision' | 'historico'): void {
    if (this.tabActiva === tab) return;
    this.tabActiva = tab;
    this.cargarDatosTabActiva();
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
      error: () => {
        // Fallback lista representativa
        this.subcomisiones = [
          { id: 6, nombre: 'Gestión Social y Ambiental' },
          { id: 9, nombre: 'Comisión Directiva' },
          { id: 2, nombre: 'Recursos Humanos' },
          { id: 4, nombre: 'Prensa y Difusión' },
          { id: 7, nombre: 'Organización y Eventos' },
          { id: 3, nombre: 'Relaciones Institucionales' },
          { id: 1, nombre: 'Cómputos' },
          { id: 10, nombre: 'Tribunal de Disciplina' },
          { id: 8, nombre: 'Comisión Rifaria' },
          { id: 5, nombre: 'Mantenimiento' },
          { id: 12, nombre: 'Grupo de Viaje y Permanencia' }
        ];
        this.cdr?.markForCheck();
      }
    });
    this.subs.push(sub);
  }

  cargarDatosTabActiva(): void {
    this.cargando = true;
    this.errorMensaje = null;
    this.cdr?.markForCheck();

    if (this.tabActiva === 't01') {
      const sub = this.reportesService.getMetricasT01(this.filtroSubcomisionId || undefined).pipe(takeUntil(this.destroy$)).subscribe({
        next: data => {
          this.metricasT01 = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas T01:', err);
          this.cargando = false;
          this.errorMensaje = 'No se pudieron cargar los datos de Gestión por T01.';
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'reuniones') {
      const sub = this.reportesService.getMetricasReuniones(this.filtroSubcomisionId || undefined).pipe(takeUntil(this.destroy$)).subscribe({
        next: data => {
          this.metricasReuniones = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas Reuniones:', err);
          this.cargando = false;
          this.errorMensaje = 'No se pudieron cargar los datos de Gestión por Reuniones.';
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    } else if (this.tabActiva === 'subcomision') {
      const sub = this.reportesService.getMetricasSubcomision(this.selectedSubcomisionId).pipe(takeUntil(this.destroy$)).subscribe({
        next: data => {
          this.metricasSubcomision = data;
          this.recomputeEscalados();
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: err => {
          console.error('Error al cargar métricas de Subcomisión:', err);
          this.cargando = false;
          this.errorMensaje = 'No se pudieron cargar los datos de la Subcomisión.';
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
          this.errorMensaje = 'No se pudieron cargar los registros históricos.';
          this.cdr?.markForCheck();
        }
      });
      this.subs.push(sub);
    }
  }

  onFiltroSubcomisionChange(id: any): void {
    this.filtroSubcomisionId = id ? Number(id) : null;
    this.cargarDatosTabActiva();
  }

  onSubcomisionSelect(id: any): void {
    this.selectedSubcomisionId = Number(id);
    this.cargarDatosTabActiva();
  }

  limpiarFiltros(): void {
    this.filtroSubcomisionId = null;
    this.cargarDatosTabActiva();
  }

  imprimir(): void {
    window.print();
  }

  descargarBalanceCuatrimestral(): void {
    this.descargandoBalance = true;
    this.errorMensaje = null;
    const sub = this.reportesService
      .descargarBalanceCuatrimestralPdf(this.balanceAnio, this.balanceCuatrimestre)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: blob => {
          const pdf = blob.type === 'application/pdf'
            ? blob
            : new Blob([blob], { type: 'application/pdf' });
          const url = URL.createObjectURL(pdf);
          const link = document.createElement('a');
          link.href = url;
          link.download = `balance_${this.balanceAnio}_cuatrimestre_${this.balanceCuatrimestre}.pdf`;
          document.body.appendChild(link);
          link.click();
          document.body.removeChild(link);
          const timerId = window.setTimeout(() => {
            this.revokeTimers.delete(timerId);
            URL.revokeObjectURL(url);
          }, 1000);
          this.revokeTimers.add(timerId);
          this.descargandoBalance = false;
          this.cdr.markForCheck();
        },
        error: () => {
          this.descargandoBalance = false;
          this.errorMensaje =
            'No se pudo generar el balance. Verificá que el período haya cerrado y esté conciliado.';
          this.cdr.markForCheck();
        }
      });
    this.subs.push(sub);
  }

  private ultimoCuatrimestreCerrado(): { anio: number; cuatrimestre: 1 | 2 } {
    const today = new Date();
    const currentYear = today.getFullYear();
    const secondQuarterCutoff = new Date(currentYear, 10, 30, 23, 59, 59, 999);
    if (today >= secondQuarterCutoff) {
      return { anio: today.getFullYear(), cuatrimestre: 2 };
    }
    const firstQuarterCutoff = new Date(currentYear, 5, 30, 23, 59, 59, 999);
    if (today >= firstQuarterCutoff) {
      return { anio: today.getFullYear(), cuatrimestre: 1 };
    }
    return { anio: today.getFullYear() - 1, cuatrimestre: 2 };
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

  // Gradiente de color semafórico para tabla de socios
  getGradientePuntos(puntos: number): string {
    if (puntos >= 20) return 'rgba(40, 167, 69, 0.85)'; // Verde oscuro destacado
    if (puntos >= 10) return 'rgba(40, 167, 69, 0.65)'; // Verde medio
    if (puntos >= 4) return 'rgba(76, 175, 80, 0.45)';  // Verde claro
    if (puntos >= 2) return 'rgba(139, 195, 74, 0.35)'; // Verde tenue
    if (puntos >= 0) return 'rgba(255, 235, 59, 0.3)';  // Amarillo neutro
    return 'rgba(244, 67, 54, 0.25)';                  // Rojizo para saldo negativo
  }

  // --- Exportación a CSV compatible con Excel en UTF-8 puro con BOM ---

  exportarCSV(): void {
    let csvContent = '\uFEFF'; // BOM para que Excel respete caracteres UTF-8 (tildes, eñes)
    let nombreArchivo = `reporte_aveit_${this.tabActiva}`;

    if (this.tabActiva === 't01' && this.metricasT01) {
      csvContent += 'GESTIÓN DE EXPEDIENTES POR T01 - A.V.E.I.T.\r\n\r\n';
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
      csvContent += `Puntaje Ciclo 2026 T01;${this.metricasSubcomision.kpis.puntaje_ciclo_t01}\r\n`;
      csvContent += `Total de Socios Nómina;${this.metricasSubcomision.kpis.total_socios}\r\n\r\n`;

      csvContent += 'ANÁLISIS INTRA VS INTER SUBCOMISIÓN\r\n';
      csvContent += 'Ámbito;Cantidad;Porcentaje (%)\r\n';
      for (const b of this.metricasSubcomision.intra_vs_inter) {
        csvContent += `${b.tipo};${b.cantidad};${b.porcentaje}%\r\n`;
      }

      csvContent += '\r\nNÓMINA DE SOCIOS Y PUNTOS\r\n';
      csvContent += 'Posición;N.º de socio;Legajo académico;Apellido;Nombre;Grupo;Puntos Asignados 2026;Puntos Totales\r\n';
      for (const s of this.metricasSubcomision.tabla_socios) {
        csvContent += `${s.posicion};${s.numero_socio ?? ''};${s.legajo ?? ''};${s.apellido};${s.nombre};${s.grupo};${s.puntos_asignados_ciclo};${s.puntos_totales}\r\n`;
      }
      nombreArchivo = `subcomision_${sub.nombre.toLowerCase().replace(/\\s+/g, '_')}`;
    } else if (this.tabActiva === 'historico' && this.historicoRecords) {
      const rec = this.historicoRecords.record_absoluto;
      csvContent += 'CUADRO DE HONOR Y RÉCORDS HISTÓRICOS - A.V.E.I.T.\r\n\r\n';
      csvContent += `RÉCORD HISTÓRICO ABSOLUTO:;${rec.nombre_completo} (Socio #${rec.socio_numero} - Legajo ${rec.legajo})\r\n`;
      csvContent += `Puntaje Máximo Histórico:;${rec.puntaje_maximo} pts\r\n`;
      csvContent += `Subcomisión:;${rec.subcomision}\r\n`;
      csvContent += `Período:;${rec.periodo}\r\n\r\n`;

      csvContent += 'TOP 10 HISTÓRICO GENERAL DE PUNTOS\r\n';
      csvContent += 'Posición;Nro Socio;Nombre y Apellido;Subcomisión;Puntaje Histórico\r\n';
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
