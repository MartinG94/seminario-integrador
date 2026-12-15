import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { FormsModule } from '@angular/forms';
import { ReportesComponent } from './reportes.component';
import {
  ReportesService,
  MetricasT01DTO,
  MetricasReunionesDTO,
  MetricasSubcomisionDTO,
  HistoricoRecordsDTO,
  BalanceCuatrimestralDTO,
  ReportesResumenDTO,
} from '../services/reportes.service';
import { NotificationService } from '../services/notification.service';

describe('ReportesComponent (SCRUM-63)', () => {
  let component: ReportesComponent;
  let fixture: ComponentFixture<ReportesComponent>;
  let mockReportesService: jasmine.SpyObj<ReportesService>;
  let mockNotificationService: jasmine.SpyObj<NotificationService>;

  const mockT01Data: MetricasT01DTO = {
    kpis: {
      expedientes_generados: 238,
      socios_alcanzados: 230,
      puntos_aprobados_positivos: 366,
      puntos_aprobados_negativos: -164,
      tiempo_vida_promedio_dias: 3.8,
    },
    expedientes_por_clasificacion: [
      { clasificacion: 'CD', label: 'Comisión Directiva', cantidad: 42 },
      { clasificacion: 'GSA', label: 'Gestión Social y Ambiental', cantidad: 23 },
    ],
    distribucion_por_grupo: [
      { grupo: '58', porcentaje: 31.1, cantidad: 74 },
      { grupo: '59', porcentaje: 26.9, cantidad: 64 },
    ],
    distribucion_puntos: [
      { puntaje: -1.0, cantidad: 14 },
      { puntaje: 0.5, cantidad: 68 },
    ],
  };

  const mockReunionesData: MetricasReunionesDTO = {
    kpis: {
      expedientes_generados: 90,
      socios_alcanzados: 263,
      puntos_por_inasistencias: -463,
    },
    expedientes_por_categoria: [
      { categoria: 'CDS', cantidad: 28 },
      { categoria: 'Reunión Subcomisión', cantidad: 27 },
    ],
    proporcion_aprobacion: [
      { tipo: 'Aprobado por TD', porcentaje: 60.0, cantidad: 54 },
      { tipo: 'Desaprobado por Sistema', porcentaje: 30.0, cantidad: 27 },
      { tipo: 'Desaprobado por TD', porcentaje: 10.0, cantidad: 9 },
    ],
    socios_por_grupo: [
      { grupo: '61', cantidad: 83 },
    ],
  };

  const mockResumenData: ReportesResumenDTO = {
    filtros_aplicados: {
      anio: null,
      cuatrimestre: null,
      fecha_desde: null,
      fecha_hasta: null,
      subcomision_id: null,
      concepto: null,
    },
    kpis_resumen: {
      tiempo_vida_promedio_dias: 4.2,
      total_emitidos_evaluados: 40,
      total_expedientes: 55,
      en_tramite: 15,
      emitidos: 40,
      sanciones: 32,
      meritos: 23,
      sin_clasificar_concepto: 3,
      backlog_urgencia: {
        total_abiertos: 15,
        baja: 4,
        normal: 8,
        urgente: 3,
        por_estado: {},
      },
      descargos_resumen: {
        total_imputaciones: 60,
        total_descargos: 30,
        descargos_t02: 20,
        descargos_t03: 10,
        tasa_presentacion_pct: 50.0,
        decisiones_t02_total: 18,
        decisiones_t02_aceptadas: 12,
        decisiones_t02_rechazadas: 6,
        tasa_aceptacion_t02_pct: 66.7,
        apelaciones_t01: 2,
        adecuaciones_t01: 1,
      },
      puntos_y_riesgo: {
        puntos_positivos: 120.5,
        puntos_negativos: -45.0,
        saldo_neto: 75.5,
        llamados_atencion_total: 14,
        felicitaciones_total: 19,
        socios_alerta_preventiva: 3,
        socios_riesgo_estatutario: 1,
      },
      eventos_resumen: {
        total_eventos: 12,
        eventos_finalizados: 10,
        total_convocatorias: 200,
        total_presentes: 170,
        tasa_asistencia_pct: 85.0,
        eventos_no_sancionables: 2,
        pct_no_sancionables: 16.7,
      },
    },
    pedidos_por_subcomision: [
      {
        subcomision_id: 6,
        subcomision_nombre: 'Gestión Social y Ambiental',
        total_expedientes: 20,
        expedientes_intra: 12,
        expedientes_inter: 8,
        imputaciones_intra: 14,
        imputaciones_inter: 10,
        desglose_por_concepto: {},
      },
    ],
    agrupacion_por_concepto: [
      {
        concepto: 'CD',
        nombre: 'Comisión Directiva',
        total: 18,
        sanciones: 10,
        meritos: 8,
        en_tramite: 4,
        emitidos: 14,
      },
    ],
    pedidos_por_autoridad: [
      {
        socio_id: 10,
        nombre_completo: 'Pérez, Juan',
        legajo: '90001',
        subcomision: 'Comisión Directiva',
        rol_display: 'Comisión Directiva',
        total_pedidos: 12,
        sanciones: 7,
        meritos: 5,
        en_tramite: 2,
        emitidos: 10,
        tasa_emision_pct: 83.3,
      },
    ],
    balance_subcomisiones_y_categorias: [],
    catalogo_conceptos: [{ codigo: 'CD', nombre: 'Comisión Directiva' }],
    catalogo_subcomisiones: [{ id: 6, nombre: 'Gestión Social y Ambiental' }],
  };

  const mockSubcomisionData: MetricasSubcomisionDTO = {
    subcomision: {
      id: 6,
      nombre: 'Gestión Social y Ambiental',
      color_hex: '#28a745',
    },
    kpis: {
      puntaje_ciclo_t01: 64.2,
      total_socios: 8,
    },
    distribucion_puntos: [
      { puntaje: 0.5, cantidad: 4 },
    ],
    intra_vs_inter: [
      { tipo: 'Intra-Subcomisión', cantidad: 13, porcentaje: 46.0, color: '#28a745' },
      { tipo: 'Inter-Subcomisiones', cantidad: 15, porcentaje: 54.0, color: '#007bff' },
    ],
    participacion_otras_subcomisiones: [
      { subcomision: 'Gestión Social y Ambiental', porcentaje: 46.0, color: '#28a745' },
    ],
    tabla_socios: [
      {
        posicion: 1,
        numero_socio: 11779,
        legajo: '87414',
        apellido: 'Sanchez Turu Michel',
        nombre: 'Diego Gabriel',
        grupo: '58',
        puntos_asignados_ciclo: 3.5,
        puntos_totales: 25.16,
      },
    ],
  };

  const mockHistoricoData: HistoricoRecordsDTO = {
    record_absoluto: {
      socio_numero: 11779,
      nombre_completo: 'Diego Gabriel Sánchez Turu Michel',
      legajo: '87414',
      subcomision: 'Gestión Social y Ambiental',
      grupo: '58',
      puntaje_maximo: 25.0,
      periodo: 'Ciclo 2021 - 2026',
      distincion: 'Récord Histórico Absoluto',
    },
    top_historico: [
      {
        posicion: 1,
        socio_numero: 11779,
        nombre_completo: 'Diego Gabriel Sánchez Turu Michel',
        apellido: 'Sánchez Turu Michel',
        nombre: 'Diego Gabriel',
        subcomision: 'Gestión Social y Ambiental',
        puntaje_historico: 25.0,
        record_destacado: true,
      },
    ],
    kpis: {
      total_expedientes_historicos: 2640,
      anios_registrados: '2013 - 2026',
    },
    serie_anual: [
      { anio: 2025, cantidad: 480 },
      { anio: 2026, cantidad: 349 },
    ],
    distribucion_historica_puntos: [
      { puntaje: -1.0, cantidad: 548 },
      { puntaje: 0.5, cantidad: 249 },
    ],
  };

  const mockBalanceData: BalanceCuatrimestralDTO = {
    periodo: {
      anio: 2026,
      cuatrimestre: 1,
      label: '2026 · 1.º Cuatrimestre (Ene-Jun)',
      fecha_inicio: '2026-01-01',
      fecha_fin: '2026-06-30',
      timezone: 'America/Argentina/Buenos_Aires',
    },
    filtros: {
      subcomision_id: null,
      subcomision_nombre: 'Todas las Subcomisiones',
    },
    sha256_hash: 'abcdef1234567890abcdef1234567890',
    kpis: {
      total_socios: 2,
      socios_con_movimientos: 2,
      total_asientos: 3,
      puntos_positivos: 4.5,
      puntos_negativos: -1.5,
      saldo_periodo: 3.0,
      saldo_acumulado: 16.0,
      total_junior: 1,
      total_senior: 1,
      saldo_junior: 1.0,
      saldo_senior: 15.0,
    },
    desglose_subcomisiones: [
      {
        subcomision_id: 6,
        subcomision_nombre: 'Gestión Social y Ambiental',
        total_socios: 2,
        puntos_positivos: 4.5,
        puntos_negativos: -1.5,
        saldo_periodo: 3.0,
        saldo_acumulado: 16.0,
        junior: {
          total_socios: 1,
          puntos_positivos: 1.5,
          puntos_negativos: -0.5,
          saldo_periodo: 1.0,
          saldo_acumulado: 1.0,
        },
        senior: {
          total_socios: 1,
          puntos_positivos: 3.0,
          puntos_negativos: -1.0,
          saldo_periodo: 2.0,
          saldo_acumulado: 15.0,
        },
      },
    ],
    desglose_grupos: [
      {
        grupo: '58',
        total_socios: 2,
        puntos_positivos: 4.5,
        puntos_negativos: -1.5,
        saldo_periodo: 3.0,
        saldo_acumulado: 16.0,
      },
    ],
    nomina_socios: [
      {
        socio_id: 1,
        numero_socio: 11779,
        apellido: 'Sánchez',
        nombre: 'Diego',
        grupo: '58',
        categoria: 'ACTIVO',
        categoria_display: 'Senior',
        subcomision: 'Gestión Social y Ambiental',
        subcomision_id: 6,
        puntos_positivos: 3.0,
        puntos_negativos: -1.0,
        saldo_periodo: 2.0,
        saldo_acumulado: 15.0,
      },
      {
        socio_id: 2,
        numero_socio: 12001,
        apellido: 'Gómez',
        nombre: 'Lucía',
        grupo: '58',
        categoria: 'PASIVO',
        categoria_display: 'Junior',
        subcomision: 'Gestión Social y Ambiental',
        subcomision_id: 6,
        puntos_positivos: 1.5,
        puntos_negativos: -0.5,
        saldo_periodo: 1.0,
        saldo_acumulado: 1.0,
      },
    ],
  };

  beforeEach(async () => {
    mockReportesService = jasmine.createSpyObj('ReportesService', [
      'getResumen',
      'getMetricasT01',
      'getMetricasReuniones',
      'getSubcomisiones',
      'getMetricasSubcomision',
      'getHistoricoYRecords',
      'getBalanceCuatrimestral',
      'descargarBalanceCuatrimestralPdf',
      'descargarBalanceCuatrimestralCsv',
    ]);
    mockNotificationService = jasmine.createSpyObj('NotificationService', [
      'success',
      'error',
      'warning',
      'info',
    ]);

    mockReportesService.getSubcomisiones.and.returnValue(
      of([
        { id: 6, nombre: 'Gestión Social y Ambiental' },
        { id: 9, nombre: 'Comisión Directiva' },
      ])
    );
    mockReportesService.getResumen.and.returnValue(of(mockResumenData));
    mockReportesService.getMetricasT01.and.returnValue(of(mockT01Data));
    mockReportesService.getMetricasReuniones.and.returnValue(of(mockReunionesData));
    mockReportesService.getMetricasSubcomision.and.returnValue(of(mockSubcomisionData));
    mockReportesService.getHistoricoYRecords.and.returnValue(of(mockHistoricoData));
    mockReportesService.getBalanceCuatrimestral.and.returnValue(of(mockBalanceData));
    mockReportesService.descargarBalanceCuatrimestralPdf.and.returnValue(
      of(new Blob(['%PDF-1.4'], { type: 'application/pdf' }))
    );
    mockReportesService.descargarBalanceCuatrimestralCsv.and.returnValue(
      of(new Blob(['col1;col2'], { type: 'text/csv' }))
    );

    await TestBed.configureTestingModule({
      declarations: [ReportesComponent],
      imports: [FormsModule],
      providers: [
        { provide: ReportesService, useValue: mockReportesService },
        { provide: NotificationService, useValue: mockNotificationService },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(ReportesComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('debe crearse correctamente el componente', () => {
    expect(component).toBeTruthy();
  });

  it('debe inicializar en la pestaña t01 y cargar sus métricas', () => {
    expect(component.tabActiva).toBe('t01');
    expect(mockReportesService.getMetricasT01).toHaveBeenCalled();
    expect(component.metricasT01?.kpis.tiempo_vida_promedio_dias).toBe(3.8);
    expect(component.metricasT01?.kpis.expedientes_generados).toBe(238);
  });

  it('debe cambiar de pestaña y cargar los datos correspondientes', () => {
    component.cambiarTab('reuniones');
    expect(component.tabActiva).toBe('reuniones');
    expect(mockReportesService.getMetricasReuniones).toHaveBeenCalled();

    component.cambiarTab('subcomision');
    expect(component.tabActiva).toBe('subcomision');
    expect(mockReportesService.getMetricasSubcomision).toHaveBeenCalled();

    component.cambiarTab('historico');
    expect(component.tabActiva).toBe('historico');
    expect(mockReportesService.getHistoricoYRecords).toHaveBeenCalled();
  });

  it('debe contener el Récord Histórico Absoluto de Diego Sánchez #11779 en 25 pts', () => {
    component.cambiarTab('historico');
    expect(component.historicoRecords?.record_absoluto?.socio_numero).toBe(11779);
    expect(component.historicoRecords?.record_absoluto?.puntaje_maximo).toBe(25.0);
    expect(component.historicoRecords?.record_absoluto?.nombre_completo).toContain('Diego');
  });

  it('debe limpiar filtros y recargar datos al invocar limpiarFiltros', () => {
    component.filtroSubcomisionId = 6;
    component.limpiarFiltros();
    expect(component.filtroSubcomisionId).toBeNull();
  });

  it('debe invocar window.print al hacer clic en imprimir', () => {
    spyOn(window, 'print');
    component.imprimir();
    expect(window.print).toHaveBeenCalled();
  });

  it('debe exportar CSV sin arrojar excepciones', () => {
    spyOn(document, 'createElement').and.callThrough();
    expect(() => component.exportarCSV()).not.toThrow();
  });

  describe('Balance Cuatrimestral (SCRUM-124)', () => {
    it('carga el balance cuatrimestral al cambiar a la pestaña balance y muestra KPIs y nómina Junior/Senior', () => {
      component.balanceAnio = 2026;
      component.balanceCuatrimestre = 1;
      component.cambiarTab('balance');
      fixture.detectChanges();

      expect(component.tabActiva).toBe('balance');
      expect(mockReportesService.getBalanceCuatrimestral).toHaveBeenCalledWith(2026, 1, null);
      const text = fixture.nativeElement.textContent;
      expect(text).toContain('Desglose por Subcomisión');
      expect(text).toContain('Desglose por Grupo Social');
      expect(text).toContain('Nómina Consolidada de Socios');
      expect(text).toContain('Senior');
      expect(text).toContain('Junior');
    });

    it('descarga PDF Oficial y CSV desde el backend en la pestaña balance', () => {
      component.balanceAnio = 2026;
      component.balanceCuatrimestre = 2;
      component.balanceSubcomisionId = 6;
      component.cambiarTab('balance');
      fixture.detectChanges();

      component.exportarBalancePdf();
      expect(mockReportesService.descargarBalanceCuatrimestralPdf).toHaveBeenCalledWith(2026, 2, 6);
      expect(mockNotificationService.success).toHaveBeenCalled();

      component.exportarCSV();
      expect(mockReportesService.descargarBalanceCuatrimestralCsv).toHaveBeenCalledWith(2026, 2, 6);
    });

    it('muestra la cantidad dinámica de cohortes en Gestión por T01', () => {
      fixture.detectChanges();
      const text = fixture.nativeElement.textContent;
      expect(text).toContain(`${component.metricasT01!.distribucion_por_grupo.length} Cohortes`);
    });
  });

  describe('PO 7 y PO 8 — Donuts dinámicos, Pestaña Resumen, NotificationService y N.º de Socio', () => {
    it('calcula dinámicamente stroke-dasharray y stroke-dashoffset en ambos Donuts SVG', () => {
      expect(component.donutT01Segments.length).toBe(2);
      expect(component.donutT01Segments[0].dasharray).toBe('31.1, 100');
      expect(component.donutT01Segments[0].dashoffset).toBe(0);
      expect(component.donutT01Segments[1].dasharray).toBe('26.9, 100');
      expect(component.donutT01Segments[1].dashoffset).toBe(-31.1);

      component.cambiarTab('reuniones');
      fixture.detectChanges();
      expect(component.donutReunionesSegments.length).toBe(3);
      expect(component.donutReunionesSegments[0].dasharray).toBe('60, 100');
      expect(component.donutReunionesSegments[0].dashoffset).toBe(0);
      expect(component.donutReunionesSegments[1].dasharray).toBe('30, 100');
      expect(component.donutReunionesSegments[1].dashoffset).toBe(-60);
      expect(component.donutReunionesSegments[2].dasharray).toBe('10, 100');
      expect(component.donutReunionesSegments[2].dashoffset).toBe(-90);
    });

    it('carga la 6.ª pestaña Resumen desde GET /reportes/resumen/ y renderiza sus KPIs', () => {
      component.cambiarTab('resumen');
      fixture.detectChanges();

      expect(component.tabActiva).toBe('resumen');
      expect(mockReportesService.getResumen).toHaveBeenCalled();
      const text = fixture.nativeElement.textContent;
      expect(text).toContain('Total Expedientes');
      expect(text).toContain('Backlog por Urgencia');
      expect(text).toContain('Agrupación por Concepto del TD');
      expect(text).toContain('Pedidos por Autoridad');
    });

    it('notifica errores de carga vía NotificationService sin alertas inline alert-danger', () => {
      mockReportesService.getMetricasReuniones.and.returnValue(
        throwError(() => new Error('Fallo de red'))
      );
      component.cambiarTab('reuniones');
      fixture.detectChanges();

      expect(mockNotificationService.error).toHaveBeenCalled();
      expect(fixture.nativeElement.querySelector('.alert-danger')).toBeNull();
    });

    it('identifica al socio récord dinámicamente desde historicoRecords y usa N.º de Socio', () => {
      component.cambiarTab('historico');
      fixture.detectChanges();
      const historicoText = fixture.nativeElement.textContent;
      expect(historicoText).toContain('N.º de Socio');
      expect(historicoText).not.toContain('Legajo');

      component.cambiarTab('subcomision');
      fixture.detectChanges();
      const subcomText = fixture.nativeElement.textContent;
      expect(subcomText).not.toContain('Legajo académico');
      expect(component.esSocioRecord(mockSubcomisionData.tabla_socios[0])).toBeTrue();
    });
  });

  describe('Impresión A4 multipágina', () => {
    it('resuelve getPrintReportTitle() para las 6 pestañas', () => {
      component.cambiarTab('resumen');
      expect(component.getPrintReportTitle()).toBe('Resumen General de Reportes');

      component.cambiarTab('t01');
      expect(component.getPrintReportTitle()).toBe('Gestión de Expedientes por Pedidos');

      component.cambiarTab('reuniones');
      expect(component.getPrintReportTitle()).toBe('Gestión de Expedientes por Reuniones');

      component.cambiarTab('subcomision');
      expect(component.getPrintReportTitle()).toBe('Balance por Subcomisión: Gestión Social y Ambiental');
      component.metricasSubcomision = null;
      expect(component.getPrintReportTitle()).toBe('Balance por Subcomisión');

      component.cambiarTab('historico');
      expect(component.getPrintReportTitle()).toBe('Récords e Histórico Institucional');

      component.cambiarTab('balance');
      expect(component.getPrintReportTitle()).toBe('Balance Cuatrimestral de Auditoría Interna');
    });

    it('genera getPrintFiltersSummary() con y sin filtros activos', () => {
      component.tabActiva = 't01';
      component.filtroSubcomisionId = null;
      expect(component.getPrintFiltersSummary()).toBe('Sin filtros adicionales aplicados');

      component.filtroSubcomisionId = 6;
      expect(component.getPrintFiltersSummary()).toBe('Subcomisión: Gestión Social y Ambiental');

      component.cambiarTab('resumen');
      component.resumenAnio = null;
      component.resumenCuatrimestre = null;
      component.resumenSubcomisionId = null;
      component.resumenConcepto = null;
      expect(component.getPrintFiltersSummary()).toBe('Sin filtros adicionales aplicados');

      component.resumenAnio = 2026;
      component.resumenCuatrimestre = '1';
      component.resumenSubcomisionId = 9;
      component.resumenConcepto = 'CD';
      expect(component.getPrintFiltersSummary()).toBe(
        'Año: 2026 · Período: 1.º Cuatrimestre · Subcomisión: Comisión Directiva · Concepto: Comisión Directiva'
      );

      component.tabActiva = 'historico';
      expect(component.getPrintFiltersSummary()).toBe('Sin filtros adicionales aplicados');

      component.tabActiva = 'balance';
      component.balanceAnio = 2026;
      component.balanceCuatrimestre = 2;
      component.balanceSubcomisionId = 6;
      component.balanceCuatrimestral = {
        ...mockBalanceData,
        filtros: { subcomision_id: 6, subcomision_nombre: 'Gestión Social y Ambiental' },
      };
      expect(component.getPrintFiltersSummary()).toBe(
        'Año: 2026 · Cuatrimestre: 2.º Cuatrimestre · Subcomisión: Gestión Social y Ambiental'
      );
    });

    it('renderiza .print-report-header en el DOM con el título de la pestaña activa', () => {
      const header = fixture.nativeElement.querySelector('.print-report-header') as HTMLElement | null;
      expect(header).not.toBeNull();
      expect(header?.querySelector('.print-report-title')?.textContent?.trim()).toBe(
        'Gestión de Expedientes por Pedidos'
      );

      component.cambiarTab('resumen');
      fixture.detectChanges();
      expect(
        fixture.nativeElement.querySelector('.print-report-header .print-report-title')?.textContent?.trim()
      ).toBe('Resumen General de Reportes');
    });

    it('indica formato A4 en el title del botón Imprimir sin mencionar apaisado', () => {
      const printBtn = fixture.nativeElement.querySelector('button[title*="Imprimir"]') as HTMLButtonElement | null;
      expect(printBtn).not.toBeNull();
      expect(printBtn?.title).toContain('A4');
      expect(printBtn?.title.toLowerCase()).not.toContain('apaisado');
    });

    it('actualiza printTimestamp e invoca window.print() al ejecutar imprimir()', () => {
      const printSpy = spyOn(window, 'print');
      component.printTimestamp = '';
      component.imprimir();
      expect(component.printTimestamp.length).toBeGreaterThan(0);
      expect(printSpy).toHaveBeenCalled();
    });

    it('asigna la clase .print-card-flow a las tarjetas con tablas o listados extensos', () => {
      component.cambiarTab('resumen');
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.print-card-flow').length).toBe(3);

      component.cambiarTab('subcomision');
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.print-card-flow').length).toBe(1);

      component.cambiarTab('historico');
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.print-card-flow').length).toBe(2);

      component.cambiarTab('balance');
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelectorAll('.print-card-flow').length).toBe(3);
    });
  });

  describe('mejoras de reportes (año reuniones, ordenamiento subcomisión, año social)', () => {
    it('formatea los años sociales en ordinales (1er Año .. 6to Año)', () => {
      expect(component.formatAnioSocialOrdinal('1')).toBe('1er Año');
      expect(component.formatAnioSocialOrdinal('2')).toBe('2do Año');
      expect(component.formatAnioSocialOrdinal('3')).toBe('3er Año');
      expect(component.formatAnioSocialOrdinal('6')).toBe('6to Año');
      expect(component.formatAnioSocialOrdinal('Sin Grupo')).toBe('Sin Grupo');
    });

    it('filtra reuniones por año y lo resetea con limpiarFiltros()', () => {
      component.cambiarTab('reuniones');
      component.onFiltroAnioReunionesChange(2025);
      expect(component.filtroAnioReuniones).toBe(2025);
      expect(mockReportesService.getMetricasReuniones).toHaveBeenCalledWith(undefined, 2025);

      component.limpiarFiltros();
      expect(component.filtroAnioReuniones).toBeNull();
    });

    it('ordena la nómina de socios de la subcomisión al alternar columna', () => {
      component.cambiarTab('subcomision');
      component.alternarOrdenSubcomision('apellido');
      expect(component.ordenSubcomisionCol).toBe('apellido');
      expect(component.ordenSubcomisionDir).toBe('asc');
      expect(component.getIconoOrdenSubcomision('apellido')).toBe('arrow_upward');

      component.alternarOrdenSubcomision('apellido');
      expect(component.ordenSubcomisionDir).toBe('desc');
      expect(component.getIconoOrdenSubcomision('apellido')).toBe('arrow_downward');
      expect(component.tablaSociosOrdenada.length).toBe(
        component.metricasSubcomision?.tabla_socios.length ?? 0
      );
    });
  });

  describe('Ordenamiento accesible en todas las 8 tablas', () => {
    it('renderiza botones <button class="sort-btn"> y aria-sort en las 3 tablas de Resumen y reordena filas', () => {
      component.cambiarTab('resumen');
      component.reportesResumen = {
        ...mockResumenData,
        agrupacion_por_concepto: [
          { concepto: 'Z', nombre: 'Zeta', total: 5, sanciones: 2, meritos: 3, en_tramite: 1, emitidos: 4 },
          { concepto: 'A', nombre: 'Alfa', total: 20, sanciones: 12, meritos: 8, en_tramite: 5, emitidos: 15 },
        ],
        pedidos_por_subcomision: [
          { subcomision_id: 2, subcomision_nombre: 'Prensa', total_expedientes: 10, expedientes_intra: 4, expedientes_inter: 6, imputaciones_intra: 4, imputaciones_inter: 6, desglose_por_concepto: {} },
          { subcomision_id: 1, subcomision_nombre: 'Deportes', total_expedientes: 25, expedientes_intra: 20, expedientes_inter: 5, imputaciones_intra: 20, imputaciones_inter: 5, desglose_por_concepto: {} },
        ],
        pedidos_por_autoridad: [
          { socio_id: 1, nombre_completo: 'Zúñiga, Ana', legajo: '1', subcomision: 'Prensa', rol_display: 'Dir', total_pedidos: 3, sanciones: 1, meritos: 2, en_tramite: 0, emitidos: 3, tasa_emision_pct: 100 },
          { socio_id: 2, nombre_completo: 'Álvarez, Luis', legajo: '2', subcomision: 'Deportes', rol_display: 'Sub', total_pedidos: 15, sanciones: 10, meritos: 5, en_tramite: 3, emitidos: 12, tasa_emision_pct: 80 },
        ],
      };
      fixture.detectChanges();

      const tables = fixture.nativeElement.querySelectorAll('table') as NodeListOf<HTMLTableElement>;
      expect(tables.length).toBe(3);

      // Ningún th sin ordenar debe tener aria-sort="none"
      const allThs = fixture.nativeElement.querySelectorAll('th[scope="col"]') as NodeListOf<HTMLElement>;
      expect(allThs.length).toBe(16); // 5 + 4 + 7
      allThs.forEach(th => {
        expect(th.getAttribute('aria-sort')).toBeNull();
        const btn = th.querySelector('button.sort-btn') as HTMLButtonElement | null;
        expect(btn).not.toBeNull();
        expect(btn?.getAttribute('type')).toBe('button');
        expect(btn?.getAttribute('aria-description')).toBe('Ordenable');
      });

      // Click en "Concepto" -> ascendente
      const btnConcepto = tables[0].querySelector('th:first-child button.sort-btn') as HTMLButtonElement;
      btnConcepto.click();
      fixture.detectChanges();
      expect(tables[0].querySelector('th:first-child')?.getAttribute('aria-sort')).toBe('ascending');
      expect(component.resumenConceptosOrdenados.map(c => c.nombre)).toEqual(['Alfa', 'Zeta']);

      const statusEl = fixture.nativeElement.querySelector('[role="status"]') as HTMLElement | null;
      expect(statusEl?.textContent).toContain('Ordenado por Concepto en orden ascendente');

      // Click en "Total" de Pedidos por subcomisión -> ascendente luego descendente
      const btnSubTotal = tables[1].querySelectorAll('button.sort-btn')[1] as HTMLButtonElement;
      btnSubTotal.click();
      fixture.detectChanges();
      expect(component.resumenSubcomisionesOrdenadas.map(s => s.total_expedientes)).toEqual([10, 25]);
      btnSubTotal.click();
      fixture.detectChanges();
      expect(tables[1].querySelectorAll('th')[1].getAttribute('aria-sort')).toBe('descending');
      expect(component.resumenSubcomisionesOrdenadas.map(s => s.total_expedientes)).toEqual([25, 10]);

      // Click en "Autoridad" de Pedidos por autoridad -> ascendente
      const btnAut = tables[2].querySelector('th:first-child button.sort-btn') as HTMLButtonElement;
      btnAut.click();
      fixture.detectChanges();
      expect(component.resumenAutoridadesOrdenadas.map(a => a.nombre_completo)).toEqual([
        'Álvarez, Luis',
        'Zúñiga, Ana',
      ]);
    });

    it('migra la tabla de Subcomisión a <button class="sort-btn"> y ordena todas sus columnas', () => {
      component.cambiarTab('subcomision');
      component.metricasSubcomision = {
        ...mockSubcomisionData,
        tabla_socios: [
          { posicion: 2, numero_socio: 200, legajo: '200', apellido: 'Zeballos', nombre: 'Beto', grupo: '59', puntos_asignados_ciclo: -1, puntos_totales: 5 },
          { posicion: 1, numero_socio: 100, legajo: '100', apellido: 'Acosta', nombre: 'Ana', grupo: '58', puntos_asignados_ciclo: 4, puntos_totales: 20 },
        ],
      };
      fixture.detectChanges();

      const ths = fixture.nativeElement.querySelectorAll('table th[scope="col"]') as NodeListOf<HTMLElement>;
      expect(ths.length).toBe(7);
      expect(ths[0].getAttribute('aria-sort')).toBe('ascending');
      expect(ths[1].getAttribute('aria-sort')).toBeNull();
      ths.forEach(th => {
        expect(th.querySelector('button.sort-btn')).not.toBeNull();
      });

      (ths[6].querySelector('button.sort-btn') as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(ths[6].getAttribute('aria-sort')).toBe('ascending');
      expect(component.tablaSociosOrdenada.map(s => s.puntos_totales)).toEqual([5, 20]);
    });

    it('ordena todas las columnas del Cuadro de Honor en Histórico', () => {
      component.cambiarTab('historico');
      component.historicoRecords = {
        ...mockHistoricoData,
        top_historico: [
          { posicion: 2, socio_numero: 500, nombre_completo: 'Beto Gómez', apellido: 'Gómez', nombre: 'Beto', subcomision: 'Prensa', puntaje_historico: 18, record_destacado: false },
          { posicion: 1, socio_numero: 100, nombre_completo: 'Ana Ávila', apellido: 'Ávila', nombre: 'Ana', subcomision: 'Deportes', puntaje_historico: 30, record_destacado: true },
        ],
      };
      fixture.detectChanges();

      const ths = fixture.nativeElement.querySelectorAll('table th[scope="col"]') as NodeListOf<HTMLElement>;
      expect(ths.length).toBe(7);
      ths.forEach(th => {
        expect(th.getAttribute('aria-sort')).toBeNull();
        expect(th.querySelector('button.sort-btn')).not.toBeNull();
      });

      (ths[2].querySelector('button.sort-btn') as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(ths[2].getAttribute('aria-sort')).toBe('ascending');
      expect(component.historicoTopOrdenado.map(t => t.apellido)).toEqual(['Ávila', 'Gómez']);

      (ths[6].querySelector('button.sort-btn') as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(component.historicoTopOrdenado.map(t => t.puntaje_historico)).toEqual([18, 30]);
    });

    it('ordena todas las columnas de las 3 tablas de Balance Cuatrimestral', () => {
      component.cambiarTab('balance');
      component.balanceCuatrimestral = {
        ...mockBalanceData,
        desglose_subcomisiones: [
          {
            subcomision_id: 2,
            subcomision_nombre: 'Prensa',
            total_socios: 10,
            puntos_positivos: 5,
            puntos_negativos: -2,
            saldo_periodo: 3,
            saldo_acumulado: 12,
            junior: { total_socios: 4, puntos_positivos: 1, puntos_negativos: 0, saldo_periodo: 1, saldo_acumulado: 2 },
            senior: { total_socios: 6, puntos_positivos: 4, puntos_negativos: -2, saldo_periodo: 2, saldo_acumulado: 10 },
          },
          {
            subcomision_id: 1,
            subcomision_nombre: 'Deportes',
            total_socios: 20,
            puntos_positivos: 12,
            puntos_negativos: -1,
            saldo_periodo: 11,
            saldo_acumulado: 30,
            junior: { total_socios: 8, puntos_positivos: 2, puntos_negativos: 0, saldo_periodo: 2, saldo_acumulado: 5 },
            senior: { total_socios: 12, puntos_positivos: 10, puntos_negativos: -1, saldo_periodo: 9, saldo_acumulado: 25 },
          },
        ],
        desglose_grupos: [
          { grupo: '60', total_socios: 12, puntos_positivos: 6, puntos_negativos: -2, saldo_periodo: 4, saldo_acumulado: 10 },
          { grupo: '58', total_socios: 8, puntos_positivos: 9, puntos_negativos: -1, saldo_periodo: 8, saldo_acumulado: 20 },
        ],
        nomina_socios: [
          { socio_id: 2, numero_socio: 250, apellido: 'Zárate', nombre: 'Carlos', grupo: '60', categoria: 'JUNIOR', categoria_display: 'Junior', subcomision_id: 2, subcomision: 'Prensa', puntos_positivos: 0, puntos_negativos: -1, saldo_periodo: -1, saldo_acumulado: 2 },
          { socio_id: 1, numero_socio: 120, apellido: 'Acosta', nombre: 'Belén', grupo: '58', categoria: 'SENIOR', categoria_display: 'Senior', subcomision_id: 1, subcomision: 'Deportes', puntos_positivos: 5, puntos_negativos: 0, saldo_periodo: 5, saldo_acumulado: 15 },
        ],
      };
      fixture.detectChanges();

      const tables = fixture.nativeElement.querySelectorAll('table') as NodeListOf<HTMLTableElement>;
      expect(tables.length).toBe(3);

      const allThs = fixture.nativeElement.querySelectorAll('th[scope="col"]') as NodeListOf<HTMLElement>;
      expect(allThs.length).toBe(22); // 9 + 5 + 8
      allThs.forEach(th => {
        expect(th.getAttribute('aria-sort')).toBeNull();
        expect(th.querySelector('button.sort-btn')).not.toBeNull();
      });

      // Desglose por subcomisión -> ordenar por Subcomisión
      (tables[0].querySelector('th:first-child button.sort-btn') as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(component.balanceSubcomisionesOrdenadas.map(r => r.subcomision_nombre)).toEqual(['Deportes', 'Prensa']);

      // Desglose por grupo -> ordenar por Grupo
      (tables[1].querySelector('th:first-child button.sort-btn') as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(component.balanceGruposOrdenados.map(g => g.grupo)).toEqual(['58', '60']);

      // Nómina consolidada -> ordenar por Saldo Acumulado
      const nominaBtns = tables[2].querySelectorAll('button.sort-btn');
      (nominaBtns[7] as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(component.balanceNominaOrdenada.map(s => s.saldo_acumulado)).toEqual([2, 15]);
      (nominaBtns[7] as HTMLButtonElement).click();
      fixture.detectChanges();
      expect(component.balanceNominaOrdenada.map(s => s.saldo_acumulado)).toEqual([15, 2]);
    });
  });
});
