import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import { AsistenciaEvento, EventoInstitucional } from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService } from '../../../services/notification.service';
import { EventoEstadoBadgeComponent } from '../shared/evento-estado-badge/evento-estado-badge.component';
import { EventoPlanillaComponent } from './evento-planilla.component';

describe('EventoPlanillaComponent', () => {
  let fixture: ComponentFixture<EventoPlanillaComponent>;
  let component: EventoPlanillaComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationsSpy: jasmine.SpyObj<NotificationService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;

  const eventoEditable: EventoInstitucional = {
    id: 10,
    titulo: 'Reunión G58',
    categoria: 'REUNION',
    tipo: 'DE_GRUPO',
    modalidad: 'PRESENCIAL_SEDE',
    fecha_programada: '2026-11-20T18:00:00Z',
    fecha_fin: '2026-11-20T20:00:00Z',
    estado: 'EN_CURSO',
    modo_convocatoria: 'GRUPO',
    puede_tomar_asistencia: true,
  };

  const mockAsistencias: AsistenciaEvento[] = [
    {
      socio_id: 1,
      socio_nombre: 'Ana Perez',
      socio_numero_socio: 1001,
      estado_asistencia: 'TARDE_LEVE',
      metodo_captura: 'BIOMETRICO',
      hora_registro: '2026-11-20T18:22:00Z',
      hora_salida: '2026-11-20T20:00:00Z',
      motivo: '',
      motivo_reservado: false,
    },
    {
      socio_id: 2,
      socio_nombre: 'Bruno Lopez',
      socio_numero_socio: 1002,
      estado_asistencia: 'SIN_REGISTRO',
      metodo_captura: 'MANUAL',
      motivo: '',
      motivo_reservado: false,
    },
    {
      socio_id: 3,
      socio_nombre: 'Carla Gomez',
      socio_numero_socio: 1003,
      estado_asistencia: 'AUSENTE',
      metodo_captura: 'MANUAL',
      motivo: 'Reservado',
      motivo_reservado: true,
    },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['registrarAsistenciasBulk', 'getAsistencias']);
    notificationsSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'info', 'warning']);
    dialogSpy = jasmine.createSpyObj('MatDialog', ['open']);

    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        FormsModule,
        MatFormFieldModule,
        MatInputModule,
        MatSelectModule,
        NoopAnimationsModule,
      ],
      declarations: [EventoPlanillaComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationsSpy },
        { provide: MatDialog, useValue: dialogSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EventoPlanillaComponent);
    component = fixture.componentInstance;
    component.evento = eventoEditable;
    component.asistencias = mockAsistencias;
    fixture.detectChanges();
  });

  it('oculta AUSENTE para filas BIOMETRICO, permite JUSTIFICADO y muestra Reservado cuando motivo_reservado=true', () => {
    const filaBio = component.filas.find((f) => f.socio_id === 1)!;
    const optsBio = component.estadosDisponiblesPara(filaBio).map((o) => o.value);
    expect(optsBio).not.toContain('AUSENTE');
    expect(optsBio).toContain('JUSTIFICADO');

    const rootText = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(rootText).toContain('Lector');
    expect(rootText).toContain('Manual');
    expect(rootText).toContain('Reservado');
  });

  it('limita la búsqueda de convocados a 100 caracteres', () => {
    const input = fixture.nativeElement.querySelector('input[name="planillaSearch"]') as HTMLInputElement;
    expect(input.getAttribute('maxlength')).toBe('100');
  });

  it('pasa a solo lectura si puede_tomar_asistencia es false (RF-46)', () => {
    component.evento = { ...eventoEditable, puede_tomar_asistencia: false };
    fixture.detectChanges();
    expect(component.soloLectura).toBeTrue();
    expect(fixture.nativeElement.querySelector('.btn-guardar-planilla')).toBeNull();
  });

  it('conserva cambio y avisa por NotificationService si deja de cumplir el filtro activo (RF-54)', () => {
    component.filtroEstado = 'SIN_REGISTRO';
    const filaSinReg = component.filas.find((f) => f.socio_id === 2)!;
    component.onEstadoCambio(filaSinReg, 'PRESENTE');
    expect(filaSinReg.estado_asistencia).toBe('PRESENTE');
    expect(notificationsSpy.info).toHaveBeenCalled();
    expect(component.cambiosSinGuardar).toBe(1);
  });

  it('al fallar guardado informa error sin éxito falso ni perder cambios; y confirmarSalida abre three-way dialog (RF-52, RF-53)', (done) => {
    const filaBio = component.filas.find((f) => f.socio_id === 1)!;
    component.onEstadoCambio(filaBio, 'JUSTIFICADO');
    component.onMotivoCambio(filaBio, 'Certificado presentado');
    expect(component.cambiosSinGuardar).toBe(1);

    eventoServiceSpy.registrarAsistenciasBulk.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'Error de red' } }))
    );
    component.guardarCambios();
    expect(notificationsSpy.error).toHaveBeenCalledWith('Error de red');
    expect(notificationsSpy.success).not.toHaveBeenCalled();
    expect(component.cambiosSinGuardar).toBe(1);

    dialogSpy.open.and.returnValue({ afterClosed: () => of('discard') } as never);
    component.confirmarSalida().subscribe((allowed) => {
      expect(allowed).toBeTrue();
      expect(component.cambiosSinGuardar).toBe(0);
      done();
    });
  });

  it('normaliza alias legacy de estado_asistencia al inicializar filas para que mat-select no quede vacío', () => {
    component.asistencias = [
      { socio_id: 10, socio_nombre: 'Ana', socio_numero_socio: 10, estado_asistencia: 'TARDANZA_LEVE', metodo_captura: 'MANUAL', motivo: '' },
      { socio_id: 11, socio_nombre: 'Beto', socio_numero_socio: 11, estado_asistencia: 'TARDANZA_GRAVE', metodo_captura: 'MANUAL', motivo: '' },
      { socio_id: 12, socio_nombre: 'Ciro', socio_numero_socio: 12, estado_asistencia: 'RETIRO_ANTICIPADO', metodo_captura: 'MANUAL', motivo: '' },
      { socio_id: 13, socio_nombre: 'Dani', socio_numero_socio: 13, estado_asistencia: 'AUSENTE_INJUSTIFICADO', metodo_captura: 'MANUAL', motivo: '' },
    ];
    fixture.detectChanges();

    expect(component.filas.map((f) => f.estado_asistencia)).toEqual([
      'TARDE_LEVE',
      'TARDE_GRAVE',
      'RETIRO_ANTICIPADO_LEVE',
      'AUSENTE',
    ]);
    expect(component.cambiosSinGuardar).toBe(0);
  });

  it('m-09 y m-13: deshabilita el motivo en filas SIN_REGISTRO y nunca muestra Socio #id si falta nombre', async () => {
    component.asistencias = [
      {
        socio_id: 99,
        socio_nombre: '',
        socio_numero_socio: 1099,
        estado_asistencia: 'SIN_REGISTRO',
        metodo_captura: 'MANUAL',
        motivo: '',
        motivo_reservado: false,
      },
    ];
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const motivoInput = fixture.nativeElement.querySelector('input[name="motivo_99"]') as HTMLInputElement;
    expect(motivoInput).not.toBeNull();
    expect(motivoInput.disabled).toBeTrue();

    const filaSinReg = component.filas[0];
    component.onMotivoCambio(filaSinReg, 'Texto que no se envía');
    expect(component.cambiosSinGuardar).toBe(0);

    const rootText = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(rootText).not.toContain('Socio #99');
  });

  it('M15: asigna aria-label individual por socio en select de estado e input de motivo', () => {
    const selectAna = fixture.nativeElement.querySelector('tbody mat-select') as HTMLElement | null;
    const motivoAna = fixture.nativeElement.querySelector('input[name="motivo_1"]') as HTMLInputElement;
    expect(selectAna?.getAttribute('aria-label')).toContain('Ana Perez');
    expect(motivoAna?.getAttribute('aria-label')).toContain('Ana Perez');
  });

  it('A-15: muestra un dato por columna, con Grupo y el nombre como «Apellido, Nombre» (SCRUM-138)', () => {
    component.asistencias = [
      {
        ...mockAsistencias[0],
        socio_apellido: 'Perez',
        socio_nombre_pila: 'Ana',
        socio_grupo: 'G58',
      },
      { ...mockAsistencias[1], socio_grupo: null },
    ];
    fixture.detectChanges();

    const root = fixture.nativeElement as HTMLElement;
    const encabezados = Array.from(root.querySelectorAll('thead th')).map(th => th.textContent?.trim());
    expect(encabezados).toEqual([
      'Número de Socio', 'Apellido y Nombre', 'Grupo', 'Registro', 'Llegada', 'Salida',
      'Estado de asistencia', 'Motivo',
    ]);

    const celda = (fila: number, etiqueta: string): string =>
      (root.querySelectorAll('tbody tr')[fila].querySelector(`td[data-label="${etiqueta}"]`)?.textContent || '').trim();
    expect(celda(0, 'Apellido y Nombre')).toBe('Perez, Ana');
    expect(celda(0, 'Grupo')).toBe('G58');
    expect(celda(0, 'Registro')).toBe('Lector');
    expect(celda(0, 'Llegada')).toBe('15:22');
    expect(celda(0, 'Salida')).toBe('17:00');
    expect(celda(1, 'Apellido y Nombre')).toBe('Bruno Lopez');
    expect(celda(1, 'Grupo')).toBe('—');
    expect(celda(1, 'Registro')).toBe('Manual');
    expect(celda(1, 'Llegada')).toBe('—');
    expect(celda(1, 'Salida')).toBe('—');
  });

  it('S19: la hora de registro se muestra en hora argentina', () => {
    expect(component.formatearHora('2026-12-05T01:30:00Z')).toBe('22:30');
  });

  describe('revisión visual por roles (02/12)', () => {
    function nota(evento: Partial<EventoInstitucional>): string | undefined {
      component.evento = { ...eventoEditable, ...evento };
      fixture.detectChanges();
      return (fixture.nativeElement as HTMLElement)
        .querySelector('.aveit-planilla__readonly-note')
        ?.textContent?.trim();
    }

    it('R18: la nota de solo lectura explica el motivo concreto', () => {
      expect(nota({ estado: 'FINALIZADO' })).toBe('El evento está finalizado: la asistencia ya no se puede modificar.');
      expect(nota({ estado: 'ANULADO' })).toBe('El evento fue anulado: no se registra asistencia.');
      expect(nota({ estado: 'CREADO' })).toBe('La asistencia se podrá cargar cuando el evento esté notificado.');
      expect(nota({ estado: 'EN_CURSO', puede_tomar_asistencia: false })).toBe(
        'Solo el responsable del evento o la Comisión Directiva pueden cargar la asistencia.'
      );
      expect(nota({ estado: 'EN_CURSO', puede_tomar_asistencia: true })).toBeUndefined();
      expect((fixture.nativeElement as HTMLElement).textContent).not.toContain('sin permisos de carga o evento cerrado');
    });

    it('R14: la tabla usa el fondo de tarjeta y no el de la página', () => {
      document.body.appendChild(fixture.nativeElement);
      try {
        const probe = document.createElement('div');
        probe.style.backgroundColor = 'var(--color-surface-card)';
        document.body.appendChild(probe);
        const tarjeta = getComputedStyle(probe).backgroundColor;
        probe.remove();
        const wrap = (fixture.nativeElement as HTMLElement).querySelector('.aveit-planilla__table-wrap') as HTMLElement;
        expect(getComputedStyle(wrap).backgroundColor).toBe(tarjeta);
      } finally {
        (fixture.nativeElement as HTMLElement).remove();
      }
    });
  });

  it('N4: la planilla completa (título, nota, filtros y tabla) es una tarjeta como las otras secciones', () => {
    component.evento = { ...eventoEditable, estado: 'FINALIZADO' };
    fixture.detectChanges();
    document.body.appendChild(fixture.nativeElement);
    try {
      const probe = document.createElement('div');
      probe.style.backgroundColor = 'var(--color-surface-card)';
      document.body.appendChild(probe);
      const tarjeta = getComputedStyle(probe).backgroundColor;
      probe.remove();
      const seccion = (fixture.nativeElement as HTMLElement).querySelector('.aveit-planilla') as HTMLElement;
      const estilo = getComputedStyle(seccion);
      expect(estilo.backgroundColor).toBe(tarjeta);
      expect(estilo.borderTopWidth).toBe('1px');
      expect(parseFloat(estilo.paddingTop)).toBeGreaterThan(0);
      const titulo = seccion.querySelector('#planilla-title') as HTMLElement;
      expect(getComputedStyle(titulo).fontSize).toBe('16.8px');
    } finally {
      (fixture.nativeElement as HTMLElement).remove();
    }
  });

  describe('ausente por lector (convocado sin marca en el archivo)', () => {
    const MOTIVO_LECTOR = 'No registró ingreso en el lector.';

    beforeEach(() => {
      component.asistencias = [
        ...mockAsistencias,
        {
          socio_id: 4,
          socio_nombre: 'Lucas Gastiaburu',
          socio_numero_socio: 1004,
          estado_asistencia: 'AUSENTE',
          metodo_captura: 'BIOMETRICO',
          hora_registro: null,
          hora_salida: null,
          motivo: MOTIVO_LECTOR,
          motivo_reservado: false,
        },
      ];
      fixture.detectChanges();
    });

    const filaLucas = () => component.filas.find((f) => f.socio_id === 4)!;

    it('ofrece Ausente a la fila del lector sin marca y lo sigue ocultando a quien fichó', () => {
      expect(component.estadosDisponiblesPara(filaLucas()).map((o) => o.value)).toContain('AUSENTE');
      const filaFichada = component.filas.find((f) => f.socio_id === 1)!;
      expect(component.estadosDisponiblesPara(filaFichada).map((o) => o.value)).not.toContain('AUSENTE');
    });

    it('si el responsable lo corrige, el origen pasa a Manual y pide un motivo propio', () => {
      component.onEstadoCambio(filaLucas(), 'PRESENTE');
      fixture.detectChanges();

      expect(filaLucas().estado_asistencia).toBe('PRESENTE');
      expect(filaLucas().metodo_captura).toBe('MANUAL');
      expect(filaLucas().motivo).toBe('');
      expect(notificationsSpy.warning).not.toHaveBeenCalled();
      expect(component.cambiosSinGuardar).toBe(1);
    });

    it('si vuelve a Ausente, recupera el origen Lector y el motivo del sistema', () => {
      component.onEstadoCambio(filaLucas(), 'PRESENTE');
      component.onEstadoCambio(filaLucas(), 'AUSENTE');

      expect(filaLucas().metodo_captura).toBe('BIOMETRICO');
      expect(filaLucas().motivo).toBe(MOTIVO_LECTOR);
      expect(component.cambiosSinGuardar).toBe(0);
    });

    it('si vuelve a Ausente antes de guardar, descarta el motivo escrito y repone el del sistema', () => {
      component.onEstadoCambio(filaLucas(), 'PRESENTE');
      filaLucas().motivo = 'Llegó a horario y no registró su huella.';
      component.onEstadoCambio(filaLucas(), 'AUSENTE');

      expect(filaLucas().metodo_captura).toBe('BIOMETRICO');
      expect(filaLucas().motivo).toBe(MOTIVO_LECTOR);
      expect(component.cambiosSinGuardar).toBe(0);
    });

    it('no altera el origen ni el motivo de una fila cargada en forma manual', () => {
      const filaManual = component.filas.find((f) => f.socio_id === 3)!;
      component.onEstadoCambio(filaManual, 'PRESENTE');

      expect(filaManual.metodo_captura).toBe('MANUAL');
      expect(filaManual.motivo).toBe('Reservado');
    });

    it('descartar cambios devuelve el origen Lector', (done) => {
      component.onEstadoCambio(filaLucas(), 'PRESENTE');
      dialogSpy.open.and.returnValue({ afterClosed: () => of('discard') } as never);

      component.confirmarSalida().subscribe(() => {
        expect(filaLucas().estado_asistencia).toBe('AUSENTE');
        expect(filaLucas().metodo_captura).toBe('BIOMETRICO');
        expect(filaLucas().motivo).toBe(MOTIVO_LECTOR);
        done();
      });
    });
  });
});
