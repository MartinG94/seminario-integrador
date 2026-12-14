import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { of, Subject, throwError } from 'rxjs';
import { AsistenciaEvento, EventoInstitucional, ReportarAsistenciaResponse } from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService } from '../../../../services/notification.service';
import { ResumenCierreDialogComponent, ResumenCierreDialogData } from './resumen-cierre-dialog.component';

describe('ResumenCierreDialogComponent', () => {
  let fixture: ComponentFixture<ResumenCierreDialogComponent>;
  let component: ResumenCierreDialogComponent;
  let dialogRefSpy: jasmine.SpyObj<MatDialogRef<ResumenCierreDialogComponent, ReportarAsistenciaResponse | null>>;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;

  const eventoCerrable: EventoInstitucional = {
    id: 30,
    titulo: 'Reunión de Grupo G59',
    categoria: 'REUNION',
    tipo: 'DE_GRUPO',
    tipo_display: 'Reunión de Grupo',
    modalidad: 'PRESENCIAL_SEDE',
    fecha_programada: '2026-11-20T18:00:00Z',
    fecha_fin: '2026-11-20T20:00:00Z',
    estado: 'EN_CURSO',
    modo_convocatoria: 'GRUPO',
    es_obligatoria: true,
    puntos_sancion: 1,
  };

  const asistenciasCompletas: AsistenciaEvento[] = [
    { socio_id: 1, socio_nombre: 'Lucas Presente', socio_numero_socio: 1001, estado_asistencia: 'PRESENTE', motivo: 'En horario' },
    { socio_id: 2, socio_nombre: 'Martín Ausente', socio_numero_socio: 1002, estado_asistencia: 'AUSENTE', motivo: 'Sin aviso' },
    { socio_id: 3, socio_nombre: 'Nicolás Leve', socio_numero_socio: 1003, estado_asistencia: 'TARDE_LEVE', motivo: 'Llegó 20m tarde' },
    { socio_id: 4, socio_nombre: 'Ignacio Grave', socio_numero_socio: 1004, estado_asistencia: 'TARDE_GRAVE', motivo: 'Llegó 45m tarde' },
  ];

  function createComponent(data: ResumenCierreDialogData): void {
    component.data = data;
    component.recalcular();
    fixture.detectChanges();
  }

  beforeEach(async () => {
    dialogRefSpy = jasmine.createSpyObj('MatDialogRef', ['close']);
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['registrarAsistenciasBulk']);
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning', 'info']);

    await TestBed.configureTestingModule({
      imports: [CommonModule],
      declarations: [ResumenCierreDialogComponent],
      providers: [
        { provide: MatDialogRef, useValue: dialogRefSpy },
        { provide: MAT_DIALOG_DATA, useValue: { evento: eventoCerrable, asistencias: asistenciasCompletas } },
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(ResumenCierreDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('previsualiza actuaciones y puntos sin mencionar artículos ni bloquear eventos listos (RF-63, RF-64)', () => {
    expect(component.puedeConfirmar).toBeTrue();
    expect(component.totalExpedientes).toBe(2);
    expect(component.totalLlamadosAtencion).toBe(1);
    expect(component.totalConformes).toBe(1);

    const ausente = component.actuacionesPrevistas.find((a) => a.socioId === 2);
    expect(ausente?.tipoActuacion).toBe('EXPEDIENTE');
    expect(ausente?.puntos).toBe(-1);

    const textContent = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(textContent).not.toContain('Art.');
    expect(textContent.toLowerCase()).not.toContain('sancionable');
  });

  it('impide confirmar cierre si falta hora de fin o hay registros/motivos pendientes (RF-61, RF-62)', () => {
    createComponent({
      evento: { ...eventoCerrable, fecha_fin: null },
      asistencias: [
        { socio_id: 1, socio_nombre: 'Socio Sin Reg', estado_asistencia: 'SIN_REGISTRO', motivo: '' },
      ],
    });

    expect(component.faltaHoraFin).toBeTrue();
    expect(component.sinRegistroCount).toBe(1);
    expect(component.sinMotivoCount).toBe(1);
    expect(component.puedeConfirmar).toBeFalse();
  });

  it('muestra sin actuaciones cuando es_obligatoria es false y confirma cerrando solo su MatDialogRef (RF-65)', () => {
    const responseMock: ReportarAsistenciaResponse = {
      mensaje: 'Cierre completado.',
      evento_id: 30,
      estado_evento: 'FINALIZADO',
    };
    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(of(responseMock));

    createComponent({
      evento: { ...eventoCerrable, es_obligatoria: false },
      asistencias: asistenciasCompletas,
    });

    expect(component.totalExpedientes).toBe(0);
    expect(component.totalLlamadosAtencion).toBe(0);

    component.confirmar();

    expect(eventoServiceSpy.registrarAsistenciasBulk).toHaveBeenCalledWith(30, jasmine.objectContaining({ cerrar_evento: true }));
    expect(dialogRefSpy.close).toHaveBeenCalledWith(responseMock);
  });

  it('M12 y m-13: muestra llamado cada tres −1, coma decimal −0,5, Número de Socio y Según configuración si falta puntaje', () => {
    createComponent({
      evento: { ...eventoCerrable, puntos_sancion: null, tipo_display: undefined },
      asistencias: asistenciasCompletas,
    });

    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Llamado de atención (cada tres, −1 punto)');
    expect(text).toContain('−0,5 pts');
    expect(text).toContain('Según configuración');
    expect(text).toContain('Número de Socio');
    expect(text).not.toContain('N° Socio');
    expect(text).not.toContain('-0.5 pts');
    expect(text).not.toContain('DE_GRUPO');
  });

  it('M12: respeta es_sancionable=false, muestra motivo_no_sancionable e informa conteos reales al cerrar', () => {
    createComponent({
      evento: {
        ...eventoCerrable,
        es_obligatoria: true,
        es_sancionable: false,
        motivo_no_sancionable: 'Superó el plazo de 72 horas.',
      },
      asistencias: asistenciasCompletas,
    });

    expect(component.totalExpedientes).toBe(0);
    expect(component.totalLlamadosAtencion).toBe(0);
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('sin actuaciones');
    expect(text).toContain('Superó el plazo de 72 horas.');

    const resSinActuaciones: ReportarAsistenciaResponse = {
      evento_id: 30,
      estado_evento: 'FINALIZADO',
      es_sancionable: false,
      motivo_no_sancionable: 'Superó el plazo de 72 horas.',
      expedientes_generados: 0,
      apercibimientos_generados: 0,
    };
    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(of(resSinActuaciones));
    component.confirmar();

    expect(notificationSpy.success).toHaveBeenCalled();
    const toastArg = notificationSpy.success.calls.mostRecent().args[0];
    expect(toastArg).not.toContain('actuaciones emitidas');
    expect(toastArg.toLowerCase()).toContain('sin actuaciones');
  });

  it('m-10, m-11 y m-15: no envía "Reservado", informa HTTP solo por toast y muestra hora habilitada cuando fin es futuro', () => {
    const futuro = new Date(Date.now() + 2 * 60 * 60 * 1000);
    // S19: la hora habilitada se muestra en hora argentina, sin importar la zona del equipo.
    const esperadoHHMM = futuro.toLocaleTimeString('es-AR', {
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
      timeZone: 'America/Argentina/Buenos_Aires',
    });

    createComponent({
      evento: { ...eventoCerrable, fecha_fin: futuro.toISOString() },
      asistencias: [
        {
          socio_id: 2,
          socio_nombre: '',
          socio_numero_socio: 1002,
          estado_asistencia: 'AUSENTE',
          motivo: 'Reservado',
          motivo_reservado: true,
        },
      ],
    });

    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain(`Podrás cerrarlo desde`);
    expect(text).toContain(esperadoHHMM);
    expect(text).not.toContain('Socio #2');

    // Probar m-10 y m-11 sobre evento ya finalizado en horario
    createComponent({
      evento: eventoCerrable,
      asistencias: [
        {
          socio_id: 2,
          socio_nombre: 'Martín Ausente',
          socio_numero_socio: 1002,
          estado_asistencia: 'AUSENTE',
          motivo: 'Reservado',
          motivo_reservado: true,
        },
      ],
    });

    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'No se pudo cerrar.' } }))
    );
    component.confirmar();
    fixture.detectChanges();

    expect(eventoServiceSpy.registrarAsistenciasBulk).toHaveBeenCalledWith(
      30,
      jasmine.objectContaining({
        asistencias: [
          jasmine.objectContaining({ socio_id: 2, motivo: '' }),
        ],
      })
    );
    expect(notificationSpy.error).toHaveBeenCalledWith('No se pudo cerrar.');
    expect(fixture.nativeElement.querySelector('.aveit-cierre-error')).toBeNull();
  });

  it('M15: el encabezado del diálogo de cierre declara mat-dialog-title', () => {
    const titleEl = fixture.nativeElement.querySelector('h2.aveit-cierre-title');
    expect(titleEl).not.toBeNull();
    expect(titleEl.hasAttribute('mat-dialog-title')).toBeTrue();
  });

  it('F2: no se puede cerrar con Escape ni con el fondo mientras se procesa el cierre', () => {
    const pendiente$ = new Subject<ReportarAsistenciaResponse>();
    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(pendiente$);
    dialogRefSpy.disableClose = false;
    createComponent({ evento: eventoCerrable, asistencias: asistenciasCompletas });

    component.confirmar();
    expect(dialogRefSpy.disableClose).toBeTrue();

    pendiente$.error({ status: 500, error: {} });
    expect(dialogRefSpy.disableClose).toBeFalse();
    expect(dialogRefSpy.close).not.toHaveBeenCalled();
  });

  it('F3: mientras se procesa el cierre no anuncia un bloqueo vacío', () => {
    const pendiente$ = new Subject<ReportarAsistenciaResponse>();
    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(pendiente$);
    createComponent({ evento: eventoCerrable, asistencias: asistenciasCompletas });

    component.confirmar();
    fixture.detectChanges();

    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('.aveit-cierre-banner--danger')).toBeNull();
    expect(component.puedeConfirmar).toBeFalse();
  });
});
