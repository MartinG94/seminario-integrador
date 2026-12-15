import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { environment } from '../../environments/environment';
import { ParametrosEventosDTO } from '../models/evento.model';
import { ParametrosVigentesService } from './parametros-vigentes.service';

describe('ParametrosVigentesService', () => {
  let service: ParametrosVigentesService;
  let httpMock: HttpTestingController;

  const mockDto: ParametrosEventosDTO = {
    puntaje_falta_reunion_institucional: '-1.5',
    puntaje_falta_reunion_grupo: '-1.5',
    puntaje_falta_reunion_subcomision: '-1.0',
    puntaje_falta_reunion_especial: '-1.5',
    puntaje_falta_asamblea_ordinaria: '-2.5',
    puntaje_falta_asamblea_extraordinaria: '-2.5',
    puntaje_falta_actividad_mantenimiento_general: '-2.0',
    puntaje_falta_actividad_default: '-1.0',
  };

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule],
      providers: [ParametrosVigentesService],
    });
    service = TestBed.inject(ParametrosVigentesService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('m-08: puntajesEventos() propaga errores HTTP y limpia la caché para permitir reintentos', () => {
    let errorRecibido: unknown = null;
    let valorRecibido = null as ParametrosEventosDTO | null;

    service.puntajesEventos().subscribe({
      next: (val) => {
        valorRecibido = val;
      },
      error: (err) => {
        errorRecibido = err;
      },
    });

    const req1 = httpMock.expectOne(`${environment.apiUrl}/parametros/eventos/`);
    req1.flush({ detail: 'Error temporal' }, { status: 503, statusText: 'Service Unavailable' });

    expect(valorRecibido).toBeNull();
    expect(errorRecibido).not.toBeNull();

    let valorReintento = null as ParametrosEventosDTO | null;
    service.puntajesEventos().subscribe({
      next: (val) => {
        valorReintento = val;
      },
    });

    const req2 = httpMock.expectOne(`${environment.apiUrl}/parametros/eventos/`);
    req2.flush(mockDto);
    expect(valorReintento).toEqual(mockDto);
  });

  it('obtenerClasificaciones() cachea el resultado y se limpia con invalidar()', () => {
    const items = [
      { codigo: 'GENERAL', etiqueta: 'General', activo: true },
      { codigo: 'TD', etiqueta: 'Tribunal de Disciplina', activo: true },
    ];
    let res1: any[] = [];
    let res2: any[] = [];

    service.obtenerClasificaciones().subscribe(v => (res1 = v));
    const req1 = httpMock.expectOne(`${environment.apiUrl}/parametros/clasificaciones/`);
    req1.flush({ clasificaciones: items });
    expect(res1).toEqual(items);

    service.obtenerClasificaciones().subscribe(v => (res2 = v));
    httpMock.expectNone(`${environment.apiUrl}/parametros/clasificaciones/`);
    expect(res2).toEqual(items);

    service.invalidar();
    service.obtenerClasificaciones().subscribe(v => (res2 = v));
    const req2 = httpMock.expectOne(`${environment.apiUrl}/parametros/clasificaciones/`);
    req2.flush(items);
    expect(res2).toEqual(items);
  });
});
