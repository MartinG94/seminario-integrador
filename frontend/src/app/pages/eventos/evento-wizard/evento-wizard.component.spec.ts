import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, Subject, throwError } from 'rxjs';
import {
  ConvocadoPreviewDTO,
  EventoInstitucional,
  ParametrosEventosDTO,
  VerificarPreavisoResponse,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService } from '../../../services/notification.service';
import { ParametrosVigentesService } from '../../../services/parametros-vigentes.service';
import { SocioAutocompleteComponent } from '../shared/socio-autocomplete/socio-autocomplete.component';
import { EventoWizardComponent } from './evento-wizard.component';

describe('EventoWizardComponent', () => {
  let fixture: ComponentFixture<EventoWizardComponent>;
  let component: EventoWizardComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let parametrosSpy: jasmine.SpyObj<ParametrosVigentesService>;
  let notificationsSpy: jasmine.SpyObj<NotificationService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;

  const mockPuntajes: ParametrosEventosDTO = {
    puntaje_falta_reunion_institucional: '-1.5',
    puntaje_falta_reunion_grupo: '-1.5',
    puntaje_falta_reunion_subcomision: '-1.0',
    puntaje_falta_reunion_especial: '-1.5',
    puntaje_falta_asamblea_ordinaria: '-2.0',
    puntaje_falta_asamblea_extraordinaria: '-2.0',
    puntaje_falta_actividad_mantenimiento_general: '-2.0',
    puntaje_falta_actividad_default: '-1.0',
  };

  const mockConvocados: ConvocadoPreviewDTO[] = [
    {
      socio_id: 10,
      numero_socio: 1001,
      apellido: 'Perez',
      nombre: 'Ana',
      grupo: 'G58',
      anio_social: 4,
      subcomision: 'Cómputos',
    },
    {
      socio_id: 11,
      numero_socio: 1002,
      apellido: 'Gomez',
      nombre: 'Luis',
      grupo: 'G59',
      anio_social: 3,
      subcomision: 'Eventos',
    },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', [
      'verificarPreaviso',
      'vistaPreviaConvocados',
      'crearEvento',
      'buscarSocios',
      'subcomisionesConvocables',
      'gruposConvocables',
    ]);
    parametrosSpy = jasmine.createSpyObj('ParametrosVigentesService', ['puntajesEventos']);
    notificationsSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning']);
    dialogSpy = jasmine.createSpyObj('MatDialog', ['open']);

    parametrosSpy.puntajesEventos.and.returnValue(of(mockPuntajes));
    eventoServiceSpy.subcomisionesConvocables.and.returnValue(
      of([
        { id: 8, nombre: 'Cómputos', cantidad_socios: 13 },
        { id: 4, nombre: 'Rifas', cantidad_socios: 0 },
      ])
    );
    eventoServiceSpy.gruposConvocables.and.returnValue(
      of([
        { grupo: 57, anio_social: 7, cantidad_socios: 0 },
        { grupo: 58, anio_social: 6, cantidad_socios: 6 },
        { grupo: 59, anio_social: 5, cantidad_socios: 1 },
      ])
    );
    eventoServiceSpy.verificarPreaviso.and.returnValue(
      of({
        dias_habiles: 4,
        permite_obligatoria: true,
        mensaje: 'Preaviso de 4 días hábiles: permite asistencia obligatoria.',
      })
    );
    eventoServiceSpy.vistaPreviaConvocados.and.returnValue(
      of({ total: 2, omitidos_sin_grupo: 0, convocados: [...mockConvocados] })
    );

    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        FormsModule,
        ReactiveFormsModule,
        MatAutocompleteModule,
        MatFormFieldModule,
        MatInputModule,
        MatSelectModule,
        NoopAnimationsModule,
      ],
      declarations: [EventoWizardComponent, SocioAutocompleteComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: ParametrosVigentesService, useValue: parametrosSpy },
        { provide: NotificationService, useValue: notificationsSpy },
        { provide: MatDialog, useValue: dialogSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EventoWizardComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('Paso 1: ofrece los 6 tipos de REUNION solo lectura y 7 de ACTIVIDAD con puntaje negativo editable', () => {
    component.seleccionarCategoria('REUNION');
    expect(component.subtiposActuales.length).toBe(6);
    component.seleccionarTipo('ASAMBLEA_ORDINARIA');
    expect(component.puntajeLabel).toBe('-2,0 puntos');

    component.seleccionarCategoria('ACTIVIDAD');
    expect(component.subtiposActuales.length).toBe(7);
    component.seleccionarTipo('MANTENIMIENTO_GENERAL');
    expect(component.puntosActividad).toBe('-2.0');

    component.puntosActividad = '0';
    expect(component.errorPaso1()).toContain('negativo');
    component.puntosActividad = '-1.5';
    expect(component.errorPaso1()).toBeNull();
  });

  it('Pasos 2 y 3: exige campos sin precargas, enlace https://, fin>inicio, leve<grave y preaviso sin "sancionable"', () => {
    component.seleccionarCategoria('ACTIVIDAD');
    component.seleccionarTipo('LIMPIEZA_GENERAL');
    component.siguiente();
    expect(component.pasoActual).toBe(2);

    expect(component.titulo).toBe('');
    expect(component.lugar).toBe('');
    component.siguiente();
    expect(component.pasoActual).toBe(2);

    component.titulo = 'Jornada Sede';
    component.detalleTarea = 'Limpieza general';
    component.modalidad = 'VIRTUAL';
    component.ubicacion = 'http://inseguro.test';
    expect(component.errorPaso2()).toContain('https://');
    component.ubicacion = 'https://meet.google.com/aveit-limpieza';
    component.siguiente();
    expect(component.pasoActual).toBe(3);

    component.fecha = '2026-12-10';
    component.horaInicio = '19:00';
    component.horaFin = '18:00';
    expect(component.errorHorario()).toContain('posterior');
    component.horaFin = '21:00';

    component.toleranciaLeve = 30;
    component.toleranciaGrave = 20;
    expect(component.errorTolerancias()).toContain('menor');
    component.toleranciaLeve = 15;
    component.toleranciaGrave = 30;

    component.onFechaHoraChange();
    fixture.detectChanges();
    const rootText = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(rootText.toLowerCase()).not.toContain('sancionable');

    eventoServiceSpy.verificarPreaviso.and.returnValue(
      of({ dias_habiles: 1, permite_obligatoria: false, mensaje: 'Menos de 2 días hábiles.' })
    );
    component.esObligatoria = true;
    component.onFechaHoraChange();
    expect(component.esObligatoria).toBeFalse();
  });

  it('A-07: el resumen de una reunión institucional nombra a los socios Senior (notasPO §5, SCRUM-138)', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('INSTITUCIONAL');

    expect(component.etiquetaCriterioSeleccionado).toBe('Automática institucional (socios Senior)');
  });

  it('Paso 4: carga automática en INSTITUCIONAL, grupos por comas, error grupo inexistente, botón Quitar y conserva estado al retroceder', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('INSTITUCIONAL');
    component.pasoActual = 3;
    component.fecha = '2026-12-15';
    component.horaInicio = '19:00';
    component.siguiente();

    expect(Number(component.pasoActual)).toBe(4);
    expect(eventoServiceSpy.vistaPreviaConvocados).toHaveBeenCalledWith({
      tipo: 'INSTITUCIONAL',
      modo_convocatoria: 'ESTADO_SOCIAL',
      excluidos_ids: [],
    });
    expect(component.convocadosPreview.length).toBe(2);

    // Quitar 1 convocado de la vista previa (N8: confirma antes)
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    component.quitarConvocado(10);
    expect(component.convocadosPreview.length).toBe(1);
    expect(component.excluidosIds).toEqual([10]);

    // Volver al Paso 1 y cambiar a DE_GRUPO -> permite grupos por comas sin desplegables
    component.anterior();
    component.anterior();
    component.anterior();
    component.seleccionarTipo('DE_GRUPO');
    component.titulo = 'Reunión G58 y G59';
    component.modalidad = 'PRESENCIAL_SEDE';
    component.lugar = 'Sede AVEIT';
    component.pasoActual = 4;
    component.onCriterioChange('GRUPO');
    component.grupoTexto = '58, G59';
    component.consultarPreviewGrupos();
    expect(eventoServiceSpy.vistaPreviaConvocados).toHaveBeenCalledWith({
      tipo: 'DE_GRUPO',
      modo_convocatoria: 'GRUPO',
      grupo_convocado: '58, G59',
      excluidos_ids: [],
    });

    // Error grupo inexistente bloquea avance
    eventoServiceSpy.vistaPreviaConvocados.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'El grupo G99 no existe.' } }))
    );
    component.grupoTexto = '99';
    component.consultarPreviewGrupos();
    expect(component.errorPaso4()).toContain('G99');
  });

  it('Paso 5: bloquea nómina vacía, confirma cantidad de correos al notificar y no muestra éxito falso si falla HTTP', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.titulo = 'Plenario G58';
    component.modalidad = 'PRESENCIAL_SEDE';
    component.lugar = 'Aula Magna';
    component.fecha = '2026-12-20';
    component.horaInicio = '19:00';
    component.criterio = 'GRUPO';
    component.grupoTexto = 'G58';
    component.convocadosPreview = [...mockConvocados];
    component.pasoActual = 5;
    fixture.detectChanges();

    // Si falla crearEvento, informa error y no emite guardado
    const emitSpy = spyOn(component.guardado, 'emit');
    eventoServiceSpy.crearEvento.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'Error de validación en servidor.' } }))
    );
    component.guardarSinNotificar();
    expect(notificationsSpy.error).toHaveBeenCalledWith('Error de validación en servidor.');
    expect(notificationsSpy.success).not.toHaveBeenCalled();
    expect(emitSpy).not.toHaveBeenCalled();

    // Guardar y notificar abre confirmación con cantidad de correos
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    eventoServiceSpy.crearEvento.and.returnValue(
      of({
        id: 55,
        titulo: 'Plenario G58',
        categoria: 'REUNION',
        tipo: 'DE_GRUPO',
        modalidad: 'PRESENCIAL_SEDE',
        fecha_programada: '2026-12-20T19:00:00',
        estado: 'NOTIFICADO',
        modo_convocatoria: 'GRUPO',
      })
    );
    component.guardarYNotificar();
    expect(dialogSpy.open).toHaveBeenCalledWith(
      jasmine.any(Function),
      jasmine.objectContaining({
        data: jasmine.objectContaining({
          mensaje: jasmine.stringMatching(/2 correo/),
        }),
      })
    );
    expect(emitSpy).toHaveBeenCalledWith(jasmine.objectContaining({ notificado: true }));

    // Nómina vacía bloquea botones en DOM
    component.convocadosPreview = [];
    fixture.detectChanges();
    const btnDraft = fixture.nativeElement.querySelector('.btn-guardar-borrador') as HTMLButtonElement;
    expect(btnDraft.disabled).toBeTrue();
  });

  it('B5: PRESENCIAL_EXTERNA exige y conserva ubicación/dirección, la muestra en resumen y la envía al crear', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.titulo = 'Reunión externa G58';
    component.pasoActual = 2;
    component.modalidad = 'PRESENCIAL_EXTERNA';
    component.ubicacion = 'Av. Universidad 450';
    component.onModalidadChange();
    fixture.detectChanges();

    const ubicacionInput = fixture.nativeElement.querySelector(
      'input[name="ubicacionExterna"]'
    ) as HTMLInputElement | null;
    expect(ubicacionInput).not.toBeNull();
    expect(component.ubicacion).toBe('Av. Universidad 450');

    component.lugar = 'Club Universitario';
    component.ubicacion = '';
    expect(component.errorUbicacionOLugar()).toBe('Indicá la dirección o ubicación del evento.');

    component.ubicacion = 'Av. Universidad 450';
    expect(component.errorUbicacionOLugar()).toBeNull();
    component.siguiente();
    expect(Number(component.pasoActual)).toBe(3);

    component.fecha = '2026-12-20';
    component.horaInicio = '19:00';
    component.siguiente();
    expect(Number(component.pasoActual)).toBe(4);

    component.onCriterioChange('GRUPO');
    component.grupoTexto = 'G58';
    component.consultarPreviewGrupos();
    component.siguiente();
    expect(Number(component.pasoActual)).toBe(5);
    fixture.detectChanges();

    const resumenText = (fixture.nativeElement.querySelector('.aveit-resumen-dl')?.textContent || '');
    expect(resumenText).toContain('Club Universitario');
    expect(resumenText).toContain('Av. Universidad 450');

    eventoServiceSpy.crearEvento.and.returnValue(
      of({
        id: 71,
        titulo: 'Reunión externa G58',
        categoria: 'REUNION',
        tipo: 'DE_GRUPO',
        modalidad: 'PRESENCIAL_EXTERNA',
        lugar: 'Club Universitario',
        ubicacion: 'Av. Universidad 450',
        fecha_programada: '2026-12-20T19:00:00',
        estado: 'CREADO',
        modo_convocatoria: 'GRUPO',
      })
    );

    component.guardarSinNotificar();
    expect(eventoServiceSpy.crearEvento).toHaveBeenCalledWith(
      jasmine.objectContaining({
        modalidad: 'PRESENCIAL_EXTERNA',
        lugar: 'Club Universitario',
        ubicacion: 'Av. Universidad 450',
      })
    );
  });

  it('M10: tolerancias inician vacías con placeholder sugerido, permiten avanzar y envían 15/30 por defecto', () => {
    expect(component.toleranciaLeve).toBeNull();
    expect(component.toleranciaGrave).toBeNull();

    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.pasoActual = 3;
    component.fecha = '2026-12-20';
    component.horaInicio = '19:00';
    fixture.detectChanges();

    const leveInput = fixture.nativeElement.querySelector('input[name="toleranciaLeve"]') as HTMLInputElement;
    const graveInput = fixture.nativeElement.querySelector('input[name="toleranciaGrave"]') as HTMLInputElement;
    expect(leveInput.placeholder).toContain('15');
    expect(graveInput.placeholder).toContain('30');
    expect(component.errorTolerancias()).toBeNull();

    component.toleranciaLeve = 35;
    expect(component.errorTolerancias()).toContain('menor');
    component.toleranciaLeve = 1.5;
    expect(component.errorTolerancias()).toBe(
      'La tolerancia de tardanza leve debe ser un número entero mayor o igual a 0 minutos.'
    );
    component.toleranciaLeve = null;
    expect(component.errorTolerancias()).toBeNull();

    component.siguiente();
    expect(Number(component.pasoActual)).toBe(4);

    component.criterio = 'GRUPO';
    component.grupoTexto = 'G58';
    component.convocadosPreview = [...mockConvocados];
    component.pasoActual = 5;
    fixture.detectChanges();

    const resumenText = (fixture.nativeElement.querySelector('.aveit-resumen-dl')?.textContent || '');
    expect(resumenText).toContain('Leve 15 min');
    expect(resumenText).toContain('Grave 30 min');

    eventoServiceSpy.crearEvento.and.returnValue(
      of({
        id: 72,
        titulo: 'Con defaults',
        categoria: 'REUNION',
        tipo: 'DE_GRUPO',
        modalidad: 'PRESENCIAL_SEDE',
        fecha_programada: '2026-12-20T19:00:00',
        estado: 'CREADO',
        modo_convocatoria: 'GRUPO',
      })
    );
    component.titulo = 'Con defaults';
    component.modalidad = 'PRESENCIAL_SEDE';
    component.lugar = 'Sede';
    component.guardarSinNotificar();
    expect(eventoServiceSpy.crearEvento).toHaveBeenCalledWith(
      jasmine.objectContaining({
        tolerancia_tardanza_minutos: 15,
        tolerancia_grave_minutos: 30,
      })
    );
  });

  it('M11: editar grupoTexto, categoría, tipo o criterio invalida la vista previa y exige recalcular', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.pasoActual = 4;
    component.onCriterioChange('GRUPO');
    component.grupoTexto = '58';
    component.consultarPreviewGrupos();
    dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    component.quitarConvocado(10);
    fixture.detectChanges();

    expect(component.convocadosPreview.length).toBe(1);
    expect(component.excluidosIds).toEqual([10]);
    expect(component.errorPaso4()).toBeNull();

    component.onGruposChange([59]);
    fixture.detectChanges();

    expect(component.convocadosPreview.length).toBe(0);
    expect(component.excluidosIds).toEqual([]);
    expect(component.errorPaso4()).toBe(
      'Presioná «Ver convocados» para calcular la nómina vigente de los grupos indicados.'
    );

    component.consultarPreviewGrupos();
    fixture.detectChanges();
    expect(component.convocadosPreview.length).toBe(2);
    expect(component.errorPaso4()).toBeNull();

    // Cambiar tipo invalida la vista previa existente
    component.seleccionarTipo('ESPECIAL');
    expect(component.convocadosPreview.length).toBe(0);

    // Cambiar criterio limpia sociosPersonalizadosIds
    component.onCriterioChange('PERSONALIZADA');
    component.agregarSocioPersonalizado({
      id: 99,
      numero_socio: 1299,
      first_name: 'Nora',
      last_name: 'Diaz',
      grupo: 'G60',
      social_year: 4,
      subcomision: null,
    });
    expect(component.sociosPersonalizadosIds).toEqual([99]);
    component.onCriterioChange('GRUPO');
    expect(component.sociosPersonalizadosIds).toEqual([]);
  });

  it('m-08: si puntajesEventos falla, avisa por toast, muestra No disponible en REUNION, bloquea ACTIVIDAD y permite reintentar', () => {
    parametrosSpy.puntajesEventos.and.returnValue(
      throwError(() => ({ status: 503, error: { detail: 'No se pudieron cargar los parámetros.' } }))
    );

    const errFixture = TestBed.createComponent(EventoWizardComponent);
    const errComponent = errFixture.componentInstance;
    errFixture.detectChanges();

    expect(notificationsSpy.error).toHaveBeenCalledWith(
      'No se pudieron cargar los puntajes vigentes de eventos.'
    );

    errComponent.seleccionarCategoria('REUNION');
    errComponent.seleccionarTipo('ASAMBLEA_ORDINARIA');
    errFixture.detectChanges();
    expect(errComponent.puntajeLabel).toBe('No disponible');

    errComponent.seleccionarCategoria('ACTIVIDAD');
    errComponent.seleccionarTipo('MANTENIMIENTO_GENERAL');
    errFixture.detectChanges();
    expect(errComponent.puntosActividad).toBe('');
    expect(errComponent.errorPaso1()).toBe(
      'No se pudieron cargar los parámetros de puntaje vigentes. Reintentá antes de continuar.'
    );

    const retryBtn = errFixture.nativeElement.querySelector(
      '.btn-reintentar-parametros'
    ) as HTMLButtonElement | null;
    expect(retryBtn).not.toBeNull();

    parametrosSpy.puntajesEventos.and.returnValue(of(mockPuntajes));
    retryBtn!.click();
    errFixture.detectChanges();

    expect(errComponent.puntosActividad).toBe('-2.0');
    expect(errComponent.errorPaso1()).toBeNull();
  });

  it('M15: expone radiogroup/radio con aria-checked en categoría y marca pasos completados con check + sr-only', () => {
    const radiogroup = fixture.nativeElement.querySelector('[role="radiogroup"]');
    expect(radiogroup).not.toBeNull();
    const radios = Array.from(fixture.nativeElement.querySelectorAll('[role="radio"]')) as HTMLElement[];
    expect(radios.length).toBe(2);
    expect(radios[0].getAttribute('aria-checked')).toBe('false');

    radios[0].click();
    component.seleccionarTipo('DE_GRUPO');
    component.siguiente();
    fixture.detectChanges();

    const stepDone = fixture.nativeElement.querySelector('.aveit-stepper__item.is-done');
    expect(stepDone?.textContent || '').toContain('completado');
  });

  it('m-24: switchMap cancela verificarPreaviso previo cuando cambia la fecha y hora', () => {
    const first$ = new Subject<VerificarPreavisoResponse>();
    const second$ = new Subject<VerificarPreavisoResponse>();
    eventoServiceSpy.verificarPreaviso.and.returnValues(first$.asObservable(), second$.asObservable());

    component.fecha = '2026-12-10';
    component.horaInicio = '19:00';
    component.onFechaHoraChange();
    expect(component.verificandoPreaviso).toBeTrue();

    component.fecha = '2026-12-20';
    component.onFechaHoraChange();
    expect(component.verificandoPreaviso).toBeTrue();

    second$.next({ dias_habiles: 6, permite_obligatoria: true, mensaje: 'Preaviso válido (6 días).' });
    second$.complete();
    expect(component.verificandoPreaviso).toBeFalse();
    expect(component.preavisoInfo?.mensaje).toBe('Preaviso válido (6 días).');

    // La respuesta lenta previa no debe pisar preavisoInfo
    first$.next({ dias_habiles: 0, permite_obligatoria: false, mensaje: 'Preaviso viejo.' });
    first$.complete();
    expect(component.preavisoInfo?.mensaje).toBe('Preaviso válido (6 días).');

    // Limpiar fecha en medio de una consulta en curso resetea el estado y cancela
    const third$ = new Subject<VerificarPreavisoResponse>();
    eventoServiceSpy.verificarPreaviso.and.returnValue(third$.asObservable());
    component.fecha = '2026-12-21';
    component.onFechaHoraChange();
    expect(component.verificandoPreaviso).toBeTrue();

    component.fecha = '';
    component.onFechaHoraChange();
    expect(component.verificandoPreaviso).toBeFalse();
    expect(component.preavisoInfo).toBeNull();

    third$.next({ dias_habiles: 5, permite_obligatoria: true, mensaje: 'No debería aplicarse.' });
    third$.complete();
    expect(component.preavisoInfo).toBeNull();
  });
  describe('F1: vista previa de convocados sin carreras', () => {
    type PreviewResp = { total: number; omitidos_sin_grupo: number; convocados: ConvocadoPreviewDTO[] };
    const socio = (id: number) => ({
      id,
      numero_socio: 1000 + id,
      first_name: 'Nombre',
      last_name: `Apellido ${id}`,
      grupo: 'G58',
      social_year: 4,
      subcomision: null,
    });

    beforeEach(() => {
      component.seleccionarCategoria('REUNION');
      component.seleccionarTipo('DE_GRUPO');
      component.pasoActual = 4;
    });

    it('una respuesta vieja no pisa la nómina del último pedido', () => {
      const primera$ = new Subject<PreviewResp>();
      const segunda$ = new Subject<PreviewResp>();
      eventoServiceSpy.vistaPreviaConvocados.and.returnValues(primera$, segunda$);
      component.onCriterioChange('PERSONALIZADA');

      component.agregarSocioPersonalizado(socio(10));
      component.agregarSocioPersonalizado(socio(11));
      segunda$.next({ total: 2, omitidos_sin_grupo: 0, convocados: [...mockConvocados] });
      segunda$.complete();
      primera$.next({ total: 1, omitidos_sin_grupo: 0, convocados: [mockConvocados[0]] });
      primera$.complete();

      expect(component.convocadosPreview.map((c) => c.socio_id)).toEqual([10, 11]);
      expect(component.sociosPersonalizadosIds).toEqual([10, 11]);
      expect(component.cargandoPreview).toBeFalse();
    });

    it('cambiar de criterio descarta la respuesta pendiente del criterio anterior', () => {
      const pendiente$ = new Subject<PreviewResp>();
      eventoServiceSpy.vistaPreviaConvocados.and.returnValue(pendiente$);
      component.onCriterioChange('SUBCOMISION');
      component.subcomisionId = 8;
      component.onSubcomisionChange();
      expect(component.cargandoPreview).toBeTrue();

      component.onCriterioChange('PERSONALIZADA');
      pendiente$.next({ total: 2, omitidos_sin_grupo: 0, convocados: [...mockConvocados] });
      pendiente$.complete();

      expect(component.convocadosPreview).toEqual([]);
      expect(component.cargandoPreview).toBeFalse();
    });

    it('no deja avanzar del paso 4 ni pulsar «Siguiente» mientras se calcula la nómina', () => {
      const pendiente$ = new Subject<PreviewResp>();
      eventoServiceSpy.vistaPreviaConvocados.and.returnValue(pendiente$);
      component.onCriterioChange('SUBCOMISION');
      component.subcomisionId = 8;
      component.onSubcomisionChange();
      fixture.detectChanges();

      expect(component.errorPaso4()).toBe('Esperá a que termine de calcularse la nómina de convocados.');
      component.siguiente();
      expect(component.pasoActual).toBe(4);
      const boton = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.btn-siguiente');
      expect(boton?.disabled).toBeTrue();

      pendiente$.next({ total: 2, omitidos_sin_grupo: 0, convocados: [...mockConvocados] });
      pendiente$.complete();
      fixture.detectChanges();
      expect(component.errorPaso4()).toBeNull();
      expect(boton?.disabled).toBeFalse();
    });
  });

  it('F4: un error HTTP de la vista previa se informa por toast y en línea queda un estado neutro', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.pasoActual = 4;
    component.onCriterioChange('GRUPO');
    eventoServiceSpy.vistaPreviaConvocados.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'El grupo G99 no existe.' } }))
    );
    component.grupoTexto = '99';
    component.consultarPreviewGrupos();
    fixture.detectChanges();

    expect(notificationsSpy.error).toHaveBeenCalledWith('El grupo G99 no existe.');
    const root = fixture.nativeElement as HTMLElement;
    expect(notificationsSpy.error).toHaveBeenCalledTimes(1);
    expect(root.querySelector('[role="alert"]')).toBeNull();
    // R12 (revisión visual 02/12): el toast ya informa; no se repite un recuadro genérico en el formulario.
    expect(root.textContent || '').not.toContain('No se pudo calcular la nómina');
    expect(component.errorPaso4()).toBe('El grupo G99 no existe.');
  });

  it('F6: la categoría es un radiogroup operable con teclado (Tab único y flechas)', () => {
    const root = fixture.nativeElement as HTMLElement;
    const radios = () => Array.from(root.querySelectorAll<HTMLButtonElement>('[role="radio"]'));
    expect(radios().map((r) => r.getAttribute('tabindex'))).toEqual(['0', '-1']);

    const grupo = root.querySelector('[role="radiogroup"]') as HTMLElement;
    grupo.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(component.categoria).toBe('ACTIVIDAD');
    expect(document.activeElement).toBe(radios()[1]);
    expect(radios().map((r) => r.getAttribute('tabindex'))).toEqual(['-1', '0']);

    grupo.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    fixture.detectChanges();
    expect(component.categoria).toBe('REUNION');
    expect(document.activeElement).toBe(radios()[0]);
  });

  it('F9: cambiar de modalidad no arrastra la dirección como enlace ni el enlace como dirección', () => {
    component.modalidad = 'PRESENCIAL_EXTERNA';
    component.onModalidadChange();
    component.lugar = 'Club Belgrano';
    component.ubicacion = 'Av. Colón 1234, Córdoba';

    component.modalidad = 'VIRTUAL';
    component.onModalidadChange();
    expect(component.lugar).toBe('');
    expect(component.ubicacion).toBe('');

    component.ubicacion = 'https://meet.google.com/aveit';
    component.modalidad = 'PRESENCIAL_EXTERNA';
    component.onModalidadChange();
    expect(component.ubicacion).toBe('');
  });

  it('S19: la fecha y hora ingresadas se envían como hora argentina', () => {
    component.seleccionarCategoria('REUNION');
    component.seleccionarTipo('DE_GRUPO');
    component.titulo = 'Reunión nocturna';
    component.modalidad = 'PRESENCIAL_SEDE';
    component.lugar = 'Sede AVEIT';
    component.fecha = '2026-12-10';
    component.horaInicio = '19:00';
    component.horaFin = '21:00';
    component.convocadosPreview = [...mockConvocados];
    eventoServiceSpy.crearEvento.and.returnValue(of({ id: 1 } as unknown as EventoInstitucional));

    component.guardarSinNotificar();

    const payload = eventoServiceSpy.crearEvento.calls.mostRecent().args[0];
    expect(payload.fecha_programada).toBe('2026-12-10T22:00:00.000Z');
    expect(payload.fecha_fin).toBe('2026-12-11T00:00:00.000Z');
  });

  describe('R1/R21: catálogo de subcomisiones del criterio «Por subcomisión»', () => {
    function abrirSelectorSubcomision(): HTMLElement[] {
      component.pasoActual = 4;
      component.onCriterioChange('SUBCOMISION');
      fixture.detectChanges();
      const trigger = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>(
        'mat-select[name="subcomisionId"] .mat-select-trigger'
      );
      trigger?.click();
      fixture.detectChanges();
      return Array.from(document.querySelectorAll<HTMLElement>('.cdk-overlay-container mat-option'));
    }

    it('R1: lo pide al catálogo de Eventos, habilitado para todos los roles que crean eventos', () => {
      expect(eventoServiceSpy.subcomisionesConvocables).toHaveBeenCalledTimes(1);
      expect(component.subcomisiones.map((s) => s.id)).toEqual([8, 4]);
    });

    it('R1: si el catálogo falla, avisa con una notificación en lugar de dejar la lista vacía en silencio', () => {
      eventoServiceSpy.subcomisionesConvocables.and.returnValue(
        throwError(() => ({ status: 403, error: { detail: 'Sin permiso' } }))
      );
      notificationsSpy.error.calls.reset();
      component.ngOnInit();
      expect(component.subcomisiones).toEqual([]);
      expect(notificationsSpy.error).toHaveBeenCalledTimes(1);
    });

    it('R21: muestra la cantidad de socios y deshabilita las subcomisiones sin socios habilitados', () => {
      const opciones = abrirSelectorSubcomision();
      expect(opciones.map((o) => o.textContent?.trim())).toEqual([
        'Cómputos (13 socios)',
        'Rifas (sin socios habilitados)',
      ]);
      expect(opciones[0].getAttribute('aria-disabled')).toBe('false');
      expect(opciones[1].getAttribute('aria-disabled')).toBe('true');
    });
  });

  describe('revisión visual por roles (02/12): asistente', () => {
    it('R13: si falla la verificación del preaviso ofrece Reintentar y vuelve a consultar', () => {
      component.pasoActual = 3;
      component.fecha = '2026-12-12';
      component.horaInicio = '20:30';
      eventoServiceSpy.verificarPreaviso.and.returnValue(throwError(() => ({ status: 0 })));
      component.onFechaHoraChange();
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const reintentar = root.querySelector<HTMLButtonElement>('.btn-reintentar-preaviso');
      expect(reintentar).not.toBeNull();
      expect(root.textContent).toContain('No se pudo calcular la anticipación');

      eventoServiceSpy.verificarPreaviso.and.returnValue(
        of({ dias_habiles: 4, permite_obligatoria: true, mensaje: 'Anticipación de 4 día(s) hábil(es).' })
      );
      reintentar?.click();
      fixture.detectChanges();
      expect(eventoServiceSpy.verificarPreaviso).toHaveBeenCalledTimes(2);
      expect(root.querySelector('.btn-reintentar-preaviso')).toBeNull();
      expect(root.querySelector<HTMLInputElement>('input[name="esObligatoria"]')?.disabled).toBeFalse();
    });

    it('R15: la columna de acciones se llama «Acciones» y los encabezados van en mayúsculas como las otras tablas', () => {
      component.seleccionarCategoria('REUNION');
      component.seleccionarTipo('DE_GRUPO');
      component.pasoActual = 4;
      component.onCriterioChange('GRUPO');
      component.grupoTexto = '58';
      component.consultarPreviewGrupos();
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      const encabezados = Array.from(root.querySelectorAll<HTMLElement>('.aveit-preview-table th'));
      expect(encabezados[encabezados.length - 1].textContent?.trim()).toBe('Acciones');
      expect(root.querySelector('.aveit-preview-table td[data-label="Acciones"] .btn-quitar')).not.toBeNull();
      for (const th of encabezados) {
        expect(getComputedStyle(th).textTransform).withContext(th.textContent || '').toBe('uppercase');
      }
    });

    it('R10: «Ver convocados» queda alineado con el campo de grupos y dentro de la fila', () => {
      component.pasoActual = 4;
      component.onCriterioChange('GRUPO');
      fixture.detectChanges();
      const root = fixture.nativeElement as HTMLElement;
      root.style.display = 'block';
      root.style.width = '900px';
      document.body.appendChild(root);
      try {
        const fila = root.querySelector('.aveit-grupo-row') as HTMLElement;
        const caja = fila.querySelector('.mat-form-field-flex') as HTMLElement;
        const boton = fila.querySelector('.btn-preview-grupos') as HTMLElement;
        const [c, b, f] = [caja.getBoundingClientRect(), boton.getBoundingClientRect(), fila.getBoundingClientRect()];
        const centro = (r: DOMRect) => r.top + r.height / 2;
        expect(Math.abs(centro(c) - centro(b))).toBeLessThanOrEqual(2);
        expect(b.right).toBeLessThanOrEqual(f.right + 0.5);
      } finally {
        root.remove();
      }
    });
  });

  describe('R9: catálogo de grupos del criterio «Por grupo»', () => {
    function abrirSelectorGrupos(): HTMLElement[] {
      component.seleccionarCategoria('REUNION');
      component.seleccionarTipo('DE_GRUPO');
      component.pasoActual = 4;
      component.onCriterioChange('GRUPO');
      fixture.detectChanges();
      const trigger = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>(
        'mat-select[name="gruposSeleccionados"] .mat-select-trigger'
      );
      expect(trigger).withContext('selector de grupos').not.toBeNull();
      trigger?.click();
      fixture.detectChanges();
      return Array.from(document.querySelectorAll<HTMLElement>('.cdk-overlay-container mat-option'));
    }

    it('ofrece los grupos convocables con su cantidad de socios, sin campo de texto libre', () => {
      const opciones = abrirSelectorGrupos();
      expect(eventoServiceSpy.gruposConvocables).toHaveBeenCalledTimes(1);
      expect(opciones.map((o) => o.textContent?.trim())).toEqual([
        'G57 (sin socios habilitados)',
        'G58 (6 socios)',
        'G59 (1 socio)',
      ]);
      expect(opciones[0].getAttribute('aria-disabled')).toBe('true');
      expect(opciones[1].getAttribute('aria-disabled')).toBe('false');
      expect((fixture.nativeElement as HTMLElement).querySelector('input[name="grupoTexto"]')).toBeNull();
    });

    it('elegir varios grupos arma el mismo criterio que acepta la API («58, 59»)', () => {
      const opciones = abrirSelectorGrupos();
      opciones[2].click();
      opciones[1].click();
      fixture.detectChanges();
      expect(component.gruposSeleccionados).toEqual([58, 59]);
      expect(component.grupoTexto).toBe('58, 59');

      component.consultarPreviewGrupos();
      const payload = eventoServiceSpy.vistaPreviaConvocados.calls.mostRecent().args[0];
      expect(payload.grupo_convocado).toBe('58, 59');
    });

    it('si el catálogo falla, avisa con una notificación', () => {
      eventoServiceSpy.gruposConvocables.and.returnValue(
        throwError(() => ({ status: 500, error: { detail: 'Error' } }))
      );
      notificationsSpy.error.calls.reset();
      component.ngOnInit();
      expect(component.grupos).toEqual([]);
      expect(notificationsSpy.error).toHaveBeenCalledTimes(1);
    });
  });

  describe('última revisión (03/12): asistente', () => {
    beforeEach(() => {
      component.convocadosPreview = [...mockConvocados];
      component.excluidosIds = [];
    });

    it('N8: «Quitar» pide confirmación con el nombre del socio y, si se cancela, no quita a nadie', () => {
      dialogSpy.open.and.returnValue({ afterClosed: () => of(undefined) } as never);
      component.quitarConvocado(10);

      expect(dialogSpy.open).toHaveBeenCalledTimes(1);
      const data = dialogSpy.open.calls.mostRecent().args[1]?.data as {
        titulo: string;
        mensaje: string;
        confirmLabel: string;
        confirmTone: string;
      };
      expect(data.titulo).toBe('Quitar convocado');
      expect(data.mensaje).toContain('Perez, Ana');
      expect(data.confirmLabel).toBe('Quitar');
      expect(data.confirmTone).toBe('danger');
      expect(component.convocadosPreview.map((c) => c.socio_id)).toEqual([10, 11]);
      expect(component.excluidosIds).toEqual([]);
    });

    it('N8: al confirmar, quita al socio de la vista previa y lo excluye', () => {
      dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
      component.quitarConvocado(10);

      expect(component.convocadosPreview.map((c) => c.socio_id)).toEqual([11]);
      expect(component.excluidosIds).toEqual([10]);
    });

    it('formatea fechaResumenArt en formato institucional dd/MM/yyyy', () => {
      component.fecha = '2026-12-14';
      component.horaInicio = '19:30';
      expect(component.fechaResumenArt).toBe('14/12/2026');
    });
  });

  describe('notificación central ante fallos de envío de correo al crear evento', () => {
    beforeEach(() => {
      component.seleccionarCategoria('REUNION');
      component.seleccionarTipo('DE_GRUPO');
      component.titulo = 'Reunión G58';
      component.modalidad = 'PRESENCIAL_SEDE';
      component.lugar = 'Sede AVEIT';
      component.fecha = '2026-12-20';
      component.horaInicio = '19:00';
      component.criterio = 'GRUPO';
      component.grupoTexto = 'G58';
      component.convocadosPreview = [...mockConvocados];
      component.pasoActual = 5;
      fixture.detectChanges();
      dialogSpy.open.and.returnValue({ afterClosed: () => of({ confirmed: true }) } as never);
    });

    it('muestra error en el centro de notificaciones cuando falla el envío total de correos al guardar y notificar', () => {
      const mensajeError =
        'El evento se registró, pero falló el envío del correo de convocatoria (2 pendientes de reintento) por error de autenticación con el servidor de correo.';
      eventoServiceSpy.crearEvento.and.returnValue(
        of({
          id: 56,
          titulo: 'Reunión G58',
          categoria: 'REUNION',
          tipo: 'DE_GRUPO',
          modalidad: 'PRESENCIAL_SEDE',
          fecha_programada: '2026-12-20T19:00:00',
          estado: 'NOTIFICADO',
          modo_convocatoria: 'GRUPO',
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
        })
      );
      const emitSpy = spyOn(component.guardado, 'emit');

      component.guardarYNotificar();

      expect(notificationsSpy.error).toHaveBeenCalledWith(mensajeError);
      expect(notificationsSpy.success).not.toHaveBeenCalled();
      expect(emitSpy).toHaveBeenCalledWith(jasmine.objectContaining({ notificado: true }));
    });

    it('muestra advertencia en el centro de notificaciones cuando el envío de correos falla parcialmente', () => {
      const mensajeWarning =
        'El evento se registró, pero 1 correo de convocatoria quedó pendiente de reintento por no se pudo conectar con el servidor de correo.';
      eventoServiceSpy.crearEvento.and.returnValue(
        of({
          id: 57,
          titulo: 'Reunión G58',
          categoria: 'REUNION',
          tipo: 'DE_GRUPO',
          modalidad: 'PRESENCIAL_SEDE',
          fecha_programada: '2026-12-20T19:00:00',
          estado: 'NOTIFICADO',
          modo_convocatoria: 'GRUPO',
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
        })
      );

      component.guardarYNotificar();

      expect(notificationsSpy.warning).toHaveBeenCalledWith(mensajeWarning);
      expect(notificationsSpy.success).not.toHaveBeenCalled();
    });
  });
});
