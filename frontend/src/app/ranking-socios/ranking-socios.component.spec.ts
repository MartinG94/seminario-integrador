import { ChangeDetectionStrategy } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { SpanishPaginatorIntl } from '../shared/spanish-paginator-intl';
import { of, throwError } from 'rxjs';

import { RankingSociosComponent } from './ranking-socios.component';
import { RankingService } from '../services/ranking.service';
import { NotificationService } from '../services/notification.service';
import { RankingSocio } from './ranking-socio.model';
import { UmbralesVigentes } from './ranking-thresholds';
import { ParametrosVigentesService } from '../services/parametros-vigentes.service';
import { PaginatedResponse } from '../models/paginated-response.model';
import { ExpedientesSocioDialogComponent } from './expedientes-socio-dialog/expedientes-socio-dialog.component';

function mockPaginated(socios: RankingSocio[]): PaginatedResponse<RankingSocio> {
  return {
    count: socios.length,
    total_pages: Math.ceil(socios.length / 10) || 1,
    current_page: 1,
    page_size: 10,
    next: null,
    previous: null,
    results: socios,
  };
}

describe('RankingSociosComponent', () => {
  let component: RankingSociosComponent;
  let fixture: ComponentFixture<RankingSociosComponent>;
  let rankingServiceSpy: jasmine.SpyObj<RankingService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;
  let notifications: jasmine.SpyObj<NotificationService>;

  const sociosMock: RankingSocio[] = [
    {
      id: '1',
      numero_socio: 1001,
      legajo: '85421',
      nombre: 'Ana',
      apellido: 'Gómez',
      categoria: 'ACTIVO',
      subcomision: 'Cómputos',
      grupo: 'G2',
      saldo: 5,
      saldoHistorico: 5,
      saldoPuntajeGeneral: 5,
      diferencia: 0,
      reconciliado: true
    },
    {
      id: '2',
      numero_socio: 1002,
      legajo: '89123',
      nombre: 'Bruno',
      apellido: 'Pérez',
      categoria: 'PASIVO',
      subcomision: 'Deportes',
      grupo: 'G1',
      saldo: -1,
      saldoHistorico: -1,
      saldoPuntajeGeneral: -1,
      diferencia: 0,
      reconciliado: true
    }
  ];

  // Por defecto se simula la alerta preventiva activa en -7 (valor inicial del catálogo).
  let umbralesVigentes: UmbralesVigentes;
  const parametrosStub = { umbrales: () => of(umbralesVigentes) };

  beforeEach(async () => {
    umbralesVigentes = { critico: -10, preventivo: -7, preventivoActivo: true };
    rankingServiceSpy = jasmine.createSpyObj('RankingService', ['obtenerRanking']);
    dialogSpy = jasmine.createSpyObj('MatDialog', ['open']);
    notifications = jasmine.createSpyObj('NotificationService', ['error']);

    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated(sociosMock)));

    await TestBed.configureTestingModule({
      imports: [FormsModule, MatPaginatorModule, NoopAnimationsModule],
      declarations: [RankingSociosComponent],
      providers: [
        { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
        { provide: NotificationService, useValue: notifications },
        { provide: RankingService, useValue: rankingServiceSpy },
        { provide: MatDialog, useValue: dialogSpy },
        { provide: ParametrosVigentesService, useValue: parametrosStub }
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(RankingSociosComponent);
    component = fixture.componentInstance;
  });

  it('debería crear el componente', () => {
    expect(component).toBeTruthy();
  });

  it('notifica un fallo sin repetirlo en la tabla y permite reintentar', () => {
    rankingServiceSpy.obtenerRanking.and.returnValue(throwError(() => ({ status: 500 })));
    fixture.detectChanges();
    expect(notifications.error).toHaveBeenCalledOnceWith(
      'No se pudo cargar el ranking. Intentá nuevamente.'
    );
    expect(fixture.nativeElement.textContent).not.toContain('No se pudo cargar el ranking');
    const retry = fixture.nativeElement.querySelector(
      '[aria-label="Reintentar carga del ranking"]'
    ) as HTMLButtonElement;
    expect(retry).toBeTruthy();
    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated(sociosMock)));
    retry.click();
    fixture.detectChanges();
    expect(component.socios.length).toBe(2);
  });

  it('debería cargar socios desde RankingService', () => {
    fixture.detectChanges();

    expect(component.socios.length).toBe(2);
    expect(component.cargando).toBeFalse();
    expect(component.error).toBeNull();
    expect(component.subcomisiones).toEqual(['Cómputos', 'Deportes']);
    expect(component.grupos).toEqual(['G1', 'G2']);
  });

  it('debería mostrar la acción de Expedientes con su etiqueta accesible', () => {
    fixture.detectChanges();

    const contenido = fixture.nativeElement.textContent as string;
    const boton = fixture.nativeElement.querySelector(
      '[aria-label="Ver expedientes de Ana Gómez"]'
    ) as HTMLButtonElement;

    expect(contenido).toContain('Expedientes');
    expect(contenido).not.toContain('Causas');
    expect(boton).toBeTruthy();
  });

  it('debería renderizar exactamente las 8 columnas canónicas en orden', () => {
    fixture.detectChanges();
    const ths: NodeListOf<HTMLTableHeaderCellElement> =
      fixture.nativeElement.querySelectorAll('thead th');

    expect(ths.length).toBe(8);
    const titulos = Array.from(ths).map((th) => th.textContent?.trim().replace(/[↑↓▲▼]/g, '').trim());
    expect(titulos[0]).toContain('Posición');
    expect(titulos[1]).toContain('Socio');
    expect(titulos[2]).toContain('N° de Socio');
    expect(titulos[3]).toContain('Categoría');
    expect(titulos[4]).toContain('Grupo');
    expect(titulos[5]).toContain('Subcomisión');
    expect(titulos[6]).toContain('Saldo');
    expect(titulos[7]).toContain('Acciones');
  });

  it('debería formatear saldo numéricamente con signo y 2 decimales sin texto pts ni badges', () => {
    rankingServiceSpy.obtenerRanking.and.returnValue(
      of(mockPaginated([
        { ...sociosMock[0], id: '1', apellido: 'Alonso', grupo: 'G1', saldo: 4.5 },
        { ...sociosMock[0], id: '2', apellido: 'Bustos', grupo: 'G1', saldo: -7.25 },
        { ...sociosMock[0], id: '3', apellido: 'Castro', grupo: 'G1', saldo: 0 }
      ]))
    );
    fixture.detectChanges();

    const filas: NodeListOf<HTMLTableRowElement> =
      fixture.nativeElement.querySelectorAll('tbody tr');
    expect(filas.length).toBe(3);

    // Celda 7 (índice 6) es Saldo
    const celda1 = filas[0].cells[6].textContent?.trim();
    const celda2 = filas[1].cells[6].textContent?.trim();
    const celda3 = filas[2].cells[6].textContent?.trim();

    expect(celda1).toContain('+4.50');
    expect(celda1).not.toContain('pts');
    expect(celda1).not.toContain('Habilitado Regular');

    expect(celda2).toContain('-7.25');
    expect(celda2).not.toContain('pts');

    expect(celda3).toContain('0.00');
    expect(celda3).not.toContain('+0.00');
  });

  it('debería asignar clases de alerta .row-cese (<= -10) y .row-alerta (-10 < saldo <= -7) según los umbrales vigentes', () => {
    component.umbrales = { critico: -10, preventivo: -7, preventivoActivo: true };
    const sCese1 = { ...sociosMock[0], saldo: -10 };
    const sCese2 = { ...sociosMock[0], saldo: -14.5 };
    const sAlerta1 = { ...sociosMock[0], saldo: -7 };
    const sAlerta2 = { ...sociosMock[0], saldo: -9.99 };
    const sNormal1 = { ...sociosMock[0], saldo: -6.99 };
    const sNormal2 = { ...sociosMock[0], saldo: 3 };

    expect(component.getRowClass(sCese1)).toBe('row-cese');
    expect(component.getRowClass(sCese2)).toBe('row-cese');
    expect(component.getRowClass(sAlerta1)).toBe('row-alerta');
    expect(component.getRowClass(sAlerta2)).toBe('row-alerta');
    expect(component.getRowClass(sNormal1)).toBe('');
    expect(component.getRowClass(sNormal2)).toBe('');

    rankingServiceSpy.obtenerRanking.and.returnValue(
      of(mockPaginated([sCese1, sAlerta1, sNormal2]))
    );
    fixture.detectChanges();

    const filas: NodeListOf<HTMLTableRowElement> =
      fixture.nativeElement.querySelectorAll('tbody tr');
    expect(filas[0].classList.contains('row-cese')).toBeTrue();
    expect(filas[1].classList.contains('row-alerta')).toBeTrue();
    expect(filas[2].classList.contains('row-cese')).toBeFalse();
    expect(filas[2].classList.contains('row-alerta')).toBeFalse();
  });

  it('debería preservar la posición informada por el backend y reenviar ordering al reordenar', () => {
    rankingServiceSpy.obtenerRanking.and.returnValue(
      of(mockPaginated([
        { ...sociosMock[0], id: '1', nombre: 'Carlos', apellido: 'Zeta', saldo: 10, posicion: 1 },
        { ...sociosMock[0], id: '2', nombre: 'Ana', apellido: 'Gómez', saldo: 5, posicion: 3 },
        { ...sociosMock[0], id: '3', nombre: 'Beto', apellido: 'Alonso', saldo: 5, posicion: 2 },
        { ...sociosMock[0], id: '4', nombre: 'Damián', apellido: 'Díaz', saldo: -2, posicion: 4 }
      ]))
    );
    fixture.detectChanges();

    expect(component.socios.map((s) => s.posicion)).toEqual([1, 3, 2, 4]);

    component.alternarOrden('saldo');
    component.alternarOrden('saldo'); // 'asc'
    expect(component.sortDir).toBe('asc');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'saldo', page: 1 })
    );
  });

  it('debería enviar el filtro de categoría al backend y mostrar la respuesta', () => {
    fixture.detectChanges();
    rankingServiceSpy.obtenerRanking.calls.reset();
    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated([sociosMock[0]])));

    component.filtroCategoria = 'ACTIVO';
    component.onFiltroSelectChange();

    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ categoria: 'ACTIVO', page: 1 })
    );
    expect(component.socios.length).toBe(1);
    expect(component.socios[0].nombre).toBe('Ana');
  });

  it('debería extraer grupos dinámicos y enviar el filtro de grupo al backend', () => {
    rankingServiceSpy.obtenerRanking.and.returnValue(
      of(mockPaginated([
        { ...sociosMock[0], id: '1', grupo: 'G58' },
        { ...sociosMock[0], id: '2', grupo: 'G60' },
        { ...sociosMock[0], id: '3', grupo: null }
      ]))
    );
    fixture.detectChanges();

    expect(component.grupos).toEqual(['G58', 'G60']);

    rankingServiceSpy.obtenerRanking.calls.reset();
    rankingServiceSpy.obtenerRanking.and.returnValue(
      of(mockPaginated([{ ...sociosMock[0], id: '1', grupo: 'G58' }]))
    );
    component.filtroGrupo = 'G58';
    component.onFiltroSelectChange();

    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ grupo: 'G58', page: 1 })
    );
    expect(component.socios.map((s) => s.id)).toEqual(['1']);

    component.limpiarFiltros();
    expect(component.filtroGrupo).toBe('');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ grupo: undefined, page: 1 })
    );
  });

  it('debería enviar la búsqueda de texto al backend y mostrar la respuesta', () => {
    fixture.detectChanges();
    rankingServiceSpy.obtenerRanking.calls.reset();
    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated([sociosMock[1]])));

    component.filtroTexto = 'luis urviola';
    component.cargarRanking();

    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ search: 'luis urviola', page: 1 })
    );
    expect(component.socios.length).toBe(1);
    expect(component.socios[0].apellido).toBe('Pérez');
  });

  it('onFiltroChange debería actualizar filtroTexto y resetear paginaActual a 1', () => {
    component.paginaActual = 2;
    component.onFiltroChange('computos');
    expect(component.filtroTexto).toBe('computos');
    expect(component.paginaActual).toBe(1);
  });

  it('debería solicitar por defecto el orden grupo,apellido,nombre y respetar el orden del backend', () => {
    const listaBackend = [
      { ...sociosMock[0], id: '3' },
      { ...sociosMock[0], id: '2' },
    ];
    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated(listaBackend)));

    fixture.detectChanges();

    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'grupo,apellido,nombre' })
    );
    expect(component.socios.map((s) => s.id)).toEqual(['3', '2']);
  });

  it('debería enviar el criterio de ordenamiento correcto al backend para todas las columnas', () => {
    fixture.detectChanges();
    rankingServiceSpy.obtenerRanking.calls.reset();

    component.alternarOrden('numero_socio');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'id', page: 1 })
    );

    component.alternarOrden('numero_socio');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: '-id', page: 1 })
    );

    component.alternarOrden('socio');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'apellido,nombre', page: 1 })
    );

    component.alternarOrden('categoria');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'categoria', page: 1 })
    );

    component.alternarOrden('subcomision');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'subcomision', page: 1 })
    );

    component.alternarOrden('grupo');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ ordering: 'grupo', page: 1 })
    );
  });

  it('debería alternar saldo descendente, ascendente y volver al orden por grupo', () => {
    fixture.detectChanges();
    component.paginaActual = 2;

    component.alternarOrdenSaldo();
    expect(component.ordenSaldo).toBe('desc');
    expect(component.paginaActual).toBe(1);

    component.paginaActual = 2;
    component.alternarOrdenSaldo();
    expect(component.ordenSaldo).toBe('asc');
    expect(component.paginaActual).toBe(1);

    component.paginaActual = 2;
    component.alternarOrdenSaldo();
    expect(component.ordenSaldo).toBeNull();
    expect(component.paginaActual).toBe(1);
  });

  it('debería paginar correctamente sin ofrecer la opción "Todas"', () => {
    const crearPagina = (desde: number, cantidad: number): RankingSocio[] =>
      Array.from({ length: cantidad }, (_, i) => ({
        ...sociosMock[0],
        id: String(desde + i),
        numero_socio: 2000 + desde + i,
        legajo: String(9000 + desde + i),
        saldo: 20 - (desde + i),
      }));

    rankingServiceSpy.obtenerRanking.and.returnValue(of({
      count: 13,
      total_pages: 2,
      current_page: 1,
      page_size: 10,
      next: 'http://api/ranking/?page=2',
      previous: null,
      results: crearPagina(1, 10),
    }));
    fixture.detectChanges();

    const selectTamano = fixture.nativeElement.querySelector('select.filtro-tamano') as HTMLSelectElement;
    const opciones = Array.from(selectTamano.options).map((o) => o.textContent?.trim());
    expect(opciones).toEqual(['10 filas', '20 filas', '50 filas', '100 filas']);
    expect(opciones).not.toContain('Todas');

    expect(component.totalPaginas).toBe(2);
    expect(component.sociosPaginados.length).toBe(10);
    expect(component.textoContador).toBe('Mostrando 1–10 de 13 socios');

    rankingServiceSpy.obtenerRanking.and.returnValue(of({
      count: 13,
      total_pages: 2,
      current_page: 2,
      page_size: 10,
      next: null,
      previous: 'http://api/ranking/?page=1',
      results: crearPagina(11, 3),
    }));
    component.cambiarPagina(2);
    expect(component.paginaActual).toBe(2);
    expect(component.sociosPaginados.length).toBe(3);
    expect(component.textoContador).toBe('Mostrando 11–13 de 13 socios');

    rankingServiceSpy.obtenerRanking.and.returnValue(of({
      count: 13,
      total_pages: 1,
      current_page: 1,
      page_size: 20,
      next: null,
      previous: null,
      results: crearPagina(1, 13),
    }));
    component.cambiarTamanoPagina(20);
    expect(component.tamanoPagina).toBe(20);
    expect(component.totalPaginas).toBe(1);
    expect(component.sociosPaginados.length).toBe(13);
    expect(component.textoContador).toBe('Mostrando 1–13 de 13 socios');
  });

  it('abrirExpedientesSocio debe abrir el diálogo con legajo, nombre y saldo correspondiente', () => {
    fixture.detectChanges();
    const socio = component.socios[0];
    component.abrirExpedientesSocio(socio);

    expect(dialogSpy.open).toHaveBeenCalledWith(ExpedientesSocioDialogComponent, {
      width: '100%',
      maxWidth: '700px',
      maxHeight: '90vh',
      panelClass: ['aveit-dialog-panel', 'expedientes-socio-dialog-panel'],
      data: {
        numeroSocio: '1001',
        nombreSocio: 'Ana Gómez',
        saldo: 5
      }
    });
  });

  it('usa el número de socio institucional al abrir expedientes', () => {
    fixture.detectChanges();
    const socio = {
      ...component.socios[0],
      id: '89123',
      numero_socio: 1002,
      legajo: '89123'
    };

    component.abrirExpedientesSocio(socio);

    expect(dialogSpy.open).toHaveBeenCalledWith(
      ExpedientesSocioDialogComponent,
      jasmine.objectContaining({
        data: jasmine.objectContaining({ numeroSocio: '1002' })
      })
    );
  });

  it('no usa legajo ni PK local como fallback del número institucional', () => {
    const socioSinNumero = { ...sociosMock[0], id: '777', numero_socio: null, legajo: '89123' };
    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated([socioSinNumero])));
    fixture.detectChanges();

    expect(component.socios[0].numero_socio).toBeNull();
  });

  it('onRowKeyDown debe abrir expedientes al presionar Enter o Space', () => {
    fixture.detectChanges();
    const socio = component.socios[0];

    const enterEvent = new KeyboardEvent('keydown', { key: 'Enter' });
    spyOn(enterEvent, 'preventDefault');
    component.onRowKeyDown(enterEvent, socio);
    expect(enterEvent.preventDefault).toHaveBeenCalled();
    expect(dialogSpy.open).toHaveBeenCalledWith(ExpedientesSocioDialogComponent, jasmine.any(Object));

    dialogSpy.open.calls.reset();

    const spaceEvent = new KeyboardEvent('keydown', { key: ' ' });
    spyOn(spaceEvent, 'preventDefault');
    component.onRowKeyDown(spaceEvent, socio);
    expect(spaceEvent.preventDefault).toHaveBeenCalled();
    expect(dialogSpy.open).toHaveBeenCalledWith(ExpedientesSocioDialogComponent, jasmine.any(Object));
  });

  it('onRowKeyDown con ArrowDown debe prevenir scroll y dar foco a la siguiente fila', () => {
    fixture.detectChanges();
    const socio = component.socios[0];
    const nextTr = document.createElement('tr');
    spyOn(nextTr, 'focus');

    const currentTr = document.createElement('tr');
    const tbody = document.createElement('tbody');
    tbody.appendChild(currentTr);
    tbody.appendChild(nextTr);

    const event = new KeyboardEvent('keydown', { key: 'ArrowDown' });
    spyOn(event, 'preventDefault');
    Object.defineProperty(event, 'target', { value: currentTr });

    component.onRowKeyDown(event, socio);

    expect(event.preventDefault).toHaveBeenCalled();
    expect(nextTr.focus).toHaveBeenCalled();
  });

  it('onRowKeyDown con ArrowUp debe prevenir scroll y dar foco a la fila anterior', () => {
    fixture.detectChanges();
    const socio = component.socios[1];
    const prevTr = document.createElement('tr');
    spyOn(prevTr, 'focus');

    const currentTr = document.createElement('tr');
    const tbody = document.createElement('tbody');
    tbody.appendChild(prevTr);
    tbody.appendChild(currentTr);

    const event = new KeyboardEvent('keydown', { key: 'ArrowUp' });
    spyOn(event, 'preventDefault');
    Object.defineProperty(event, 'target', { value: currentTr });

    component.onRowKeyDown(event, socio);

    expect(event.preventDefault).toHaveBeenCalled();
    expect(prevTr.focus).toHaveBeenCalled();
  });

  it('debería alternar entre pestaña general y alertas disciplinarias con cabecera teal', () => {
    const todos = [
      { ...sociosMock[0], id: '1', apellido: 'Gómez', saldo: 5.0 },
      { ...sociosMock[0], id: '2', apellido: 'Pérez', saldo: -8.0 },
      { ...sociosMock[0], id: '3', apellido: 'López', saldo: -10.5 }
    ];
    const enAlerta = [todos[1], todos[2]];

    rankingServiceSpy.obtenerRanking.and.callFake((params?: any) =>
      of(mockPaginated(params?.solo_alertas ? enAlerta : todos))
    );
    component.ngOnInit();
    fixture.detectChanges();

    expect(component.tabActiva).toBe('general');
    expect(component.cantidadSociosEnAlerta).toBe(2);
    expect(component.socios.length).toBe(3);

    const cabeceraTeal = fixture.nativeElement.querySelector('.card-header-tabs-teal');
    expect(cabeceraTeal).toBeTruthy();
    expect(fixture.nativeElement.querySelector('.nav-tabs')).toBeNull();

    rankingServiceSpy.obtenerRanking.and.returnValue(of(mockPaginated(enAlerta)));
    component.setTab('alertas');
    fixture.detectChanges();

    expect(component.tabActiva).toBe('alertas');
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ solo_alertas: true, page: 1 })
    );
    expect(component.socios.length).toBe(2);
    expect(component.socios.every((s) => s.saldo <= -7)).toBeTrue();

    rankingServiceSpy.obtenerRanking.and.callFake((params?: any) =>
      of(mockPaginated(params?.solo_alertas ? enAlerta : todos))
    );
    component.setTab('general');
    fixture.detectChanges();
    expect(rankingServiceSpy.obtenerRanking).toHaveBeenCalledWith(
      jasmine.objectContaining({ solo_alertas: undefined, page: 1 })
    );
    expect(component.socios.length).toBe(3);
  });

  it('SCRUM-119: debería utilizar ChangeDetectionStrategy.OnPush', () => {
    // Inspeccionar la metadata del componente
    const cdStrategy = (RankingSociosComponent as any).ɵcmp?.onPush;
    expect(cdStrategy).toBeTrue();
  });

  it('SCRUM-119: trackBySocioId retorna el identificador unívoco de cada socio', () => {
    const s = sociosMock[0];
    expect(component.trackBySocioId(0, s)).toBe('1');
  });

  it('SCRUM-119: ngOnDestroy emite y completa destroy$ evitando memory leaks', () => {
    const destroySpy = spyOn((component as any).destroy$, 'next').and.callThrough();
    const completeSpy = spyOn((component as any).destroy$, 'complete').and.callThrough();

    component.ngOnDestroy();

    expect(destroySpy).toHaveBeenCalled();
    expect(completeSpy).toHaveBeenCalled();
  });

  it('SCRUM-119: sociosOrdenados y sociosPaginados reutilizan caché sin recalcular en accesos sucesivos', () => {
    fixture.detectChanges();
    const primeraInstanciaOrdenados = component.sociosOrdenados;
    const segundaInstanciaOrdenados = component.sociosOrdenados;
    expect(primeraInstanciaOrdenados).toBe(segundaInstanciaOrdenados);

    const primeraInstanciaPaginados = component.sociosPaginados;
    const segundaInstanciaPaginados = component.sociosPaginados;
    expect(primeraInstanciaPaginados).toBe(segundaInstanciaPaginados);
  });

  describe('umbrales configurados en el panel de administración', () => {
    const socios = () => [
      { ...sociosMock[0], id: '1', apellido: 'Uno', saldo: -1 },
      { ...sociosMock[0], id: '2', apellido: 'Dos', saldo: -3 },
      { ...sociosMock[0], id: '3', apellido: 'Tres', saldo: -8 },
      { ...sociosMock[0], id: '4', apellido: 'Cuatro', saldo: -12 }
    ];

    it('con la alerta preventiva inactiva sólo resalta el umbral crítico', () => {
      umbralesVigentes = { critico: -10, preventivo: -2, preventivoActivo: false };
      rankingServiceSpy.obtenerRanking.and.callFake((params?: any) => {
        const list = socios();
        return of(mockPaginated(params?.solo_alertas ? list.filter((s) => s.saldo <= umbralesVigentes.critico) : list));
      });
      fixture.detectChanges();

      expect(component.getRowClass(component.socios[2])).toBe('');
      expect(component.getRowClass(component.socios[3])).toBe('row-cese');
      expect(component.cantidadSociosEnAlerta).toBe(1);
      expect(component.umbralAlertaTexto).toBe('-10');
    });

    it('con la alerta preventiva activa en -2 resalta y cuenta desde ese saldo', () => {
      umbralesVigentes = { critico: -10, preventivo: -2, preventivoActivo: true };
      rankingServiceSpy.obtenerRanking.and.callFake((params?: any) => {
        const list = socios();
        return of(mockPaginated(params?.solo_alertas ? list.filter((s) => s.saldo <= umbralesVigentes.preventivo) : list));
      });
      fixture.detectChanges();

      expect(component.getRowClass(component.socios[0])).toBe('');
      expect(component.getRowClass(component.socios[1])).toBe('row-alerta');
      expect(component.getEstadoDescripcion(component.socios[1])).toBe('Alerta Preventiva');
      expect(component.cantidadSociosEnAlerta).toBe(3);
      const badge = (fixture.nativeElement as HTMLElement).querySelector('.badge-pill') as HTMLElement;
      expect(badge.getAttribute('title')).toContain('-2 pts');
    });

    it('acepta umbrales decimales y los muestra con coma', () => {
      umbralesVigentes = { critico: -10, preventivo: -8.5, preventivoActivo: true };
      rankingServiceSpy.obtenerRanking.and.callFake((params?: any) => {
        const list = socios();
        return of(mockPaginated(params?.solo_alertas ? list.filter((s) => s.saldo <= umbralesVigentes.preventivo) : list));
      });
      fixture.detectChanges();
      expect(component.umbralAlertaTexto).toBe('-8,5');
      expect(component.getRowClass(component.socios[2])).toBe('');
    });
  });

  describe('mejoras de conteo global de alertas, filtros completos y accesibilidad', () => {
    it('consulta el total global de alertas en ngOnInit y sincroniza al filtrar soloAlertas sin otros filtros', () => {
      rankingServiceSpy.obtenerRanking.and.callFake((params?: any) => {
        if (params?.solo_alertas && params?.page_size === 1) {
          return of({
            count: 27,
            total_pages: 27,
            current_page: 1,
            page_size: 1,
            next: null,
            previous: null,
            results: [sociosMock[1]],
          });
        }
        return of(mockPaginated(sociosMock));
      });

      fixture.detectChanges();

      expect(component.totalEnAlertas).toBe(27);
      expect(component.cantidadSociosEnAlerta).toBe(27);

      rankingServiceSpy.obtenerRanking.and.returnValue(
        of({
          count: 19,
          total_pages: 2,
          current_page: 1,
          page_size: 10,
          next: null,
          previous: null,
          results: [sociosMock[1]],
        })
      );
      component.toggleFiltroAlerta();
      expect(component.totalEnAlertas).toBe(19);
      expect(component.cantidadSociosEnAlerta).toBe(19);
    });

    it('carga subcomisiones y grupos completos desde obtenerFiltrosRanking cuando está disponible', () => {
      (rankingServiceSpy as any).obtenerFiltrosRanking = jasmine
        .createSpy('obtenerFiltrosRanking')
        .and.returnValue(
          of({
            subcomisiones: ['Prensa', 'Académica', 'Deportes'],
            grupos: ['G12', 'G2', 'G10'],
          })
        );

      fixture.detectChanges();

      expect(component.subcomisiones).toEqual(['Académica', 'Deportes', 'Prensa']);
      expect(component.grupos).toEqual(['G2', 'G10', 'G12']);
    });

    it('renderiza región accesible, caption e input de búsqueda type="search"', () => {
      fixture.detectChanges();
      const region = fixture.nativeElement.querySelector('.table-responsive') as HTMLElement;
      const caption = fixture.nativeElement.querySelector('table caption.sr-only') as HTMLElement;
      const searchInput = fixture.nativeElement.querySelector('.filtro-busqueda input') as HTMLInputElement;

      expect(region.getAttribute('tabindex')).toBe('0');
      expect(region.getAttribute('role')).toBe('region');
      expect(region.getAttribute('aria-label')).toBe('Ranking de socios');
      expect(caption).toBeTruthy();
      expect(caption.textContent?.trim()).toBe('Ranking de socios');
      expect(searchInput.type).toBe('search');
    });
  });
});
