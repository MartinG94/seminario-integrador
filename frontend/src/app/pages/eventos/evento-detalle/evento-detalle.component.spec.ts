import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { By } from '@angular/platform-browser';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import { AsistenciaEvento, EstadoEvento, EventoInstitucional } from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService } from '../../../services/notification.service';
import { EventoPlanillaComponent } from '../evento-planilla/evento-planilla.component';
import { EventoEstadoBadgeComponent } from '../shared/evento-estado-badge/evento-estado-badge.component';
import { EventoDetalleComponent } from './evento-detalle.component';

describe('EventoDetalleComponent', () => {
  let fixture: ComponentFixture<EventoDetalleComponent>;
  let component: EventoDetalleComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;

  const eventoBorrador: EventoInstitucional = {
    id: 14,
    titulo: 'Reunión de Grupo G60',
    categoria: 'REUNION',
    categoria_display: 'Reunión',
    tipo: 'DE_GRUPO',
    tipo_display: 'Reunión de Grupo',
    modalidad: 'PRESENCIAL_SEDE',
    modalidad_display: 'Presencial en sede',
    ubicacion: 'Sede AVEIT',
    fecha_programada: '2026-11-28T19:00:00Z',
    fecha_fin: null,
    estado: 'CREADO',
    estado_display: 'Creado',
    modo_convocatoria: 'GRUPO',
    modo_convocatoria_display: 'Por grupo',
    es_obligatoria: true,
    puede_tomar_asistencia: false,
    total_convocados: 2,
    total_sin_registro: 2,
  };

  const nominaInicial: AsistenciaEvento[] = [
    { socio_id: 101, socio_nombre: 'Juan Pérez', socio_numero_socio: 1200, estado_asistencia: 'SIN_REGISTRO', motivo: '' },
    { socio_id: 102, socio_nombre: 'Lucía Gómez', socio_numero_socio: 1201, estado_asistencia: 'SIN_REGISTRO', motivo: '' },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', [
      'getEventoById',
      'notificarEvento',
      'anularEvento',
      'actualizarConvocados',
      'fijarHoraFin',
      'registrarAsistenciasBulk',
    ]);
    eventoServiceSpy.getEventoById.and.returnValue(of(eventoBorrador));
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning', 'info']);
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
      declarations: [EventoDetalleComponent, EventoPlanillaComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
        { provide: MatDialog, useValue: dialogSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EventoDetalleComponent);
    component = fixture.componentInstance;
    component.evento = { ...eventoBorrador };
    component.asistencias = nominaInicial.map((a) => ({ ...a }));
    fixture.detectChanges();
  });

  it('permite quitar un convocado mientras el evento está en CREADO (RF-36)', () => {
    eventoServiceSpy.actualizarConvocados.and.returnValue(
      of({
        total: 1,
        convocados_ids: [101],
      })
    );

    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    component.quitarConvocado(nominaInicial[1]);

    expect(eventoServiceSpy.actualizarConvocados).toHaveBeenCalledWith(14, [102]);
    expect(component.asistencias.length).toBe(1);
    expect(notificationSpy.success).toHaveBeenCalledWith('Convocado quitado de la nómina.');
  });

  it('notifica el evento con confirmación y emite el evento actualizado', () => {
    const actualizado: EventoInstitucional = { ...eventoBorrador, estado: 'NOTIFICADO', estado_display: 'Notificado' };
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    eventoServiceSpy.notificarEvento.and.returnValue(
      of({ detail: 'Evento notificado.', enviados: 2, perdio_obligatoriedad: false, evento: actualizado })
    );
    const emitSpy = spyOn(component.eventoActualizado, 'emit');

    component.notificarEvento();

    expect(eventoServiceSpy.notificarEvento).toHaveBeenCalledWith(14);
    expect(emitSpy).toHaveBeenCalledWith(actualizado);
    expect(notificationSpy.success).toHaveBeenCalledWith('Evento notificado.');
  });

  it('anula un evento notificado enviando el motivo confirmado', () => {
    component.evento = { ...eventoBorrador, estado: 'NOTIFICADO', estado_display: 'Notificado' };
    fixture.detectChanges();
    const anulado: EventoInstitucional = { ...eventoBorrador, estado: 'ANULADO', estado_display: 'Anulado' };
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true, motivo: 'Corte de luz en sede' }) } as never);
    eventoServiceSpy.anularEvento.and.returnValue(of({ detail: 'Evento anulado.', evento: anulado }));
    const emitSpy = spyOn(component.eventoActualizado, 'emit');

    component.anularEvento();

    expect(eventoServiceSpy.anularEvento).toHaveBeenCalledWith(14, 'Corte de luz en sede');
    expect(emitSpy).toHaveBeenCalledWith(anulado);
  });

  it('M9: al presionar Importar lector con cambios sin guardar pide confirmación antes de emitir', () => {
    component.evento = {
      ...eventoBorrador,
      estado: 'EN_CURSO',
      estado_display: 'En curso',
      puede_tomar_asistencia: true,
    };
    component.asistencias = [
      { socio_id: 101, socio_nombre: 'Juan Pérez', socio_numero_socio: 1200, estado_asistencia: 'SIN_REGISTRO', motivo: '' },
    ];
    fixture.detectChanges();

    const planillaDe = fixture.debugElement.query(By.directive(EventoPlanillaComponent));
    expect(planillaDe).not.toBeNull();
    const planilla = planillaDe.componentInstance as EventoPlanillaComponent;
    // Ensuciar la planilla real: cambiar el estado de una fila.
    planilla.filas[0].estado_asistencia = 'PRESENTE';
    expect(planilla.cambiosSinGuardar).toBe(1);
    const abrirSpy = spyOn(component.abrirImportarLector, 'emit');
    const btnLector = fixture.nativeElement.querySelector('.btn-importar-lector') as HTMLButtonElement;

    // «Quedarme»: no sale y conserva el cambio.
    dialogSpy.open.and.returnValue({ afterClosed: () => of('stay') } as never);
    btnLector.click();
    expect(dialogSpy.open).toHaveBeenCalledTimes(1);
    expect(dialogSpy.open.calls.mostRecent().args[1]?.data).toEqual(
      jasmine.objectContaining({ modo: 'three-way' })
    );
    expect(abrirSpy).not.toHaveBeenCalled();
    expect(planilla.cambiosSinGuardar).toBe(1);

    // «Salir sin guardar»: descarta y abre el importador.
    dialogSpy.open.and.returnValue({ afterClosed: () => of('discard') } as never);
    btnLector.click();
    expect(abrirSpy).toHaveBeenCalledTimes(1);
    expect(planilla.cambiosSinGuardar).toBe(0);
  });

  it('m-11: si falla fijarHoraFin por HTTP informa solo por toast sin error inline', () => {
    component.evento = {
      ...eventoBorrador,
      estado: 'ABIERTO',
      // 18:00 hora argentina.
      fecha_programada: '2026-11-20T21:00:00Z',
    };
    component.horaFinFecha = '2026-11-20';
    component.horaFinHora = '20:00';
    fixture.detectChanges();

    eventoServiceSpy.fijarHoraFin.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'Hora inválida en servidor.' } }))
    );

    component.guardarHoraFin();
    fixture.detectChanges();

    expect(notificationSpy.error).toHaveBeenCalledWith('Hora inválida en servidor.');
    expect(component.errorHoraFin).toBe('');
    expect(fixture.nativeElement.querySelector('.aveit-error-inline')).toBeNull();
  });

  it('m-13: nunca muestra enums crudos ni Socio #id ante faltantes de *_display o socio_nombre', () => {
    component.evento = {
      ...eventoBorrador,
      categoria_display: undefined,
      tipo_display: undefined,
      modalidad_display: undefined,
      modo_convocatoria_display: undefined,
    };
    component.asistencias = [
      { socio_id: 101, socio_nombre: '', socio_numero_socio: 1200, estado_asistencia: 'SIN_REGISTRO', motivo: '' },
    ];
    fixture.detectChanges();

    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Reunión');
    expect(text).toContain('Reunión de Grupo');
    expect(text).toContain('Presencial en sede');
    expect(text).toContain('Por grupo');
    expect(text).toContain('Número de Socio: 1200');
    expect(text).not.toContain('DE_GRUPO');
    expect(text).not.toContain('PRESENCIAL_SEDE');
    expect(text).not.toContain('Socio #101');
  });

  it('S19: muestra y carga la hora de fin en hora argentina', () => {
    expect(component.formatearFechaHora('2026-12-05T01:30:00Z')).toBe('04/12/2026 22:30');

    component.evento = { ...eventoBorrador, estado: 'ABIERTO', fecha_programada: '2026-11-20T21:00:00Z' };
    component.horaFinFecha = '2026-11-20';
    component.horaFinHora = '20:00';
    eventoServiceSpy.fijarHoraFin.and.returnValue(
      of({ detail: 'ok', evento: { ...eventoBorrador, estado: 'EN_CURSO' } })
    );
    component.guardarHoraFin();
    expect(eventoServiceSpy.fijarHoraFin).toHaveBeenCalledWith(
      eventoBorrador.id,
      '2026-11-20T23:00:00.000Z'
    );
  });

  describe('revisión visual por roles (02/12)', () => {
    function render(evento: Partial<EventoInstitucional>): HTMLElement {
      component.evento = { ...eventoBorrador, ...evento };
      fixture.detectChanges();
      return fixture.nativeElement as HTMLElement;
    }

    function rotuloFin(root: HTMLElement): string | undefined {
      const rotulos = Array.from(root.querySelectorAll('.aveit-detalle-meta strong')).map((r) => r.textContent?.trim());
      return rotulos.find((r) => r?.startsWith('Fin'));
    }

    it('R5: la hora de fin se rotula como prevista hasta que el evento ocurre, y como real después', () => {
      for (const estado of ['CREADO', 'NOTIFICADO', 'ANULADO'] as EstadoEvento[]) {
        expect(rotuloFin(render({ estado, fecha_fin: '2026-11-28T21:00:00Z' }))).withContext(estado).toBe('Fin previsto:');
      }
      for (const estado of ['ABIERTO', 'EN_CURSO', 'FINALIZADO'] as EstadoEvento[]) {
        expect(rotuloFin(render({ estado, fecha_fin: '2026-11-28T21:00:00Z' }))).withContext(estado).toBe('Fin real:');
      }
    });

    it('R19: descripción, tarea y motivo de anulación van en bloques con su título', () => {
      const bloques = (root: HTMLElement) =>
        Array.from(root.querySelectorAll('.aveit-detalle-bloque')).map((b) => ({
          titulo: b.querySelector('.aveit-detalle-bloque__titulo')?.textContent?.trim(),
          texto: b.querySelector('.aveit-detalle-bloque__texto')?.textContent?.trim(),
        }));
      expect(bloques(render({ descripcion: 'Balance del mes' }))).toEqual([
        { titulo: 'Orden del día', texto: 'Balance del mes' },
      ]);
      const actividad = render({
        categoria: 'ACTIVIDAD',
        descripcion: 'Pintura de la sede',
        detalle_tarea: 'Llevar rodillos',
        estado: 'ANULADO',
        motivo_cancelacion: 'Lluvia',
      });
      expect(bloques(actividad)).toEqual([
        { titulo: 'Descripción', texto: 'Pintura de la sede' },
        { titulo: 'Detalle de la tarea', texto: 'Llevar rodillos' },
        { titulo: 'Motivo de anulación', texto: 'Lluvia' },
      ]);
      expect(actividad.querySelector('.aveit-detalle-bloque--anulado')).not.toBeNull();
    });

    it('R17: la píldora de obligatoriedad tiene el mismo formato que el badge de estado', () => {
      const root = render({});
      document.body.appendChild(root);
      try {
        const badge = root.querySelector('.aveit-detalle-badges .aveit-estado-badge') as HTMLElement;
        const pill = root.querySelector('.aveit-obligatoriedad-pill') as HTMLElement;
        const [b, p] = [getComputedStyle(badge), getComputedStyle(pill)];
        expect(Math.round(pill.getBoundingClientRect().height)).toBe(Math.round(badge.getBoundingClientRect().height));
        expect(p.fontSize).toBe(b.fontSize);
        expect(p.borderTopWidth).toBe(b.borderTopWidth);
      } finally {
        root.remove();
      }
    });

    it('R6: a ancho medio las 6 tarjetas de conteo forman filas completas', () => {
      const root = render({});
      root.style.display = 'block';
      root.style.width = '700px';
      document.body.appendChild(root);
      try {
        const tops = Array.from(root.querySelectorAll('.aveit-metric-card')).map((c) =>
          Math.round(c.getBoundingClientRect().top)
        );
        expect(tops.length).toBe(6);
        const porFila = new Map<number, number>();
        tops.forEach((t) => porFila.set(t, (porFila.get(t) || 0) + 1));
        expect(new Set(porFila.values()).size).withContext(`filas: ${[...porFila.values()].join('+')}`).toBe(1);
      } finally {
        root.remove();
      }
    });
  });

  describe('revisión de correcciones (02/12)', () => {
    it('N5: «Quitar» pide confirmación y, si se cancela, no toca la nómina', () => {
      dialogSpy.open.and.returnValue({ afterClosed: () => of(undefined) } as never);
      component.quitarConvocado(nominaInicial[1]);

      expect(dialogSpy.open).toHaveBeenCalledTimes(1);
      const data = dialogSpy.open.calls.mostRecent().args[1]?.data as { mensaje: string; confirmTone: string };
      expect(data.mensaje).toContain('Lucía Gómez');
      expect(data.confirmTone).toBe('danger');
      expect(eventoServiceSpy.actualizarConvocados).not.toHaveBeenCalled();
      expect(component.asistencias.length).toBe(2);
    });

    it('N6: al quitar un convocado, «Sin registro» baja junto con «Convocados»', () => {
      dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
      eventoServiceSpy.actualizarConvocados.and.returnValue(of({ total: 1, convocados_ids: [101] }));
      component.quitarConvocado(nominaInicial[1]);
      fixture.detectChanges();

      const tarjetas = Array.from(
        (fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('.aveit-metric-card')
      ).map((c) => [
        c.querySelector('.aveit-metric-label')?.textContent?.trim(),
        c.querySelector('.aveit-metric-value')?.textContent?.trim(),
      ]);
      expect(tarjetas).toContain(['Convocados', '1']);
      expect(tarjetas).toContain(['Sin registro', '1']);
    });
  });

  describe('última revisión (03/12)', () => {
    const inicioPasado = '2026-11-20T21:00:00Z';

    it('N7: en Creado no ofrece cargar la hora de fin aunque ya haya pasado el inicio', () => {
      component.evento = { ...eventoBorrador, estado: 'CREADO', fecha_programada: inicioPasado };
      fixture.detectChanges();

      expect(component.puedeEditarHoraFin).toBeFalse();
      expect(fixture.nativeElement.querySelector('.aveit-horafin-inline')).toBeNull();

      component.horaFinFecha = '2026-11-20';
      component.horaFinHora = '20:00';
      component.guardarHoraFin();
      expect(eventoServiceSpy.fijarHoraFin).not.toHaveBeenCalled();
    });

    it('N7: sigue ofreciendo la hora de fin en los estados que ya empezaron y no cerraron', () => {
      for (const estado of ['NOTIFICADO', 'ABIERTO', 'EN_CURSO'] as const) {
        component.evento = { ...eventoBorrador, estado, fecha_programada: inicioPasado };
        fixture.detectChanges();
        expect(component.puedeEditarHoraFin).withContext(estado).toBeTrue();
        expect(fixture.nativeElement.querySelector('.aveit-horafin-inline')).withContext(estado).not.toBeNull();
      }
      for (const estado of ['FINALIZADO', 'ANULADO'] as const) {
        component.evento = { ...eventoBorrador, estado, fecha_programada: inicioPasado };
        fixture.detectChanges();
        expect(component.puedeEditarHoraFin).withContext(estado).toBeFalse();
      }
    });

    it('al guardar la planilla refresca el evento para actualizar el resumen de asistencia', () => {
      const eventoActualizado: EventoInstitucional = {
        ...eventoBorrador,
        estado: 'EN_CURSO',
        total_presentes: 1,
        total_justificados: 1,
        total_sin_registro: 0,
      };
      eventoServiceSpy.getEventoById.and.returnValue(of(eventoActualizado));
      const emitSpy = spyOn(component.eventoActualizado, 'emit');

      component.onPlanillaGuardada([
        { ...nominaInicial[0], estado_asistencia: 'PRESENTE' },
        { ...nominaInicial[1], estado_asistencia: 'JUSTIFICADO', motivo: 'Certificado' },
      ]);
      fixture.detectChanges();

      expect(eventoServiceSpy.getEventoById).toHaveBeenCalledWith(eventoBorrador.id);
      expect(component.evento.total_justificados).toBe(1);
      expect(emitSpy).toHaveBeenCalledWith(eventoActualizado);
    });

    it('muestra lugar y ubicacion juntos cuando la modalidad es PRESENCIAL_EXTERNA', () => {
      component.evento = {
        ...eventoBorrador,
        modalidad: 'PRESENCIAL_EXTERNA',
        lugar: 'Club Náutico',
        ubicacion: 'Av. Costanera 123',
      };
      expect(component.lugarFormateado).toBe('Club Náutico · Av. Costanera 123');
    });
  });

  describe('notificación central ante fallos de envío de correo', () => {
    it('notifica error cuando falla el envío de correos al notificar un evento', () => {
      const actualizado: EventoInstitucional = { ...eventoBorrador, estado: 'NOTIFICADO', estado_display: 'Notificado' };
      const mensajeError =
        'El evento se registró, pero falló el envío del correo de convocatoria (2 pendientes de reintento) por error de autenticación con el servidor de correo.';
      dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
      eventoServiceSpy.notificarEvento.and.returnValue(
        of({
          detail: 'Evento notificado.',
          enviados: 0,
          perdio_obligatoriedad: false,
          notificacion_correo: {
            total: 2,
            enviados: 0,
            pendientes: 2,
            fallidos: 0,
            hubo_error: true,
            nivel: 'error',
            motivo: 'error de autenticación con el servidor de correo',
            mensaje: mensajeError,
          },
          evento: actualizado,
        })
      );
      const emitSpy = spyOn(component.eventoActualizado, 'emit');

      component.notificarEvento();

      expect(notificationSpy.error).toHaveBeenCalledWith(mensajeError);
      expect(notificationSpy.success).not.toHaveBeenCalled();
      expect(emitSpy).toHaveBeenCalledWith(actualizado);
    });

    it('notifica advertencia cuando falla parcialmente el envío de correos al anular un evento', () => {
      component.evento = { ...eventoBorrador, estado: 'NOTIFICADO', estado_display: 'Notificado' };
      fixture.detectChanges();
      const anulado: EventoInstitucional = { ...eventoBorrador, estado: 'ANULADO', estado_display: 'Anulado' };
      const mensajeWarning =
        'El evento se anuló, pero 1 correo de aviso quedó pendiente de reintento por no se pudo conectar con el servidor de correo.';
      dialogSpy.open.and.returnValue({
        afterClosed: () => of({ confirmed: true, motivo: 'Corte de luz en sede' }),
      } as never);
      eventoServiceSpy.anularEvento.and.returnValue(
        of({
          detail: 'Evento anulado.',
          notificacion_correo: {
            total: 2,
            enviados: 1,
            pendientes: 1,
            fallidos: 0,
            hubo_error: true,
            nivel: 'warning',
            motivo: 'no se pudo conectar con el servidor de correo',
            mensaje: mensajeWarning,
          },
          evento: anulado,
        })
      );
      const emitSpy = spyOn(component.eventoActualizado, 'emit');

      component.anularEvento();

      expect(notificationSpy.warning).toHaveBeenCalledWith(mensajeWarning);
      expect(notificationSpy.success).not.toHaveBeenCalled();
      expect(emitSpy).toHaveBeenCalledWith(anulado);
    });
  });
});
