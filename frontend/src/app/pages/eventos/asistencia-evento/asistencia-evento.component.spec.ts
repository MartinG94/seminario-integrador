import { NO_ERRORS_SCHEMA } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, Subject, throwError } from 'rxjs';
import { AsistenciaEvento, EventoInstitucional } from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService } from '../../../services/notification.service';
import { SpanishPaginatorIntl } from '../../../shared/spanish-paginator-intl';
import { EventosListadoComponent } from '../eventos-listado/eventos-listado.component';
import { EventoEstadoBadgeComponent } from '../shared/evento-estado-badge/evento-estado-badge.component';
import { AsistenciaEventoComponent } from './asistencia-evento.component';

describe('AsistenciaEventoComponent (Contenedor)', () => {
  let fixture: ComponentFixture<AsistenciaEventoComponent>;
  let component: AsistenciaEventoComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;

  const eventoBase: EventoInstitucional = {
    id: 1,
    titulo: 'Reunión Ordinaria G58',
    categoria: 'REUNION',
    tipo: 'DE_GRUPO',
    tipo_display: 'Reunión de Grupo',
    modalidad: 'PRESENCIAL_SEDE',
    lugar: 'Sede AVEIT',
    fecha_programada: '2026-11-20T18:00:00Z',
    fecha_fin: null,
    estado: 'CREADO',
    estado_display: 'Creado',
    modo_convocatoria: 'GRUPO',
    total_convocados: 5,
  };

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', [
      'getEventos',
      'getEventoById',
      'getAsistencias',
      'notificarEvento',
      'anularEvento',
      'fijarHoraFin',
    ]);
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning']);
    dialogSpy = jasmine.createSpyObj('MatDialog', ['open']);

    eventoServiceSpy.getEventos.and.returnValue(
      of({
        count: 1,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: [eventoBase],
        pendientes_hora_fin: 0,
      })
    );
    eventoServiceSpy.getEventoById.and.returnValue(of(eventoBase));
    eventoServiceSpy.getAsistencias.and.returnValue(of([]));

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
      declarations: [AsistenciaEventoComponent, EventosListadoComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
        { provide: MatDialog, useValue: dialogSpy },
        { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();

    fixture = TestBed.createComponent(AsistenciaEventoComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('abre siempre en el listado inicial (no en el formulario de alta, RF-3)', () => {
    expect(component.vistaActiva).toBe('listado');
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('app-eventos-listado')).toBeTruthy();
    expect(eventoServiceSpy.getEventos).toHaveBeenCalledTimes(1);
  });

  it('notifica al confirmar el diálogo y avisa si perdió obligatoriedad', () => {
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    eventoServiceSpy.notificarEvento.and.returnValue(
      of({
        detail: 'Evento notificado.',
        enviados: 5,
        perdio_obligatoriedad: true,
        evento: { ...eventoBase, estado: 'NOTIFICADO' },
      })
    );

    component.confirmarNotificar(eventoBase);
    expect(eventoServiceSpy.notificarEvento).toHaveBeenCalledWith(1);
    expect(notificationSpy.success).toHaveBeenCalledWith('Evento notificado.');
    expect(notificationSpy.warning).toHaveBeenCalled();
  });

  it('F12: un segundo «Notificar» mientras el primero está en curso no repite el pedido', () => {
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    const pendiente$ = new Subject<{ detail: string; evento: EventoInstitucional }>();
    eventoServiceSpy.notificarEvento.and.returnValue(pendiente$);

    component.confirmarNotificar(eventoBase);
    component.confirmarNotificar(eventoBase);
    expect(dialogSpy.open).toHaveBeenCalledTimes(1);
    expect(eventoServiceSpy.notificarEvento).toHaveBeenCalledTimes(1);

    pendiente$.next({ detail: 'Evento notificado.', evento: { ...eventoBase, estado: 'NOTIFICADO' } });
    pendiente$.complete();
    expect(notificationSpy.error).not.toHaveBeenCalled();

    // Terminado el envío, se puede volver a intentar (por ejemplo, otro evento o un reintento).
    eventoServiceSpy.notificarEvento.and.returnValue(of({ detail: 'ok', evento: eventoBase }));
    component.confirmarNotificar(eventoBase);
    expect(eventoServiceSpy.notificarEvento).toHaveBeenCalledTimes(2);
  });

  it('anula enviando motivo confirmado por el diálogo', () => {
    dialogSpy.open.and.returnValue({
      afterClosed: () => of({ confirmed: true, motivo: 'Fuerza mayor climática' }),
    } as never);
    eventoServiceSpy.anularEvento.and.returnValue(
      of({ detail: 'Evento anulado.', evento: { ...eventoBase, estado: 'ANULADO' } })
    );

    component.confirmarAnular(eventoBase);
    expect(eventoServiceSpy.anularEvento).toHaveBeenCalledWith(1, 'Fuerza mayor climática');
    expect(notificationSpy.success).toHaveBeenCalledWith('Evento anulado.');
  });

  it('notifica error en el centro de notificaciones si falla el envío de correos al notificar desde el listado', () => {
    const mensajeError =
      'El evento se registró, pero falló el envío del correo de convocatoria (5 pendientes de reintento) por error de autenticación con el servidor de correo.';
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    eventoServiceSpy.notificarEvento.and.returnValue(
      of({
        detail: 'Evento notificado.',
        enviados: 0,
        perdio_obligatoriedad: false,
        notificacion_correo: {
          total: 5,
          enviados: 0,
          pendientes: 5,
          fallidos: 0,
          hubo_error: true,
          nivel: 'error',
          motivo: 'error de autenticación con el servidor de correo',
          mensaje: mensajeError,
        },
        evento: { ...eventoBase, estado: 'NOTIFICADO' },
      })
    );

    component.confirmarNotificar(eventoBase);
    expect(notificationSpy.error).toHaveBeenCalledWith(mensajeError);
    expect(notificationSpy.success).not.toHaveBeenCalled();
  });

  it('notifica error en el centro de notificaciones si falla el envío de correos al anular desde el listado', () => {
    const mensajeError =
      'El evento se anuló, pero falló el envío de los correos de aviso (5 pendientes de reintento) por no se pudo conectar con el servidor de correo.';
    dialogSpy.open.and.returnValue({
      afterClosed: () => of({ confirmed: true, motivo: 'Fuerza mayor climática' }),
    } as never);
    eventoServiceSpy.anularEvento.and.returnValue(
      of({
        detail: 'Evento anulado.',
        notificacion_correo: {
          total: 5,
          enviados: 0,
          pendientes: 5,
          fallidos: 0,
          hubo_error: true,
          nivel: 'error',
          motivo: 'no se pudo conectar con el servidor de correo',
          mensaje: mensajeError,
        },
        evento: { ...eventoBase, estado: 'ANULADO' },
      })
    );

    component.confirmarAnular(eventoBase);
    expect(notificationSpy.error).toHaveBeenCalledWith(mensajeError);
    expect(notificationSpy.success).not.toHaveBeenCalled();
  });

  it('cambia a detalle cargando evento y asistencias y vuelve al listado correctamente', () => {
    component.abrirDetalle(eventoBase);
    fixture.detectChanges();
    expect(component.vistaActiva).toBe('detalle');
    expect(eventoServiceSpy.getEventoById).toHaveBeenCalledWith(1);
    expect(eventoServiceSpy.getAsistencias).toHaveBeenCalledWith(1);
    expect(component.canDeactivate()).toBeTrue();

    component.volverAlListado();
    fixture.detectChanges();
    expect(component.vistaActiva).toBe('listado');
  });

  it('m-11 y M15: abrirModalHoraFin usa MatDialog accesible sin overlay manual y refresca al confirmar', () => {
    dialogSpy.open.and.returnValue({ afterClosed: () => of(true) } as never);
    const antesCalls = eventoServiceSpy.getEventos.calls.count();

    component.abrirModalHoraFin({
      ...eventoBase,
      estado: 'ABIERTO',
      fecha_programada: '2026-11-20T18:00:00Z',
    });
    fixture.detectChanges();

    expect(dialogSpy.open).toHaveBeenCalledWith(
      jasmine.any(Function),
      jasmine.objectContaining({
        panelClass: 'aveit-dialog-panel',
        data: jasmine.objectContaining({ evento: jasmine.objectContaining({ id: 1 }) }),
      })
    );
    expect(fixture.nativeElement.querySelector('.aveit-horafin-overlay')).toBeNull();
    expect(eventoServiceSpy.getEventos.calls.count()).toBeGreaterThan(antesCalls);
  });

  it('m-24: switchMap cancela la carga de detalle previa si se abre otro evento antes de responder', () => {
    const evA: EventoInstitucional = { ...eventoBase, id: 101, titulo: 'Evento A lento' };
    const evB: EventoInstitucional = { ...eventoBase, id: 102, titulo: 'Evento B reciente' };
    const detA$ = new Subject<EventoInstitucional>();
    const asistA$ = new Subject<AsistenciaEvento[]>();
    const detB$ = new Subject<EventoInstitucional>();
    const asistB$ = new Subject<AsistenciaEvento[]>();

    eventoServiceSpy.getEventoById.and.returnValues(detA$.asObservable(), detB$.asObservable());
    eventoServiceSpy.getAsistencias.and.returnValues(asistA$.asObservable(), asistB$.asObservable());

    component.abrirDetalle(evA);
    expect(component.cargandoDetalle).toBeTrue();

    component.abrirDetalle(evB);
    expect(component.cargandoDetalle).toBeTrue();

    detB$.next({ ...evB, titulo: 'Evento B detalle cargado' });
    detB$.complete();
    asistB$.next([{ socio_id: 2, socio_nombre: 'Socio B', estado_asistencia: 'PRESENTE', motivo: 'OK' }]);
    asistB$.complete();

    expect(component.cargandoDetalle).toBeFalse();
    expect(component.eventoSeleccionado?.id).toBe(102);
    expect(component.asistenciasSeleccionadas.map((a) => a.socio_id)).toEqual([2]);

    // La respuesta atrasada de A no debe sobrescribir B
    detA$.next({ ...evA, titulo: 'Evento A detalle atrasado' });
    detA$.complete();
    asistA$.next([{ socio_id: 1, socio_nombre: 'Socio A', estado_asistencia: 'AUSENTE', motivo: 'Viejo' }]);
    asistA$.complete();

    expect(component.eventoSeleccionado?.id).toBe(102);
    expect(component.asistenciasSeleccionadas.map((a) => a.socio_id)).toEqual([2]);
  });

  it('R2: en modo oscuro los campos de búsqueda y filtros usan los colores de texto del tema', () => {
    document.body.classList.add('dark-edition');
    document.body.appendChild(fixture.nativeElement);
    try {
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const token = (nombre: string): string => {
        const probe = document.createElement('span');
        probe.style.color = `var(${nombre})`;
        document.body.appendChild(probe);
        const valor = getComputedStyle(probe).color;
        probe.remove();
        return valor;
      };
      const primario = token('--color-text-primary');
      const secundario = token('--color-text-secondary');
      const color = (selector: string): string => {
        const el = root.querySelector(selector) as HTMLElement;
        expect(el).withContext(selector).not.toBeNull();
        return getComputedStyle(el).color;
      };

      expect(color('.aveit-filtros-bar input.mat-input-element')).toBe(primario);
      expect(color('.aveit-filtros-bar .mat-form-field-label')).toBe(secundario);
      expect(color('.aveit-filtros-bar .mat-select-value')).toBe(primario);
      expect(color('.aveit-filtros-bar .mat-form-field-outline')).toBe(secundario);
    } finally {
      document.body.classList.remove('dark-edition');
      (fixture.nativeElement as HTMLElement).remove();
    }
  });

  describe('N3: modo oscuro del paginador y de los desplegables', () => {
    function token(nombre: string, prop: 'color' | 'backgroundColor'): string {
      const probe = document.createElement('span');
      probe.style[prop] = `var(${nombre})`;
      document.body.appendChild(probe);
      const valor = getComputedStyle(probe)[prop];
      probe.remove();
      return valor;
    }

    it('el paginador y el panel de un desplegable usan la superficie oscura, y la clase del módulo se quita al salir', () => {
      document.body.classList.add('dark-edition');
      document.body.appendChild(fixture.nativeElement);
      try {
        fixture.detectChanges();
        const root = fixture.nativeElement as HTMLElement;
        const tarjeta = token('--color-surface-card', 'backgroundColor');
        const paginador = root.querySelector('.mat-paginator') as HTMLElement;
        expect(getComputedStyle(paginador).backgroundColor).toBe(tarjeta);
        expect(getComputedStyle(paginador).color).toBe(token('--color-text-secondary', 'color'));

        (root.querySelector('mat-select[name="estadoFiltro"] .mat-select-trigger') as HTMLElement).click();
        fixture.detectChanges();
        const panel = document.querySelector('.cdk-overlay-container .mat-select-panel') as HTMLElement;
        expect(panel).not.toBeNull();
        expect(getComputedStyle(panel).backgroundColor).toBe(
          token('--color-surface-elevated', 'backgroundColor')
        );
        const opcion = panel.querySelector('mat-option:not(.mat-selected)') as HTMLElement;
        expect(getComputedStyle(opcion).color).toBe(token('--color-text-primary', 'color'));
      } finally {
        document.body.classList.remove('dark-edition');
        (fixture.nativeElement as HTMLElement).remove();
      }
      fixture.destroy();
      expect(document.querySelector('.cdk-overlay-container')?.classList.contains('aveit-eventos-overlay')).toBeFalse();
    });
  });
});
