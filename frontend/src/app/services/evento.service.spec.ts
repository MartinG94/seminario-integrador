import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { EventoService } from './evento.service';
import { environment } from '../../environments/environment';
import {
  CrearEventoPayload,
  EventoInstitucional,
  ReportarAsistenciaPayload
} from '../models/evento.model';

describe('EventoService', () => {
  let service: EventoService;
  let httpMock: HttpTestingController;
  const baseUrl = `${environment.apiUrl}/expedientes/eventos`;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
      providers: [EventoService]
    });
    service = TestBed.inject(EventoService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('debe crearse correctamente', () => {
    expect(service).toBeTruthy();
  });

  it('getEventos debe solicitar GET con parámetros de filtro', () => {
    service.getEventos({ categoria: 'REUNION', tipo: 'ORDINARIA', estado: 'EN_CURSO', search: 'Consejo' }).subscribe(res => {
      expect(res.results.length).toBe(1);
      expect(res.count).toBe(1);
    });

    const req = httpMock.expectOne(request =>
      request.url === `${baseUrl}/` &&
      request.params.get('categoria') === 'REUNION' &&
      request.params.get('tipo') === 'ORDINARIA' &&
      request.params.get('estado') === 'EN_CURSO' &&
      request.params.get('search') === 'Consejo'
    );
    expect(req.request.method).toBe('GET');
    req.flush([{ id: 1, titulo: 'Reunión Ordinaria', categoria: 'REUNION' }]);
  });

  it('getEventos debe procesar respuesta canónica paginada de 7 campos', () => {
    const mockPaged = {
      count: 25,
      total_pages: 2,
      current_page: 1,
      page_size: 20,
      next: 'http://test/eventos/?page=2',
      previous: null,
      results: [{ id: 1, titulo: 'Reunión Paginada', categoria: 'REUNION' as const }]
    };

    service.getEventos({ page: 1, page_size: 20 }).subscribe(res => {
      expect(res.count).toBe(25);
      expect(res.total_pages).toBe(2);
      expect(res.current_page).toBe(1);
      expect(res.page_size).toBe(20);
      expect(res.results.length).toBe(1);
      expect(res.results[0].titulo).toBe('Reunión Paginada');
    });

    const req = httpMock.expectOne(request =>
      request.url === `${baseUrl}/` &&
      request.params.get('page') === '1' &&
      request.params.get('page_size') === '20'
    );
    expect(req.request.method).toBe('GET');
    req.flush(mockPaged);
  });

  it('getEventoById debe solicitar GET por id', () => {
    service.getEventoById(42).subscribe(res => {
      expect(res.id).toBe(42);
      expect(res.titulo).toBe('Asamblea General');
    });

    const req = httpMock.expectOne(`${baseUrl}/42/`);
    expect(req.request.method).toBe('GET');
    req.flush({ id: 42, titulo: 'Asamblea General' });
  });

  it('crearEvento debe emitir POST con payload', () => {
    const payload: CrearEventoPayload = {
      titulo: 'Nueva Reunión Ordinaria',
      categoria: 'REUNION',
      tipo: 'ORDINARIA',
      modalidad: 'PRESENCIAL_SEDE',
      fecha_programada: '2026-11-01T18:00:00Z',
      fecha_fin: null,
      modo_convocatoria: 'GRUPO',
      grupo_convocado: 'G58'
    };

    service.crearEvento(payload).subscribe(res => {
      expect(res.id).toBe(10);
      expect(res.titulo).toBe('Nueva Reunión Ordinaria');
    });

    const req = httpMock.expectOne(`${baseUrl}/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(payload);
    req.flush({ id: 10, ...payload });
  });

  it('getAsistencias debe solicitar GET al subrecurso de asistencias', () => {
    service.getAsistencias(15).subscribe(res => {
      expect(res.length).toBe(2);
    });

    const req = httpMock.expectOne(`${baseUrl}/15/asistencias/`);
    expect(req.request.method).toBe('GET');
    req.flush([
      { id: 1, socio_id: 101, estado_asistencia: 'PRESENTE', motivo: 'En sede' },
      { id: 2, socio_id: 102, estado_asistencia: 'AUSENTE_INJUSTIFICADO', motivo: 'Sin aviso' }
    ]);
  });

  it('registrarAsistenciasBulk debe emitir POST con asistencias y motivos circunstanciados', () => {
    const payload: ReportarAsistenciaPayload = {
      estrategia: 'MANUAL',
      cerrar_evento: false,
      asistencias: [
        { socio_id: 101, estado_asistencia: 'PRESENTE', motivo: 'A tiempo' }
      ]
    };

    service.registrarAsistenciasBulk(15, payload).subscribe(res => {
      expect(res.asistencias_procesadas).toBe(1);
    });

    const req = httpMock.expectOne(`${baseUrl}/15/reportar-asistencia/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual(payload);
    req.flush({ evento_id: 15, estado_evento: 'EN_CURSO', asistencias_procesadas: 1, expedientes_generados: 0, apercibimientos_generados: 0 });
  });

  it('notificarEvento debe emitir POST a /{id}/notificar/', () => {
    service.notificarEvento(10).subscribe(res => {
      expect(res.detail).toContain('notificada');
    });

    const req = httpMock.expectOne(`${baseUrl}/10/notificar/`);
    expect(req.request.method).toBe('POST');
    req.flush({ detail: 'Convocatoria notificada formalmente.', evento: { id: 10, estado: 'NOTIFICADO' } });
  });

  it('anularEvento debe emitir POST a /{id}/anular/ con motivo opcional', () => {
    service.anularEvento(10, 'Inclemencias climáticas').subscribe(res => {
      expect(res.detail).toContain('anulado');
    });

    const req = httpMock.expectOne(`${baseUrl}/10/anular/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ motivo: 'Inclemencias climáticas' });
    req.flush({ detail: 'Evento anulado correctamente.', evento: { id: 10, estado: 'ANULADO' } });
  });

  it('fijarHoraFin debe emitir POST a /{id}/fijar-hora-fin/ con fecha_fin', () => {
    service.fijarHoraFin(10, '2026-10-15T20:00:00Z').subscribe(res => {
      expect(res.detail).toContain('Fecha');
    });

    const req = httpMock.expectOne(`${baseUrl}/10/fijar-hora-fin/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ fecha_fin: '2026-10-15T20:00:00Z' });
    req.flush({ detail: 'Fecha de finalización registrada exitosamente.', evento: { id: 10, estado: 'FINALIZADO' } });
  });

  it('verificarPreaviso debe consultar días hábiles para la fecha programada', () => {
    service.verificarPreaviso('2026-11-30T19:00:00Z').subscribe(res => {
      expect(res.permite_obligatoria).toBeTrue();
      expect(res.dias_habiles).toBe(4);
    });
    const req = httpMock.expectOne(r =>
      r.url === `${baseUrl}/verificar-preaviso/` &&
      r.params.get('fecha_programada') === '2026-11-30T19:00:00Z'
    );
    expect(req.request.method).toBe('GET');
    req.flush({ dias_habiles: 4, permite_obligatoria: true, mensaje: 'Preaviso suficiente.' });
  });

  it('vistaPreviaConvocados y actualizarConvocados deben enviar los payloads tipados', () => {
    service.vistaPreviaConvocados({ modo_convocatoria: 'GRUPO', grupo_convocado: '58,59' }).subscribe(res => {
      expect(res.total).toBe(2);
    });
    const reqPrev = httpMock.expectOne(`${baseUrl}/vista-previa-convocados/`);
    expect(reqPrev.request.method).toBe('POST');
    expect(reqPrev.request.body).toEqual({ modo_convocatoria: 'GRUPO', grupo_convocado: '58,59' });
    reqPrev.flush({ total: 2, omitidos_sin_grupo: 0, convocados: [] });

    service.actualizarConvocados(12, [44]).subscribe(res => {
      expect(res.total).toBe(1);
    });
    const reqPut = httpMock.expectOne(`${baseUrl}/12/convocados/`);
    expect(reqPut.request.method).toBe('PUT');
    expect(reqPut.request.body).toEqual({ excluidos_ids: [44] });
    reqPut.flush({ total: 1, convocados_ids: [45] });
  });

  it('buscarSocios debe consultar GET /buscar-socios/ con q y page', () => {
    service.buscarSocios('Gomez', 2).subscribe(res => {
      expect(res.count).toBe(1);
    });
    const req = httpMock.expectOne(r =>
      r.url === `${baseUrl}/buscar-socios/` &&
      r.params.get('q') === 'Gomez' &&
      r.params.get('page') === '2'
    );
    expect(req.request.method).toBe('GET');
    req.flush({ count: 1, total_pages: 1, current_page: 2, page_size: 20, next: null, previous: null, results: [] });
  });

  it('importador lector vistaPrevia y aplicar deben enviar FormData multipart', () => {
    const file = new File(['numero,entrada\n101,19:00'], 'reloj.csv', { type: 'text/csv' });
    service.vistaPreviaImportacionLector(7, file).subscribe(res => {
      expect(res.filas_validas).toBe(1);
    });
    const reqPrev = httpMock.expectOne(`${baseUrl}/7/importar-lector/vista-previa/`);
    expect(reqPrev.request.method).toBe('POST');
    expect(reqPrev.request.body instanceof FormData).toBeTrue();
    reqPrev.flush({ nombre_archivo: 'reloj.csv', columnas: ['numero', 'entrada'], unidad: 'Línea', mapa_sugerido: {}, mapa_aplicado: {}, filas_validas: 1, filas_con_error: 0, resultados: [] });

    service.aplicarImportacionLector(7, file, { numero: 'numero', entrada: 'entrada' }).subscribe(res => {
      expect(res.aplicadas).toBe(1);
    });
    const reqApply = httpMock.expectOne(`${baseUrl}/7/importar-lector/aplicar/`);
    expect(reqApply.request.method).toBe('POST');
    expect(reqApply.request.body instanceof FormData).toBeTrue();
    reqApply.flush({ aplicadas: 1, ignoradas: 0, asistencias: [] });
  });

  it('getMisConvocatorias debe solicitar GET /expedientes/mis-convocatorias/', () => {
    service.getMisConvocatorias().subscribe(res => {
      expect(res.length).toBe(1);
    });
    const req = httpMock.expectOne(`${environment.apiUrl}/expedientes/mis-convocatorias/`);
    expect(req.request.method).toBe('GET');
    req.flush([{ id: 3, evento_id: 3, titulo: 'Asamblea' }]);
  });
});
