import { CommonModule } from '@angular/common';
import { ComponentFixture, discardPeriodicTasks, fakeAsync, flush, TestBed, tick } from '@angular/core/testing';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, Subject, throwError } from 'rxjs';
import { EventosPaginadosResponse, EventoInstitucional } from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { SpanishPaginatorIntl } from '../../../shared/spanish-paginator-intl';
import { EventoEstadoBadgeComponent } from '../shared/evento-estado-badge/evento-estado-badge.component';
import { EventosListadoComponent } from './eventos-listado.component';

describe('EventosListadoComponent', () => {
  let fixture: ComponentFixture<EventosListadoComponent>;
  let component: EventosListadoComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;

  const mockEventos: EventoInstitucional[] = [
    {
      id: 1,
      titulo: 'Reunión Creada G58',
      categoria: 'REUNION',
      tipo: 'DE_GRUPO',
      tipo_display: 'Reunión de Grupo',
      modalidad: 'PRESENCIAL_SEDE',
      lugar: 'Sede Central',
      fecha_programada: '2026-12-01T19:00:00Z',
      fecha_fin: null,
      estado: 'CREADO',
      estado_display: 'Creado',
      modo_convocatoria: 'GRUPO',
      total_convocados: 12,
    },
    {
      id: 2,
      titulo: 'Asamblea Abierta',
      categoria: 'REUNION',
      tipo: 'ASAMBLEA_ORDINARIA',
      tipo_display: 'Asamblea General Ordinaria',
      modalidad: 'VIRTUAL',
      ubicacion: 'https://meet.google.com/aveit',
      fecha_programada: '2026-11-23T18:00:00Z',
      fecha_fin: null,
      estado: 'ABIERTO',
      estado_display: 'Falta hora de fin',
      modo_convocatoria: 'ESTADO_SOCIAL',
      total_convocados: 45,
    },
    {
      id: 3,
      titulo: 'Actividad Finalizada',
      categoria: 'ACTIVIDAD',
      tipo: 'MANTENIMIENTO_GENERAL',
      tipo_display: 'Mantenimiento General',
      modalidad: 'PRESENCIAL_EXTERNA',
      lugar: 'Predio Deportivo',
      fecha_programada: '2026-11-10T09:00:00Z',
      fecha_fin: '2026-11-10T12:00:00Z',
      estado: 'FINALIZADO',
      estado_display: 'Finalizado',
      modo_convocatoria: 'PERSONALIZADA',
      total_convocados: 8,
    },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['getEventos']);
    eventoServiceSpy.getEventos.and.returnValue(
      of({
        count: 3,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: mockEventos,
        pendientes_hora_fin: 1,
      })
    );

    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        FormsModule,
        ReactiveFormsModule,
        MatFormFieldModule,
        MatInputModule,
        MatSelectModule,
        MatPaginatorModule,
        NoopAnimationsModule,
      ],
      declarations: [EventosListadoComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EventosListadoComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('renderiza las 8 columnas, alerta de pendientes_hora_fin y acciones estrictas por estado', () => {
    const root: HTMLElement = fixture.nativeElement;
    const headers = Array.from(root.querySelectorAll('th')).map((th) => th.textContent?.trim());
    expect(headers).toEqual(['Evento', 'Tipo', 'Fecha', 'Horario', 'Lugar', 'Convocados', 'Estado', 'Acciones']);

    const alert = root.querySelector('.aveit-alert-pendientes');
    expect(alert?.textContent).toContain('1');
    expect(alert?.textContent).toContain('hora real de fin');

    const rows = Array.from(root.querySelectorAll('tbody tr'));
    expect(rows.length).toBe(3);

    // Fila 1: CREADO -> Ver detalle, Notificar, Anular (no Cargar hora de fin)
    expect(rows[0].textContent).toContain('Ver detalle');
    expect(rows[0].textContent).toContain('Notificar');
    expect(rows[0].textContent).toContain('Anular');
    expect(rows[0].textContent).not.toContain('Cargar hora de fin');

    // Fila 2: ABIERTO -> Ver detalle, Cargar hora de fin (no Notificar ni Anular)
    expect(rows[1].textContent).toContain('Falta hora de fin');
    expect(rows[1].textContent).toContain('Cargar hora de fin');
    expect(rows[1].textContent).not.toContain('Notificar');
    expect(rows[1].textContent).not.toContain('Anular');

    // Fila 3: FINALIZADO -> solo Ver detalle
    expect(rows[2].textContent).toContain('Ver detalle');
    expect(rows[2].textContent).not.toContain('Notificar');
    expect(rows[2].textContent).not.toContain('Cargar hora de fin');
    expect(rows[2].textContent).not.toContain('Anular');
  });

  it('limita la barra de búsqueda de eventos a 100 caracteres', () => {
    const input = (fixture.nativeElement as HTMLElement).querySelector('input[type="search"]') as HTMLInputElement;
    expect(input.getAttribute('maxlength')).toBe('100');
  });

  it('filtra por búsqueda y estado consultando al servidor sin usar mocks', fakeAsync(() => {
    component.searchControl.setValue('Asamblea');
    tick(350);
    expect(eventoServiceSpy.getEventos).toHaveBeenCalledWith(
      jasmine.objectContaining({ search: 'Asamblea', page: 1 })
    );

    component.filtrarPendientesHoraFin();
    expect(eventoServiceSpy.getEventos).toHaveBeenCalledWith(
      jasmine.objectContaining({ estado: 'ABIERTO', page: 1 })
    );
    flush();
    discardPeriodicTasks();
  }));

  it('muestra error con Reintentar sin cargar mocks cuando falla el servidor, y estado vacío cuando no hay resultados', () => {
    eventoServiceSpy.getEventos.and.returnValue(throwError(() => new Error('500')));
    component.cargarEventos();
    fixture.detectChanges();

    const root: HTMLElement = fixture.nativeElement;
    expect(component.eventos.length).toBe(0);
    expect(root.querySelector('.aveit-estado-panel--error')?.textContent).toContain('Reintentar');

    eventoServiceSpy.getEventos.and.returnValue(
      of({
        count: 0,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: [],
        pendientes_hora_fin: 0,
      })
    );
    component.cargarEventos();
    fixture.detectChanges();
    expect(root.textContent).toContain('No hay eventos ni reuniones que coincidan');
  });

  it('m-24: switchMap cancela la respuesta lenta previa si llega una recarga más reciente', () => {
    const first$ = new Subject<EventosPaginadosResponse>();
    const second$ = new Subject<EventosPaginadosResponse>();
    eventoServiceSpy.getEventos.and.returnValues(first$.asObservable(), second$.asObservable());

    component.cargarEventos();
    expect(component.cargando).toBeTrue();

    component.estadoFiltro = 'ABIERTO';
    component.onFiltroCambio();
    expect(component.cargando).toBeTrue();

    second$.next({
      count: 1,
      total_pages: 1,
      current_page: 1,
      page_size: 20,
      next: null,
      previous: null,
      results: [mockEventos[1]],
      pendientes_hora_fin: 1,
    });
    second$.complete();
    expect(component.cargando).toBeFalse();
    expect(component.eventos.map((e) => e.id)).toEqual([2]);

    // La primera respuesta atrasada no debe pisar la segunda
    first$.next({
      count: 1,
      total_pages: 1,
      current_page: 1,
      page_size: 20,
      next: null,
      previous: null,
      results: [mockEventos[0]],
      pendientes_hora_fin: 0,
    });
    first$.complete();
    expect(component.eventos.map((e) => e.id)).toEqual([2]);
  });

  it('S19: el horario del listado se muestra en hora argentina', () => {
    const ev = {
      fecha_programada: '2026-12-05T01:30:00Z',
      fecha_fin: '2026-12-05T03:00:00Z',
    } as never;
    expect(component.formatearHorario(ev)).toBe('22:30 a 00:00');
  });

  describe('revisión visual por roles (02/12)', () => {
    it('R4: no repite el título del navbar ni agrega una leyenda; el encabezado queda solo para lectores de pantalla', () => {
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const titulo = root.querySelector('#eventos-listado-title') as HTMLElement;
      expect(titulo).not.toBeNull();
      expect(titulo.classList).toContain('sr-only');
      expect(root.querySelector('.aveit-listado-subtitle')).toBeNull();
      expect(root.textContent).not.toContain('Administración integral de convocatorias');
      expect(root.querySelector('.btn-nuevo-evento')).not.toBeNull();
    });

    it('R16: las acciones de una fila quedan alineadas y con el mismo ancho', () => {
      fixture.detectChanges();
      document.body.appendChild(fixture.nativeElement);
      try {
        const fila = (fixture.nativeElement as HTMLElement).querySelector('tbody tr') as HTMLElement;
        const botones = Array.from(fila.querySelectorAll<HTMLElement>('.aveit-acciones-group .btn-accion'));
        expect(botones.length).toBe(3);
        const cajas = botones.map((b) => b.getBoundingClientRect());
        expect(new Set(cajas.map((c) => Math.round(c.left))).size).toBe(1);
        expect(new Set(cajas.map((c) => Math.round(c.width))).size).toBe(1);
      } finally {
        (fixture.nativeElement as HTMLElement).remove();
      }
    });

    function montarConAncho(ancho: number): HTMLElement {
      const root = fixture.nativeElement as HTMLElement;
      root.style.display = 'block';
      root.style.width = `${ancho}px`;
      document.body.appendChild(root);
      fixture.detectChanges();
      return root;
    }

    it('N1: «Nuevo evento» va en la misma fila que la búsqueda y los filtros, sin una fila vacía arriba', () => {
      const root = montarConAncho(1044);
      try {
        const boton = root.querySelector('.aveit-filtros-bar .btn-nuevo-evento') as HTMLElement;
        expect(boton).withContext('botón dentro de la barra de filtros').not.toBeNull();
        const caja = root.querySelector('.aveit-filtro-search .mat-form-field-flex') as HTMLElement;
        const [b, c] = [boton.getBoundingClientRect(), caja.getBoundingClientRect()];
        expect(Math.abs(b.top + b.height / 2 - (c.top + c.height / 2))).toBeLessThanOrEqual(2);
      } finally {
        root.remove();
      }
    });

    it('N2: a 1366 px con el menú lateral (1044 px útiles) la tabla entra completa, sin barra horizontal', () => {
      component.eventos = component.eventos.map((ev) => ({
        ...ev,
        titulo: 'Reunión Extraordinaria de Coordinación Técnica de Cómputos',
        tipo_display: 'Reunión de Subcomisión',
        lugar: 'Sede Central AVEIT - Aula Magna del edificio central',
      }));
      const root = montarConAncho(1044);
      try {
        const scroll = root.querySelector('.aveit-tabla-scroll') as HTMLElement;
        expect(scroll.scrollWidth).toBeLessThanOrEqual(scroll.clientWidth);
      } finally {
        root.remove();
      }
    });
  });
});
