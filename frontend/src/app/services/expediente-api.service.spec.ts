import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { environment } from '../../environments/environment';
import {
  AntecedenteT03DTO,
  ArticuloReglamentoDTO,
  DescargoVersionDto,
  ExpedienteApiService,
  GuardarArticuloReglamentoPayload,
  JurisprudenceCatalogItemDTO,
  ValoracionT03DTO
} from './expediente-api.service';

describe('ExpedienteApiService', () => {
  let service: ExpedienteApiService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [HttpClientTestingModule] });
    service = TestBed.inject(ExpedienteApiService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('usa el endpoint de expedientes para crear, actualizar, emitir y obtener', () => {
    const payload = { tipo_accion: 'SANCTION' as const, puntos: -1, motivo: 'Motivo' };
    let respuestas = 0;
    service.crearBorrador(payload).subscribe(() => { respuestas++; });
    http.expectOne({ method: 'POST', url: `${environment.apiUrl}/expedientes/` }).flush({});
    service.actualizarBorrador('abc', payload).subscribe(() => { respuestas++; });
    http.expectOne({ method: 'PATCH', url: `${environment.apiUrl}/expedientes/abc/` }).flush({});
    service.emitir('abc').subscribe(() => { respuestas++; });
    http.expectOne({ method: 'POST', url: `${environment.apiUrl}/expedientes/abc/emitir/` }).flush({});
    service.obtener('abc').subscribe(() => { respuestas++; });
    http.expectOne({ method: 'GET', url: `${environment.apiUrl}/expedientes/abc/` }).flush({});
    expect(respuestas).toBe(4);
  });

  it('lista los reglamentos respaldantes disponibles', () => {
    service.listarReglamentos().subscribe(res => {
      expect(res.reglamentos).toEqual(['Reglamento General']);
    });
    const req = http.expectOne({ method: 'GET', url: `${environment.apiUrl}/expedientes/reglamentos/` });
    req.flush({ reglamentos: ['Reglamento General'] });
  });

  it('consulta el catálogo de jurisprudencia con búsqueda, filtros y paginación', () => {
    const entry: JurisprudenceCatalogItemDTO = {
      expediente_id: 42,
      numero: '7/2026',
      titulo: 'Resolución publicada',
      fecha_emision: '2026-10-10T12:00:00Z',
      resolucion_version: 2,
      tipo_accion: 'SANCTION',
      puntos_finales: '-1.00',
      medidas: []
    };
    service.listarJurisprudencia({
      page: 2,
      page_size: 10,
      search: '7/2026',
      tipo: 'SANCTION',
      desde: '2026-10-01',
      hasta: '2026-10-31'
    }).subscribe(response => {
      expect(response.results).toEqual([entry]);
      expect(response.count).toBe(1);
    });

    const req = http.expectOne(
      r => r.url === `${environment.apiUrl}/expedientes/jurisprudencia/`
    );
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('page')).toBe('2');
    expect(req.request.params.get('page_size')).toBe('10');
    expect(req.request.params.get('search')).toBe('7/2026');
    expect(req.request.params.get('tipo')).toBe('SANCTION');
    expect(req.request.params.get('desde')).toBe('2026-10-01');
    expect(req.request.params.get('hasta')).toBe('2026-10-31');
    req.flush({
      count: 1,
      total_pages: 1,
      current_page: 1,
      page_size: 10,
      next: null,
      previous: null,
      results: [entry]
    });
  });

  it('descarga el PDF mediante el endpoint existente de resolución publicada', () => {
    const downloaded: Blob[] = [];
    service.descargarResolucionPublicadaPdf(42).subscribe(blob => { downloaded.push(blob); });

    const request = http.expectOne(
      `${environment.apiUrl}/expedientes/42/resolucion/publicada/pdf/`
    );
    expect(request.request.method).toBe('GET');
    expect(request.request.responseType).toBe('blob');
    request.flush(new Blob(['%PDF-1.4']));
    expect(downloaded[0].size).toBeGreaterThan(0);
  });

  describe('gestión de artículos de reglamentos', () => {
    const articulosBaseUrl = `${environment.apiUrl}/expedientes/reglamentos/articulos/`;
    const mockArticulo: ArticuloReglamentoDTO = {
      id: 1,
      titulo: 'Reglamento Interno',
      seccion: 1,
      articulo: 14,
      inciso: 'a',
      cuerpo: 'Faltas leves en la convivencia interna.',
      descripcion: 'Faltas leves en la convivencia interna.',
      cita_corta: 'Art. 14 inc. a',
      cita_completa: 'Art. 14 inc. a - Reglamento Interno',
      activo: true,
      created_at: '2026-10-27T10:00:00Z',
      updated_at: '2026-10-27T10:00:00Z'
    };

    it('lista artículos de reglamentos sin parámetros', () => {
      service.listarArticulosReglamento().subscribe(articulos => {
        expect(articulos.length).toBe(1);
        expect(articulos[0].articulo).toBe(14);
      });

      const req = http.expectOne(r => r.url === articulosBaseUrl);
      expect(req.request.method).toBe('GET');
      expect(req.request.params.keys().length).toBe(0);
      req.flush([mockArticulo]);
    });

    it('lista artículos filtrando por título y búsqueda', () => {
      service.listarArticulosReglamento({ titulo: 'Estatuto', search: 'asamblea' }).subscribe(articulos => {
        expect(articulos.length).toBe(1);
      });

      const req = http.expectOne(
        r => r.url === articulosBaseUrl &&
             r.params.get('titulo') === 'Estatuto' &&
             r.params.get('search') === 'asamblea'
      );
      expect(req.request.method).toBe('GET');
      req.flush([mockArticulo]);
    });

    it('crea un artículo de reglamento', () => {
      const payload: GuardarArticuloReglamentoPayload = {
        titulo: 'Reglamento Interno',
        articulo: 15,
        inciso: 'b',
        cuerpo: 'Faltas graves a las normas estatutarias.'
      };

      service.crearArticuloReglamento(payload).subscribe(art => {
        expect(art.id).toBe(2);
        expect(art.articulo).toBe(15);
      });

      const req = http.expectOne({ method: 'POST', url: articulosBaseUrl });
      expect(req.request.body).toEqual(payload);
      req.flush({ ...mockArticulo, id: 2, articulo: 15, inciso: 'b' });
    });

    it('actualiza un artículo de reglamento parcialmente', () => {
      const updatePayload: Partial<GuardarArticuloReglamentoPayload> = {
        cuerpo: 'Texto modificado del artículo.'
      };

      service.actualizarArticuloReglamento(1, updatePayload).subscribe(art => {
        expect(art.cuerpo).toBe('Texto modificado del artículo.');
      });

      const req = http.expectOne({ method: 'PATCH', url: `${articulosBaseUrl}1/` });
      expect(req.request.body).toEqual(updatePayload);
      req.flush({ ...mockArticulo, cuerpo: 'Texto modificado del artículo.' });
    });

    it('elimina lógicamente un artículo de reglamento', () => {
      service.eliminarArticuloReglamento(1).subscribe(res => {
        expect(res).toBeNull();
      });

      const req = http.expectOne({ method: 'DELETE', url: `${articulosBaseUrl}1/` });
      req.flush(null);
    });
  });

  it('lista mis solicitudes sin parámetros adicionales', () => {
    service.listarMisSolicitudes().subscribe(solicitudes => {
      expect(solicitudes.length).toBe(1);
      expect(solicitudes[0].numero).toBe('T01-001');
    });

    const req = http.expectOne(r => r.url === `${environment.apiUrl}/expedientes/mis-solicitudes/`);
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys().length).toBe(0);
    req.flush([{ id: 'uuid-1', numero: 'T01-001', estado: 'DRAFT', titulo: 'Test' }]);
  });

  it('lista mis solicitudes enviando search y estado como query params', () => {
    service.listarMisSolicitudes({ search: 'inconducta', estado: 'DRAFT' }).subscribe(solicitudes => {
      expect(solicitudes.length).toBe(1);
      expect(solicitudes[0].titulo).toBe('Inconducta');
    });

    const req = http.expectOne(
      r => r.url === `${environment.apiUrl}/expedientes/mis-solicitudes/` &&
           r.params.get('search') === 'inconducta' &&
           r.params.get('estado') === 'DRAFT'
    );
    expect(req.request.method).toBe('GET');
    req.flush([{ id: 'uuid-2', numero: 'T01-002', estado: 'DRAFT', titulo: 'Inconducta' }]);
  });

  it('normaliza los puntos decimales del monitoreo para retomar borradores sin perder la selección', () => {
    service.listarMisSolicitudes().subscribe(solicitudes => {
      expect(solicitudes.map(solicitud => solicitud.puntos)).toEqual([-0.5, 2, 2, null]);
      expect(solicitudes[0].urgencia).toBe('urgente');
    });
    http.expectOne(`${environment.apiUrl}/expedientes/mis-solicitudes/`).flush([
      { id: 'draft-1', puntos: '-0.50', urgencia: 'urgente' },
      { id: 'draft-2', puntos: '2.00' },
      { id: 'draft-3', puntos: 2 },
      { id: 'draft-4', puntos: null }
    ]);
  });

  it('consulta las causas de un socio filtrando por legajo', () => {
    service.listarPorLegajo('74907').subscribe(expedientes => {
      expect(expedientes.results.length).toBe(1);
      expect(expedientes.results[0].numero).toBe('EXP-0001/2026');
    });

    const req = http.expectOne(
      r =>
        r.url === `${environment.apiUrl}/expedientes/gestion/` &&
        r.params.get('legajo') === '74907'
    );

    expect(req.request.method).toBe('GET');

    req.flush([
      {
        id: 1,
        numero: 'EXP-0001/2026',
        motivo: 'Motivo de prueba',
        puntos: '-2.00',
        estado: 'creado',
        urgencia: 'normal',
        urgencia_display: 'Normal',
        created_at: '2026-10-11T08:00:00Z'
      }
    ]);
  });

  it('elimina un borrador existente mediante DELETE', () => {
    let completed = false;
    service.eliminarBorrador('draft-123').subscribe(() => {
      completed = true;
    });

    const req = http.expectOne({ method: 'DELETE', url: `${environment.apiUrl}/expedientes/draft-123/` });
    req.flush(null);
    expect(completed).toBeTrue();
  });
  it('registra la decisión sobre una causal T02 con su fundamento', () => {
    service.registrarDecisionCausal(12, 5, { decision: 'REJECTED', fundamento: 'El certificado no acredita la fecha.' })
      .subscribe(decision => {
        expect(decision.version).toBe(2);
      });

    const req = http.expectOne(`${environment.apiUrl}/expedientes/12/descargos/5/decisiones/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ decision: 'REJECTED', fundamento: 'El certificado no acredita la fecha.' });
    req.flush({ id: 9, descargo: 5, version: 2, decision: 'REJECTED' });
  });

  it('lista el historial de decisiones de una causal', () => {
    service.listarDecisionesCausal(12, 5).subscribe(decisiones => {
      expect(decisiones.map(d => d.version)).toEqual([2, 1]);
    });

    const req = http.expectOne(`${environment.apiUrl}/expedientes/12/descargos/5/decisiones/`);
    expect(req.request.method).toBe('GET');
    req.flush([{ version: 2 }, { version: 1 }]);
  });

  it('obtiene el detalle del expediente con sus descargos', () => {
    service.obtenerDetalleExpediente(12).subscribe(detalle => {
      expect(detalle.descargos.length).toBe(1);
    });

    const req = http.expectOne(`${environment.apiUrl}/expedientes/12/`);
    expect(req.request.method).toBe('GET');
    req.flush({ id: 12, numero: 'EXP-0012/2026', estado: 'revision_resolucion', descargos: [{ id: 5 }] });
    });

  it('consulta el historial inmutable de versiones del descargo de un expediente', () => {
    let versiones: DescargoVersionDto[] = [];
    service.obtenerVersionesDescargo(42).subscribe(v => (versiones = v));

    const req = http.expectOne({ method: 'GET', url: `${environment.apiUrl}/expedientes/42/descargo/versiones/` });
    req.flush([{ id: 1, numero: 1, operacion: 'PRESENTADO' }]);
    expect(versiones.length).toBe(1);
    expect(versiones[0].numero).toBe(1);
  });

  describe('valoración T03 (S4-03)', () => {
    it('registra la valoración de un T03 con su fundamento y antecedentes', () => {
      let valoracion: ValoracionT03DTO | undefined;
      service.registrarValoracionT03(12, 5, {
        resultado: 'ACCEPTED',
        fundamento: 'El Tribunal considera acreditada la causa extraordinaria.',
        antecedente_ids: [7]
      }).subscribe(v => (valoracion = v));

      const req = http.expectOne(`${environment.apiUrl}/expedientes/12/descargos/5/valoraciones-t03/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({
        resultado: 'ACCEPTED',
        fundamento: 'El Tribunal considera acreditada la causa extraordinaria.',
        antecedente_ids: [7]
      });
      req.flush({ id: 3, descargo: 5, version: 1, resultado: 'ACCEPTED', antecedentes: [{ expediente_id: 7, numero: 'EXP-0007/2026' }] });
      expect(valoracion?.version).toBe(1);
      expect(valoracion?.antecedentes[0].numero).toBe('EXP-0007/2026');
    });

    it('lista el historial de valoraciones de un T03', () => {
      let versiones: number[] = [];
      service.listarValoracionesT03(12, 5).subscribe(v => (versiones = v.map(item => item.version)));

      const req = http.expectOne(`${environment.apiUrl}/expedientes/12/descargos/5/valoraciones-t03/`);
      expect(req.request.method).toBe('GET');
      req.flush([{ version: 2 }, { version: 1 }]);
      expect(versiones).toEqual([2, 1]);
    });

    it('busca un antecedente emitido enviando el número tal como lo escribe el miembro', () => {
      let ficha: AntecedenteT03DTO | undefined;
      service.buscarAntecedente(' 7/2026 ').subscribe(a => (ficha = a));

      const req = http.expectOne(r => r.url === `${environment.apiUrl}/expedientes/antecedentes/`);
      expect(req.request.method).toBe('GET');
      expect(req.request.params.get('numero')).toBe('7/2026');
      req.flush({
        id: 7,
        numero: 'EXP-0007/2026',
        fecha_emision: '2026-09-15T12:00:00Z',
        motivo: 'Inasistencia a la reunión plenaria',
        reglamento_invocado: 'Art. 86 del Reglamento Interno'
      });
      expect(ficha?.id).toBe(7);
      expect(ficha?.reglamento_invocado).toBe('Art. 86 del Reglamento Interno');
    });
  });

  describe('Tribunal de la causa (S4-04)', () => {
    const base = `${environment.apiUrl}/expedientes/12`;

    it('consulta la composición de la causa', () => {
      service.obtenerComposicionTribunal(12).subscribe(c => expect(c.asientos.length).toBe(3));
      const req = http.expectOne(`${base}/composicion/`);
      expect(req.request.method).toBe('GET');
      req.flush({ asientos: [{}, {}, {}] });
    });
  });

  describe('apelación y adecuación del T01 (PB-02)', () => {
    const base = `${environment.apiUrl}/expedientes`;

    it('consulta el historial del T01', () => {
      service.obtenerHistorialT01(7).subscribe(h => expect(h.es_t01).toBeTrue());
      const req = http.expectOne(`${base}/7/t01/historial/`);
      expect(req.request.method).toBe('GET');
      req.flush({ es_t01: true });
    });

    it('presenta la apelación del socio', () => {
      service.apelarT01(7, 'No estuve presente en el lugar del hecho.').subscribe();
      const req = http.expectOne(`${base}/7/apelacion/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ texto: 'No estuve presente en el lugar del hecho.' });
      req.flush({});
    });

    it('registra la adecuación del TD', () => {
      const payload = { puntos: -1.5, socios: [3, 4], motivos: 'Motivos del debate del Tribunal.', reabrir_plazo: true };
      service.adecuarT01(7, payload).subscribe();
      const req = http.expectOne(`${base}/7/adecuaciones/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual(payload);
      req.flush({});
    });

    it('consulta y actualiza el plazo de apelación', () => {
      service.obtenerPlazoApelacion().subscribe(p => expect(p.dias_habiles).toBe(5));
      http.expectOne(`${base}/parametros/plazo-apelacion/`).flush({ dias_habiles: 5 });

      service.actualizarPlazoApelacion(7).subscribe(p => expect(p.dias_habiles).toBe(7));
      const req = http.expectOne(`${base}/parametros/plazo-apelacion/`);
      expect(req.request.method).toBe('PUT');
      expect(req.request.body).toEqual({ dias_habiles: 7 });
      req.flush({ dias_habiles: 7 });
    });
  });

  describe('Resolución Oficial (US S5-01 / SCRUM-56)', () => {
    const base = `${environment.apiUrl}/expedientes/15/resolucion`;

    it('obtiene la resolución de un expediente', () => {
      service.obtenerResolucion(15).subscribe(res => {
        expect(res.estado).toBe('DRAFT');
        expect(res.articulos_resolutivos).toContain('ARTÍCULO 1°');
      });
      const req = http.expectOne(`${base}/`);
      expect(req.request.method).toBe('GET');
      req.flush({ id: 1, estado: 'DRAFT', articulos_resolutivos: 'ARTÍCULO 1°...' });
    });

    it('crea una resolución oficial en borrador', () => {
      const payload = {
        vistos: 'VISTO...',
        considerandos: 'CONSIDERANDO...',
        articulos_resolutivos: 'ARTÍCULO 1°...'
      };
      service.crearResolucion(15, payload).subscribe(res => {
        expect(res.id).toBe(2);
      });
      const req = http.expectOne(`${base}/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual(payload);
      req.flush({ id: 2, ...payload, estado: 'DRAFT' });
    });

    it('actualiza parcialmente una resolución existente', () => {
      service.actualizarResolucion(15, { considerandos: 'Nuevos considerandos...' }).subscribe(res => {
        expect(res.considerandos).toBe('Nuevos considerandos...');
      });
      const req = http.expectOne(`${base}/`);
      expect(req.request.method).toBe('PATCH');
      expect(req.request.body).toEqual({ considerandos: 'Nuevos considerandos...' });
      req.flush({ id: 2, considerandos: 'Nuevos considerandos...', estado: 'DRAFT' });
    });

    it('emite la resolución oficial', () => {
      service.emitirResolucionOficial(15).subscribe(res => {
        expect(res.estado).toBe('ISSUED');
      });
      const req = http.expectOne(`${base}/emitir/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({});
      req.flush({ id: 2, estado: 'ISSUED' });
    });

    it('descarga el preview en PDF de la resolución', () => {
      service.descargarPreviewResolucionPdf(15).subscribe(blob => {
        expect(blob).toBeTruthy();
      });
      const req = http.expectOne(`${base}/preview/`);
      expect(req.request.method).toBe('GET');
      req.flush(new Blob(['%PDF-1.4'], { type: 'application/pdf' }));
    });

    it('firma la resolución oficial con endpoint /firmar/', () => {
      service.firmarResolucionOficial(15).subscribe(res => {
        expect(res.firmantes_td?.length).toBe(1);
      });
      const req = http.expectOne(`${base}/firmar/`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({});
      req.flush({
        id: 2,
        estado: 'DRAFT',
        firmantes_td: [{ legajo: '11239', full_name: 'Giuliano Toselli', social_year: 6, grupo: 'G57', etiqueta: '11239 - Giuliano Toselli - G57' }]
      });
    });
  });

  it('actualiza el concepto del expediente mediante PATCH', () => {
    service.actualizarConceptoExpediente(123, 'GSA').subscribe(res => {
      expect(res.concepto).toBe('GSA');
    });

    const req = http.expectOne(`${environment.apiUrl}/expedientes/123/`);
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body).toEqual({ concepto: 'GSA' });
    req.flush({ id: 123, concepto: 'GSA', concepto_display: 'GSA — Gestión Social y Ambiental' });
  });

  describe('reportes e informes analíticos (SCRUM-63)', () => {
    const reportesBaseUrl = `${environment.apiUrl}/expedientes/reportes/resumen/`;
    const exportarBaseUrl = `${environment.apiUrl}/expedientes/reportes/exportar-csv/`;

    it('obtiene el resumen de reportes sin filtros', () => {
      service.obtenerResumenReportes().subscribe(res => {
        expect(res.kpis_resumen.total_expedientes).toBe(10);
        expect(res.kpis_resumen.tiempo_vida_promedio_dias).toBe(4.5);
      });

      const req = http.expectOne(r => r.url === reportesBaseUrl);
      expect(req.request.method).toBe('GET');
      expect(req.request.params.keys().length).toBe(0);
      req.flush({
        filtros_aplicados: { anio: null, cuatrimestre: null, fecha_desde: null, fecha_hasta: null, subcomision_id: null, concepto: null },
        kpis_resumen: {
          tiempo_vida_promedio_dias: 4.5,
          total_emitidos_evaluados: 6,
          total_expedientes: 10,
          en_tramite: 4,
          emitidos: 6,
          sanciones: 7,
          meritos: 3,
          sin_clasificar_concepto: 1,
          backlog_urgencia: { total_abiertos: 4, baja: 1, normal: 2, urgente: 1, por_estado: {} },
          descargos_resumen: { total_imputaciones: 10, total_descargos: 8, descargos_t02: 5, descargos_t03: 3, tasa_presentacion_pct: 80, decisiones_t02_total: 5, decisiones_t02_aceptadas: 4, decisiones_t02_rechazadas: 1, tasa_aceptacion_t02_pct: 80, apelaciones_t01: 1, adecuaciones_t01: 1 },
          puntos_y_riesgo: { puntos_positivos: 15, puntos_negativos: -20, saldo_neto: -5, llamados_atencion_total: 2, felicitaciones_total: 4, socios_alerta_preventiva: 3, socios_riesgo_estatutario: 1 },
          eventos_resumen: { total_eventos: 5, eventos_finalizados: 4, total_convocatorias: 40, total_presentes: 35, tasa_asistencia_pct: 87.5, eventos_no_sancionables: 1, pct_no_sancionables: 20 }
        },
        pedidos_por_subcomision: [],
        agrupacion_por_concepto: [],
        pedidos_por_autoridad: [],
        balance_subcomisiones_y_categorias: [],
        catalogo_conceptos: [],
        catalogo_subcomisiones: []
      });
    });

    it('obtiene el resumen de reportes aplicando todos los filtros', () => {
      service.obtenerResumenReportes({
        anio: 2026,
        cuatrimestre: '1',
        fecha_desde: '2026-03-01',
        fecha_hasta: '2026-06-30',
        subcomision_id: 2,
        concepto: 'GSA'
      }).subscribe(res => {
        expect(res.filtros_aplicados.anio).toBe(2026);
      });

      const req = http.expectOne(r =>
        r.url === reportesBaseUrl &&
        r.params.get('anio') === '2026' &&
        r.params.get('cuatrimestre') === '1' &&
        r.params.get('fecha_desde') === '2026-03-01' &&
        r.params.get('fecha_hasta') === '2026-06-30' &&
        r.params.get('subcomision_id') === '2' &&
        r.params.get('concepto') === 'GSA'
      );
      expect(req.request.method).toBe('GET');
      req.flush({ filtros_aplicados: { anio: 2026 } });
    });

    it('descarga el reporte en formato CSV como Blob', () => {
      const mockBlob = new Blob(['Subcomision,Total\nGSA,5'], { type: 'text/csv' });
      service.descargarReporteCsv({ anio: 2026 }, 'autoridades').subscribe(blob => {
        expect(blob.size).toBeGreaterThan(0);
      });

      const req = http.expectOne(r =>
        r.url === exportarBaseUrl &&
        r.params.get('seccion') === 'autoridades' &&
        r.params.get('anio') === '2026'
      );
      expect(req.request.method).toBe('GET');
      expect(req.request.responseType).toBe('blob');
      req.flush(mockBlob);
    });
  });

  describe('catálogo de antecedentes / expedientes referenciados', () => {
    const antecedentesUrl = `${environment.apiUrl}/expedientes/antecedentes/`;
    const mockAntecedente: AntecedenteT03DTO = {
      id: 5,
      numero: '5/2026',
      fecha_emision: '2026-03-15',
      motivo: 'Incumplimiento de guardia',
      titulo: 'Guardia no cubierta',
      puntos: -1,
      tipo_accion: 'SANCTION',
      reglamento_invocado: 'Art. 14 inc. a'
    };

    it('consulta catálogo de antecedentes con catalogo=1 por defecto', () => {
      service.listarCatalogoAntecedentes().subscribe(res => {
        expect(res.length).toBe(1);
        expect(res[0].id).toBe(5);
        expect(res[0].tipo_accion).toBe('SANCTION');
      });

      const req = http.expectOne(r =>
        r.url === antecedentesUrl &&
        r.params.get('catalogo') === '1' &&
        !r.params.has('search') &&
        !r.params.has('tipo')
      );
      expect(req.request.method).toBe('GET');
      req.flush([mockAntecedente]);
    });

    it('consulta catálogo de antecedentes aplicando filtros search, tipo y exclude_id', () => {
      service.listarCatalogoAntecedentes({
        search: 'Guardia',
        tipo: 'SANCTION',
        exclude_id: 10
      }).subscribe(res => {
        expect(res.length).toBe(1);
      });

      const req = http.expectOne(r =>
        r.url === antecedentesUrl &&
        r.params.get('catalogo') === '1' &&
        r.params.get('search') === 'Guardia' &&
        r.params.get('tipo') === 'SANCTION' &&
        r.params.get('exclude_id') === '10'
      );
      expect(req.request.method).toBe('GET');
      req.flush([mockAntecedente]);
    });
  });
  describe('libro mayor y publicación protegida (Spec 011)', () => {
    const base = `${environment.apiUrl}/expedientes`;

    it('consulta el saldo del socio autenticado', () => {
      service.obtenerMiSaldo().subscribe(saldo => {
        expect(saldo.saldo).toBe('-2.00');
        expect(saldo.llamados_pendientes).toBe(1);
      });
      const req = http.expectOne(`${base}/mis-expedientes/saldo/`);
      expect(req.request.method).toBe('GET');
      req.flush({ saldo: '-2.00', llamados_pendientes: 1, felicitaciones_pendientes: 0, movimientos: [] });
    });

    it('obtiene la resolución publicada de un expediente', () => {
      service.obtenerResolucionPublicada(7).subscribe(pub => expect(pub.identificador).toBe('RESOLUCIÓN 7/2026'));
      const req = http.expectOne(`${base}/7/resolucion/publicada/`);
      expect(req.request.method).toBe('GET');
      req.flush({ identificador: 'RESOLUCIÓN 7/2026' });
    });

    it('descarga el PDF publicado como Blob', () => {
      service.descargarResolucionPublicadaPdf(7).subscribe(blob => expect(blob.size).toBeGreaterThan(0));
      const req = http.expectOne(`${base}/7/resolucion/publicada/pdf/`);
      expect(req.request.responseType).toBe('blob');
      req.flush(new Blob(['%PDF-1.4'], { type: 'application/pdf' }));
    });
  });

  describe('paginación server-side (SCRUM-118 / T-87.13)', () => {
    it('listarMisExpedientes solicita page y page_size y mapea envolvente', () => {
      service.listarMisExpedientes({ page: 2, page_size: 10 }).subscribe((res) => {
        expect(res.count).toBe(15);
        expect(res.total_pages).toBe(2);
        expect(res.results.length).toBe(1);
      });

      const req = http.expectOne(
        (r) =>
          r.url === `${environment.apiUrl}/expedientes/mis-expedientes/` &&
          r.params.get('page') === '2' &&
          r.params.get('page_size') === '10'
      );
      expect(req.request.method).toBe('GET');
      req.flush({
        count: 15,
        total_pages: 2,
        current_page: 2,
        page_size: 10,
        next: null,
        previous: 'http://testserver/api/v1/expedientes/mis-expedientes/?page=1',
        results: [{ id: 1, numero: 'EXP-0001/2026' }],
      });
    });

    it('listarPorLegajo solicita legajo, page y page_size', () => {
      service.listarPorLegajo('74907', { page: 1, page_size: 5 }).subscribe((res) => {
        expect(res.count).toBe(5);
        expect(res.results.length).toBe(1);
      });

      const req = http.expectOne(
        (r) =>
          r.url === `${environment.apiUrl}/expedientes/gestion/` &&
          r.params.get('legajo') === '74907' &&
          r.params.get('page') === '1' &&
          r.params.get('page_size') === '5'
      );
      expect(req.request.method).toBe('GET');
      req.flush({
        count: 5,
        total_pages: 1,
        current_page: 1,
        page_size: 5,
        next: null,
        previous: null,
        results: [{ id: 1, numero: 'EXP-0001/2026', estado: 'emitido' }],
      });
    });

    it('listarMisExpedientes propaga estado_ne en query params', () => {
      service.listarMisExpedientes({ page: 1, page_size: 20, estado_ne: 'emitido' }).subscribe((res) => {
        expect(res.count).toBe(2);
        expect(res.results.length).toBe(2);
      });

      const req = http.expectOne(
        (r) =>
          r.url === `${environment.apiUrl}/expedientes/mis-expedientes/` &&
          r.params.get('page') === '1' &&
          r.params.get('page_size') === '20' &&
          r.params.get('estado_ne') === 'emitido' &&
          !r.params.has('estado')
      );
      expect(req.request.method).toBe('GET');
      req.flush({
        count: 2,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: [
          { id: 1, numero: 'EXP-0001/2026', estado: 'creado' },
          { id: 2, numero: 'EXP-0002/2026', estado: 'justificando' },
        ],
      });
    });
  });
});

