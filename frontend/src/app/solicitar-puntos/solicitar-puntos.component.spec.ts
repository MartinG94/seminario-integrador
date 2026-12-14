import { HttpClientTestingModule } from '@angular/common/http/testing';
import { ComponentsModule } from '../components/components.module';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { RouterTestingModule } from '@angular/router/testing';
import { of, throwError } from 'rxjs';

import { AntecedenteT03DTO, ExpedienteApiService, SolicitudMonitoreo, SolicitudT01 } from '../services/expediente-api.service';
import { PadronApiService } from '../services/padron-api.service';
import { NotificationService } from '../services/notification.service';
import { SolicitudDetalleDialogComponent } from './solicitud-detalle-dialog/solicitud-detalle-dialog.component';
import { SolicitarPuntosComponent } from './solicitar-puntos.component';

describe('SolicitarPuntosComponent', () => {
  let component: SolicitarPuntosComponent;
  let notifications: jasmine.SpyObj<NotificationService>;
  let fixture: ComponentFixture<SolicitarPuntosComponent>;
  let expediente: jasmine.SpyObj<ExpedienteApiService>;
  let padron: jasmine.SpyObj<PadronApiService>;
  let dialog: jasmine.SpyObj<MatDialog>;

  const draft: SolicitudT01 = {
    id: 'draft-1',
    estado: 'DRAFT',
    solicitante: 1,
    destinatario_socio_id: 7,
    destinatarios_socios_ids: [7],
    tipo_accion: 'SANCTION',
    titulo: 'Título causa',
    causal: '',
    puntos: -1,
    motivo: 'Motivo',
    razon: 'Razón',
    reglamentos_respaldantes: [],
    anexo_fecha: null,
    anexo_lugar: '',
    anexo_relato: '',
    anexo_testigos: '',
    snapshot_destinatario: null,
    snapshots_destinatarios: [],
    snapshot_emitido: null,
    numero_expediente: null,
    created_at: '',
    updated_at: '',
    issued_at: null,
  };

  const mockSolicitudes: SolicitudMonitoreo[] = [
    {
      id: 'draft-1',
      numero: 'T01-001',
      numero_expediente: null,
      fecha: '2026-03-01T10:00:00Z',
      estado: 'DRAFT',
      tipo_accion: 'SANCTION',
      puntos: -1,
      titulo: 'Borrador 1',
      motivo: 'Motivo borrador',
      causal: 'Causal borrador',
      razon: 'Razón borrador',
      reglamentos_respaldantes: ['Estatuto AVEIT'],
      anexo_fecha: '2026-03-01',
      anexo_lugar: 'Sede AVEIT',
      anexo_relato: 'Relato anexo',
      anexo_testigos: 'Testigo 1',
      destinatarios_socios_ids: [7],
      estado_procesal: 'borrador',
      estado_procesal_display: 'Borrador',
      involucrados: [{ socio_id: 7, numero_socio: 1007, legajo: '777', first_name: 'Ana', last_name: 'Prueba' }],
      resolucion_final: null,
      created_at: '2026-03-01T10:00:00Z',
      issued_at: null,
    },
    {
      id: 'issued-2',
      numero: 'T01-002',
      numero_expediente: '2/2026',
      fecha: '2026-03-02T12:00:00Z',
      estado: 'ISSUED',
      tipo_accion: 'MERIT',
      puntos: 2,
      titulo: 'Mérito 2',
      motivo: 'Motivo emitido',
      causal: 'Causal emitido',
      razon: 'Razón emitida',
      reglamentos_respaldantes: [],
      anexo_fecha: null,
      anexo_lugar: '',
      anexo_relato: '',
      anexo_testigos: '',
      destinatarios_socios_ids: [7, 8],
      estado_procesal: 'en_descargo',
      estado_procesal_display: 'En Descargo',
      involucrados: [
        { socio_id: 7, numero_socio: 1007, legajo: '777', first_name: 'Ana', last_name: 'Prueba' },
        { socio_id: 8, numero_socio: 1008, legajo: '888', first_name: 'Bruno', last_name: 'García' },
      ],
      resolucion_final: null,
      created_at: '2026-03-02T12:00:00Z',
      issued_at: '2026-03-02T12:30:00Z',
    },
  ];

  beforeEach(() => {
    expediente = jasmine.createSpyObj('ExpedienteApiService', [
      'crearBorrador',
      'actualizarBorrador',
      'emitir',
      'obtener',
      'listarReglamentos',
      'listarMisSolicitudes',
      'eliminarBorrador',
      'listarCatalogoAntecedentes',
      'listarAdjuntosT01',
      'subirAdjuntosT01',
      'descargarAdjuntoT01',
      'eliminarAdjuntoT01',
    ]);
    padron = jasmine.createSpyObj('PadronApiService', ['listarSocios']);
    dialog = jasmine.createSpyObj('MatDialog', ['open']);

    expediente.listarCatalogoAntecedentes.and.returnValue(of([]));
    expediente.listarAdjuntosT01.and.returnValue(of([]));
    expediente.subirAdjuntosT01.and.returnValue(of([]));
    expediente.descargarAdjuntoT01.and.returnValue(of(new Blob()));
    expediente.eliminarAdjuntoT01.and.returnValue(of(undefined as unknown as void));

    padron.listarSocios.and.returnValue(
      of([
        {
          socio_id: 7,
          numero_socio: 1007,
          legajo: '777',
          first_name: 'Ana',
          last_name: 'Prueba',
          grupo: 'G57',
          subcomision: { id: 1, name: 'Cómputos' },
          is_active: true,
        },
        {
          socio_id: 8,
          numero_socio: 1008,
          legajo: '888',
          first_name: 'Bruno',
          last_name: 'García',
          grupo: 'G58',
          subcomision: null,
          is_active: true,
        },
      ])
    );
    expediente.crearBorrador.and.returnValue(of(draft));
    expediente.actualizarBorrador.and.returnValue(of(draft));
    expediente.emitir.and.returnValue(
      of({ ...draft, estado: 'ISSUED', numero_expediente: '1/2026', issued_at: '2026-01-01' })
    );
    expediente.listarReglamentos.and.returnValue(of({ reglamentos: ['Estatuto AVEIT Reforma 2026'] }));
    expediente.listarMisSolicitudes.and.returnValue(of(mockSolicitudes));
    expediente.eliminarBorrador.and.returnValue(of(undefined as unknown as void));

    notifications = jasmine.createSpyObj('NotificationService', ['error', 'success', 'info']);
    TestBed.configureTestingModule({
      imports: [
        HttpClientTestingModule,
        ComponentsModule,
        FormsModule,
        ReactiveFormsModule,
        MatAutocompleteModule,
        MatButtonModule,
        MatFormFieldModule,
        MatInputModule,
        MatSelectModule,
        MatDialogModule,
        MatExpansionModule,
        MatIconModule,
        NoopAnimationsModule,
        RouterTestingModule,
      ],
      declarations: [SolicitarPuntosComponent],
      providers: [
        { provide: NotificationService, useValue: notifications },
        { provide: ExpedienteApiService, useValue: expediente },
        { provide: PadronApiService, useValue: padron },
        { provide: MatDialog, useValue: dialog },
      ],
    });
    fixture = TestBed.createComponent(SolicitarPuntosComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('carga lista de socios del padrón', () => {
    expect(component.socios.length).toBe(2);
    expect(component.socios[0].socio_id).toBe(7);
  });

  function urgencyOption(value: string): HTMLInputElement {
    const option = fixture.nativeElement.querySelector(`input[name="urgency"][value="${value}"]`) as HTMLInputElement | null;
    if (!option) throw new Error(`Falta la opción visible de urgencia ${value}.`);
    return option;
  }

  function selectedUrgency(): string {
    const selected = fixture.nativeElement.querySelector('input[name="urgency"]:checked') as HTMLInputElement | null;
    if (!selected) throw new Error('Debe haber un nivel de urgencia seleccionado.');
    return selected.value;
  }

  function selectUrgency(value: string): void {
    tick();
    urgencyOption(value).click();
    fixture.detectChanges();
    tick();
  }

  it('ofrece tres opciones visibles y etiquetadas con Normal seleccionado, sin desplegable', async () => {
    await fixture.whenStable();
    fixture.detectChanges();
    const options: HTMLInputElement[] = Array.from(fixture.nativeElement.querySelectorAll('input[name="urgency"]'));
    expect(options.map(option => option.value)).toEqual(['baja', 'normal', 'urgente']);
    expect(options.map(option => option.closest('label')?.textContent?.trim())).toEqual(['Baja', 'Normal', 'Urgente']);
    expect(fixture.nativeElement.querySelector('.urgency-field legend').textContent.trim()).toBe('Urgencia');
    expect(fixture.nativeElement.querySelector('select#urgencia-solicitud')).toBeNull();
    expect(selectedUrgency()).toBe('normal');
  });

  it('permite elegir desde la etiqueta y mantiene un único nivel incluso al pulsar el ya elegido', fakeAsync(() => {
    tick();
    for (const value of ['urgente', 'baja', 'baja', 'normal']) {
      urgencyOption(value).closest('label')?.click();
      fixture.detectChanges();
      tick();
      expect(selectedUrgency()).toBe(value);
      expect(component.urgency).toBe(value);
      expect(fixture.nativeElement.querySelectorAll('input[name="urgency"]:checked').length).toBe(1);
    }
  }));

  it('bloquea los tres niveles durante la carga sin perder la elección y vuelve a habilitarlos', async () => {
    await fixture.whenStable();
    fixture.detectChanges();
    expect(selectedUrgency()).toBe('normal');
    component.cargando = true;
    fixture.detectChanges();
    await fixture.whenStable();
    for (const value of ['baja', 'normal', 'urgente']) {
      expect(urgencyOption(value).matches(':disabled')).toBeTrue();
      urgencyOption(value).click();
    }
    fixture.detectChanges();
    await fixture.whenStable();
    expect(selectedUrgency()).toBe('normal');
    component.cargando = false;
    fixture.detectChanges();
    await fixture.whenStable();
    urgencyOption('urgente').click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(selectedUrgency()).toBe('urgente');
    expect(urgencyOption('urgente').matches(':disabled')).toBeFalse();
  });

  for (const urgency of ['baja', 'urgente'] as const) {
    it(`envía y conserva la urgencia ${urgency} al guardar y actualizar un borrador`, fakeAsync(() => {
      expediente.crearBorrador.and.returnValue(of({ ...draft, urgencia: urgency }));
      expediente.actualizarBorrador.and.returnValue(of({ ...draft, urgencia: urgency }));
      selectUrgency(urgency);
      component.guardarBorrador();
      fixture.detectChanges();
      tick();
      expect(expediente.crearBorrador).toHaveBeenCalledWith(jasmine.objectContaining({ urgencia: urgency }));
      expect(selectedUrgency()).toBe(urgency);
      component.guardarBorrador();
      expect(expediente.actualizarBorrador).toHaveBeenCalledWith('draft-1', jasmine.objectContaining({ urgencia: urgency }));
    }));
  }

  it('retoma un borrador urgente y lo emite conservando su urgencia y bloqueando el selector', fakeAsync(() => {
    spyOn(window, 'scrollTo');
    expediente.actualizarBorrador.and.returnValue(of({ ...draft, urgencia: 'urgente' as const }));
    expediente.emitir.and.returnValue(of({ ...draft, urgencia: 'urgente' as const, estado: 'ISSUED', numero_expediente: '1/2026' }));
    component.continuarEdicion({ ...mockSolicitudes[0], urgencia: 'urgente' });
    fixture.detectChanges();
    tick();
    expect(selectedUrgency()).toBe('urgente');
    component.emitirT01();
    fixture.detectChanges();
    tick();
    expect(expediente.actualizarBorrador).toHaveBeenCalledWith('draft-1', jasmine.objectContaining({ urgencia: 'urgente' }));
    expect(expediente.emitir).toHaveBeenCalledWith('draft-1');
    expect(selectedUrgency()).toBe('urgente');
    expect(urgencyOption('urgente').matches(':disabled')).toBeTrue();
  }));

  it('vuelve a Normal al iniciar otra solicitud o retomar un borrador sin urgencia', fakeAsync(() => {
    spyOn(window, 'scrollTo');
    selectUrgency('baja');
    component.resetearFormulario();
    fixture.detectChanges();
    tick();
    expect(selectedUrgency()).toBe('normal');
    selectUrgency('urgente');
    component.continuarEdicion(mockSolicitudes[0]);
    fixture.detectChanges();
    tick();
    expect(selectedUrgency()).toBe('normal');
  }));

  it('conserva la urgencia seleccionada si falla el guardado', fakeAsync(() => {
    expediente.crearBorrador.and.returnValue(throwError(() => ({ status: 500 })));
    selectUrgency('urgente');
    component.guardarBorrador();
    fixture.detectChanges();
    tick();
    expect(selectedUrgency()).toBe('urgente');
    expect(urgencyOption('urgente').matches(':disabled')).toBeFalse();
  }));

  it('muestra inmediatamente el número canónico devuelto al guardar', fakeAsync(() => {
    const numberedDraft = { ...draft, numero_expediente: null };
    expediente.crearBorrador.and.returnValue(of(numberedDraft));
    component.guardarBorrador();
    fixture.detectChanges();
    tick();
    expect(component.numeroExpediente).toBeNull();
    expect(notifications.success).toHaveBeenCalledWith('Borrador guardado.');
    expect(fixture.nativeElement.textContent).toContain('Borrador sin número');
  }));

  it('conserva la opción de puntos al recibir decimales serializados por Django', async () => {
    await fixture.whenStable();
    expediente.crearBorrador.and.returnValue(of({ ...draft, puntos: '-1.00' }));
    component.guardarBorrador();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(component.puntosSeleccionados).toBe(-1);
    expect(component.puntosTexto).toBe('-1.0 pts');
    component.guardarBorrador();
    expect(expediente.actualizarBorrador).toHaveBeenCalledWith('draft-1', jasmine.objectContaining({ puntos: -1 }));
  });

  it('normaliza decimales REST al mismo paso de puntaje al recuperar un borrador', () => {
    const cases: Array<[number | string, number]> = [
      [-1, -1], ['-1.00', -1], [-0.25, -0.25], ['0.25', 0.25],
      [1.5, 1.5], ['1.50', 1.5],
    ];
    for (const [received, expected] of cases) {
      component.continuarEdicion({ ...mockSolicitudes[0], puntos: received as number });
      expect(component.puntosSeleccionados).toBe(expected);
    }
  });

  it('muestra la columna Grupo y los grupos de los socios seleccionados en la tabla', () => {
    component.agregarSocio(component.socios[0]);
    fixture.detectChanges();

    const tableHeaders = fixture.nativeElement.querySelectorAll('th');
    const headerTexts = Array.from(tableHeaders).map((th: any) => th.textContent.trim());
    expect(headerTexts).toContain('Grupo');

    const tableCells = fixture.nativeElement.querySelectorAll('td');
    const cellTexts = Array.from(tableCells).map((td: any) => td.textContent.trim());
    expect(cellTexts).toContain('G57');
  });

  it('agrega socios seleccionados a la lista', () => {
    component.agregarSocio(component.socios[0]);
    expect(component.sociosSeleccionados.length).toBe(1);
    expect(component.sociosSeleccionados[0].socio_id).toBe(7);
  });

  it('evita duplicados al intentar agregar el mismo socio dos veces', () => {
    component.agregarSocio(component.socios[0]);
    component.agregarSocio(component.socios[0]);
    expect(component.sociosSeleccionados.length).toBe(1);
  });

  it('permite eliminar un socio de la lista de seleccionados', () => {
    component.agregarSocio(component.socios[0]);
    component.agregarSocio(component.socios[1]);
    expect(component.sociosSeleccionados.length).toBe(2);
    component.eliminarSocio(7);
    expect(component.sociosSeleccionados.length).toBe(1);
    expect(component.sociosSeleccionados[0].socio_id).toBe(8);
  });

  it('no muestra coincidencias con menos de tres caracteres', () => {
    component.filtrarSocios('Pr');
    expect(component.sociosFiltrados).toEqual([]);
  });

  it('filtra por legajo y por nombre o apellido excluyendo los ya seleccionados', () => {
    component.filtrarSocios('777');
    expect(component.sociosFiltrados.map(socio => socio.socio_id)).toEqual([7]);
    component.agregarSocio(component.socios[0]);
    component.filtrarSocios('777');
    expect(component.sociosFiltrados).toEqual([]);
  });

  it('filtra por número institucional sin confundirlo con el legajo', () => {
    component.filtrarSocios('1007');
    expect(component.sociosFiltrados.map(socio => socio.socio_id)).toEqual([7]);
    expect(component.sociosFiltrados[0].numero_socio).toBe(1007);
    expect(component.sociosFiltrados[0].legajo).toBe('777');
  });

  it('deshabilita el control cuando el expediente está emitido', () => {
    component.estado = 'ISSUED';
    component.sincronizarEstadoSocio();
    fixture.detectChanges();
    expect(component.socioBusqueda.disabled).toBeTrue();
  });

  it('guarda por POST y luego por PATCH, sin exigir anexo', () => {
    component.agregarSocio(component.socios[0]);
    component.guardarBorrador();
    expect(expediente.crearBorrador).toHaveBeenCalled();
    component.guardarBorrador();
    expect(expediente.actualizarBorrador).toHaveBeenCalledWith('draft-1', jasmine.any(Object));
    expect(notifications.success).toHaveBeenCalledWith('Borrador guardado.');
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).not.toContain('Borrador guardado.');
  });

  it('emite usando el id del borrador y bloquea el estado ISSUED', () => {
    component.titulo = 'Título de prueba';
    component.agregarSocio(component.socios[0]);
    component.razon = 'Motivo de prueba';
    component.reglamentosSeleccionados = ['Estatuto - Art. 14: Deberes de los socios'];
    component.emitirT01();
    expect(expediente.emitir).toHaveBeenCalledWith('draft-1');
    expect(component.estado).toBe('ISSUED');
    expect(component.numeroExpediente).toBe('1/2026');
    expect(notifications.success).toHaveBeenCalledWith('Exp 1/2026.');
  });

  it('valida que se seleccione como mínimo un artículo de algún reglamento antes de emitir', () => {
    component.titulo = 'Título de prueba';
    component.agregarSocio(component.socios[0]);
    component.razon = 'Motivo de prueba';
    component.reglamentosSeleccionados = [];
    component.emitirT01();
    expect(notifications.error).toHaveBeenCalledOnceWith('Seleccioná al menos un artículo del reglamento respaldante.');
    expect(expediente.crearBorrador).not.toHaveBeenCalled();
    expect(expediente.emitir).not.toHaveBeenCalled();
  });

  it('muestra errores del backend', () => {
    expediente.crearBorrador.and.returnValue(throwError(() => ({ error: { detail: 'No autorizado' } })));
    component.guardarBorrador();
    expect(notifications.error).toHaveBeenCalledOnceWith('No autorizado');
  });

  it('muestra un mensaje seguro para errores 500', () => {
    expediente.crearBorrador.and.returnValue(
      throwError(() => ({ status: 500, error: '<pre>traceback</pre>' }))
    );
    component.guardarBorrador();
    expect(notifications.error).toHaveBeenCalledOnceWith('El servicio no está disponible en este momento. Intentá nuevamente más tarde.');
  });

  it('no trata una respuesta string o HTML como objeto de errores', () => {
    expediente.crearBorrador.and.returnValue(
      throwError(() => ({ status: 400, error: '<html>Error interno</html>' }))
    );
    component.guardarBorrador();
    expect(notifications.error).toHaveBeenCalledOnceWith('No se pudo completar la operación.');
  });

  // ==========================================
  // Pruebas TS-75.5: Panel Mis Solicitudes T01
  // ==========================================

  it('notifica la validación de emisión sin crear un borrador ni insertar una alerta', () => {
    component.titulo = '';
    component.emitirT01();
    fixture.detectChanges();
    expect(notifications.error).toHaveBeenCalledOnceWith('Indica el título de la solicitud.');
    expect(expediente.crearBorrador).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).not.toContain('Indica el título de la solicitud.');
  });

  it('notifica un fallo de solicitudes y conserva un botón de reintento', () => {
    expediente.listarMisSolicitudes.and.returnValue(throwError(() => ({ status: 500 })));
    component.cargarMisSolicitudes();
    component.setTab('creadas');
    fixture.detectChanges();
    expect(notifications.error).toHaveBeenCalledWith('No se pudieron cargar las solicitudes iniciadas.');
    expect(fixture.nativeElement.textContent).not.toContain('No se pudieron cargar las solicitudes iniciadas.');
    expect(fixture.nativeElement.querySelector('[aria-label="Reintentar carga de solicitudes"]')).toBeTruthy();
  });

  it('carga la lista de solicitudes al inicializar el componente', () => {
    expect(expediente.listarMisSolicitudes).toHaveBeenCalledWith({ search: undefined, estado: undefined });
    expect(component.misSolicitudes.length).toBe(2);
    expect(component.misSolicitudes[0].id).toBe('draft-1');
  });

  it('filtra solicitudes con debounce al escribir en el buscador', fakeAsync(() => {
    expediente.listarMisSolicitudes.calls.reset();
    component.busquedaControl.setValue('inconducta');
    tick(100);
    expect(expediente.listarMisSolicitudes).not.toHaveBeenCalled();

    tick(250); // Completa el debounceTime(300)
    expect(expediente.listarMisSolicitudes).toHaveBeenCalledWith({ search: 'inconducta', estado: undefined });
  }));

  it('filtra solicitudes inmediatamente al cambiar el estado', () => {
    expediente.listarMisSolicitudes.calls.reset();
    component.estadoFiltro.setValue('DRAFT');
    expect(expediente.listarMisSolicitudes).toHaveBeenCalledWith({ search: undefined, estado: 'DRAFT' });
  });

  it('carga el borrador en el formulario al presionar continuarEdicion y desplaza hacia arriba', () => {
    spyOn(window, 'scrollTo').and.callFake(() => {});
    const borrador = mockSolicitudes[0];

    component.continuarEdicion(borrador);

    expect(component.borradorId).toBe('draft-1');
    expect(component.tabActiva).toBe('nueva');
    expect(component.titulo).toBe('Borrador 1');
    expect(component.causal).toBe('Causal borrador');
    expect(component.tipoAccion).toBe('SANCTION');
    expect(component.puntosSeleccionados).toBe(-1);
    expect(component.razon).toBe('Razón borrador');
    expect(component.anexoFecha).toBe('2026-03-01');
    expect(component.anexoLugar).toBe('Sede AVEIT');
    expect(component.anexoExpandido).toBeTrue();
    expect(component.sociosSeleccionados.length).toBe(1);
    expect(component.sociosSeleccionados[0].socio_id).toBe(7);
    expect(notifications.info).toHaveBeenCalledWith(jasmine.stringContaining('cargado en el formulario'));
    expect(window.scrollTo).toHaveBeenCalled();
  });

  it('ajusta los puntos con las flechas y deriva el tipo de acción del signo', () => {
    expect(component.puntosSeleccionados).toBe(-1);
    expect(component.tipoAccion).toBe('SANCTION');

    component.decrementarPuntos();
    expect(component.puntosSeleccionados).toBe(-1.5);

    component.puntosSeleccionados = -0.5;
    component.incrementarPuntos();
    expect(component.puntosSeleccionados).toBe(-0.25);
    expect(component.puntosTexto).toBe('Llamado de Atención');
    expect(component.tipoAccion).toBe('SANCTION');

    component.incrementarPuntos();
    expect(component.puntosSeleccionados).toBe(0.25);
    expect(component.puntosTexto).toBe('Felicitación');
    expect(component.tipoAccion).toBe('MERIT');

    component.incrementarPuntos();
    expect(component.puntosSeleccionados).toBe(0.5);
    expect(component.puntosTexto).toBe('+0.5 pts');
  });

  it('respeta los límites de la escala de puntos y no permite 0', () => {
    component.puntosSeleccionados = -3;
    expect(component.puedeDecrementarPuntos).toBeFalse();
    component.decrementarPuntos();
    expect(component.puntosSeleccionados).toBe(-3);

    component.puntosSeleccionados = 3;
    expect(component.puedeIncrementarPuntos).toBeFalse();
    component.incrementarPuntos();
    expect(component.puntosSeleccionados).toBe(3);
    expect(component.escalaPuntos).not.toContain(0);
  });

  it('bloquea las flechas de puntos en solicitudes emitidas', () => {
    component.estado = 'ISSUED';
    component.puntosSeleccionados = -1;
    component.incrementarPuntos();
    expect(component.puntosSeleccionados).toBe(-1);
    expect(component.puedeIncrementarPuntos).toBeFalse();
  });

  it('conmuta correctamente entre pestañas (nueva solicitud y solicitudes creadas)', () => {
    expect(component.tabActiva).toBe('nueva');
    component.setTab('creadas');
    expect(component.tabActiva).toBe('creadas');
    component.setTab('nueva');
    expect(component.tabActiva).toBe('nueva');
  });

  it('no ejecuta continuarEdicion si la solicitud ya está en estado ISSUED', () => {
    const emitida = mockSolicitudes[1];
    component.borradorId = null;
    component.continuarEdicion(emitida);
    expect(component.borradorId).toBeNull();
  });

  it('cancela la eliminación de borrador si el usuario rechaza la confirmación', () => {
    component.eliminarBorrador(mockSolicitudes[0]);
    expect(component.modalConfirmacionBorradorAbierto).toBeTrue();
    component.cerrarConfirmacionEliminarBorrador();
    expect(component.modalConfirmacionBorradorAbierto).toBeFalse();
    expect(expediente.eliminarBorrador).not.toHaveBeenCalled();
  });

  it('elimina el borrador, limpia el formulario si coincidía y recarga la lista cuando el usuario confirma', () => {
    expediente.listarMisSolicitudes.calls.reset();
    component.borradorId = 'draft-1';
    component.titulo = 'Borrador 1';

    component.eliminarBorrador(mockSolicitudes[0]);
    expect(component.modalConfirmacionBorradorAbierto).toBeTrue();
    component.confirmarEliminarBorrador();

    expect(component.modalConfirmacionBorradorAbierto).toBeFalse();
    expect(expediente.eliminarBorrador).toHaveBeenCalledWith('draft-1');
    expect(notifications.success).toHaveBeenCalledWith('Borrador eliminado correctamente.');
    expect(component.borradorId).toBeNull();
    expect(component.titulo).toBe('');
    expect(expediente.listarMisSolicitudes).toHaveBeenCalled();
  });

  it('abre el modal de detalle al presionar abrirDetalle sobre una solicitud emitida', () => {
    const emitida = mockSolicitudes[1];
    component.abrirDetalle(emitida);

    expect(component.modalDetalleAbierto).toBeTrue();
    expect(component.solicitudSeleccionada).toBe(emitida);
  });

  it('retorna clases semánticas de badge conformes a DESIGN.md', () => {
    expect(component.obtenerClaseBadge(mockSolicitudes[0])).toBe('badge-mat-rose'); // DRAFT
    expect(component.obtenerClaseBadge(mockSolicitudes[1])).toBe('badge-mat-warning'); // en_descargo

    const solCreada = { ...mockSolicitudes[1], estado_procesal: 'creado' };
    expect(component.obtenerClaseBadge(solCreada)).toBe('badge-mat-info');

    const solEval = { ...mockSolicitudes[1], estado_procesal: 'espera_resolucion' };
    expect(component.obtenerClaseBadge(solEval)).toBe('badge-mat-primary');

    const solEmitida = { ...mockSolicitudes[1], estado_procesal: 'emitido' };
    expect(component.obtenerClaseBadge(solEmitida)).toBe('badge-mat-success');

    const solRechazada = { ...mockSolicitudes[1], estado_procesal: 'rechazado' };
    expect(component.obtenerClaseBadge(solRechazada)).toBe('badge-mat-danger');
  });

  it('formatea correctamente el texto de socios involucrados', () => {
    expect(component.obtenerTextoInvolucrados({ ...mockSolicitudes[0], involucrados: [] })).toBe('Sin socios asignados');
    expect(component.obtenerTextoInvolucrados(mockSolicitudes[0])).toBe('Prueba, Ana');
    expect(component.obtenerTextoInvolucrados(mockSolicitudes[1])).toBe('Prueba, Ana (+1)');
  });

  describe('ordenamiento y tabla interactiva de solicitudes creadas (PB-04 / SCRUM-75)', () => {
    it('alterna el orden ascendente/descendente al hacer clic en la misma columna y cambia columna en caso contrario', () => {
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;

      component.cambiarOrden('numero');
      expect(component.columnaOrden).toBe('numero');
      expect(component.ordenAscendente).toBeFalse();
      expect(component.getIconoOrden('numero')).toBe('arrow_downward');

      component.cambiarOrden('numero');
      expect(component.ordenAscendente).toBeTrue();
      expect(component.getIconoOrden('numero')).toBe('arrow_upward');

      component.cambiarOrden('titulo');
      expect(component.columnaOrden).toBe('titulo');
      expect(component.ordenAscendente).toBeTrue();
      expect(component.getIconoOrden('numero')).toBe('swap_vert');
      expect(component.getIconoOrden('titulo')).toBe('arrow_upward');
    });

    it('ordena correctamente por número, título, involucrados, fecha, puntos, urgencia y estado', () => {
      component.misSolicitudes = [
        {
          ...mockSolicitudes[0],
          id: '1',
          numero: 'T01-002',
          numero_expediente: '2/2026',
          titulo: 'B - Falta a reunión',
          involucrados: [mockSolicitudes[0].involucrados[0]],
          fecha: '2026-05-10T10:00:00Z',
          puntos: -1,
          urgencia: 'normal',
          estado_procesal: 'creado'
        },
        {
          ...mockSolicitudes[1],
          id: '2',
          numero: 'T01-001',
          numero_expediente: '1/2026',
          titulo: 'A - Felicitación aniversario',
          involucrados: [...mockSolicitudes[1].involucrados],
          fecha: '2026-06-01T10:00:00Z',
          puntos: 2,
          urgencia: 'urgente',
          estado_procesal: 'emitido'
        }
      ];

      // Orden por número asc
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;
      let ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].numero_expediente).toBe('1/2026');
      expect(ordenadas[1].numero_expediente).toBe('2/2026');

      // Orden por título asc
      component.columnaOrden = 'titulo';
      component.ordenAscendente = true;
      ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].titulo).toContain('A -');
      expect(ordenadas[1].titulo).toContain('B -');

      // Orden por involucrados asc y desc
      component.columnaOrden = 'involucrados';
      component.ordenAscendente = true;
      ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].involucrados.length).toBe(1);
      component.ordenAscendente = false;
      ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].involucrados.length).toBe(2);

      // Orden por puntos asc
      component.columnaOrden = 'puntos';
      component.ordenAscendente = true;
      ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].puntos).toBe(-1);
      expect(ordenadas[1].puntos).toBe(2);

      // Orden por urgencia desc (urgente > normal)
      component.columnaOrden = 'urgencia';
      component.ordenAscendente = false;
      ordenadas = component.misSolicitudesOrdenadas;
      expect(ordenadas[0].urgencia).toBe('urgente');
    });

    it('ordena números canónicos por año y correlativo, no alfabéticamente', () => {
      component.misSolicitudes = [
        { ...mockSolicitudes[0], numero_expediente: 'EXP-0010/2025' },
        { ...mockSolicitudes[1], numero_expediente: 'EXP-0002/2026' },
        { ...mockSolicitudes[0], id: 'historico', numero_expediente: null },
      ];
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;
      expect(component.misSolicitudesOrdenadas.map(s => s.numero_expediente)).toEqual([
        'EXP-0010/2025', 'EXP-0002/2026', null
      ]);
    });

    it('abre detalle al presionar Enter o Espacio en onTableKeyDown', () => {
      spyOn(component, 'abrirDetalle');
      const sol = mockSolicitudes[0];

      const enterEvent = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true });
      component.onTableKeyDown(enterEvent, sol);
      expect(component.abrirDetalle).toHaveBeenCalledWith(sol);

      const spaceEvent = new KeyboardEvent('keydown', { key: ' ', cancelable: true });
      component.onTableKeyDown(spaceEvent, sol);
      expect(component.abrirDetalle).toHaveBeenCalledTimes(2);
    });

    it('renderiza el encabezado sin la columna Creador y abre detalle al hacer click en fila u ojito', () => {
      component.tabActiva = 'creadas';
      component.cargandoSolicitudes = false;
      component.failedToLoadRequests = false;
      component.misSolicitudes = [...mockSolicitudes];
      fixture.detectChanges();

      const thElements = fixture.nativeElement.querySelectorAll('.explorer-table-container thead th');
      const headerTexts = Array.from(thElements).map((el: any) => el.textContent.trim());
      
      // Debe contener EXP, TÍTULO, INVOLUCRADOS, FECHA, PUNTOS, URGENCIA, ESTADO, ACCIONES
      expect(headerTexts.some((t: string) => t.includes('Exp.'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Título'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Involucrados'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Fecha'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Puntos'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Urgencia'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Estado'))).toBeTrue();
      expect(headerTexts.some((t: string) => t.includes('Acciones'))).toBeTrue();

      // Mandato explícito: NO debe contener columna Creador
      expect(headerTexts.some((t: string) => t.toLowerCase().includes('creador'))).toBeFalse();

      // Clic en la fila debe disparar abrirDetalle
      spyOn(component, 'abrirDetalle');
      const rows = fixture.nativeElement.querySelectorAll('.explorer-table-container tbody tr');
      expect(rows.length).toBeGreaterThan(0);
      (rows[0] as HTMLElement).click();
      expect(component.abrirDetalle).toHaveBeenCalledWith(component.misSolicitudesOrdenadas[0]);

      // Clic en el botón ojito
      const ojitoBtn = rows[0].querySelector('.btn-just-icon') as HTMLElement;
      expect(ojitoBtn).toBeTruthy();
      ojitoBtn.click();
      expect(component.abrirDetalle).toHaveBeenCalledTimes(2);
    });
  });

  describe('selección y filtrado de reglamentos vigentes (Milestone 5)', () => {
    it('carga articulos y reglamentos vigentes desde el backend en ngOnInit', () => {
      expect(expediente.listarReglamentos).toHaveBeenCalled();
      expect(component.reglamentosDisponibles).toEqual(['Estatuto AVEIT Reforma 2026']);
    });

    it('permite filtrar la lista de reglamentos por término de búsqueda', () => {
      component.reglamentosDisponibles = [
        'Reglamento Interno - Art. 10: Inconducta en reuniones',
        'Reglamento Interno - Art. 12: Inasistencia a asambleas',
        'Estatuto - Art. 25: Deberes societarios'
      ];
      component.filtroReglamentos = 'Art. 12';
      expect(component.reglamentosFiltrados).toEqual([
        'Reglamento Interno - Art. 12: Inasistencia a asambleas'
      ]);

      component.filtroReglamentos = 'Estatuto';
      expect(component.reglamentosFiltrados).toEqual([
        'Estatuto - Art. 25: Deberes societarios'
      ]);
    });

    it('conserva los reglamentos ya seleccionados en la lista aunque no coincidan con la búsqueda activa', () => {
      component.reglamentosDisponibles = [
        'Reglamento Interno - Art. 10: Inconducta en reuniones',
        'Reglamento Interno - Art. 12: Inasistencia a asambleas',
        'Estatuto - Art. 25: Deberes societarios'
      ];
      component.reglamentosSeleccionados = ['Estatuto - Art. 25: Deberes societarios'];
      component.filtroReglamentos = 'Art. 10';

      const filtrados = component.reglamentosFiltrados;
      expect(filtrados).toContain('Reglamento Interno - Art. 10: Inconducta en reuniones');
      expect(filtrados).toContain('Estatuto - Art. 25: Deberes societarios');
    });

    it('permite alternar, remover y limpiar reglamentos seleccionados', () => {
      const art1 = 'Reglamento Interno - Art. 10';
      const art2 = 'Estatuto - Art. 25';

      component.toggleReglamento(art1);
      expect(component.reglamentosSeleccionados).toEqual([art1]);

      component.toggleReglamento(art2);
      expect(component.reglamentosSeleccionados).toEqual([art1, art2]);

      component.removerReglamento(art1);
      expect(component.reglamentosSeleccionados).toEqual([art2]);

      component.limpiarReglamentos();
      expect(component.reglamentosSeleccionados).toEqual([]);
    });

    it('limpia el filtro y la selección al resetear el formulario', () => {
      component.filtroReglamentos = 'búsqueda';
      component.reglamentosSeleccionados = ['Reglamento Interno - Art. 10'];
      component.resetearFormulario();

      expect(component.filtroReglamentos).toBe('');
      expect(component.reglamentosSeleccionados).toEqual([]);
    });

    it('permite combinar artículos del Estatuto y del Reglamento Interno en el catálogo modal y desplegar su texto completo desde los chips', () => {
      const est1 = 'Estatuto - Art. 14 Inc. a: Es deber de todo socio activo asistir a las asambleas.';
      const est2 = 'Estatuto - Art. 25: Obligaciones generales del socio.';
      const reg1 = 'Reglamento Interno - Art. 5: Puntualidad en reuniones de subcomisión.';
      component.reglamentosDisponibles = [est1, est2, reg1];

      component.abrirModalReglamentos();
      expect(component.modalReglamentosAbierto).toBeTrue();

      component.setFiltroDocumentoModal('Estatuto');
      expect(component.articulosModalFiltrados.map(i => i.raw)).toEqual([est1, est2]);

      component.toggleReglamento(est1);
      component.toggleReglamento(est2);
      component.setFiltroDocumentoModal('Reglamento Interno');
      expect(component.articulosModalFiltrados.map(i => i.raw)).toEqual([reg1]);
      component.toggleReglamento(reg1);

      expect(component.contarSeleccionadosPorDocumento('Estatuto')).toBe(2);
      expect(component.contarSeleccionadosPorDocumento('Reglamento Interno')).toBe(1);
      expect(component.reglamentosSeleccionadosCitas.map(c => c.citaCorta)).toEqual([
        'Estatuto · Art. 14 Inc. a',
        'Estatuto · Art. 25',
        'Reglamento Interno · Art. 5'
      ]);

      component.cerrarModalReglamentos();
      expect(component.modalReglamentosAbierto).toBeFalse();

      component.toggleExpandirReglamentoForm(est1);
      expect(component.reglamentoExpandidoFormDetalle?.citaCorta).toBe('Estatuto · Art. 14 Inc. a');
      expect(component.reglamentoExpandidoFormDetalle?.cuerpo).toContain('Es deber de todo socio activo');

      component.toggleExpandirReglamentoForm(est1);
      expect(component.reglamentoExpandidoFormDetalle).toBeNull();
    });

    it('activa el bloqueo de scroll al abrir el modal y lo remueve al cerrar o destruir', fakeAsync(() => {
      component.abrirModalReglamentos();
      fixture.detectChanges();
      tick();
      expect(component.modalReglamentosAbierto).toBeTrue();
      expect(document.body.classList.contains('modal-open-scroll-lock')).toBeTrue();

      component.cerrarModalReglamentos();
      fixture.detectChanges();
      tick();
      expect(component.modalReglamentosAbierto).toBeFalse();
      expect(document.body.classList.contains('modal-open-scroll-lock')).toBeFalse();

      component.abrirModalReglamentos();
      fixture.detectChanges();
      tick();
      expect(document.body.classList.contains('modal-open-scroll-lock')).toBeTrue();
      component.ngOnDestroy();
      expect(document.body.classList.contains('modal-open-scroll-lock')).toBeFalse();
    }));

    it('transfiere el foco al modal y buscador al abrirse y lo restaura al cerrarse', fakeAsync(() => {
      const botonDisparador = document.createElement('button');
      document.body.appendChild(botonDisparador);
      botonDisparador.focus();
      expect(document.activeElement).toBe(botonDisparador);

      component.abrirModalReglamentos();
      fixture.detectChanges();
      tick();

      expect(component.modalReglamentosAbierto).toBeTrue();
      expect(component.modalSearchInput?.nativeElement).toBeTruthy();
      expect(document.activeElement).toBe(component.modalSearchInput!.nativeElement);

      component.cerrarModalReglamentos();
      fixture.detectChanges();
      tick();

      expect(component.modalReglamentosAbierto).toBeFalse();
      expect(document.activeElement).toBe(botonDisparador);
      botonDisparador.remove();
    }));

    it('cierra el modal al hacer clic en el backdrop y permanece abierto al hacer clic dentro del diálogo', fakeAsync(() => {
      component.abrirModalReglamentos();
      fixture.detectChanges();
      tick();

      const dialogEl = fixture.nativeElement.querySelector('.modal-reglamentos-dialog') as HTMLElement;
      expect(dialogEl).toBeTruthy();
      dialogEl.click();
      fixture.detectChanges();
      expect(component.modalReglamentosAbierto).toBeTrue();

      const backdropEl = fixture.nativeElement.querySelector('.modal-reglamentos-backdrop') as HTMLElement;
      expect(backdropEl).toBeTruthy();
      backdropEl.click();
      fixture.detectChanges();
      expect(component.modalReglamentosAbierto).toBeFalse();
    }));

    it('cierra el modal de reglamentos al presionar Escape y desplaza el cuerpo con teclas de flecha', fakeAsync(() => {
      component.abrirModalReglamentos();
      fixture.detectChanges();
      tick();

      const bodyEl = component.modalReglamentosBody?.nativeElement;
      if (bodyEl) {
        let scrollValue = 100;
        Object.defineProperty(bodyEl, 'scrollTop', {
          get: () => scrollValue,
          set: (v: number) => { scrollValue = v; },
          configurable: true
        });
        bodyEl.scrollTop = 100;
        const downEvent = new KeyboardEvent('keydown', { key: 'ArrowDown', cancelable: true });
        component.onModalReglamentosKeydown(downEvent);
        expect(bodyEl.scrollTop).toBe(140);

        const upEvent = new KeyboardEvent('keydown', { key: 'ArrowUp', cancelable: true });
        component.onModalReglamentosKeydown(upEvent);
        expect(bodyEl.scrollTop).toBe(100);
      }

      const escEvent = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true });
      component.onModalReglamentosKeydown(escEvent);
      expect(component.modalReglamentosAbierto).toBeFalse();
    }));
  });

  describe('selector de expedientes referenciados / antecedentes', () => {
    const mockCatalogo: AntecedenteT03DTO[] = [
      { id: 101, numero: '101/2026', titulo: 'Sanción por falta', motivo: 'Inasistencia', puntos: -1, fecha_emision: '2026-02-01', tipo_accion: 'SANCTION', reglamento_invocado: 'Art. 14 inc. a' },
      { id: 102, numero: '102/2026', titulo: 'Mérito voluntariado', motivo: 'Colaboración', puntos: 2, fecha_emision: '2026-02-15', tipo_accion: 'MERIT', reglamento_invocado: 'Art. 25' }
    ];

    it('abre el modal y carga el catálogo de antecedentes cuando no está cargado', () => {
      expediente.listarCatalogoAntecedentes.and.returnValue(of(mockCatalogo));
      component.abrirModalExpedientes();

      expect(component.modalExpedientesAbierto).toBeTrue();
      expect(expediente.listarCatalogoAntecedentes).toHaveBeenCalled();
      expect(component.catalogoExpedientesModal.length).toBe(2);
      expect(component.catalogoExpedientesCargado).toBeTrue();
    });

    it('actualiza y remueve expedientes referenciados seleccionados', () => {
      component.onExpedientesSeleccionadosChange(mockCatalogo);
      expect(component.expedientesReferenciadosSeleccionados.length).toBe(2);

      component.removerExpedienteReferenciado(101);
      expect(component.expedientesReferenciadosSeleccionados.length).toBe(1);
      expect(component.expedientesReferenciadosSeleccionados[0].id).toBe(102);
    });

    it('incluye expedientes_referenciados en el payload del borrador', () => {
      component.onExpedientesSeleccionadosChange(mockCatalogo);
      const p = component['payload']();
      expect(p.expedientes_referenciados).toEqual([101, 102]);
    });

    it('formatea correctamente el número de expediente en solicitudes creadas', () => {
      expect(component.formatSolicitudExpediente(null)).toBe('Borrador sin número');
      expect(component.formatSolicitudExpediente({ estado: 'DRAFT', numero: 'EXP-0001/2026' } as any)).toBe('Borrador sin número');
      expect(component.formatSolicitudExpediente({ estado: 'ISSUED', numero: 'EXP-0001/2026', numero_expediente: null } as any)).toBe('1/2026');
      expect(component.formatSolicitudExpediente({ estado: 'ISSUED', numero: 'EXP-0013/2026', numero_expediente: 'T01-2026-4B07617805E6' } as any)).toBe('13/2026');
      expect(component.formatSolicitudExpediente({ estado: 'ISSUED', numero: 'EXP-0005/2026', numero_expediente: 'EXP-0005/2026' } as any)).toBe('5/2026');
    });
  });

  describe('Pedido de expulsión y adjuntos opcionales T01 (PO 1)', () => {
    it('mapea Pedido de expulsión a puntaje_especial EXPULSION, SANCTION y 0 puntos deshabilitando el stepper', () => {
      component.togglePedidoExpulsion(true);
      expect(component.esPedidoExpulsion).toBeTrue();
      expect(component.tipoAccion).toBe('SANCTION');
      expect(component.puntosTexto).toBe('Pedido de expulsión');
      expect(component.puedeIncrementarPuntos).toBeFalse();
      expect(component.puedeDecrementarPuntos).toBeFalse();

      const p = component['payload']();
      expect(p.puntaje_especial).toBe('EXPULSION');
      expect(p.tipo_accion).toBe('SANCTION');
      expect(p.puntos).toBe(0);

      component.togglePedidoExpulsion(false);
      expect(component.esPedidoExpulsion).toBeFalse();
      expect(component.puntosSeleccionados).toBe(-1);
    });

    it('adjunta archivos válidos y los sube al guardar el borrador', () => {
      const pdf = new File(['contenido'], 'evidencia.pdf', { type: 'application/pdf' });
      expediente.subirAdjuntosT01.and.returnValue(of([{
        id: 'adj-1',
        nombre_original: 'evidencia.pdf',
        content_type: 'application/pdf',
        size_bytes: 9,
        created_at: '2026-12-08T10:00:00Z'
      }]));

      component.onAdjuntosSelected({ target: { files: [pdf], value: '' } } as unknown as Event);
      expect(component.archivosAdjuntosPendientes.length).toBe(1);

      component.guardarBorrador();
      expect(expediente.subirAdjuntosT01).toHaveBeenCalledWith('draft-1', [pdf]);
      expect(component.adjuntosExistentes.length).toBe(1);
      expect(component.archivosAdjuntosPendientes.length).toBe(0);
    });

    it('rechaza adjuntos con extensión inválida mediante NotificationService', () => {
      const exe = new File(['x'], 'script.exe', { type: 'application/octet-stream' });
      component.onAdjuntosSelected({ target: { files: [exe], value: '' } } as unknown as Event);
      expect(notifications.error).toHaveBeenCalledWith('El archivo "script.exe" no tiene un formato válido (PDF, JPG, PNG).');
      expect(component.archivosAdjuntosPendientes.length).toBe(0);
    });
  });
});
