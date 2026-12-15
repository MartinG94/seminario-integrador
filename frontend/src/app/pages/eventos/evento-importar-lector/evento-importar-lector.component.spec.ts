import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, throwError } from 'rxjs';
import {
  EventoInstitucional,
  ImportarLectorAplicarResponse,
  ImportarLectorPreviewResponse,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService } from '../../../services/notification.service';
import { EventoEstadoBadgeComponent } from '../shared/evento-estado-badge/evento-estado-badge.component';
import { EventoImportarLectorComponent } from './evento-importar-lector.component';

describe('EventoImportarLectorComponent', () => {
  let fixture: ComponentFixture<EventoImportarLectorComponent>;
  let component: EventoImportarLectorComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;

  const eventoBase: EventoInstitucional = {
    id: 22,
    titulo: 'Asamblea Anual',
    categoria: 'REUNION',
    tipo: 'ASAMBLEA_ORDINARIA',
    modalidad: 'PRESENCIAL_SEDE',
    fecha_programada: '2026-11-20T18:00:00Z',
    estado: 'EN_CURSO',
    modo_convocatoria: 'GRUPO',
  };

  const previewMock: ImportarLectorPreviewResponse = {
    nombre_archivo: 'fichajes.csv',
    columnas: ['NroSocio', 'Entrada', 'Salida', 'Terminal'],
    unidad: 'CSV',
    mapa_sugerido: { numero: 'NroSocio', entrada: 'Entrada', salida: 'Salida', equipo: 'Terminal' },
    mapa_aplicado: { numero: 'NroSocio', entrada: 'Entrada', salida: 'Salida', equipo: 'Terminal' },
    filas_validas: 1,
    filas_con_error: 1,
    resultados: [
      {
        ubicacion: 'Fila 2',
        numero_socio: 1200,
        socio_id: 10,
        socio_nombre: 'Juan Pérez',
        llegada: '2026-11-20T18:05:00-03:00',
        salida: '2026-11-20T20:00:00-03:00',
        dispositivo: 'Puerta 1',
        estado_calculado: 'PRESENTE',
        minutos_tardanza: 5,
        minutos_retiro: 0,
        error: null,
      },
      {
        ubicacion: 'Fila 3',
        numero_socio: 9999,
        socio_id: null,
        socio_nombre: null,
        llegada: '2026-11-20T18:10:00-03:00',
        salida: null,
        dispositivo: 'Puerta 1',
        estado_calculado: null,
        minutos_tardanza: 0,
        minutos_retiro: 0,
        error: 'No corresponde a un socio convocado.',
      },
    ],
  };

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', [
      'vistaPreviaImportacionLector',
      'aplicarImportacionLector',
    ]);
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning', 'info']);

    await TestBed.configureTestingModule({
      imports: [CommonModule, FormsModule, MatFormFieldModule, MatSelectModule, NoopAnimationsModule],
      declarations: [EventoImportarLectorComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EventoImportarLectorComponent);
    component = fixture.componentInstance;
    component.evento = { ...eventoBase };
    fixture.detectChanges();
  });

  it('rechaza formatos no soportados sin invocar al backend (RF-55, RF-60)', () => {
    const archivoInvalido = new File(['contenido'], 'fichajes.txt', { type: 'text/plain' });
    component.seleccionarArchivo(archivoInvalido);

    expect(component.archivo).toBeNull();
    expect(notificationSpy.error).toHaveBeenCalledWith(
      'Formato no admitido. Seleccioná un archivo .csv, .xlsx o .json.'
    );
    fixture.detectChanges();
    // F5: el mismo aviso no se repite en línea.
    expect(fixture.nativeElement.querySelector('[role="alert"]')).toBeNull();
    expect(eventoServiceSpy.vistaPreviaImportacionLector).not.toHaveBeenCalled();
  });

  it('recorre los 3 pasos (archivo, mapeo y vista previa) y aplica re-enviando archivo y mapa (RF-56..59)', () => {
    const csv = new File(['NroSocio,Entrada\n1200,18:05'], 'fichajes.csv', { type: 'text/csv' });
    const aplicarRes: ImportarLectorAplicarResponse = {
      aplicadas: 1,
      ignoradas: 1,
      asistencias: [],
    };
    eventoServiceSpy.vistaPreviaImportacionLector.and.returnValue(of(previewMock));
    eventoServiceSpy.aplicarImportacionLector.and.returnValue(of(aplicarRes));
    const emitSpy = spyOn(component.importacionAplicada, 'emit');

    component.seleccionarArchivo(csv);
    component.analizarArchivo();

    expect(component.paso).toBe(2);
    expect(component.mapa.numero).toBe('NroSocio');
    expect(component.mapa.entrada).toBe('Entrada');

    component.generarVistaPreviaConMapa();
    expect(component.paso).toBe(3);
    expect(eventoServiceSpy.vistaPreviaImportacionLector).toHaveBeenCalledTimes(2);

    component.aplicarFichajes();
    expect(eventoServiceSpy.aplicarImportacionLector).toHaveBeenCalledWith(22, csv, {
      numero: 'NroSocio',
      entrada: 'Entrada',
      salida: 'Salida',
      equipo: 'Terminal',
    });
    expect(emitSpy).toHaveBeenCalledWith(aplicarRes);
  });

  it('avisa cuántos convocados sin marca quedaron Ausentes por el lector', () => {
    const csv = new File(['NroSocio,Entrada\n1200,18:05'], 'fichajes.csv', { type: 'text/csv' });
    eventoServiceSpy.vistaPreviaImportacionLector.and.returnValue(of(previewMock));
    eventoServiceSpy.aplicarImportacionLector.and.returnValue(
      of({ aplicadas: 2, ignoradas: 0, ausentes_por_lector: 1, asistencias: [] })
    );

    component.seleccionarArchivo(csv);
    component.analizarArchivo();
    component.generarVistaPreviaConMapa();
    component.aplicarFichajes();

    expect(notificationSpy.success).toHaveBeenCalledWith(
      'Importación aplicada: 2 fichaje(s) incorporado(s) a la planilla. ' +
        '1 convocado(s) sin registro en el lector quedaron Ausentes.'
    );
  });

  it('informa error de formato del backend sin avanzar ni aplicar cambios (RF-60)', () => {
    const csv = new File(['corrupto'], 'malo.csv', { type: 'text/csv' });
    eventoServiceSpy.vistaPreviaImportacionLector.and.returnValue(
      throwError(() => ({ error: { detail: 'Encabezados inválidos en CSV.' } }))
    );

    component.seleccionarArchivo(csv);
    component.analizarArchivo();

    expect(component.paso).toBe(1);
    expect(notificationSpy.error).toHaveBeenCalledWith('Encabezados inválidos en CSV.');
  });

  it('m-07, m-11, m-13 y M14 badge: respeta mapa_aplicado null, notifica HTTP solo por toast y renderiza badge + Número de Socio', () => {
    const previewSinSalida: ImportarLectorPreviewResponse = {
      ...previewMock,
      mapa_aplicado: { numero: 'NroSocio', entrada: 'Entrada', salida: null, equipo: null },
      resultados: [
        {
          ...previewMock.resultados[0],
          estado_calculado: 'TARDE_LEVE',
        },
        previewMock.resultados[1],
      ],
    };

    const csv = new File(['NroSocio,Entrada\n1200,18:05'], 'fichajes.csv', { type: 'text/csv' });
    eventoServiceSpy.vistaPreviaImportacionLector.and.returnValue(of(previewSinSalida));

    component.seleccionarArchivo(csv);
    component.analizarArchivo();
    expect(component.mapa.salida).toBe('');
    expect(component.mapa.equipo).toBe('');

    component.generarVistaPreviaConMapa();
    fixture.detectChanges();

    const tableText = (fixture.nativeElement.querySelector('.aveit-lector-table')?.textContent || '');
    expect(tableText).toContain('Número de Socio');
    // F8: la hora se muestra legible en hora argentina, no en ISO crudo.
    expect(tableText).toContain('20/11/2026 18:05');
    expect(tableText).not.toContain('2026-11-20T18:05');
    expect(tableText).not.toContain('N° Socio');
    expect(tableText).toContain('Llegada tarde leve');
    expect(tableText).toContain('Excluida');
    expect(tableText).not.toContain('TARDE_LEVE');
    expect(fixture.nativeElement.querySelectorAll('app-evento-estado-badge').length).toBe(1);

    // m-11: error HTTP en aplicarFichajes solo va por toast
    eventoServiceSpy.aplicarImportacionLector.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'El evento ya fue cerrado.' } }))
    );
    component.aplicarFichajes();
    fixture.detectChanges();
    expect(notificationSpy.error).toHaveBeenCalledWith('El evento ya fue cerrado.');
    expect(fixture.nativeElement.querySelector('[role="alert"]')).toBeNull();
  });

  it('m-19: usa aria-current="step" en el indicador del paso activo y role="status" en el resumen', () => {
    const activePill = fixture.nativeElement.querySelector('.aveit-paso-pill--activo');
    expect(activePill?.getAttribute('aria-current')).toBe('step');
    // F11: el aria-label del indicador necesita un rol para anunciarse.
    const indicador = fixture.nativeElement.querySelector('.aveit-pasos-indicador');
    expect(indicador?.getAttribute('role')).toBe('group');

    const csv = new File(['NroSocio,Entrada\n1200,18:05'], 'fichajes.csv', { type: 'text/csv' });
    eventoServiceSpy.vistaPreviaImportacionLector.and.returnValue(of(previewMock));
    component.seleccionarArchivo(csv);
    component.analizarArchivo();
    component.generarVistaPreviaConMapa();
    fixture.detectChanges();

    const summary = fixture.nativeElement.querySelector('.aveit-preview-summary');
    expect(summary?.getAttribute('role')).toBe('status');
  });
});
