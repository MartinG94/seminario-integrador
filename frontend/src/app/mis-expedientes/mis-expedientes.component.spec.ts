import { ComponentsModule } from '../components/components.module';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { async, ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { SpanishPaginatorIntl } from '../shared/spanish-paginator-intl';
import { environment } from '../../environments/environment';
import { MisExpedientesComponent, mensajeErrorDescarga, nombreArchivoResolucion } from './mis-expedientes.component';
import { NotificationService } from '../services/notification.service';
import { TribunalDataService, Expediente } from '../services/tribunal-data.service';

describe('MisExpedientesComponent', () => {
  let component: MisExpedientesComponent;
  let fixture: ComponentFixture<MisExpedientesComponent>;
  let notifications: jasmine.SpyObj<NotificationService>;
  let http: HttpTestingController;
  const apiUrl = `${environment.apiUrl}/expedientes`;

  beforeEach(async(() => {
    notifications = jasmine.createSpyObj('NotificationService', ['error', 'success', 'info']);
    TestBed.configureTestingModule({
      imports: [HttpClientTestingModule, FormsModule, ComponentsModule, MatPaginatorModule, NoopAnimationsModule],
      declarations: [MisExpedientesComponent],
      providers: [
        TribunalDataService,
        { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
        { provide: NotificationService, useValue: notifications }
      ]
    }).compileComponents();
  }));

  beforeEach(() => {
    fixture = TestBed.createComponent(MisExpedientesComponent);
    component = fixture.componentInstance;
    http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
  });

  it('debe crearse correctamente', () => {
    expect(component).toBeTruthy();
  });

  it('aplica los límites de adjuntos configurados por el Administrador', () => {
    http.match(`${environment.apiUrl}/parametros/adjuntos/`)
      .forEach(req => req.flush({ tamano_maximo_mb: 8, cantidad_maxima: 4 }));
    expect(component.MAX_BYTES).toBe(8 * 1024 * 1024);
    component.tipoDescargo = 'T03_EXTRAORDINARIO';
    expect(component.limiteActual).toBe(4);
    component.tipoDescargo = 'T02_CERTIFICADO';
    expect(component.limiteActual).toBe(3);
  });

  it('notifica validaciones de justificativo sin enviar un descargo inválido', () => {
    const submit = spyOn(TestBed.inject(TribunalDataService), 'enviarDescargo');
    component.expedienteSeleccionado = { id: 'test' } as Expediente;
    component.tipoDescargo = 'T02_CERTIFICADO';
    component.nombreArchivo = '';
    component.archivosSeleccionados = [];
    component.enviarDescargo();
    expect(notifications.error).toHaveBeenCalledWith('Debe adjuntar al menos un documento.');
    component.tipoDescargo = 'T03_EXTRAORDINARIO';
    component.relatoTexto = '';
    component.enviarDescargo();
    expect(notifications.error).toHaveBeenCalledWith('Por favor ingrese el motivo de la justificación.');
    
    // Validar límite superior de 5000 caracteres (decisión del PO, igual al T01)
    component.relatoTexto = 'X'.repeat(5001);
    component.enviarDescargo();
    expect(notifications.error).toHaveBeenCalledWith('El motivo o justificación no puede superar los 5000 caracteres.');
    expect(submit).not.toHaveBeenCalled();
  });

  it('expone el límite de 5000 caracteres y acepta un texto de exactamente ese largo', () => {
    expect(component.MAX_CARACTERES_JUSTIFICACION).toBe(5000);
    const submit = spyOn(TestBed.inject(TribunalDataService), 'enviarDescargo');
    component.expedienteSeleccionado = { id: 'test' } as Expediente;
    component.tipoDescargo = 'T03_EXTRAORDINARIO';
    component.causalSeleccionada = 'Otro';
    component.relatoTexto = 'X'.repeat(5000);
    component.enviarDescargo();
    expect(notifications.error).not.toHaveBeenCalledWith(
      'El motivo o justificación no puede superar los 5000 caracteres.'
    );
    const req = http.expectOne({ method: 'POST', url: `${apiUrl}/test/descargo/` });
    expect(req.request.body.texto.length).toBe(5000);
    req.flush({ detail: 'ok' }, { status: 201, statusText: 'Created' });
    expect(submit).toHaveBeenCalled();
  });

  it('permite alternar causal a Otro y modela descargo como extraordinario', () => {
    component.causalSeleccionada = 'Otro';
    component.onCausalChange();
    expect(component.tipoDescargo).toBe('T03_EXTRAORDINARIO');
    expect(component.limiteActual).toBe(5);

    component.causalSeleccionada = 'Compromiso Laboral Comprobable';
    component.onCausalChange();
    expect(component.tipoDescargo).toBe('T02_CERTIFICADO');
    expect(component.limiteActual).toBe(3);
  });

  it('permite enviar motivo o justificación opcional en justificaciones con certificado (T02)', () => {
    const submit = spyOn(TestBed.inject(TribunalDataService), 'enviarDescargo');
    component.expedienteSeleccionado = { id: 'test-t02' } as Expediente;
    component.tipoDescargo = 'T02_CERTIFICADO';
    component.causalSeleccionada = 'Examen Académico Universitario en UTN FRC';
    component.nombreArchivo = 'certificado.pdf';
    component.relatoTexto = 'Rendí examen de Sistemas Operativos en el turno mañana.';
    component.enviarDescargo();

    const req = http.expectOne({ method: 'POST', url: `${apiUrl}/test-t02/descargo/` });
    expect(req.request.body.tipo).toBe('T02_CERTIFICADO');
    expect(req.request.body.causal).toBe('Examen Académico Universitario en UTN FRC');
    expect(req.request.body.texto).toBe('Rendí examen de Sistemas Operativos en el turno mañana.');
    req.flush({ detail: 'ok' }, { status: 201, statusText: 'Created' });
    expect(submit).toHaveBeenCalled();
  });

  describe('Custodia de Evidencias Protegidas (US S3-04)', () => {
    it('valida límite de hasta 3 comprobantes para causal tipificada considerando evidencias existentes y nuevas', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      component.evidenciasExistentes = [{ id: 10, nombre_original: 'previo.pdf', tamano_bytes: 1024 }];
      const file1 = new File(['1'], 'doc1.pdf', { type: 'application/pdf' });
      const file2 = new File(['2'], 'doc2.pdf', { type: 'application/pdf' });
      const file3 = new File(['3'], 'doc3.pdf', { type: 'application/pdf' });

      // 1 existente + 3 nuevos = 4 > 3
      component.onFileSelected({ target: { files: [file1, file2, file3] } });
      expect(notifications.error).toHaveBeenCalledWith('Solo se admite un máximo de 3 documentos en total.');
      expect(component.archivosSeleccionados.length).toBe(0);
    });

    it('valida límite de 5 MB por archivo', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      const bigFile = new File([''], 'grande.pdf', { type: 'application/pdf' });
      Object.defineProperty(bigFile, 'size', { value: 6 * 1024 * 1024 });

      component.onFileSelected({ target: { files: [bigFile] } });
      expect(notifications.error).toHaveBeenCalledWith('El archivo "grande.pdf" supera el límite de 5 MB.');
      expect(component.archivosSeleccionados.length).toBe(0);
    });

    it('valida formatos permitidos (PDF, JPG, PNG)', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      const exeFile = new File(['test'], 'malicioso.exe', { type: 'application/octet-stream' });

      component.onFileSelected({ target: { files: [exeFile] } });
      expect(notifications.error).toHaveBeenCalledWith('El archivo "malicioso.exe" no tiene un formato válido (PDF, JPG, PNG).');
      expect(component.archivosSeleccionados.length).toBe(0);
    });

    it('rechaza archivos que ya están en custodia (evidenciasExistentes)', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      component.evidenciasExistentes = [{ id: 1, nombre_original: 'comprobante_duplicado.pdf' }];
      const dupFile = new File(['test'], 'comprobante_duplicado.pdf', { type: 'application/pdf' });

      component.onFileSelected({ target: { files: [dupFile] } });
      expect(notifications.error).toHaveBeenCalledWith('El documento "comprobante_duplicado.pdf" ya se encuentra adjunto.');
      expect(component.archivosSeleccionados.length).toBe(0);
    });

    it('rechaza archivos que ya fueron seleccionados en la tanda actual', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      const file = new File(['test'], 'repetido.pdf', { type: 'application/pdf' });
      component.archivosSeleccionados = [file];

      const dupFile = new File(['test'], 'repetido.pdf', { type: 'application/pdf' });
      component.onFileSelected({ target: { files: [dupFile] } });
      expect(notifications.error).toHaveBeenCalledWith('El archivo "repetido.pdf" ya está seleccionado.');
      expect(component.archivosSeleccionados.length).toBe(1);
    });

    it('abre modal propio de confirmación al querer remover un archivo seleccionado y lo elimina si confirma', () => {
      const file1 = new File(['1'], 'doc1.pdf', { type: 'application/pdf' });
      const file2 = new File(['2'], 'doc2.pdf', { type: 'application/pdf' });
      component.tipoDescargo = 'T02_CERTIFICADO';
      component.archivosSeleccionados = [file1, file2];

      component.removerArchivo(0);
      expect(component.modalConfirmacionAbierto).toBeTrue();
      expect(component.modalConfirmacionTitulo).toBe('Quitar archivo');

      component.confirmarAccion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      expect(component.archivosSeleccionados.length).toBe(1);
      expect(component.archivosSeleccionados[0].name).toBe('doc2.pdf');
    });

    it('no remueve un archivo si el usuario cancela en el modal propio', () => {
      const file1 = new File(['1'], 'doc1.pdf', { type: 'application/pdf' });
      component.archivosSeleccionados = [file1];

      component.removerArchivo(0);
      expect(component.modalConfirmacionAbierto).toBeTrue();

      component.cerrarConfirmacion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      expect(component.archivosSeleccionados.length).toBe(1);
    });

    it('abre modal propio y remueve evidencia existente tras confirmación', () => {
      component.evidenciasExistentes = [{ id: 10, nombre_original: 'doc_custodia.pdf' }];

      component.removerEvidenciaExistente(0);
      expect(component.modalConfirmacionAbierto).toBeTrue();
      expect(component.modalConfirmacionTitulo).toBe('Eliminar documento');

      component.confirmarAccion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      expect(component.evidenciasExistentes.length).toBe(0);
      expect(notifications.info).toHaveBeenCalledWith('Documento "doc_custodia.pdf" eliminado del justificativo.');
    });

    it('controla puedeSubirMas ocultando subida al alcanzar límite (3 para T02, 5 para T03)', () => {
      component.tipoDescargo = 'T02_CERTIFICADO';
      component.evidenciasExistentes = [
        { id: 1, nombre_original: 'a.pdf' },
        { id: 2, nombre_original: 'b.pdf' }
      ];
      component.archivosSeleccionados = [new File([''], 'c.pdf')];
      expect(component.totalComprobantes).toBe(3);
      expect(component.puedeSubirMas).toBeFalse();

      component.removerArchivo(0);
      expect(component.modalConfirmacionAbierto).toBeTrue();
      component.confirmarAccion();
      expect(component.totalComprobantes).toBe(2);
      expect(component.puedeSubirMas).toBeTrue();
    });

    it('abre modal propio de confirmación al retirar el descargo y lo procesa al confirmar el servidor', () => {
      const expMock: Expediente = {
        id: 'EXP-1',
        numero: 'EXP-001/2026',
        descargo: { tipo: 'T02_CERTIFICADO', texto: 'test', fecha: '2026-10-10' }
      } as Expediente;

      const eliminarSpy = spyOn(TestBed.inject(TribunalDataService), 'eliminarDescargo');

      component.eliminarDescargo(expMock);
      expect(component.modalConfirmacionAbierto).toBeTrue();
      expect(component.modalConfirmacionTitulo).toBe('Retirar descargo');
      expect(eliminarSpy).not.toHaveBeenCalled();

      component.confirmarAccion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      expect(eliminarSpy).not.toHaveBeenCalled();

      http.expectOne({ method: 'DELETE', url: `${apiUrl}/EXP-1/descargo/` }).flush({ detail: 'ok' });
      expect(eliminarSpy).toHaveBeenCalledWith('EXP-1', jasmine.any(Object));
      expect(notifications.info).toHaveBeenCalledWith(
        'Descargo del expediente 1/2026 retirado. Queda registrado en el historial.'
      );
    });

    it('formatea adecuadamente el tamaño de archivo en bytes', () => {
      expect(component.formatFileSize(500)).toBe('500 B');
      expect(component.formatFileSize(2048)).toBe('2.0 KB');
      expect(component.formatFileSize(1048576 * 2.5)).toBe('2.50 MB');
    });
  });

  describe('Coloreado de Puntos Totales', () => {
    it('retorna clase verde para puntos >= 0', () => {
      expect(component.getColorClasePuntos(10)).toBe('puntos-verde');
      expect(component.getColorClasePuntos(0)).toBe('puntos-verde');
      expect(component.getHeaderClassPuntos(0)).toBe('card-header-success');
    });

    it('retorna clase gris para puntos < 0 y >= -7', () => {
      expect(component.getColorClasePuntos(-1)).toBe('puntos-gris');
      expect(component.getColorClasePuntos(-7)).toBe('puntos-gris');
      expect(component.getHeaderClassPuntos(-5)).toBe('card-header-secondary');
    });

    it('retorna clase amarillo desde el umbral preventivo vigente cuando está activo', () => {
      component.umbrales = { critico: -10, preventivo: -7, preventivoActivo: true };
      expect(component.getColorClasePuntos(-7)).toBe('puntos-amarillo');
      expect(component.getColorClasePuntos(-8)).toBe('puntos-amarillo');
      expect(component.getColorClasePuntos(-9.99)).toBe('puntos-amarillo');
      expect(component.getHeaderClassPuntos(-8)).toBe('card-header-warning');
    });

    it('no resalta el umbral preventivo si la alerta preventiva está inactiva', () => {
      component.umbrales = { critico: -10, preventivo: -2, preventivoActivo: false };
      expect(component.getColorClasePuntos(-8)).toBe('puntos-gris');
      expect(component.getHeaderClassPuntos(-8)).toBe('card-header-secondary');
    });

    it('usa un umbral preventivo configurado distinto de -7', () => {
      component.umbrales = { critico: -10, preventivo: -2, preventivoActivo: true };
      expect(component.getColorClasePuntos(-1)).toBe('puntos-gris');
      expect(component.getColorClasePuntos(-2)).toBe('puntos-amarillo');
    });

    it('retorna clase rojo desde el umbral crítico (-10)', () => {
      expect(component.getColorClasePuntos(-9.5)).not.toBe('puntos-rojo');
      expect(component.getColorClasePuntos(-10)).toBe('puntos-rojo');
      expect(component.getColorClasePuntos(-15)).toBe('puntos-rojo');
      expect(component.getHeaderClassPuntos(-10)).toBe('card-header-danger');
    });
  });

  describe('Ordenamiento de tabla', () => {
    const mockExpedientes: Expediente[] = [
      {
        id: '1',
        numero: 'EXP-2026-002',
        tipo: 'falta',
        socio: 'Juan Perez',
        legajo: '12345',
        motivo: 'Falta a reunión',
        subcomision: 'Deportes',
        puntos: -2,
        estado: 'creado',
        fechaCreacion: '2026-03-01',
        horasRestantes: 72
      },
      {
        id: '2',
        numero: 'EXP-2026-001',
        tipo: 'merito',
        socio: 'Juan Perez',
        legajo: '12345',
        motivo: 'Reconocimiento',
        subcomision: 'Cultura',
        puntos: 5,
        estado: 'emitido',
        fechaCreacion: '2026-02-15',
        horasRestantes: 0
      }
    ];

    beforeEach(() => {
      component.misExpedientes = [...mockExpedientes];
    });

    it('ordena ascendentemente por defecto', () => {
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;
      const ordenados = component.expedientesOrdenados;
      expect(ordenados[0].numero).toBe('EXP-2026-001');
      expect(ordenados[1].numero).toBe('EXP-2026-002');
    });

    it('invierte orden al hacer click en la misma columna', () => {
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;
      component.cambiarOrden('numero');
      expect(component.ordenAscendente).toBeFalse();
      const ordenados = component.expedientesOrdenados;
      expect(ordenados[0].numero).toBe('EXP-2026-002');
      expect(ordenados[1].numero).toBe('EXP-2026-001');
    });

    it('cambia columna y reinicia orden a ascendente', () => {
      component.columnaOrden = 'numero';
      component.ordenAscendente = false;
      component.cambiarOrden('motivo');
      expect(component.columnaOrden).toBe('motivo');
      expect(component.ordenAscendente).toBeTrue();
    });

    it('ordena por involucrados y urgencia', () => {
      const exp1: Expediente = { ...mockExpedientes[0], cantidadSocios: 1, urgencia: 'normal' };
      const exp2: Expediente = { ...mockExpedientes[1], cantidadSocios: 3, urgencia: 'urgente' };
      component.misExpedientes = [exp1, exp2];

      component.columnaOrden = 'involucrados';
      component.ordenAscendente = true;
      expect(component.expedientesOrdenados[0].numero).toBe(exp1.numero);

      component.columnaOrden = 'urgencia';
      component.ordenAscendente = true;
      expect(component.expedientesOrdenados[0].numero).toBe(exp1.numero);
    });

    it('obtiene cantidad de involucrados correctamente', () => {
      const expConSocios: any = { cantidadSocios: 4 };
      expect(component.getCantidadInvolucrados(expConSocios)).toBe(4);

      const expConArray: any = { sociosInvolucrados: [{}, {}] };
      expect(component.getCantidadInvolucrados(expConArray)).toBe(2);

      const expVacio: any = {};
      expect(component.getCantidadInvolucrados(expVacio)).toBe(1);
    });

    it('obtiene badges y etiquetas de urgencia', () => {
      expect(component.getUrgenciaLabel('urgente')).toBe('URGENTE');
      expect(component.getUrgenciaLabel('baja')).toBe('BAJA');
      expect(component.getUrgenciaLabel('normal')).toBe('NORMAL');

      expect(component.getUrgenciaBadgeClass('urgente')).toContain('badge-mat-danger');
      expect(component.getUrgenciaBadgeClass('normal')).toContain('badge-mat-info');

      expect(component.getUrgenciaIcon('urgente')).toBe('priority_high');
      expect(component.getUrgenciaIcon('baja')).toBe('arrow_downward');
      expect(component.getUrgenciaIcon('normal')).toBe('remove');
    });

    it('maneja eventos de teclado en la fila de tabla', () => {
      spyOn(component, 'abrirModalDetalle');
      const exp = mockExpedientes[0];
      const eventEnter = new KeyboardEvent('keydown', { key: 'Enter' });
      const eventEscape = new KeyboardEvent('keydown', { key: 'Escape' });

      component.onTableKeyDown(eventEnter, exp);
      expect(component.abrirModalDetalle).toHaveBeenCalledWith(exp);

      component.onTableKeyDown(eventEscape, exp);
      expect(component.abrirModalDetalle).toHaveBeenCalledTimes(1);
    });
  });

  describe('Temporizador Dinámico y Plazo Preclusivo (S3-02 / CA3)', () => {
    const expEnPlazo: Expediente = {
      id: 'EXP-01',
      numero: 'EXP-001/2026',
      tipo: 'falta',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      motivo: 'Inasistencia',
      subcomision: 'Cómputos',
      puntos: -1,
      estado: 'justificando',
      fechaCreacion: '2026-10-08',
      horasRestantes: 48,
      plazoInicioAt: '2026-10-08T18:00:00-03:00',
      plazoLimiteAt: '2026-10-15T18:00:00-03:00',
      descargoPresentado: false
    };

    it('formatea la fecha y hora exacta del vencimiento (getDeadlineLabel)', () => {
      const label = component.getDeadlineLabel(expEnPlazo);
      expect(label).toContain('Vence:');
      expect(label).toContain('15/10/2026');
      expect(label).toContain('18:00 hs');
    });

    it('calcula el countdown dinámico restante cuando está en plazo (getCountdownLabel)', () => {
      // Fijamos ahoraMs a 2 días y 4 horas antes del vencimiento
      const vencimientoMs = new Date('2026-10-15T18:00:00-03:00').getTime();
      component.ahoraMs = vencimientoMs - (2 * 86400 + 4 * 3600 + 15 * 60) * 1000;

      const countdown = component.getCountdownLabel(expEnPlazo);
      expect(countdown).toBe('2d 04h 15m restantes');
      expect(component.esPlazoVencido(expEnPlazo)).toBeFalse();
    });

    it('detecta plazo vencido y muestra "Plazo expirado" al superar el límite', () => {
      const vencimientoMs = new Date('2026-10-15T18:00:00-03:00').getTime();
      component.ahoraMs = vencimientoMs + 1000; // 1 segundo después

      expect(component.esPlazoVencido(expEnPlazo)).toBeTrue();
      expect(component.getCountdownLabel(expEnPlazo)).toBe('Plazo expirado');
    });

    it('si se venció el plazo de justificación no existe estado justificando (plazo vencido) y pasa a En Revisión', () => {
      const vencimientoMs = new Date('2026-10-15T18:00:00-03:00').getTime();
      component.ahoraMs = vencimientoMs + 1000; // 1 segundo después

      expect(component.esPlazoVencido(expEnPlazo)).toBeTrue();
      expect(component.getEstadoLabel('justificando', expEnPlazo)).toBe('En Revisión');
      expect(component.getEstadoBadgeClass('justificando', expEnPlazo)).toBe('badge-mat-info');
    });

    it('formatea countdown compacto para el badge (getCompactCountdownLabel)', () => {
      const vencimientoMs = new Date('2026-10-15T18:00:00-03:00').getTime();
      component.ahoraMs = vencimientoMs - (2 * 86400 + 4 * 3600 + 15 * 60) * 1000;

      const compact = component.getCompactCountdownLabel(expEnPlazo);
      expect(compact).toBe('2d 04h');
      expect(component.getEstadoLabel('justificando', expEnPlazo)).toBe('Justificando 2d 04h');
    });

    it('abre y cierra el modal de detalle del expediente', () => {
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(component.expedienteDetalle).toBeNull();

      component.abrirModalDetalle(expEnPlazo);
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(component.expedienteDetalle).toBe(expEnPlazo);

      component.cerrarModalDetalle();
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(component.expedienteDetalle).toBeNull();
    });

    it('limpia el timer subscription en ngOnDestroy para evitar memory leaks', () => {
      component.ngOnDestroy();
      expect((component as any).tickerSub).toBeNull();
    });
  });

  describe('Gestión de Justificativos y Auditoría en Modal Detalle', () => {
    const expConDescargo: Expediente = {
      id: 'EXP-99',
      numero: 'EXP-099/2026',
      tipo: 'falta',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      motivo: 'Inasistencia',
      subcomision: 'Cómputos',
      puntos: -1,
      estado: 'revision_resolucion',
      fechaCreacion: '2026-10-01',
      horasRestantes: 0,
      descargoPresentado: true,
      descargo: {
        tipo: 'T02_CERTIFICADO',
        causal: 'Examen Académico Universitario en UTN FRC',
        archivo: 'comprobante.pdf',
        texto: 'Certificado de examen rendido',
        fecha: '2026-10-01'
      },
      logsDescargo: [
        {
          operacion: 'CREACION',
          accionLabel: 'Añadir Justificativo',
          usuario: 'Lucas Gastiaburu (Legajo 74907)',
          timestamp: '01/10/2026 10:00 hs',
          detalle: 'Modalidad T02 (Certificado)'
        }
      ]
    };

    it('abre el modal de añadir justificativo en modo creación', () => {
      const expSinDescargo: Expediente = { ...expConDescargo, descargo: undefined, logsDescargo: [] };
      component.abrirModalDescargo(expSinDescargo);
      expect(component.modalAbierto).toBeTrue();
      expect(component.esEdicion).toBeFalse();
      expect(component.expedienteSeleccionado).toBe(expSinDescargo);
      expect(component.nombreArchivo).toBe('');
    });

    it('abre el modal de editar justificativo precargando los datos existentes', () => {
      component.abrirModalEditarDescargo(expConDescargo);
      expect(component.modalAbierto).toBeTrue();
      expect(component.esEdicion).toBeTrue();
      expect(component.tipoDescargo).toBe('T02_CERTIFICADO');
      expect(component.causalSeleccionada).toBe('Examen Académico Universitario en UTN FRC');
      expect(component.nombreArchivo).toBe('comprobante.pdf');
      expect(component.relatoTexto).toBe('Certificado de examen rendido');
    });

    it('abre el modal de editar justificativo extraordinario precargando causal como Otro', () => {
      const expExtraordinario: Expediente = {
        ...expConDescargo,
        descargo: {
          tipo: 'T03_EXTRAORDINARIO',
          texto: 'Motivos imprevistos',
          fecha: '2026-10-02'
        }
      };
      component.abrirModalEditarDescargo(expExtraordinario);
      expect(component.modalAbierto).toBeTrue();
      expect(component.tipoDescargo).toBe('T03_EXTRAORDINARIO');
      expect(component.causalSeleccionada).toBe('Otro');
      expect(component.relatoTexto).toBe('Motivos imprevistos');
    });

    it('retira el descargo al confirmar en el diálogo propio y tras la respuesta del servidor', () => {
      const dataSpy = spyOn(component.dataService, 'eliminarDescargo').and.callThrough();

      component.eliminarDescargo(expConDescargo);
      expect(component.modalConfirmacionAbierto).toBeTrue();
      expect(dataSpy).not.toHaveBeenCalled();

      component.confirmarAccion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      http.expectOne({ method: 'DELETE', url: `${apiUrl}/EXP-99/descargo/` }).flush({ detail: 'ok' });
      expect(dataSpy).toHaveBeenCalledWith('EXP-99', jasmine.objectContaining({ nombre: jasmine.any(String) }));
    });

    it('no elimina el justificativo si el usuario cancela en el diálogo propio', () => {
      const dataSpy = spyOn(component.dataService, 'eliminarDescargo').and.callThrough();

      component.eliminarDescargo(expConDescargo);
      expect(component.modalConfirmacionAbierto).toBeTrue();

      component.cerrarConfirmacion();
      expect(component.modalConfirmacionAbierto).toBeFalse();
      expect(dataSpy).not.toHaveBeenCalled();
    });

    it('asigna clases badge adecuadas a cada tipo de operación', () => {
      expect(component.getBadgeClaseOperacion('CREACION')).toBe('badge-success');
      expect(component.getBadgeClaseOperacion('EDICION')).toBe('badge-info');
      expect(component.getBadgeClaseOperacion('ELIMINACION')).toBe('badge-danger');
    });
  });

  describe('Descargo versionado contra el backend (SCRUM-49)', () => {
    const expDetalle: Expediente = {
      id: 'EXP-77',
      numero: 'EXP-077/2026',
      tipo: 'falta',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      motivo: 'Inasistencia',
      subcomision: 'Cómputos',
      puntos: -1,
      estado: 'justificando',
      fechaCreacion: '2026-10-01',
      horasRestantes: 48
    } as Expediente;

    const versionesApi = [
      {
        id: 1, numero: 1, operacion: 'PRESENTADO', operacion_display: 'Descargo presentado',
        tipo: 'T03_EXTRAORDINARIO', causal: 'Otro', texto: 'v1', archivo: '', evidencias: [{ id: 'a' }],
        actor: 'SOCIO_74907', socio_id: 1, socio_legajo: '74907', socio_numero: 55555, socio_nombre: 'Lucas Gastiaburu',
        created_at: '2026-10-16T15:30:00-03:00'
      },
      {
        id: 2, numero: 2, operacion: 'CORREGIDO', operacion_display: 'Descargo corregido dentro del plazo',
        tipo: 'T02_CERTIFICADO', causal: 'Examen', texto: '', archivo: 'c.pdf', evidencias: [],
        actor: 'SOCIO_74907', socio_id: 1, socio_legajo: '74907', socio_numero: 55555, socio_nombre: 'Lucas Gastiaburu',
        created_at: '2026-10-16T16:05:00-03:00'
      },
      {
        id: 3, numero: 3, operacion: 'RETIRADO', operacion_display: 'Descargo retirado dentro del plazo',
        tipo: 'T02_CERTIFICADO', causal: 'Examen', texto: '', archivo: 'c.pdf', evidencias: [],
        actor: 'SOCIO_74907', socio_id: 1, socio_legajo: '74907', socio_numero: 55555, socio_nombre: 'Lucas Gastiaburu',
        created_at: '2026-10-16T17:00:00-03:00'
      }
    ];

    it('muestra un guion si el socio no tiene N.º de socio, nunca el legajo (SCRUM-138 A-10)', () => {
      component.abrirModalDetalle(expDetalle);
      http.expectOne({ method: 'GET', url: `${apiUrl}/EXP-77/descargo/versiones/` })
        .flush([{ ...versionesApi[0], socio_numero: null }]);

      expect(component.historialDescargo[0].usuario).toBe('Lucas Gastiaburu (N.º de Socio —)');
    });

    it('carga el historial real del backend al abrir el detalle y lo mapea a la tabla de auditoría', () => {
      component.abrirModalDetalle(expDetalle);
      http.expectOne({ method: 'GET', url: `${apiUrl}/EXP-77/descargo/versiones/` }).flush(versionesApi);

      expect(component.historialDescargo.length).toBe(3);
      const [primera, segunda, tercera] = component.historialDescargo;
      expect(primera.operacion).toBe('CREACION');
      expect(primera.accionLabel).toBe('Descargo presentado');
      // SCRUM-138 A-10: rotula el N.º de socio, no el legajo.
      expect(primera.usuario).toBe('Lucas Gastiaburu (N.º de Socio 55555)');
      expect(primera.timestamp).toBe('16/10/2026 15:30 hs');
      expect(primera.detalle).toBe('v1 · Otros · 1 comprobante');
      expect(segunda.operacion).toBe('EDICION');
      expect(segunda.detalle).toBe('v2 · Con Certificado · Examen · 0 comprobantes');
      expect(tercera.operacion).toBe('ELIMINACION');
    });

    it('limpia el historial al cerrar el detalle y no depende del estado local del navegador', () => {
      component.abrirModalDetalle({ ...expDetalle, logsDescargo: [{ operacion: 'CREACION', accionLabel: 'Local', usuario: 'x', timestamp: 'y', detalle: 'z' }] });
      http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush(versionesApi);
      expect(component.historialDescargo.map(h => h.accionLabel)).not.toContain('Local');

      component.cerrarModalDetalle();
      expect(component.historialDescargo).toEqual([]);
    });

    it('informa el error si no puede cargar el historial y deja la tabla vacía', () => {
      component.abrirModalDetalle(expDetalle);
      http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush({ detail: 'Error' }, { status: 500, statusText: 'Server Error' });

      expect(component.historialDescargo).toEqual([]);
      expect(notifications.error).toHaveBeenCalledWith('No se pudo cargar el historial del descargo.');
    });

    it('refresca el historial cuando el retiro se confirma con el detalle abierto', () => {
      component.abrirModalDetalle({ ...expDetalle, descargo: { tipo: 'T03_EXTRAORDINARIO', texto: 'x', fecha: '2026-10-16' } });
      http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush([]);

      component.eliminarDescargo(component.expedienteDetalle as Expediente);
      component.confirmarAccion();
      http.expectOne({ method: 'DELETE', url: `${apiUrl}/EXP-77/descargo/` }).flush({ detail: 'ok' });

      http.expectOne({ method: 'GET', url: `${apiUrl}/EXP-77/descargo/versiones/` }).flush(versionesApi);
      expect(component.historialDescargo.length).toBe(3);
    });

    it('no registra el retiro ni avisa éxito si el servidor lo rechaza fuera de plazo', () => {
      const localSpy = spyOn(component.dataService, 'eliminarDescargo');
      component.eliminarDescargo({ ...expDetalle, descargo: { tipo: 'T03_EXTRAORDINARIO', texto: 'x', fecha: '2026-10-16' } });
      component.confirmarAccion();

      http.expectOne({ method: 'DELETE', url: `${apiUrl}/EXP-77/descargo/` }).flush(
        { detail: 'El plazo perentorio de 5 días hábiles ha expirado.' },
        { status: 409, statusText: 'Conflict' }
      );

      expect(localSpy).not.toHaveBeenCalled();
      expect(notifications.info).not.toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalledWith('El plazo perentorio de 5 días hábiles ha expirado.');
    });

    it('no confirma la presentación y conserva el modal si el servidor rechaza el descargo', () => {
      const localSpy = spyOn(component.dataService, 'enviarDescargo');
      component.expedienteSeleccionado = expDetalle;
      component.modalAbierto = true;
      component.tipoDescargo = 'T03_EXTRAORDINARIO';
      component.causalSeleccionada = 'Otro';
      component.relatoTexto = 'Exposición de los hechos.';

      component.enviarDescargo();
      http.expectOne({ method: 'POST', url: `${apiUrl}/EXP-77/descargo/` }).flush(
        { detail: 'El plazo perentorio de 5 días hábiles ha expirado.' },
        { status: 409, statusText: 'Conflict' }
      );

      expect(localSpy).not.toHaveBeenCalled();
      expect(notifications.success).not.toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalledWith('El plazo perentorio de 5 días hábiles ha expirado.');
      expect(component.modalAbierto).toBeTrue();
    });

    it('muestra el primer error de validación del campo cuando el servidor responde 400', () => {
      component.expedienteSeleccionado = expDetalle;
      component.modalAbierto = true;
      component.tipoDescargo = 'T03_EXTRAORDINARIO';
      component.causalSeleccionada = 'Otro';
      component.relatoTexto = 'Texto';

      component.enviarDescargo();
      http.expectOne({ method: 'POST', url: `${apiUrl}/EXP-77/descargo/` }).flush(
        { texto: ['El motivo o justificación no puede superar los 5000 caracteres.'] },
        { status: 400, statusText: 'Bad Request' }
      );

      expect(notifications.error).toHaveBeenCalledWith('El motivo o justificación no puede superar los 5000 caracteres.');
    });

    it('registra la presentación y refresca el historial cuando el servidor la acepta', () => {
      const localSpy = spyOn(component.dataService, 'enviarDescargo');
      component.expedienteSeleccionado = expDetalle;
      component.modalAbierto = true;
      component.tipoDescargo = 'T03_EXTRAORDINARIO';
      component.causalSeleccionada = 'Otro';
      component.relatoTexto = 'Exposición de los hechos.';

      component.enviarDescargo();
      http.expectOne({ method: 'POST', url: `${apiUrl}/EXP-77/descargo/` }).flush({ detail: 'ok' }, { status: 201, statusText: 'Created' });

      expect(localSpy).toHaveBeenCalled();
      expect(notifications.success).toHaveBeenCalledWith('Justificación y documentos registrados correctamente.');
      expect(component.modalAbierto).toBeFalse();
    });

    describe('Panel de detalle sincronizado con la lista del backend', () => {
      const listaUrl = `${apiUrl}/mis-expedientes/`;
      const rawExpediente = (extra: object = {}) => ({
        id: 'EXP-77', numero: 'EXP-077/2026', socio_nombre: 'Lucas Gastiaburu', socio_legajo: '74907',
        motivo: 'Inasistencia', estado: 'justificando', puntos: -1, ...extra
      });

      /** Recarga la lista y responde solo la última petición, ignorando las del arranque del componente. */
      const recargarLista = (respuesta: any[]) => {
        component.cargarMisExpedientes();
        const pendientes = http.match(req => req.url === listaUrl);
        pendientes[pendientes.length - 1].flush(respuesta);
      };

      beforeEach(() => {
        http.match(req => req.url === listaUrl).forEach(req => req.flush([]));
      });

      it('muestra el descargo recién presentado sin cerrar el detalle ni depender del almacén local', () => {
        component.abrirModalDetalle(expDetalle);
        http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush([]);
        expect(component.expedienteDetalle?.descargo).toBeUndefined();

        recargarLista([rawExpediente({
          descargo_presentado: true, descargo_tipo: 'T03_EXTRAORDINARIO',
          descargo_causal: 'Otro', descargo_texto: 'Exposición de los hechos.'
        })]);

        expect(component.expedienteDetalle?.id).toBe('EXP-77');
        expect(component.expedienteDetalle?.descargo?.tipo).toBe('T03_EXTRAORDINARIO');
        expect(component.expedienteDetalle?.descargoPresentado).toBeTrue();
      });

      it('quita el descargo del detalle abierto cuando la lista del backend ya no lo tiene vigente', () => {
        component.abrirModalDetalle({ ...expDetalle, descargoPresentado: true, descargo: { tipo: 'T03_EXTRAORDINARIO', texto: 'x', fecha: '2026-10-16' } });
        http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush([]);

        recargarLista([rawExpediente({ descargo_presentado: false })]);

        expect(component.expedienteDetalle?.descargo).toBeUndefined();
        expect(component.expedienteDetalle?.descargoPresentado).toBeFalse();
      });

      it('conserva el detalle abierto si el expediente no figura en la lista recargada', () => {
        component.abrirModalDetalle(expDetalle);
        http.expectOne(`${apiUrl}/EXP-77/descargo/versiones/`).flush([]);

        recargarLista([rawExpediente({ id: 'OTRO-1', numero: 'EXP-001/2026' })]);

        expect(component.expedienteDetalle).toBe(expDetalle);
      });

      it('no abre ningún detalle al recargar la lista con el panel cerrado', () => {
        recargarLista([rawExpediente()]);

        expect(component.expedienteDetalle).toBeNull();
        expect(component.modalDetalleAbierto).toBeFalse();
      });
    });
  });

  describe('Bloqueo de scroll al abrir modales', () => {
    const mockExpediente: Expediente = {
      id: 'EXP-101',
      numero: 'EXP-2026-101',
      tipo: 'falta',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      motivo: 'Inasistencia',
      subcomision: 'Cómputos',
      puntos: -1,
      estado: 'justificando',
      fechaCreacion: '2026-10-01',
      horasRestantes: 72
    };

    afterEach(() => {
      document.body.classList.remove('modal-open');
      document.body.style.removeProperty('overflow');
      document.documentElement.style.removeProperty('overflow');
    });

    it('bloquea el scroll del fondo al abrir el modal de detalle y lo restaura al cerrar', () => {
      component.abrirModalDetalle(mockExpediente);
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(document.body.classList.contains('modal-open')).toBeTrue();
      expect(document.body.style.overflow).toBe('hidden');
      expect(document.documentElement.style.overflow).toBe('hidden');

      component.cerrarModalDetalle();
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(document.body.classList.contains('modal-open')).toBeFalse();
      expect(document.body.style.overflow).toBe('');
      expect(document.documentElement.style.overflow).toBe('');
    });

    it('bloquea el scroll al abrir el modal de justificación T02/T03 y lo restaura al cerrar', () => {
      component.abrirModalDescargo(mockExpediente);
      expect(component.modalAbierto).toBeTrue();
      expect(document.body.classList.contains('modal-open')).toBeTrue();
      expect(document.body.style.overflow).toBe('hidden');

      component.cerrarModal();
      expect(component.modalAbierto).toBeFalse();
      expect(document.body.classList.contains('modal-open')).toBeFalse();
      expect(document.body.style.overflow).toBe('');
    });

    it('mantiene el bloqueo de scroll activo si el modal de detalle sigue abierto al cerrar el de justificación', () => {
      component.abrirModalDetalle(mockExpediente);
      component.abrirModalDescargo(mockExpediente);
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(component.modalAbierto).toBeTrue();
      expect(document.body.style.overflow).toBe('hidden');

      // Cerrar solo el de justificación
      component.cerrarModal();
      expect(component.modalAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(document.body.style.overflow).toBe('hidden');
      expect(document.body.classList.contains('modal-open')).toBeTrue();

      // Cerrar finalmente el de detalle
      component.cerrarModalDetalle();
      expect(document.body.style.overflow).toBe('');
      expect(document.body.classList.contains('modal-open')).toBeFalse();
    });

    it('limpia las clases y estilos de scroll al destruir el componente', () => {
      component.abrirModalDetalle(mockExpediente);
      expect(document.body.classList.contains('modal-open')).toBeTrue();
      expect(document.body.style.overflow).toBe('hidden');

      component.ngOnDestroy();
      expect(document.body.classList.contains('modal-open')).toBeFalse();
      expect(document.body.style.overflow).toBe('');
    });
  });

  describe('Interacción Drag and Drop y Carga API', () => {
    it('maneja eventos dragover y dragleave alternando isDragging', () => {
      const eventMock = {
        preventDefault: jasmine.createSpy('preventDefault'),
        stopPropagation: jasmine.createSpy('stopPropagation')
      } as any;

      component.onDragOver(eventMock);
      expect(component.isDragging).toBeTrue();
      expect(eventMock.preventDefault).toHaveBeenCalled();

      component.onDragLeave(eventMock);
      expect(component.isDragging).toBeFalse();
    });

    it('procesa archivos arrojados en onFileDropped', () => {
      const dropSpy = spyOn(component, 'procesarArchivos');
      const testFile = new File(['content'], 'prueba.pdf', { type: 'application/pdf' });
      const eventMock = {
        preventDefault: jasmine.createSpy('preventDefault'),
        stopPropagation: jasmine.createSpy('stopPropagation'),
        dataTransfer: {
          files: [testFile]
        }
      } as any;

      component.onFileDropped(eventMock);
      expect(component.isDragging).toBeFalse();
      expect(dropSpy).toHaveBeenCalledWith([testFile]);
    });
  });

  describe('Saldo del libro mayor y aislamiento por socio (Spec 011)', () => {
    const saldoUrl = `${apiUrl}/mis-expedientes/saldo/`;
    const listaUrl = `${apiUrl}/mis-expedientes/`;

    it('muestra el saldo y los pendientes 3:1 que informa el libro mayor', () => {
      http.match(saldoUrl).forEach(req => req.flush({
        saldo: '-2.50', llamados_pendientes: 2, felicitaciones_pendientes: 1, movimientos: []
      }));
      expect(component.saldoNeto).toBe(-2.5);
      expect(component.llamadosAtencion).toBe(2);
      expect(component.felicitaciones).toBe(1);
    });

    it('avisa por el servicio central si el saldo no se puede cargar', () => {
      http.match(saldoUrl).forEach(req => req.flush({ detail: 'x' }, { status: 500, statusText: 'Error' }));
      expect(notifications.error).toHaveBeenCalled();
      expect(component.saldoNeto).toBe(0);
    });

    it('no reemplaza una lista vacía del backend por expedientes locales', () => {
      const data = TestBed.inject(TribunalDataService);
      (data as any).expedientesSubject.next([
        { id: '9', numero: 'EXP-0009/2026', socio: 'Otro Socio', legajo: '99999', estado: 'creado', puntos: -1 }
      ]);
      http.match(r => r.url === listaUrl).forEach(req => req.flush([]));
      expect(component.misExpedientes).toEqual([]);
    });

    it('muestra los puntos aplicados por la resolución en las causas emitidas', () => {
      http.match(r => r.url === listaUrl).forEach(req => req.flush([
        { id: 1, numero: 'EXP-0001/2026', estado: 'emitido', puntos: -3, puntos_aplicados: '0.00', medida_aplicada: null },
        { id: 2, numero: 'EXP-0002/2026', estado: 'emitido', puntos: -0.25, puntos_aplicados: '0.00', medida_aplicada: 'LLAMADO_ATENCION' },
        { id: 3, numero: 'EXP-0003/2026', estado: 'justificando', puntos: -2, puntos_aplicados: null }
      ]));
      const [absuelto, llamado, enTramite] = component.misExpedientes;
      expect(component.puntosVisibles(absuelto)).toBe(0);
      expect(component.tieneImpactoAplicado(llamado)).toBeTrue();
      expect(component.getMedidaLabel(llamado.medidaAplicada)).toBe('Llamado de atención');
      expect(component.tieneImpactoAplicado(enTramite)).toBeFalse();
      expect(component.puntosVisibles(enTramite)).toBe(-2);
    });
  });

  describe('Resolución oficial publicada (Spec 011)', () => {
    const publicacion = {
      identificador: 'RESOLUCIÓN 0950/2026', expediente_id: 7, expediente_numero: 'EXP-0950/2026',
      titulo: 'Inasistencia', version: 1, fecha_emision: '2026-11-15T10:00:00Z',
      vistos: 'Visto.', considerandos: 'Faltó. [Dato de salud reservado]', articulos_resolutivos: 'Art. 1.',
      reglamentos_respaldantes: ['Art. 83 R.I.'], medidas: [],
      firmantes: [{ numero_socio: '78010', nombre: 'Ana', grupo: 'G59', social_year: 5, condicion: '', etiqueta: '78010 - Ana - G59', firmado_at: null }],
      impactos: [{ numero_socio: '78001', nombre: 'Lu', apellido: 'Gas', puntos: '-2.00', medida: null }],
      contiene_datos_reservados: true, contenido_hash: 'abc', integridad_verificada: true
    };

    it('abre la publicación censurada desde el detalle', () => {
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente);
      expect(component.cargandoResolucion).toBeTrue();
      http.expectOne(`${apiUrl}/7/resolucion/publicada/`).flush(publicacion);
      fixture.detectChanges();

      expect(component.resolucionPublicada?.identificador).toBe('RESOLUCIÓN 0950/2026');
      const modal: HTMLElement = fixture.nativeElement.querySelector('.modal-resolucion');
      expect(modal.textContent).toContain('[Dato de salud reservado]');
      expect(modal.textContent).toContain('Los datos de salud están reservados.');
      expect(modal.textContent).toContain('-2 pts');
      expect(modal.textContent).toContain('78010 - Ana - G59');
    });

    it('cierra el modal y avisa si la resolución todavía no fue publicada', () => {
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente);
      http.expectOne(`${apiUrl}/7/resolucion/publicada/`).flush(
        { detail: 'La resolución de este expediente todavía no fue publicada.' },
        { status: 404, statusText: 'Not Found' }
      );
      expect(component.modalResolucionAbierto).toBeFalse();
      expect(notifications.error).toHaveBeenCalled();
    });

    it('descarga el PDF publicado con el enlace en el DOM y libera la URL después', fakeAsync(() => {
      component.resolucionPublicada = publicacion as any;
      spyOn(URL, 'createObjectURL').and.returnValue('blob:resolucion');
      spyOn(URL, 'revokeObjectURL');
      let enDom = false;
      let nombre = '';
      const click = spyOn(HTMLAnchorElement.prototype, 'click').and.callFake(function (this: HTMLAnchorElement) {
        enDom = document.body.contains(this);
        nombre = this.download;
      });

      component.descargarResolucionPdf();
      component.descargarResolucionPdf(); // doble clic: una sola descarga
      const req = http.expectOne(`${apiUrl}/7/resolucion/publicada/pdf/`);
      expect(req.request.responseType).toBe('blob');
      req.flush(new Blob(['%PDF-1.4'], { type: 'application/pdf' }));

      expect(click).toHaveBeenCalledTimes(1);
      expect(enDom).toBeTrue();
      expect(nombre).toBe('resolucion-EXP-0950-2026.pdf');
      expect(URL.revokeObjectURL).not.toHaveBeenCalled();
      tick(30000);
      expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:resolucion');
      expect(component.descargandoResolucionPdf).toBeFalse();
    }));

    it('muestra el detail del servidor aunque el error llegue como Blob', async () => {
      component.resolucionPublicada = publicacion as any;
      component.descargarResolucionPdf();
      const cuerpo = new Blob([JSON.stringify({ detail: 'La resolución todavía no fue publicada.' })],
        { type: 'application/json' });
      http.expectOne(`${apiUrl}/7/resolucion/publicada/pdf/`).flush(cuerpo, { status: 404, statusText: 'Not Found' });
      for (let intento = 0; intento < 20 && !notifications.error.calls.count(); intento++) {
        await new Promise(resolve => setTimeout(resolve, 10));
      }
      expect(notifications.error).toHaveBeenCalledWith('La resolución todavía no fue publicada.');
      expect(await mensajeErrorDescarga({ error: new Blob(['no-json']) })).toBe('No se pudo descargar la resolución.');
      expect(component.descargandoResolucionPdf).toBeFalse();
    });

    it('arma nombres de archivo seguros reemplazando todas las barras', () => {
      expect(nombreArchivoResolucion('EXP-0950/2026/B')).toBe('resolucion-EXP-0950-2026-B.pdf');
      expect(nombreArchivoResolucion('"; rm')).toBe('resolucion-rm.pdf');
      expect(nombreArchivoResolucion('')).toBe('resolucion-expediente.pdf');
    });

    it('Esc cierra sólo la publicación y no el detalle que queda debajo', () => {
      component.modalDetalleAbierto = true;
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente);
      http.expectOne(`${apiUrl}/7/resolucion/publicada/`).flush(publicacion);
      fixture.detectChanges();

      const evento = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true });
      const stop = spyOn(evento, 'stopPropagation').and.callThrough();
      component.onEscapeResolucion(evento);

      expect(stop).toHaveBeenCalled();
      expect(component.modalResolucionAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
    });

    it('lleva el foco al diálogo, vuelve el detalle inerte y restaura el foco al cerrar', fakeAsync(() => {
      const disparador = document.createElement('button');
      document.body.appendChild(disparador);
      disparador.focus();
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente, disparador);
      fixture.detectChanges();
      tick();
      const dialogo: HTMLElement = fixture.nativeElement.querySelector('.modal-resolucion');
      expect(dialogo.getAttribute('tabindex')).toBe('-1');
      expect(document.activeElement).toBe(dialogo);

      http.expectOne(`${apiUrl}/7/resolucion/publicada/`).flush(publicacion);
      component.cerrarResolucionPublicada();
      tick();
      expect(document.activeElement).toBe(disparador);
      disparador.remove();
    }));

    it('bloquea el scroll también con la publicación abierta', () => {
      const lock = spyOn((component as any).scrollLock, 'lock').and.callThrough();
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente);
      expect(lock).toHaveBeenCalled();
      expect(document.body.classList.contains('modal-open')).toBeTrue();
      http.expectOne(`${apiUrl}/7/resolucion/publicada/`).flush(publicacion);
      component.cerrarResolucionPublicada();
      expect(document.body.classList.contains('modal-open')).toBeFalse();
    });

    it('al cerrar en vuelo resetea la carga y descarta la respuesta obsoleta', () => {
      component.abrirResolucionPublicada({ id: '7', estado: 'emitido' } as Expediente);
      const pendiente = http.expectOne(`${apiUrl}/7/resolucion/publicada/`);
      component.cerrarResolucionPublicada();
      expect(component.cargandoResolucion).toBeFalse();
      expect(pendiente.cancelled).toBeTrue();

      component.abrirResolucionPublicada({ id: '8', estado: 'emitido' } as Expediente);
      const primera = http.expectOne(`${apiUrl}/8/resolucion/publicada/`);
      component.abrirResolucionPublicada({ id: '9', estado: 'emitido' } as Expediente);
      expect(primera.cancelled).toBeTrue();
      http.expectOne(`${apiUrl}/9/resolucion/publicada/`).flush({ ...publicacion, expediente_id: 9 });
      expect(component.resolucionPublicada?.expediente_id).toBe(9);
    });
  });

  describe('Carga y renderizado de puntos aplicados (Spec 011)', () => {
    const listaUrl = `${apiUrl}/mis-expedientes/`;

    it('el modal de detalle muestra lo aplicado por la resolución en causas emitidas', () => {
      component.expedienteDetalle = {
        id: '1', numero: 'EXP-0001/2026', estado: 'emitido', puntos: -3, puntosAplicados: '-1.50', medidaAplicada: null
      } as unknown as Expediente;
      component.modalDetalleAbierto = true;
      fixture.detectChanges();
      const valor = fixture.nativeElement.querySelector('.detalle-puntaje-aplicado') as HTMLElement;
      expect(valor.textContent).toContain('-1.5');
      expect(fixture.nativeElement.textContent).toContain('Puntaje aplicado:');
      expect(fixture.nativeElement.querySelector('.puntaje-solicitado-val')).toBeNull();
    });

    it('notifica por el servicio central si la lista no se puede cargar', () => {
      http.match(r => r.url === listaUrl).forEach(req => req.flush({ detail: 'x' }, { status: 500, statusText: 'Error' }));
      expect(component.misExpedientes).toEqual([]);
      expect(notifications.error).toHaveBeenCalledWith('No se pudieron cargar tus expedientes.');
    });

    it('renderiza los puntos aplicados en la vista paginada', () => {
      http.match(r => r.url === listaUrl).forEach(req => req.flush({
        count: 2, total_pages: 1, current_page: 1, page_size: 10, next: null, previous: null,
        results: [
          { id: 1, numero: 'EXP-0001/2026', estado: 'emitido', puntos: -3, puntos_aplicados: '-1.50', medida_aplicada: null },
          { id: 2, numero: 'EXP-0002/2026', estado: 'emitido', puntos: 0, puntos_aplicados: '0.00', medida_aplicada: 'FELICITACION' }
        ]
      }));
      fixture.detectChanges();
      const root: HTMLElement = fixture.nativeElement;
      const puntos = root.querySelector('.puntos-aplicados') as HTMLElement;
      expect(puntos.textContent).toContain('-1.5');
      expect(puntos.classList).toContain('puntos-rojo');
      const medida = root.querySelector('.medida-aplicada') as HTMLElement;
      expect(medida.textContent).toContain('Felicitación');
      expect(medida.classList).toContain('medida-felicitacion');
    });
  });

  describe('Unificación transversal de expedientes (<n>/<YYYY>) y estados sin guiones', () => {
    it('formatea el identificador de expediente como <n>/<YYYY> sin ceros a la izquierda', () => {
      expect(component.formatCaseNumber('EXP-0007/2026')).toBe('7/2026');
      expect(component.formatCaseNumber('EXP-2026-0007')).toBe('7/2026');
      expect(component.formatCaseNumber('007/2026')).toBe('7/2026');
      expect(component.formatCaseNumber('7/2026')).toBe('7/2026');
      expect(component.formatCaseNumber('EXP-0419/2025')).toBe('419/2025');
      expect(component.formatCaseNumber('')).toBe('');
      expect(component.formatCaseNumber(null)).toBe('');
    });

    it('formatea el solicitante correctamente', () => {
      expect(component.formatSolicitante(null)).toBe('Comisión Directiva');
      expect(component.formatSolicitante({ solicitante: 'Giuliano Toselli (11239)' } as any)).toBe('11239 - Giuliano Toselli');
      expect(component.formatSolicitante({ creador: 'Toselli, Giuliano (11239)' } as any)).toBe('11239 - Toselli, Giuliano');
      expect(component.formatSolicitante({} as any)).toBe('Comisión Directiva');
    });

    it('homologa estados y evita guiones o snake_case', () => {
      expect(component.getEstadoLabel('espera_resolucion')).toBe('En Revisión');
      expect(component.getEstadoLabel('ESPERA_RESOLUCION')).toBe('En Revisión');
      expect(component.getEstadoLabel('revision_resolucion')).toBe('En Revisión');
      expect(component.getEstadoLabel('creado')).toBe('Creado');
      expect(component.getEstadoLabel('pendiente_firma')).toBe('Pendiente de Firma');
      expect(component.getEstadoLabel('pendiente_correos')).toBe('Pendiente de Envío');
      expect(component.getEstadoLabel('emitido')).toBe('Emitido');
      // Fallback
      expect(component.getEstadoLabel('otro_estado_proceso')).toBe('Otro Estado Proceso');
    });

    it('solo crea descargoObj si hay contenido real de descargo en la API', () => {
      const rawVacio = {
        id: 1,
        numero: 'EXP-0001/2026',
        descargo_presentado: true,
        descargo_texto: null,
        descargo_causal: null,
        descargo_archivo: null,
        evidencias: []
      };
      const mapeadoVacio = (component as any).mapearExpedienteApi(rawVacio);
      expect(mapeadoVacio.descargo).toBeUndefined();

      const rawValido = {
        id: 3,
        numero: 'EXP-0003/2026',
        descargo_presentado: true,
        descargo_texto: 'Presento constancia de examen',
        descargo_causal: 'Examen Académico',
        descargo_archivo: 'certificado.pdf',
        evidencias: []
      };
      const mapeadoValido = (component as any).mapearExpedienteApi(rawValido);
      expect(mapeadoValido.descargo).toBeDefined();
      expect(mapeadoValido.descargo.texto).toBe('Presento constancia de examen');
    });
  });
  describe('Apelación del T01 (PB-02)', () => {
    const texto = 'No estuve presente en el laboratorio ese día; hay testigos.';
    const futuro = new Date(Date.now() + 3 * 24 * 3600 * 1000).toISOString();
    const pasado = new Date(Date.now() - 3600 * 1000).toISOString();

    const expT01 = {
      id: '7',
      numero: 'EXP-0701/2026',
      socio: 'Ana Pérez',
      legajo: '78002',
      subcomision: 'Cómputos',
      motivo: 'Uso indebido del laboratorio',
      fechaCreacion: '2026-10-20',
      estado: 'justificando',
      horasRestantes: 72,
      tipo: 'falta',
      puntos: -2,
      plazoLimiteAt: futuro,
      esT01: true
    } as Expediente;

    const historial = (limite = futuro, apelaciones: any[] = []) => ({
      es_t01: true,
      estado: 'justificando',
      plazo_dias_vigente: 5,
      puntos_vigentes: '-2.00',
      involucrados: [],
      original: null,
      periodos: [{ socio_id: 3, socio: 'Ana Pérez', origen: 'APERTURA', dias_habiles: 5, inicio_at: pasado, limite_at: limite, abierto: limite === futuro }],
      apelaciones,
      adecuaciones: [{
        version: 1, puntos_anteriores: '-2.00', puntos_nuevos: '-1.50', socios_anteriores: [], socios_nuevos: [],
        motivos: 'El debate atenuó la gravedad de la falta.', reabre_plazo: false, socios_con_nuevo_plazo: [],
        autor_legajo: '78100', created_at: pasado
      }]
    });

    function abrir(h = historial()): void {
      component.abrirModalDetalle(expT01);
      http.expectOne(`${apiUrl}/7/t01/historial/`).flush(h);
      http.match(`${apiUrl}/7/descargo/versiones/`).forEach(r => r.flush([]));
      http.match(`${apiUrl}/7/`).forEach(r => r.flush({ id: 7, numero: 'EXP-0701/2026', estado: 'justificando', es_t01: true, plazo_limite_at: futuro }));
      fixture.detectChanges();
    }

    it('mapea el origen T01 desde la API', () => {
      expect((component as any).mapearExpedienteApi({ id: 1, es_t01: true }).esT01).toBeTrue();
      expect((component as any).mapearExpedienteApi({ id: 2 }).esT01).toBeFalse();
    });

    it('muestra únicamente el descargo unificado (sin sección ni botón de apelar) también en expedientes T01', () => {
      component.abrirModalDetalle(expT01);
      http.expectOne(`${apiUrl}/7/t01/historial/`).flush(historial());
      http.expectOne(`${apiUrl}/7/descargo/versiones/`).flush([]);
      http.match(`${apiUrl}/7/`).forEach(r => r.flush({ id: 7, numero: 'EXP-0701/2026', estado: 'justificando', es_t01: true, plazo_limite_at: futuro }));
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      expect(compiled.querySelector('.seccion-apelacion')).toBeNull();
      expect(compiled.querySelector('.btn-apelar')).toBeNull();
      expect(compiled.querySelector('.btn-descargo')?.textContent).toContain('Descargo');
    });

    it('exige un texto mínimo antes de enviar', () => {
      abrir();
      component.abrirApelacion();
      component.textoApelacion = 'No fui yo';
      component.enviarApelacion();
      http.expectNone(`${apiUrl}/7/apelacion/`);
      expect(notifications.error).toHaveBeenCalledWith('Escribí tu apelación con al menos 20 caracteres.');
    });

    it('envía la apelación y muestra la versión registrada', () => {
      abrir();
      component.abrirApelacion();
      component.textoApelacion = `  ${texto}  `;
      component.enviarApelacion();

      const req = http.expectOne(`${apiUrl}/7/apelacion/`);
      expect(req.request.body).toEqual({ texto });
      req.flush(historial(futuro, [{ socio_id: 3, socio: 'Ana Pérez', numero: 1, texto, created_at: pasado }]));
      fixture.detectChanges();

      expect(component.apelacionAbierta).toBeFalse();
      expect(component.ultimaApelacion?.numero).toBe(1);
      expect(notifications.success).toHaveBeenCalledWith('Apelación registrada. Te enviamos la constancia por mail.');
    });

    it('con el plazo vencido no permite apelar', () => {
      abrir(historial(pasado));
      expect(component.puedeApelar).toBeFalse();
      expect(fixture.nativeElement.querySelector('.btn-apelar')).toBeNull();
    });

    it('cuando el socio fue excluido oculta acciones de descargo y bloquea puedeApelar', () => {
      const rawExcluido = {
        id: 77,
        numero: 'EXP-0077/2026',
        socio_nombre: 'Ana Pérez',
        socio_legajo: '777',
        motivo: 'Causa grupal',
        estado: 'justificando',
        puntos: -1,
        plazo_limite_at: futuro,
        descargo_presentado: false,
        descargos: [{ esta_excluido: true, motivo_exclusion: 'No correspondía citación.' }]
      };
      const mapeado = (component as any).mapearExpedienteApi(rawExcluido);
      expect(mapeado.estaExcluido).toBeTrue();
      expect(mapeado.motivoExclusion).toBe('No correspondía citación.');

      abrir(historial(futuro));
      component.expedienteDetalle = mapeado;
      component.modalDetalleAbierto = true;
      fixture.detectChanges();

      expect(component.puedeApelar).toBeFalse();
      expect(fixture.nativeElement.querySelector('.btn-descargo')).toBeNull();
      expect(fixture.nativeElement.textContent).toContain('Exclusión fundada del expediente');
    });

    it('informa el rechazo del servidor', () => {
      abrir();
      component.abrirApelacion();
      component.textoApelacion = texto;
      component.enviarApelacion();
      http.expectOne(`${apiUrl}/7/apelacion/`).flush({ detail: 'Tu plazo de apelación venció.' }, { status: 409, statusText: 'Conflict' });
      expect(notifications.error).toHaveBeenCalled();
      expect(component.enviandoApelacion).toBeFalse();
    });

    it('mapea reglamentos_respaldantes desde la API y los renderiza como chips interactivos en el modal de detalle', () => {
      const rawApi = {
        id: 88,
        numero: 'EXP-0088/2026',
        socio_nombre: 'Ana Pérez',
        socio_legajo: '777',
        motivo: 'Inasistencia a plenaria',
        estado: 'justificando',
        puntos: -1,
        reglamentos_respaldantes: [
          'Estatuto - Art. 14 Inc. a: Es deber de todo socio activo asistir a las asambleas.',
          'Reglamento Interno - Art. 12: Sanciones por inasistencia injustificada.'
        ]
      };
      const mapeado = (component as any).mapearExpedienteApi(rawApi);
      expect(mapeado.reglamentos_respaldantes.length).toBe(2);

      component.expedienteDetalle = mapeado;
      component.modalDetalleAbierto = true;
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      const rows = compiled.querySelectorAll('.table-reglamentos-normativa tbody tr');
      expect(rows.length).toBe(2);
      expect(rows[0].querySelector('.td-documento')?.textContent).toContain('Estatuto');
      expect(rows[0].querySelector('.td-articulo')?.textContent?.trim()).toBe('14');
      expect(rows[0].querySelector('.td-inciso')?.textContent?.trim()).toBe('a');
      expect(rows[0].querySelector('.td-cuerpo')?.textContent).toContain('Es deber de todo socio activo asistir a las asambleas.');

      expect(rows[1].querySelector('.td-documento')?.textContent).toContain('Reglamento Interno');
      expect(rows[1].querySelector('.td-articulo')?.textContent?.trim()).toBe('12');
    });

    it('ordena numericamente los expedientes evitando que 3/2026 quede tras 289/2024', () => {
      component.misExpedientes = [
        { id: '289', numero: 'EXP-0289/2024', estado: 'emitido' } as any,
        { id: '3', numero: 'EXP-0003/2026', estado: 'justificando' } as any,
        { id: '1', numero: 'EXP-0001/2026', estado: 'emitido' } as any
      ];
      component.columnaOrden = 'numero';
      component.ordenAscendente = true;

      const ordenados = component.expedientesOrdenados;
      expect(ordenados[0].numero).toBe('EXP-0001/2026');
      expect(ordenados[1].numero).toBe('EXP-0003/2026');
      expect(ordenados[2].numero).toBe('EXP-0289/2024');
    });

    describe('Correcciones PO PR #76 (filtro en_tramite server-side y Llamado de atención / Felicitación)', () => {
      const listaUrl = `${apiUrl}/mis-expedientes/`;

      beforeEach(() => {
        http.match(req => req.url === listaUrl).forEach(req => req.flush({
          count: 0,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: []
        }));
      });

      it('setFiltroTab en modo serverPaginated envía estado_ne=emitido para en_tramite, conserva serverPaginated con resultados vacíos y limpia filas previas', () => {
        component.cargarMisExpedientes();
        const reqTodos = http.expectOne(req =>
          req.url === listaUrl &&
          !req.params.has('estado') &&
          !req.params.has('estado_ne')
        );
        reqTodos.flush({
          count: 1,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: [{ id: 10, numero: 'EXP-0010/2026', estado: 'emitido', puntos: -1, motivo: 'Resuelto' }]
        });
        expect(component.serverPaginated).toBeTrue();
        expect(component.misExpedientes.length).toBe(1);

        component.setFiltroTab('en_tramite');
        const reqTramite = http.expectOne(req =>
          req.url === listaUrl &&
          req.params.get('estado_ne') === 'emitido' &&
          !req.params.has('estado')
        );
        reqTramite.flush({
          count: 0,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: []
        });
        expect(component.serverPaginated).toBeTrue();
        expect(component.misExpedientes).toEqual([]);
        expect(component.totalRegistros).toBe(0);

        component.setFiltroTab('resueltos');
        const reqResueltos = http.expectOne(req =>
          req.url === listaUrl &&
          req.params.get('estado') === 'emitido' &&
          !req.params.has('estado_ne')
        );
        reqResueltos.flush({
          count: 1,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: [{ id: 10, numero: 'EXP-0010/2026', estado: 'emitido', puntos: -1, motivo: 'Resuelto' }]
        });
        expect(component.serverPaginated).toBeTrue();
        expect(component.misExpedientes.length).toBe(1);

        component.setFiltroTab('todos');
        const reqBackTodos = http.expectOne(req =>
          req.url === listaUrl &&
          !req.params.has('estado') &&
          !req.params.has('estado_ne')
        );
        reqBackTodos.flush({
          count: 1,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: [{ id: 10, numero: 'EXP-0010/2026', estado: 'emitido', puntos: -1, motivo: 'Resuelto' }]
        });
        expect(component.misExpedientes.length).toBe(1);
      });

      it('muestra "Llamado de atención" y "Felicitación" para ±0.25 sin mostrar valores numéricos y aplica consolidación 3:1', () => {
        component.cargarMisExpedientes();
        const req = http.expectOne(r => r.url === listaUrl);
        req.flush({
          count: 5,
          total_pages: 1,
          current_page: 1,
          page_size: 20,
          next: null,
          previous: null,
          results: [
            { id: 1, numero: 'EXP-0001/2026', estado: 'emitido', puntos: -0.25, puntaje_solicitado: 'LLAMADO_ATENCION', motivo: 'Llamado 1' },
            { id: 2, numero: 'EXP-0002/2026', estado: 'emitido', puntos: -0.25, motivo: 'Llamado 2' },
            { id: 3, numero: 'EXP-0003/2026', estado: 'emitido', puntos: -0.25, motivo: 'Llamado 3' },
            { id: 4, numero: 'EXP-0004/2026', estado: 'emitido', puntos: 0.25, puntaje_solicitado: 'FELICITACION', motivo: 'Felicitación 1' },
            { id: 5, numero: 'EXP-0005/2026', estado: 'emitido', puntos: -0.25, motivo: 'Llamado 4' }
          ]
        });
        // El saldo y los pendientes 3:1 los informa el libro mayor, no la página visible (Spec 011).
        http.match(r => r.url === `${apiUrl}/mis-expedientes/saldo/`).forEach(r => r.flush({
          saldo: '-1.00', llamados_pendientes: 1, felicitaciones_pendientes: 1, movimientos: []
        }));
        fixture.detectChanges();

        expect(component.saldoNeto).toBe(-1);
        expect(component.llamadosAtencion).toBe(1);
        expect(component.felicitaciones).toBe(1);

        const compiled = fixture.nativeElement as HTMLElement;
        const tableText = compiled.querySelector('table')?.textContent || '';
        expect(tableText).toContain('Llamado de atención');
        expect(tableText).toContain('Felicitación');
        expect(tableText).not.toContain('0.25');
        expect(tableText).not.toContain('0.33');

        component.abrirModalDetalle(component.misExpedientes[0]);
        http.expectOne(`${apiUrl}/1/descargo/versiones/`).flush([]);
        fixture.detectChanges();
        let modalText = compiled.querySelector('.modal-backdrop-custom')?.textContent || '';
        expect(modalText).toContain('Llamado de atención');
        expect(modalText).not.toContain('0.25');
        expect(modalText).not.toContain('0.33');
        component.cerrarModalDetalle();

        component.abrirModalDetalle(component.misExpedientes[3]);
        http.expectOne(`${apiUrl}/4/descargo/versiones/`).flush([]);
        fixture.detectChanges();
        modalText = compiled.querySelector('.modal-backdrop-custom')?.textContent || '';
        expect(modalText).toContain('Felicitación');
        expect(modalText).not.toContain('0.25');
        expect(modalText).not.toContain('0.33');
      });
    });
  });

  describe('Optimizaciones de rendimiento en modales', () => {
    it('getReglamentosCitas devuelve la misma referencia de array en llamadas consecutivas con los mismos datos', () => {
      const exp = {
        id: 'exp-99',
        reglamentos_respaldantes: ['Estatuto - Art. 14 Inc. a: Deber de asistencia'],
        reglamento_asociado: 'Estatuto - Art. 14 Inc. a'
      } as unknown as Expediente;

      const primera = component.getReglamentosCitas(exp);
      const segunda = component.getReglamentosCitas(exp);
      expect(primera.length).toBe(1);
      expect(segunda).toBe(primera);

      const otroExp = {
        id: 'exp-100',
        reglamentos_respaldantes: ['Reglamento Interno - Art. 5: Plazos']
      } as unknown as Expediente;
      const tercera = component.getReglamentosCitas(otroExp);
      expect(tercera).not.toBe(primera);
    });

    it('no renderiza el modal de detalle debajo cuando modalAbierto es true', () => {
      const exp = {
        id: 'exp-detalle-1',
        numero: 'EXP-0099/2026',
        estado: 'justificando',
        motivo: 'Prueba modal único'
      } as unknown as Expediente;

      component.expedienteDetalle = exp;
      component.modalDetalleAbierto = true;
      component.modalAbierto = false;
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('.modal-detalle-card')).not.toBeNull();

      component.abrirModalDescargo(exp);
      fixture.detectChanges();
      expect(component.modalAbierto).toBeTrue();
      expect(fixture.nativeElement.querySelector('.modal-detalle-card')).toBeNull();
      expect(fixture.nativeElement.querySelector('#modal-descargo-titulo')).not.toBeNull();

      component.cerrarModal();
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('.modal-detalle-card')).not.toBeNull();
    });
  });

  describe('Legibilidad y layout en modo claro y oscuro', () => {
    const listaUrl = `${apiUrl}/mis-expedientes/`;
    const tituloLargo = 'Inasistencia injustificada a guardia programada en el predio institucional de la Asociación';

    const rgb = (color: string): number[] => (color.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
    const luminance = (color: string): number => {
      const [r, g, b] = rgb(color).map(v => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const backgroundOf = (el: Element): string => {
      for (let node: Element | null = el; node; node = node.parentElement) {
        const bg = getComputedStyle(node).backgroundColor;
        if (bg && bg !== 'transparent' && !bg.startsWith('rgba(0, 0, 0, 0)')) {
          return bg;
        }
      }
      return 'rgb(255, 255, 255)';
    };
    const contrast = (el: Element): number => {
      const [a, b] = [luminance(getComputedStyle(el).color), luminance(backgroundOf(el))].sort((x, y) => y - x);
      return (a + 0.05) / (b + 0.05);
    };

    const cargarFilas = (): HTMLElement => {
      http.match(r => r.url === listaUrl).forEach(req => req.flush({
        count: 2, total_pages: 1, current_page: 1, page_size: 20, next: null, previous: null,
        results: [
          { id: 1, numero: '1/2026', titulo: tituloLargo, estado: 'emitido', urgencia: 'normal', puntos: -1,
            puntos_aplicados: '-1.00', medida_aplicada: null, created_at: '2026-12-01T12:00:00Z' },
          { id: 2, numero: '2/2026', titulo: tituloLargo, estado: 'justificando', urgencia: 'baja', puntos: 2,
            created_at: '2026-12-01T12:00:00Z' }
        ]
      }));
      fixture.detectChanges();
      return fixture.nativeElement as HTMLElement;
    };

    const temas: Array<[string, boolean]> = [['claro', false], ['oscuro', true]];

    afterEach(() => document.body.classList.remove('dark-edition'));

    temas.forEach(([tema, oscuro]) => {
      describe(`tema ${tema}`, () => {
        beforeEach(() => document.body.classList.toggle('dark-edition', oscuro));

        it('el número y el título del expediente cumplen contraste AA (4.5:1)', () => {
          const fila = cargarFilas().querySelector('table.table-mat tbody tr') as HTMLElement;
          const numero = fila.querySelector('td') as HTMLElement;
          const titulo = fila.querySelector('td:nth-child(2) div') as HTMLElement;
          expect(numero.textContent).toContain('1/2026');
          expect(contrast(numero)).toBeGreaterThanOrEqual(4.5);
          expect(titulo.textContent).toContain('Inasistencia injustificada');
          expect(contrast(titulo)).toBeGreaterThanOrEqual(4.5);
        });

        it('renderiza exactamente las 6 columnas en orden (Exp., Título, Puntos, Creado, Estado, Acciones) y los badges de estado cumplen contraste AA', () => {
          const root = cargarFilas();
          const headers = Array.from(root.querySelectorAll('table.table-mat thead th')).map(th =>
            (th.textContent || '').replace(/swap_vert|arrow_upward|arrow_downward/g, '').trim().toUpperCase()
          );
          expect(headers).toEqual(['EXP.', 'TÍTULO', 'PUNTOS', 'CREADO', 'ESTADO', 'ACCIONES']);
          const badges = root.querySelectorAll('table.table-mat tbody td:nth-child(5) .badge-mat');
          expect(badges.length).toBe(2);
          badges.forEach(badge => expect(contrast(badge)).toBeGreaterThanOrEqual(4.5));
        });

        it('el paginador usa la superficie de la tarjeta y su texto es legible', () => {
          const root = cargarFilas();
          const paginador = root.querySelector('mat-paginator') as HTMLElement;
          const tarjeta = paginador.closest('.card') as HTMLElement;
          expect(backgroundOf(paginador)).toBe(backgroundOf(tarjeta));
          const rango = paginador.querySelector('.mat-paginator-range-label') as HTMLElement;
          expect(rango.textContent).toContain('1 – 2 de 2');
          expect(contrast(rango)).toBeGreaterThanOrEqual(4.5);
        });
      });
    });

    it('las tarjetas de resumen que comparten fila tienen la misma altura', () => {
      const root = fixture.nativeElement as HTMLElement;
      const rotulos = root.querySelectorAll('.card-stats .card-category');
      // Un rótulo en dos líneas (como «Felicitaciones vigentes» a 1366 px) no debe achicar a las demás.
      (rotulos[1] as HTMLElement).style.width = '4em';
      const filas = new Map<number, number[]>();
      (Array.from(root.querySelectorAll('.card-stats')) as HTMLElement[]).forEach(t => {
        const { top, height } = t.getBoundingClientRect();
        filas.set(Math.round(top), [...(filas.get(Math.round(top)) || []), Math.round(height)]);
      });
      const compartidas = Array.from(filas.values()).filter(alturas => alturas.length > 1);
      expect(compartidas.length).toBeGreaterThanOrEqual(1);
      compartidas.forEach(alturas => expect(new Set(alturas).size).toBe(1));
    });

    it('la tabla no desborda cuando las columnas fijas entran en el ancho disponible', () => {
      const host = fixture.nativeElement as HTMLElement;
      host.style.display = 'block';
      host.style.width = '2000px';
      const wrapper = cargarFilas().querySelector('.table-responsive') as HTMLElement;
      const margen = host.getBoundingClientRect().width - wrapper.clientWidth;
      // Ancho mínimo de las columnas fijas (todas menos Título), medido con el contenedor al mínimo:
      // así no depende de las fuentes del entorno.
      host.style.width = '1px';
      const encabezados = Array.from(wrapper.querySelectorAll('thead th')) as HTMLElement[];
      const fijas = encabezados.filter((_, i) => i !== 1).reduce((total, th) => total + th.getBoundingClientRect().width, 0);
      // Se deja a Título 150 px (o el mínimo de su encabezado): menos que su texto, pero suficiente truncado.
      const rango = document.createRange();
      rango.selectNodeContents(encabezados[1]);
      const estiloTh = getComputedStyle(encabezados[1]);
      const encabezadoTitulo = rango.getBoundingClientRect().width
        + parseFloat(estiloTh.paddingLeft) + parseFloat(estiloTh.paddingRight);
      const libreTitulo = Math.max(150, Math.ceil(encabezadoTitulo));
      host.style.width = `${Math.ceil(fijas + libreTitulo + margen)}px`;
      expect(wrapper.scrollWidth - wrapper.clientWidth).toBeLessThanOrEqual(0);
      const titulo = wrapper.querySelector('tbody tr td:nth-child(2) div') as HTMLElement;
      expect(titulo.getAttribute('title')).toBe(tituloLargo);
    });
  });

  describe('«Ver expediente» desde Mis convocatorias (RF-71, prototipo PR-3)', () => {
    const listaUrl = `${apiUrl}/mis-expedientes/`;
    const responderLista = (): HTMLElement => {
      http.match(r => r.url === listaUrl).forEach(req => req.flush({
        count: 2, total_pages: 1, current_page: 1, page_size: 20, next: null, previous: null,
        results: [
          { id: 9, numero: '9/2026', titulo: 'Otro expediente', estado: 'emitido', urgencia: 'normal', puntos: -1,
            created_at: '2026-11-20T12:00:00Z' },
          { id: 10, numero: '10/2026', titulo: 'Inasistencia a reunión', estado: 'justificando', urgencia: 'baja',
            puntos: -1, created_at: '2026-12-01T12:00:00Z' }
        ]
      }));
      fixture.detectChanges();
      return fixture.nativeElement as HTMLElement;
    };

    it('resalta la fila del expediente, la lleva a la vista y lo explica por notificación', fakeAsync(() => {
      const scroll = spyOn(HTMLElement.prototype, 'scrollIntoView');
      component.resaltarExpediente = { id: 10, numero: '10/2026' };
      const root = responderLista();
      tick();

      const fila = root.querySelector('tr[data-expediente-id="10"]') as HTMLElement;
      expect(fila).withContext('fila del expediente 10').toBeTruthy();
      expect(fila.classList).toContain('fila-resaltada');
      expect(root.querySelectorAll('tr.fila-resaltada').length).toBe(1);
      expect(scroll).toHaveBeenCalled();
      expect(scroll.calls.mostRecent().object).toBe(fila);
      expect(document.activeElement).toBe(fila);
      expect(notifications.info).toHaveBeenCalledWith(
        'Este es el expediente 10/2026, generado por la convocatoria. Abrí su detalle para ver el estado o presentar el descargo.'
      );
      tick(10000);
    }));

    it('el recuadro dura lo mismo que el aviso (10 s) y la fila conserva el foco', fakeAsync(() => {
      spyOn(HTMLElement.prototype, 'scrollIntoView');
      component.resaltarExpediente = { id: 10, numero: '10/2026' };
      const root = responderLista();
      tick();
      expect(root.querySelectorAll('tr.fila-resaltada').length).toBe(1);

      tick(9999);
      fixture.detectChanges();
      expect(root.querySelectorAll('tr.fila-resaltada').length).withContext('antes de los 10 s').toBe(1);

      tick(1);
      fixture.detectChanges();
      expect(root.querySelectorAll('tr.fila-resaltada').length).withContext('a los 10 s').toBe(0);
      expect(document.activeElement?.getAttribute('data-expediente-id')).toBe('10');
    }));

    it('al abrir el detalle de un expediente, el recuadro se quita antes de tiempo', fakeAsync(() => {
      spyOn(HTMLElement.prototype, 'scrollIntoView');
      component.resaltarExpediente = { id: 10, numero: '10/2026' };
      const root = responderLista();
      tick();

      component.abrirModalDetalle(component.misExpedientes.find(e => e.id === '10') as Expediente);
      fixture.detectChanges();
      expect(root.querySelectorAll('tr.fila-resaltada').length).toBe(0);
      tick(10000);
    }));

    it('si el expediente no está en la página cargada, avisa dónde buscarlo sin resaltar otra fila', fakeAsync(() => {
      component.resaltarExpediente = { id: 77, numero: '77/2026' };
      const root = responderLista();
      tick();

      expect(root.querySelectorAll('tr.fila-resaltada').length).toBe(0);
      expect(notifications.info).toHaveBeenCalledWith(
        'El expediente 77/2026 está en otra página de tu lista. Usá la paginación o el orden para encontrarlo.'
      );
    }));

    it('sin expediente indicado, la lista se muestra como siempre (RF-74)', fakeAsync(() => {
      const root = responderLista();
      tick();

      expect(root.querySelectorAll('tr.fila-resaltada').length).toBe(0);
      expect(notifications.info).not.toHaveBeenCalled();
    }));
  });

  describe('Expedientes de referencia en modal de Descargo (PO 4)', () => {
    it('envía expedientes_referenciados al presentar descargo y los precarga al editar', () => {
      const antecedente = {
        id: 42,
        numero: 'EXP-0042/2025',
        fecha_emision: '2025-11-10',
        motivo: 'Antecedente similar',
        reglamento_invocado: 'Art. 14'
      };
      const exp = {
        id: '77',
        numero: 'EXP-0077/2026',
        estado: 'justificando',
        descargo: {
          tipo: 'T03_EXTRAORDINARIO',
          texto: 'Justificación previa',
          fecha: '2026-10-16',
          expedientes_referenciados: [42],
          expedientes_referenciados_detalle: [antecedente]
        }
      } as unknown as Expediente;

      component.abrirModalEditarDescargo(exp);
      expect(component.expedientesReferenciadosDescargo.map(e => e.id)).toEqual([42]);

      component.enviarDescargo();
      const req = http.expectOne({ method: 'POST', url: `${apiUrl}/77/descargo/` });
      expect(req.request.body.expedientes_referenciados).toEqual([42]);
      req.flush({ detail: 'ok' }, { status: 201, statusText: 'Created' });
    });

    it('carga el catálogo de antecedentes del socio desde jurisprudencia sin motivo crudo', () => {
      component.expedienteSeleccionado = { id: '77', numero: '77/2026', estado: 'justificando' } as any;
      component.abrirModalExpedientesDescargo();

      const req = http.expectOne(`${apiUrl}/jurisprudencia/?page_size=100&exclude_id=77`);
      req.flush({
        count: 1,
        results: [
          {
            expediente_id: 42,
            expediente_numero: '42/2025',
            resolucion_identificador: 'RESOLUCIÓN 42/2025',
            fecha_emision: '2025-11-10T12:00:00Z',
            titulo: 'Inasistencia [Información médica reservada]',
            reglamentos_respaldantes: ['Art. 14 R.I.'],
            reglamento_invocado: 'Art. 14 R.I.',
            puntos_finales: '-1.50',
            tipo: 'sancion'
          }
        ]
      });

      expect(component.catalogoExpedientesDescargo.length).toBe(1);
      expect(component.catalogoExpedientesDescargo[0]).toEqual({
        id: 42,
        numero: '42/2025',
        titulo: 'Inasistencia [Información médica reservada]',
        fecha_emision: '2025-11-10T12:00:00Z',
        motivo: '',
        reglamento_invocado: 'Art. 14 R.I.',
        puntos: -1.5,
        tipo_accion: 'SANCTION'
      });
    });
  });
});
