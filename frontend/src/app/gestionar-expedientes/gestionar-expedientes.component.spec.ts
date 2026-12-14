import { ComponentsModule } from '../components/components.module';
import { A11yModule } from '@angular/cdk/a11y';
import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { CommonModule } from '@angular/common';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { RouterTestingModule } from '@angular/router/testing';
import { MatButtonModule } from '@angular/material/button';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { SpanishPaginatorIntl } from '../shared/spanish-paginator-intl';
import { of, Subject, throwError } from 'rxjs';
import { NotificationService } from '../services/notification.service';

import { GestionarExpedientesComponent, InvolucradoJustificacion } from './gestionar-expedientes.component';
import { AuthService } from '../services/auth.service';
import { TribunalDataService, BoardResponseDTO, Expediente, EstadoExpediente } from '../services/tribunal-data.service';
import {
  AntecedenteT03DTO,
  ComposicionTribunalDTO,
  DecisionCausalDTO,
  DescargoDetalleDTO,
  ExpedienteApiService,
  HistorialT01DTO,
  ValoracionT03DTO
} from '../services/expediente-api.service';
import { SocioApiService, SocioListItemDTO } from '../services/socio-api.service';
import { ValoracionT03PanelComponent } from './valoracion-t03-panel/valoracion-t03-panel.component';

describe('GestionarExpedientesComponent', () => {
  let component: GestionarExpedientesComponent;
  let fixture: ComponentFixture<GestionarExpedientesComponent>;
  let authService: AuthService;
  let dataService: TribunalDataService;
  let httpMock: HttpTestingController;
  let notifications: jasmine.SpyObj<NotificationService>;
  let expedienteApi: ExpedienteApiService;

  const mockBoardResponse: BoardResponseDTO = {
    columns: [
      { key: 'creado', label: 'Expediente Creado', cases: [] },
      { key: 'justificando', label: 'En período de justificaciones', cases: [] },
      { key: 'revision_resolucion', label: 'Justificaciones en revisión', cases: [] },
      { key: 'espera_resolucion', label: 'Espera de resolución', cases: [] },
      { key: 'pendiente_correos', label: 'Pendiente de correos', cases: [] },
      { key: 'emitido', label: 'Expedientes ya emitidos', cases: [] }
    ]
  };

  beforeEach(async () => {
    notifications = jasmine.createSpyObj('NotificationService', ['error', 'success', 'warning', 'info']);
    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        ComponentsModule,
        A11yModule,
        HttpClientTestingModule,
        FormsModule,
        RouterTestingModule,
        MatButtonModule,
        MatAutocompleteModule,
        MatFormFieldModule,
        MatInputModule,
        MatPaginatorModule,
        NoopAnimationsModule
      ],
      declarations: [GestionarExpedientesComponent, ValoracionT03PanelComponent],
      providers: [
        { provide: MatPaginatorIntl, useClass: SpanishPaginatorIntl },
        { provide: NotificationService, useValue: notifications },
        TribunalDataService,
        AuthService
      ]
    }).compileComponents();
  });

  beforeEach(() => {
    fixture = TestBed.createComponent(GestionarExpedientesComponent);
    component = fixture.componentInstance;
    authService = TestBed.inject(AuthService);
    dataService = TestBed.inject(TribunalDataService);
    httpMock = TestBed.inject(HttpTestingController);
    expedienteApi = TestBed.inject(ExpedienteApiService);

    // Mockear reglamentos vigentes y tablero inicial
    spyOn(expedienteApi, 'listarReglamentos').and.returnValue(of({
      reglamentos: [
        'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión',
        'Estatuto - Art. 25: Deberes y obligaciones de los socios'
      ]
    }));
    spyOn(dataService, 'obtenerTablero').and.returnValue(of(mockBoardResponse));
    spyOn(expedienteApi, 'listarCatalogoAntecedentes').and.returnValue(of([]));

    fixture.detectChanges();
  });

  it('debe crearse correctamente', () => {
    expect(component).toBeTruthy();
  });

  it('debe configurar las seis columnas canónicas del ciclo de vida ordenadas correctamente', () => {
    expect(component.columnasKanban.length).toBe(6);
    const estados = component.columnasKanban.map(c => c.estado);
    expect(estados).toEqual([
      'creado',
      'justificando',
      'revision_resolucion',
      'pendiente_firma',
      'pendiente_correos',
      'emitido'
    ]);
  });

  it('debe inicializar colapsadas creado, pendiente_correos y emitido y permitir colapsar y expandir columnas', () => {
    expect(component.isColumnaColapsada('creado')).toBeTrue();
    expect(component.isColumnaColapsada('pendiente_correos')).toBeTrue();
    expect(component.isColumnaColapsada('emitido')).toBeTrue();
    expect(component.isColumnaColapsada('justificando')).toBeFalse();
    expect(component.isColumnaColapsada('revision_resolucion')).toBeFalse();
    expect(component.isColumnaColapsada('pendiente_firma')).toBeFalse();

    component.toggleColapsar('emitido');
    expect(component.isColumnaColapsada('emitido')).toBeFalse();
    component.toggleColapsar('emitido');
    expect(component.isColumnaColapsada('emitido')).toBeTrue();
  });

  it('columnasKanbanVisibles debe mostrar únicamente la columna filtrada si filtroEstado está activo', () => {
    component.filtroEstado = 'justificando';
    expect(component.columnasKanbanVisibles.length).toBe(1);
    expect(component.columnasKanbanVisibles[0].estado).toBe('justificando');
  });

  it('puedeVotarOFirmar debe ser true únicamente para miembros con rol TD', () => {
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
    expect(component.puedeVotarOFirmar).toBeTrue();
  });

  it('puedeVotarOFirmar debe ser false para CD, ADMIN u otros roles sin rol TD', () => {
    spyOn(authService, 'tieneRol').and.callFake((...roles) => !roles.includes('TD'));
    expect(component.puedeVotarOFirmar).toBeFalse();
  });

  it('cargarDatosTablero debe llamar a obtenerTablero con los filtros ingresados (CA2)', () => {
    component.filtroSocio = '74907';
    component.filtroEstado = 'creado';
    component.filtroFechaDesde = '2026-01-01';
    component.filtroFechaHasta = '2026-03-31';

    component.cargarDatosTablero();

    expect(dataService.obtenerTablero).toHaveBeenCalledWith({
      socio: '74907',
      estado: 'creado',
      fecha_desde: '2026-01-01',
      fecha_hasta: '2026-03-31'
    });
  });

  it('cambiar el selector de Estado en el DOM auto-aplica filtros y mantiene visible el botón + si hay más resultados', () => {
    const mockConMas: any = {
      columns: [
        {
          key: 'justificando',
          label: 'En Justificación',
          cases: [],
          total_count: 12,
          has_more: true
        }
      ],
      total_count: 12
    };
    (dataService.obtenerTablero as jasmine.Spy).and.returnValue(of(mockConMas));
    (dataService.obtenerTablero as jasmine.Spy).calls.reset();

    const selectEstado: HTMLSelectElement = fixture.nativeElement.querySelector('#filtro-estado');
    expect(selectEstado).toBeTruthy();

    selectEstado.value = 'justificando';
    selectEstado.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(component.filtroEstado).toBe('justificando');
    expect(dataService.obtenerTablero).toHaveBeenCalledWith(jasmine.objectContaining({
      estado: 'justificando'
    }));
    expect(component.getTotalColumnCount('justificando')).toBe(12);
    expect(component.tieneMasEnColumna('justificando')).toBeTrue();
    const btnMas = fixture.nativeElement.querySelector('.btn-mostrar-mas');
    expect(btnMas).toBeTruthy();
  });

  it('getIconoOrden debe retornar swap_vert para columnas no ordenadas y arrow_upward/arrow_downward segun ordenAscendente', () => {
    component.columnaOrden = 'numero';
    component.ordenAscendente = true;

    expect(component.getIconoOrden('numero')).toBe('arrow_upward');
    expect(component.getIconoOrden('titulo')).toBe('swap_vert');

    component.cambiarOrden('numero');
    expect(component.ordenAscendente).toBeFalse();
    expect(component.getIconoOrden('numero')).toBe('arrow_downward');

    component.cambiarOrden('titulo');
    expect(component.columnaOrden).toBe('titulo');
    expect(component.ordenAscendente).toBeTrue();
    expect(component.getIconoOrden('titulo')).toBe('arrow_upward');
    expect(component.getIconoOrden('numero')).toBe('swap_vert');
  });

  it('debe renderizar el encabezado estilo mis expedientes con Exp. y sortable-th en vista tabla', () => {
    component.vistaActual = 'tabla';
    fixture.detectChanges();

    const compiled = fixture.nativeElement as HTMLElement;
    const expTh = compiled.querySelector('thead th.sortable-th');
    expect(expTh).toBeTruthy();
    expect(expTh?.textContent).toContain('Exp.');
    expect(compiled.querySelector('.card-header-tabs-teal .card-title')?.textContent).toContain('Detalle de Expedientes');
  });

  it('transicionarEstado debe invocar transicionarExpediente del servicio (CA3 y CA4)', () => {
    const expMock = {
      id: '1',
      numero: 'EXP-001',
      socio: 'Lucas G',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Falta',
      fechaCreacion: '2026-03-01',
      estado: 'creado' as const,
      horasRestantes: 0,
      tipo: 'falta' as const,
      puntos: -1,
      transicionesPermitidas: ['justificando' as const]
    };

    spyOn(dataService, 'transicionarExpediente').and.returnValue(of({ detail: 'Ok' }));
    spyOn(component, 'cargarDatosTablero');

    component.transicionarEstado(expMock, 'justificando');

    expect(dataService.transicionarExpediente).toHaveBeenCalledWith('1', 'justificando');
    expect(component.cargarDatosTablero).toHaveBeenCalled();
  });

  it('debe mostrar el botón Abrir Período de Justificaciones en el modal de detalle sólo para TD cuando el expediente está creado y transicionarlo al hacer clic', () => {
    const expMock = {
      id: '1',
      numero: 'EXP-001',
      socio: 'Lucas G',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Falta',
      fechaCreacion: '2026-03-01',
      estado: 'creado' as const,
      horasRestantes: 0,
      tipo: 'falta' as const,
      puntos: -1,
      transicionesPermitidas: ['justificando' as const]
    };

    spyOn(authService, 'tieneRol').and.callFake((...roles: string[]) => roles.includes('TD'));
    spyOn(dataService, 'transicionarExpediente').and.returnValue(of({ detail: 'Ok' }));
    spyOn(component, 'cargarDatosTablero');

    component.expedienteSeleccionado = expMock;
    component.modalDetalleAbierto = true;
    fixture.detectChanges();

    const btnModal = fixture.nativeElement.querySelector('.btn-abrir-justificaciones') as HTMLButtonElement | null;
    expect(btnModal).not.toBeNull();

    btnModal!.click();
    fixture.detectChanges();

    expect(dataService.transicionarExpediente).toHaveBeenCalledWith('1', 'justificando');
    expect(component.modalDetalleAbierto).toBeFalse();
    expect(component.cargarDatosTablero).toHaveBeenCalled();
  });

  it('no debe mostrar el botón Abrir Período de Justificaciones si el rol no es TD o el estado no es creado', () => {
    const expMock = {
      id: '1',
      numero: 'EXP-001',
      socio: 'Lucas G',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Falta',
      fechaCreacion: '2026-03-01',
      estado: 'justificando' as const,
      horasRestantes: 120,
      tipo: 'falta' as const,
      puntos: -1
    };

    const rolSpy = spyOn(authService, 'tieneRol').and.returnValue(true);
    component.expedienteSeleccionado = expMock;
    component.modalDetalleAbierto = true;
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('.btn-abrir-justificaciones')).toBeNull();

    expMock.estado = 'creado' as any;
    rolSpy.and.returnValue(false);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('.btn-abrir-justificaciones')).toBeNull();
  });

  it('onTableKeyDown debe navegar entre filas con ArrowDown y ArrowUp sin hacer scroll', () => {
    const expMock = {
      id: '1',
      numero: 'EXP-001',
      socio: 'Lucas G',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Falta',
      fechaCreacion: '2026-03-01',
      estado: 'creado' as const,
      horasRestantes: 0,
      tipo: 'falta' as const,
      puntos: -1
    };

    const dummyNextTr = document.createElement('tr');
    spyOn(dummyNextTr, 'focus');

    const dummyCurrentTr = document.createElement('tr');
    const parentTable = document.createElement('table');
    const tbody = document.createElement('tbody');
    tbody.appendChild(dummyCurrentTr);
    tbody.appendChild(dummyNextTr);
    parentTable.appendChild(tbody);

    const eventDown = new KeyboardEvent('keydown', { key: 'ArrowDown' });
    spyOn(eventDown, 'preventDefault');

    // Simular event target
    Object.defineProperty(eventDown, 'target', { value: dummyCurrentTr });

    component.onTableKeyDown(eventDown, expMock);

    expect(eventDown.preventDefault).toHaveBeenCalled();
    expect(dummyNextTr.focus).toHaveBeenCalled();
  });

  it('onKanbanCardKeyDown debe navegar con ArrowDown y ArrowRight en el tablero kanban', () => {
    const expMock = {
      id: '1',
      numero: 'EXP-001',
      socio: 'Lucas G',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Falta',
      fechaCreacion: '2026-03-01',
      estado: 'creado' as const,
      horasRestantes: 0,
      tipo: 'falta' as const,
      puntos: -1
    };

    const col1 = document.createElement('div');
    col1.className = 'kanban-col-mat';
    const card1 = document.createElement('div');
    card1.className = 'kanban-card-mat';
    const card2 = document.createElement('div');
    card2.className = 'kanban-card-mat';
    col1.appendChild(card1);
    col1.appendChild(card2);
    spyOn(card2, 'focus');

    const eventDown = new KeyboardEvent('keydown', { key: 'ArrowDown' });
    spyOn(eventDown, 'preventDefault');
    Object.defineProperty(eventDown, 'target', { value: card1 });

    component.onKanbanCardKeyDown(eventDown, expMock);

    expect(eventDown.preventDefault).toHaveBeenCalled();
    expect(card2.focus).toHaveBeenCalled();
  });

  describe('Tarjetas Kanban simplificadas (observaciones PO PR #50)', () => {
    function renderCase(overrides: Partial<Expediente> = {}): Expediente {
      const expediente: Expediente = {
        id: 'case-1', numero: 'EXP-0007/2026', socio: 'Socio secundario',
        legajo: '74907', subcomision: 'Subcomisión secundaria',
        motivo: 'Inasistencia a reunión institucional', fechaCreacion: '2026-10-07',
        estado: 'creado', horasRestantes: 24, tipo: 'falta', puntos: -1,
        urgencia: 'urgente', cantidadSocios: 1,
        firmas: { juecesFirmantes: ['Juez 1', 'Juez 2', 'Juez 3'] },
        ...overrides
      };
      component.columnasColapsadas[expediente.estado] = false;
      component.expedientes = [expediente];
      fixture.detectChanges();
      return expediente;
    }

    it('muestra únicamente ID, urgencia, puntos, motivo, fecha y cantidad de involucrados en las seis etapas', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      for (const column of component.columnasKanban) {
        renderCase({ estado: column.estado });
        const cards: HTMLElement[] = Array.from(fixture.nativeElement.querySelectorAll('.kanban-card-mat'));
        expect(cards.length).toBe(1);
        const card = cards[0];
        expect(card.innerText.replace(/\s+/g, ' ').trim()).toBe(
          '7/2026 Urgente -1 pts Inasistencia a reunión institucional 07/10/2026 group 1'
        );
        expect(card.querySelector('button, .card-subcomm, .timer-badge')).toBeNull();
      }
    });

    it('conserva el número canónico y mantiene ID y puntos sin quiebres', () => {
      const expediente = renderCase({ numero: 'EXP-1234/2026', puntos: 2, urgencia: 'baja' });
      const id: HTMLElement | null = fixture.nativeElement.querySelector('.card-id');
      const points: HTMLElement | null = fixture.nativeElement.querySelector('.card-points');
      expect(id?.textContent?.trim()).toBe('1234/2026');
      expect(points?.textContent?.trim()).toBe('+2 pts');
      if (id && points) {
        expect(getComputedStyle(id).whiteSpace).toBe('nowrap');
        expect(getComputedStyle(points).whiteSpace).toBe('nowrap');
      }
      expect(expediente.numero).toBe('EXP-1234/2026');
    });

    it('mantiene el signo de puntos fraccionarios y Normal para registros anteriores', () => {
      renderCase({ numero: '018/2026', puntos: -0.5, urgencia: undefined });
      const card: HTMLElement = fixture.nativeElement.querySelector('.kanban-card-mat');
      expect(card.innerText.replace(/\s+/g, ' ').trim()).toBe(
        '18/2026 Normal -0.5 pts Inasistencia a reunión institucional 07/10/2026 group 1'
      );
    });

    it('mantiene legible el máximo de puntos sin desbordar ni superponer los datos de cabecera', () => {
      fixture.nativeElement.style.width = '375px';
      renderCase({ numero: 'EXP-1234/2026', puntos: 99999999.99 });
      const card: HTMLElement = fixture.nativeElement.querySelector('.kanban-card-mat');
      const header: HTMLElement = card.querySelector('.card-top')!;
      expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth);
      expect(header.scrollWidth).toBeLessThanOrEqual(header.clientWidth);
      expect(card.querySelector('.card-points')?.textContent?.trim()).toBe('+99999999.99 pts');
      const bounds = Array.from(header.children).map(element => element.getBoundingClientRect());
      for (let index = 0; index < bounds.length; index++) {
        for (const other of bounds.slice(index + 1)) {
          const current = bounds[index];
          const overlap = Math.min(current.right, other.right) > Math.max(current.left, other.left) &&
            Math.min(current.bottom, other.bottom) > Math.max(current.top, other.top);
          expect(overlap).toBeFalse();
        }
      }
    });

    it('permite abrir el detalle mediante clic, Enter y espacio', () => {
      const expediente = renderCase();
      const card: HTMLElement = fixture.nativeElement.querySelector('.kanban-card-mat');
      spyOn(component, 'abrirDetalle');
      expect(card.tabIndex).toBe(0);
      card.click();
      card.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      card.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true }));
      expect(component.abrirDetalle).toHaveBeenCalledTimes(3);
      expect(component.abrirDetalle).toHaveBeenCalledWith(expediente);
    });
  });

  describe('Clasificador e indicador visual de urgencia (SCRUM-78)', () => {
    it('notifica un fallo de urgencia como error y conserva su valor anterior', () => {
      component.expedienteSeleccionado = { id: '1', urgencia: 'normal' } as Expediente;
      spyOn(dataService, 'actualizarUrgencia').and.returnValue(
        throwError(() => ({ status: 500, error: { detail: 'Traceback database' } })));
      component.cambiarUrgenciaExpediente('urgente');
      expect(notifications.error).toHaveBeenCalledOnceWith('No se pudo actualizar la urgencia.');
      expect(notifications.success).not.toHaveBeenCalled();
      expect(component.expedienteSeleccionado.urgencia).toBe('normal');
    });

    it('SCRUM-138 A-08: informa que el correo de apertura se envió al despachar', () => {
      spyOn(dataService, 'transicionarExpediente').and.returnValue(of({
        estado: 'justificando',
        outbox_status: 'SENT'
      }));
      component.transicionarEstado({ id: '1', numero: 'EXP-0007/2026' } as Expediente, 'justificando');
      expect(notifications.success).toHaveBeenCalledOnceWith(
        'Expediente 7/2026 en Justificando: se notificó la apertura al socio por correo.');
      expect(notifications.warning).not.toHaveBeenCalled();
    });

    it('SCRUM-138 A-08: advierte cuando el correo de apertura quedó pendiente', () => {
      const pendiente = 'Expediente 7/2026 en Justificando, pero el correo de apertura quedó '
        + 'pendiente de envío. El sistema lo reintentará automáticamente.';
      spyOn(dataService, 'transicionarExpediente').and.returnValue(of({
        estado: 'justificando',
        outbox_status: 'PENDING'
      }));
      component.transicionarEstado({ id: '1', numero: 'EXP-0007/2026' } as Expediente, 'justificando');
      expect(notifications.warning).toHaveBeenCalledOnceWith(pendiente);
      expect(notifications.success).not.toHaveBeenCalled();
    });

    it('SCRUM-138 A-08: informa como error un correo de apertura que agotó sus reintentos', () => {
      spyOn(dataService, 'transicionarExpediente').and.returnValue(of({
        estado: 'justificando',
        outbox_status: 'FAILED'
      }));
      component.transicionarEstado({ id: '1', numero: 'EXP-0007/2026' } as Expediente, 'justificando');
      expect(notifications.error).toHaveBeenCalledOnceWith(
        'Expediente 7/2026 en Justificando, pero no se pudo enviar el correo de apertura. '
        + 'Revisá la dirección de correo del socio y reenviá la notificación.');
      expect(notifications.warning).not.toHaveBeenCalled();
      expect(notifications.success).not.toHaveBeenCalled();
    });

    it('notifica fallos de transición sin insertarlos como mensajes de éxito', () => {
      spyOn(dataService, 'transicionarExpediente').and.returnValue(
        throwError(() => ({ status: 400, error: { to_status: ['Transición no permitida.'] } })));
      component.transicionarEstado({ id: '1', numero: '001/2026' } as Expediente, 'justificando');
      fixture.detectChanges();
      expect(notifications.error).toHaveBeenCalledOnceWith('Transición no permitida.');
      expect(notifications.success).not.toHaveBeenCalled();
      expect(fixture.nativeElement.textContent).not.toContain('Transición no permitida.');
    });

    it('notifica un fallo de tablero y ofrece reintentar su carga', () => {
      (dataService.obtenerTablero as jasmine.Spy).and.returnValue(throwError(() => ({ status: 500 })));
      component.cargarDatosTablero();
      fixture.detectChanges();
      expect(notifications.error).toHaveBeenCalledWith('No se pudo cargar el tablero. Intentá nuevamente.');
      const retry = fixture.nativeElement.querySelector('[aria-label="Reintentar carga del tablero"]') as HTMLButtonElement;
      expect(retry).toBeTruthy();
      (dataService.obtenerTablero as jasmine.Spy).and.returnValue(of(mockBoardResponse));
      retry.click();
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('[aria-label="Reintentar carga del tablero"]')).toBeNull();
    });
    it('debe mapear correctamente etiquetas, clases e iconos de urgencia', () => {
      expect(component.getUrgenciaLabel('baja')).toBe('Baja');
      expect(component.getUrgenciaLabel('normal')).toBe('Normal');
      expect(component.getUrgenciaLabel('urgente')).toBe('Urgente');
      expect(component.getUrgenciaLabel(undefined)).toBe('Normal');

      expect(component.getUrgenciaBadgeClass('urgente')).toBe('badge-mat-danger');

      expect(component.getUrgenciaBadgeClass('normal')).toBe('badge-mat-info');
      expect(component.getUrgenciaBadgeClass('baja')).toBe('badge-mat-success');

      expect(component.getUrgenciaIcon('urgente')).toBe('priority_high');
      expect(component.getUrgenciaIcon('normal')).toBe('horizontal_rule');
      expect(component.getUrgenciaIcon('baja')).toBe('arrow_downward');
    });

    it('cargarDatosTablero debe incluir el filtro de urgencia si está seleccionado', () => {
      component.filtroUrgencia = 'urgente';
      component.cargarDatosTablero();

      expect(dataService.obtenerTablero).toHaveBeenCalledWith(jasmine.objectContaining({
        urgencia: 'urgente'
      }));
    });

    it('cambiarUrgenciaExpediente debe actualizar la urgencia vía TribunalDataService', () => {
      const expMock: any = {
        id: '1',
        numero: 'EXP-001',
        socio: 'Lucas G',
        legajo: '74907',
        subcomision: 'Cómputos',
        motivo: 'Falta',
        fechaCreacion: '2026-03-01',
        estado: 'creado',
        horasRestantes: 0,
        tipo: 'falta',
        puntos: -1,
        urgencia: 'normal'
      };

      spyOn(dataService, 'actualizarUrgencia').and.returnValue(of({ id: 1, urgencia: 'urgente', urgencia_display: 'Urgente' } as any));

      component.expedienteSeleccionado = expMock;
      component.cambiarUrgenciaExpediente('urgente');

      expect(dataService.actualizarUrgencia).toHaveBeenCalledWith('1', 'urgente');
      expect(expMock.urgencia).toBe('urgente');
      expect(notifications.success).toHaveBeenCalledWith('Urgencia actualizada a "Urgente" exitosamente.');
    });
  });
  describe('Evaluación de justificaciones T02 (S4-02)', () => {
    let api: ExpedienteApiService;
    const fundamento = 'El certificado no acredita la fecha de la reunión.';

    const expRevision = {
      id: '12',
      numero: 'EXP-0012/2026',
      socio: 'Ana Pérez',
      legajo: '76001',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia',
      fechaCreacion: '2026-10-01',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -1
    } as Expediente;

    const descargoT02 = (): DescargoDetalleDTO => ({
      id: 5,
      socio_id: 3,
      socio_legajo: '76001',
      socio_nombre: 'Ana Pérez',
      socio_first_name: 'Ana',
      socio_last_name: 'Pérez',
      tipo: 'T02_CERTIFICADO',
      causal: 'Enfermedad certificada',
      texto: 'Adjunto certificado.',
      presentado_at: '2026-10-05T10:00:00Z',
      evidencias: [{ id: 'ev-1', nombre_original: 'certificado.pdf' } as any],
      regla_sugerida: 'ACCEPTED',
      decisiones_causal: []
    });

    const descargoT03 = (): DescargoDetalleDTO => ({
      ...descargoT02(),
      id: 6,
      socio_id: 4,
      socio_legajo: '76002',
      tipo: 'T03_EXTRAORDINARIO',
      causal: '',
      evidencias: [],
      regla_sugerida: undefined,
      decisiones_causal: undefined,
      valoraciones_t03: []
    });

    const detalle = (estado = 'revision_resolucion') => ({
      id: 12,
      numero: 'EXP-0012/2026',
      estado,
      socios: [
        { id: 3, legajo: '76001', nombre: 'Ana Pérez', first_name: 'Ana', last_name: 'Pérez', grupo: '59' },
        { id: 4, legajo: '76002', nombre: 'Bruno Díaz', first_name: 'Bruno', last_name: 'Díaz', grupo: '60' },
        { id: 7, legajo: '76003', nombre: 'Carla Gómez', first_name: 'Carla', last_name: 'Gómez', grupo: '61' }
      ],
      descargos: [descargoT02(), descargoT03()]
    });

    const decisionRegistrada = {
      id: 1, version: 1, decision: 'REJECTED', decision_display: 'Rechazada'
    } as DecisionCausalDTO;

    beforeEach(() => {
      api = TestBed.inject(ExpedienteApiService);
    });

    function abrirComo(rol: string, estado = 'revision_resolucion'): void {
      spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes(rol as any));
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of(detalle(estado)));
      component.abrirDetalle({ ...expRevision, estado } as Expediente);
    }

    function filaT02() {
      return component.involucradosJustificacion.find(f => f.descargo?.id === 5)!;
    }

    function evaluarT02() {
      abrirComo('TD');
      const fila = filaT02();
      component.seleccionarInvolucrado(fila);
      return fila;
    }

    it('lista una fila por involucrado con su estado de justificación', () => {
      abrirComo('TD');

      expect(api.obtenerDetalleExpediente).toHaveBeenCalledWith('12');
      const filas = component.involucradosJustificacion;
      expect(filas.map(f => f.legajo)).toEqual(['76001', '76002', '76003']);
      expect(filas.map(f => [f.nombre, f.apellido, f.grupo])).toEqual([
        ['Ana', 'Pérez', '59'], ['Bruno', 'Díaz', '60'], ['Carla', 'Gómez', '61']
      ]);
      expect(filas.map(f => component.estadoJustificacion(f))).toEqual([
        'Pendiente de evaluación', 'Pendiente de evaluación', 'Sin justificación'
      ]);
    });

    it('permite evaluar las justificaciones con descargo vigente', () => {
      abrirComo('TD');
      const [t02, t03, sinDescargo] = component.involucradosJustificacion;

      expect(component.esEvaluable(t02)).toBeTrue();
      expect(component.esEvaluable(t03)).toBeTrue();
      expect(component.esEvaluable(sinDescargo)).toBeFalse();
    });

    it('carga justificaciones e involucrados al abrir el detalle', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of(detalle('justificando')));

      component.abrirDetalle({ ...expRevision, estado: 'justificando' } as Expediente);

      expect(api.obtenerDetalleExpediente).toHaveBeenCalledWith('12');
      expect(component.involucradosJustificacion.length).toBe(3);
    });

    it('permite a la Comisión Directiva consultar después de emitida la resolución, sin registrar', () => {
      abrirComo('CD', 'emitido');

      expect(api.obtenerDetalleExpediente).toHaveBeenCalledWith('12');
      expect(component.puedeConsultarJustificaciones).toBeTrue();
      expect(component.puedeEvaluarJustificaciones).toBeFalse();
    });

    it('el Tribunal no puede registrar decisiones una vez emitida la resolución', () => {
      abrirComo('TD', 'emitido');

      expect(component.puedeConsultarJustificaciones).toBeTrue();
      expect(component.puedeEvaluarJustificaciones).toBeFalse();
    });

    it('navega del listado al panel del involucrado y vuelve', () => {
      const fila = evaluarT02();
      expect(component.involucradoSeleccionado).toBe(fila);

      component.volverAListadoInvolucrados();

      expect(component.involucradoSeleccionado).toBeNull();
      expect(component.modalDetalleAbierto).toBeTrue();
    });

    it('exige fundamento al desaprobar y no llama a la API sin él', () => {
      evaluarT02();
      spyOn(api, 'registrarDecisionCausal');
      component.borradorCausal.decision = 'REJECTED';

      expect(component.requiereFundamento()).toBeTrue();
      component.registrarDecisionCausal();

      expect(api.registrarDecisionCausal).not.toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalledWith('Escribí un fundamento de al menos 20 caracteres.');
    });

    it('exige fundamento al apartarse de la sugerencia del sistema', () => {
      const fila = evaluarT02();
      fila.descargo!.regla_sugerida = 'REJECTED';
      component.borradorCausal.decision = 'ACCEPTED';

      expect(component.requiereFundamento()).toBeTrue();
    });

    it('aprueba siguiendo la sugerencia sin fundamento', () => {
      evaluarT02();
      component.borradorCausal.decision = 'ACCEPTED';

      expect(component.requiereFundamento()).toBeFalse();
    });

    it('exige elegir aprobar o desaprobar', () => {
      evaluarT02();
      spyOn(api, 'registrarDecisionCausal');

      component.registrarDecisionCausal();

      expect(api.registrarDecisionCausal).not.toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalledWith('Elegí si aprobás o desaprobás la justificación.');
    });

    it('registra la decisión valorando los comprobantes vigentes y actualiza el estado', () => {
      const fila = evaluarT02();
      spyOn(api, 'registrarDecisionCausal').and.returnValue(of(decisionRegistrada));
      component.borradorCausal.decision = 'REJECTED';
      component.borradorCausal.fundamento = `  ${fundamento}  `;

      component.registrarDecisionCausal();

      expect(api.registrarDecisionCausal).toHaveBeenCalledWith('12', 5, {
        decision: 'REJECTED',
        fundamento,
        evidencia_ids: ['ev-1']
      });
      expect(fila.descargo!.decisiones_causal?.[0]).toBe(decisionRegistrada);
      expect(component.estadoJustificacion(fila)).toBe('Desaprobada');
      expect(component.borradorCausal.decision).toBe('');
      expect(notifications.success).toHaveBeenCalledWith('Decisión registrada (versión 1).');
    });

    it('informa el error del servidor mediante el servicio de notificaciones', () => {
      evaluarT02();
      spyOn(api, 'registrarDecisionCausal').and.returnValue(
        throwError(() => ({ status: 409, error: { detail: 'El expediente no admite decisiones.' } }))
      );
      component.borradorCausal.decision = 'ACCEPTED';

      component.registrarDecisionCausal();

      expect(notifications.error).toHaveBeenCalledWith('El expediente no admite decisiones.');
      expect(component.registrandoCausal).toBeFalse();
    });

    it('abre el comprobante con la descarga segura de evidencias', () => {
      evaluarT02();
      const ventana = { location: { href: '' }, close: jasmine.createSpy('close') };
      spyOn(window, 'open').and.returnValue(ventana as any);
      spyOn(URL, 'createObjectURL').and.returnValue('blob:comprobante');
      spyOn(api, 'descargarEvidencia').and.returnValue(of(new Blob(['%PDF'])));

      component.verComprobante({ id: 'ev-1', nombre_original: 'certificado.pdf' } as any);

      expect(api.descargarEvidencia).toHaveBeenCalledWith('12', 'ev-1');
      expect(ventana.location.href).toBe('blob:comprobante');
    });

    it('cierra la ventana y avisa si no se puede abrir el comprobante', () => {
      evaluarT02();
      const ventana = { location: { href: '' }, close: jasmine.createSpy('close') };
      spyOn(window, 'open').and.returnValue(ventana as any);
      spyOn(api, 'descargarEvidencia').and.returnValue(throwError(() => ({ status: 403 })));

      component.verComprobante({ id: 'ev-1', nombre_original: 'certificado.pdf' } as any);

      expect(ventana.close).toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalledWith('No se pudo abrir el comprobante.');
    });

    it('muestra la tabla de involucrados con el botón Ver Descargo para quienes tienen descargo', () => {
      abrirComo('TD');
      fixture.detectChanges();

      const tabla: HTMLElement = fixture.nativeElement.querySelector('.tabla-involucrados');
      expect(tabla).toBeTruthy();
      expect(tabla.textContent).toContain('Pérez');
      const botones = tabla.querySelectorAll('.btn-ver-descargo');
      expect(botones.length).toBe(2);
      expect(botones[0].textContent).toContain('Descargo');
    });

    it('abre el modal de descargo al hacer clic en Ver Descargo y permite volver al detalle', () => {
      const router = TestBed.inject(Router);
      spyOn(router, 'navigate');
      abrirComo('TD');
      fixture.detectChanges();

      const btnVerDescargo = fixture.nativeElement.querySelector('.btn-ver-descargo') as HTMLButtonElement;
      expect(btnVerDescargo).toBeTruthy();
      btnVerDescargo.click();

      expect(router.navigate).not.toHaveBeenCalled();
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(component.modalDescargoAbierto).toBeTrue();
      expect(component.involucradoSeleccionado).toBeTruthy();
      expect(component.involucradoSeleccionado?.socioId).toBe(3);

      component.volverADetalleDesdeDescargo();
      expect(component.modalDescargoAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
    });

    describe('Valoración T03 en la sala (S4-03)', () => {
      const valoracion = (overrides: Partial<ValoracionT03DTO> = {}): ValoracionT03DTO => ({
        id: 1,
        descargo: 6,
        version: 1,
        resultado: 'ACCEPTED',
        resultado_display: 'Aprobada',
        fundamento,
        antecedentes: [],
        autor: 'miembro.td',
        autor_legajo: '408917',
        autor_rol: 'TD',
        autor_condicion: 'TITULAR',
        autor_condicion_display: 'Miembro Titular',
        created_at: '2026-10-20T15:30:00Z',
        ...overrides
      });

      const antecedente: AntecedenteT03DTO = {
        id: 7,
        numero: 'EXP-0007/2026',
        fecha_emision: '2026-09-15T12:00:00Z',
        motivo: 'Inasistencia a la reunión plenaria',
        reglamento_invocado: 'Art. 86 del Reglamento Interno'
      };

      const payload = { resultado: 'ACCEPTED' as const, fundamento, antecedente_ids: [7] };

      function abrirConT03(valoraciones: ValoracionT03DTO[] = [], rol = 'TD', estado = 'revision_resolucion') {
        const base = detalle(estado);
        base.descargos[1].valoraciones_t03 = valoraciones;
        spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes(rol as any));
        spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of(base));
        component.abrirDetalle({ ...expRevision, estado } as Expediente);
        return component.involucradosJustificacion.find(f => f.descargo?.id === 6)!;
      }

      function valorarT03(valoraciones: ValoracionT03DTO[] = []) {
        const fila = abrirConT03(valoraciones);
        component.verDescargo(fila);
        return fila;
      }

      it('permite valorar un T03 vigente', () => {
        expect(component.esEvaluable(abrirConT03())).toBeTrue();
      });

      it('muestra el T03 sin valorar como pendiente de evaluación', () => {
        expect(component.estadoJustificacion(abrirConT03())).toBe('Pendiente de evaluación');
      });

      it('muestra el resultado de la versión vigente del T03', () => {
        const fila = abrirConT03([
          valoracion({ id: 2, version: 2, resultado: 'REJECTED', resultado_display: 'Desaprobada' }),
          valoracion()
        ]);

        expect(component.estadoJustificacion(fila)).toBe('Desaprobada');
      });

      it('no revela la valoración a la autoridad imputada, que no la recibe del servidor', () => {
        const fila = abrirConT03();
        delete fila.descargo?.valoraciones_t03;

        expect(component.estadoJustificacion(fila)).toBe('Descargo - Otros');
      });

      it('ofrece la acción de valorar el T03 y conserva Ver Descargo en el T02', () => {
        abrirConT03();
        fixture.detectChanges();

        const acciones = Array.from<HTMLElement>(fixture.nativeElement.querySelectorAll('.btn-ver-descargo'));
        expect(acciones.length).toBe(2);
        acciones.forEach(accion => {
          expect(accion.textContent).toContain('Descargo');
        });
      });

      it('sólo ofrece ver el descargo a quien no puede valorar', () => {
        const fila = abrirConT03([], 'CD', 'emitido');

        expect(component.accionDescargo(fila)).toBe('Ver Descargo');
      });

      it('muestra el estado de la valoración en la fila del T03', () => {
        abrirConT03();
        fixture.detectChanges();

        const estados = Array.from<HTMLElement>(fixture.nativeElement.querySelectorAll('.estado-justificacion'));
        expect(estados.length).toBeGreaterThan(0);
      });

      it('integra la evaluación unificada de puntaje final para el T03 sin panel redundante', () => {
        valorarT03();
        fixture.detectChanges();

        expect(fixture.nativeElement.querySelector('app-valoracion-t03-panel')).toBeNull();
        expect(fixture.nativeElement.querySelector('.seccion-evaluacion-descargo')).toBeTruthy();
        expect(fixture.nativeElement.querySelector('.btn-guardar-volver')).toBeTruthy();
      });

      it('no muestra el panel de valoración para el T02', () => {
        abrirConT03();
        component.verDescargo(filaT02());
        fixture.detectChanges();

        expect(fixture.nativeElement.querySelector('app-valoracion-t03-panel')).toBeNull();
        expect(fixture.nativeElement.querySelector('.seccion-evaluacion-descargo')).toBeTruthy();
      });

      it('no da por leído un T03 sin valorar', () => {
        expect(component.getEstadoDescargo(abrirConT03())).toBe('No Leído');
      });

      it('da por leído un T03 valorado', () => {
        expect(component.getEstadoDescargo(abrirConT03([valoracion()]))).toBe('Leído');
      });

      it('no permite generar la resolución con un T03 sin valorar', () => {
        const base = abrirConT03();
        filaT02().descargo!.leido = true;

        expect(component.getEstadoDescargo(base)).toBe('No Leído');
        expect(component.puedeGenerarResolucion).toBeFalse();
      });

      it('permite generar la resolución cuando se valoró el T03', () => {
        spyOn(api, 'registrarValoracionT03').and.returnValue(of(valoracion()));
        valorarT03();
        filaT02().descargo!.leido = true;

        component.registrarValoracionT03(payload);

        expect(component.puedeGenerarResolucion).toBeTrue();
      });

      it('agrega el antecedente encontrado', () => {
        spyOn(api, 'buscarAntecedente').and.returnValue(of(antecedente));
        valorarT03();

        component.buscarAntecedenteT03('7/2026');

        expect(api.buscarAntecedente).toHaveBeenCalledOnceWith('7/2026');
        expect(component.antecedentesT03).toEqual([antecedente]);
      });

      it('no vincula dos veces el mismo antecedente aunque se escriba distinto', () => {
        spyOn(api, 'buscarAntecedente').and.returnValue(of(antecedente));
        valorarT03();
        component.buscarAntecedenteT03('7/2026');

        component.buscarAntecedenteT03('EXP-0007/2026');

        expect(component.antecedentesT03.length).toBe(1);
        expect(notifications.error).toHaveBeenCalledOnceWith('Ese antecedente ya está vinculado.');
      });

      it('notifica el error cuando el antecedente no existe', () => {
        const detail = 'No existe un expediente emitido con ese número.';
        spyOn(api, 'buscarAntecedente').and.returnValue(throwError(() => ({ status: 404, error: { detail } })));
        valorarT03();

        component.buscarAntecedenteT03('999/2026');

        expect(component.antecedentesT03).toEqual([]);
        expect(notifications.error).toHaveBeenCalledOnceWith(detail);
      });

      it('quita un antecedente de la valoración', () => {
        valorarT03();
        component.antecedentesT03 = [antecedente];

        component.quitarAntecedenteT03(7);

        expect(component.antecedentesT03).toEqual([]);
      });

      it('registra la valoración, suma la versión al historial y limpia los antecedentes', () => {
        const nueva = valoracion({ id: 2, version: 2 });
        spyOn(api, 'registrarValoracionT03').and.returnValue(of(nueva));
        const anterior = valoracion();
        const fila = valorarT03([anterior]);
        component.antecedentesT03 = [antecedente];

        component.registrarValoracionT03(payload);

        expect(api.registrarValoracionT03).toHaveBeenCalledOnceWith('12', 6, payload);
        expect(fila.descargo?.valoraciones_t03).toEqual([nueva, anterior]);
        expect(component.antecedentesT03).toEqual([]);
        expect(component.registrandoValoracion).toBeFalse();
        expect(notifications.success).toHaveBeenCalledOnceWith('Valoración registrada (versión 2).');
      });

      it('conserva el borrador si el registro falla', () => {
        const detail = 'No podés valorar: sos parte interesada en esta causa.';
        spyOn(api, 'registrarValoracionT03').and.returnValue(throwError(() => ({ status: 403, error: { detail } })));
        const fila = valorarT03();
        component.antecedentesT03 = [antecedente];

        component.registrarValoracionT03(payload);

        expect(fila.descargo?.valoraciones_t03).toEqual([]);
        expect(component.antecedentesT03).toEqual([antecedente]);
        expect(component.registrandoValoracion).toBeFalse();
        expect(notifications.error).toHaveBeenCalledOnceWith(detail);
      });

      describe('respuestas tardías de la búsqueda de antecedentes', () => {
        let respuesta: Subject<AntecedenteT03DTO>;

        beforeEach(() => {
          respuesta = new Subject<AntecedenteT03DTO>();
          spyOn(api, 'buscarAntecedente').and.returnValue(respuesta);
        });

        it('no la suma al borrador de otro involucrado', () => {
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.verDescargo(filaT02());
          respuesta.next(antecedente);

          expect(component.antecedentesT03).toEqual([]);
        });

        it('no la suma después de volver al listado', () => {
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.volverADetalleDesdeDescargo();
          respuesta.next(antecedente);

          expect(component.antecedentesT03).toEqual([]);
        });

        it('no la suma después de cerrar el expediente', () => {
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.cerrarModales();
          respuesta.next(antecedente);

          expect(component.antecedentesT03).toEqual([]);
        });

        it('no la suma al borrador que sigue a un registro', () => {
          spyOn(api, 'registrarValoracionT03').and.returnValue(of(valoracion()));
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.registrarValoracionT03(payload);
          respuesta.next(antecedente);

          expect(component.antecedentesT03).toEqual([]);
        });

        it('no notifica el error de una búsqueda descartada', () => {
          valorarT03();
          component.buscarAntecedenteT03('999/2026');

          component.volverADetalleDesdeDescargo();
          respuesta.error({ status: 404, error: { detail: 'No existe.' } });

          expect(notifications.error).not.toHaveBeenCalled();
        });

        it('cancela la búsqueda en curso al destruir la sala', () => {
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.ngOnDestroy();

          expect(respuesta.observers.length).toBe(0);
        });

        it('conserva dos búsquedas seguidas del mismo borrador', () => {
          const segunda = new Subject<AntecedenteT03DTO>();
          (api.buscarAntecedente as jasmine.Spy).and.returnValues(respuesta, segunda);
          const otroAntecedente = { ...antecedente, id: 8, numero: 'EXP-0008/2026' };
          valorarT03();
          component.buscarAntecedenteT03('7/2026');
          component.buscarAntecedenteT03('8/2026');

          segunda.next(otroAntecedente);
          respuesta.next(antecedente);

          expect(component.antecedentesT03.map(a => a.id)).toEqual([8, 7]);
        });
      });

      describe('registro y búsquedas en curso', () => {
        it('informa la búsqueda en curso hasta que responde', () => {
          const respuesta = new Subject<AntecedenteT03DTO>();
          spyOn(api, 'buscarAntecedente').and.returnValue(respuesta);
          valorarT03();

          component.buscarAntecedenteT03('7/2026');
          expect(component.buscandoAntecedente).toBeTrue();

          respuesta.next(antecedente);
          respuesta.complete();
          expect(component.buscandoAntecedente).toBeFalse();
        });

        it('deja de informar la búsqueda cuando falla', () => {
          spyOn(api, 'buscarAntecedente').and.returnValue(throwError(() => ({ status: 404 })));
          valorarT03();

          component.buscarAntecedenteT03('999/2026');

          expect(component.buscandoAntecedente).toBeFalse();
        });

        it('deja de informar la búsqueda cuando se descarta el borrador', () => {
          spyOn(api, 'buscarAntecedente').and.returnValue(new Subject<AntecedenteT03DTO>());
          valorarT03();
          component.buscarAntecedenteT03('7/2026');

          component.volverADetalleDesdeDescargo();

          expect(component.buscandoAntecedente).toBeFalse();
        });

        it('no borra el borrador de otro involucrado si el registro responde tarde', () => {
          const respuesta = new Subject<ValoracionT03DTO>();
          spyOn(api, 'registrarValoracionT03').and.returnValue(respuesta);
          const fila = valorarT03();
          component.registrarValoracionT03(payload);

          component.verDescargo(filaT02());
          component.antecedentesT03 = [antecedente];
          respuesta.next(valoracion());

          expect(component.antecedentesT03).toEqual([antecedente]);
          expect(fila.descargo?.valoraciones_t03?.length).toBe(1);
        });

        it('mantiene el bloqueo de doble envío aunque se cierre el expediente', () => {
          const respuesta = new Subject<ValoracionT03DTO>();
          spyOn(api, 'registrarValoracionT03').and.returnValue(respuesta);
          valorarT03();
          component.registrarValoracionT03(payload);

          component.cerrarModales();
          expect(component.registrandoValoracion).toBeTrue();

          respuesta.next(valoracion());
          expect(component.registrandoValoracion).toBeFalse();
        });
      });

      it('muestra el motivo cuando el padrón no está disponible', () => {
        const detail = 'No se pudo confirmar tu condición en el padrón. Intentá nuevamente.';
        spyOn(api, 'registrarValoracionT03').and.returnValue(throwError(() => ({ status: 503, error: { detail } })));
        valorarT03();

        component.registrarValoracionT03(payload);

        expect(notifications.error).toHaveBeenCalledOnceWith(detail);
      });

      it('mantiene el mensaje genérico ante otros errores del servidor', () => {
        const detail = 'Traza interna del servidor.';
        spyOn(api, 'registrarValoracionT03').and.returnValue(throwError(() => ({ status: 500, error: { detail } })));
        valorarT03();

        component.registrarValoracionT03(payload);

        expect(notifications.error).toHaveBeenCalledOnceWith('No se pudo registrar la valoración.');
      });

      it('descarta los antecedentes al volver al listado', () => {
        valorarT03();
        component.antecedentesT03 = [antecedente];

        component.volverADetalleDesdeDescargo();

        expect(component.antecedentesT03).toEqual([]);
      });

      it('indica en el buscador que se puede buscar por número y motivo', () => {
        fixture.detectChanges();

        const buscador: HTMLInputElement = fixture.nativeElement.querySelector('input[placeholder*="Buscar por"]');
        expect(buscador.placeholder).toContain('número');
        expect(buscador.placeholder).toContain('motivo');
      });
    });
  });

  describe('Evaluación de Descargo y Fijación de Puntaje Final (Modal 6 - SCRUM-51)', () => {
    let api: ExpedienteApiService;
    let filaPrueba: InvolucradoJustificacion;
    const expBase: Expediente = {
      id: '888',
      numero: 'EXP-0888/2026',
      socio: 'Diego Gabriel Sánchez',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia a reunión obligatoria',
      puntos: -3,
      estado: 'revision_resolucion',
      urgencia: 'normal',
      fechaCreacion: '2026-03-10'
    } as any;

    beforeEach(() => {
      api = TestBed.inject(ExpedienteApiService);
      spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
      filaPrueba = {
        socioId: 10,
        numero_socio: 7010,
        legajo: '74907',
        nombre: 'Diego Gabriel',
        apellido: 'Sánchez',
        grupo: '59',
        descargo: {
          id: 5,
          tipo: 'T02_CERTIFICADO',
          leido: false,
          texto: 'Presento certificado médico...',
          evidencias: [{ id: 'ev-1', nombre_original: 'certificado.pdf' }]
        } as any
      };
      component.expedienteSeleccionado = { ...expBase, id: '888', numero: 'EXP-0888/2026', puntos: -3 };
      component.involucradosJustificacion = [filaPrueba];
    });

    it('genera el encabezado correcto con id de expediente, legajo y nombre completo', () => {
      component.involucradoSeleccionado = filaPrueba;
      const encabezado = component.getEncabezadoModalDescargo();
      expect(encabezado).toBe('Descargo exp 888 y 7010, Diego Gabriel Sánchez');
    });

    it('inicializa puntajeFinalInput con los puntos del expediente al abrir el descargo', () => {
      component.verDescargo(filaPrueba);
      expect(component.modalDescargoAbierto).toBeTrue();
      expect(component.involucradoSeleccionado).toBe(filaPrueba);
      expect(component.puntajeFinalInput).toBe(-3);
      expect(filaPrueba.descargo!.leido).toBeFalse();
    });

    it('valida la regla de fundamentación: obligatoria cuando puntaje_final < puntos_pedido', () => {
      component.verDescargo(filaPrueba);
      // Pedido es -3 (sanción).
      // Si puntajeFinalInput = -5 (agrava la sanción, < -3) -> obligatorio
      component.puntajeFinalInput = -5;
      expect(component.esFundamentoObligatorio()).toBeTrue();

      // Si puntajeFinalInput = -1 o 0 (reduce o anula la sanción, >= -3) -> opcional
      component.puntajeFinalInput = 0;
      expect(component.esFundamentoObligatorio()).toBeFalse();

      component.puntajeFinalInput = -3;
      expect(component.esFundamentoObligatorio()).toBeFalse();
    });

    it('no permite guardar si el fundamento es obligatorio y tiene menos de 10 caracteres', () => {
      component.verDescargo(filaPrueba);
      component.puntajeFinalInput = -5; // Menor que -3
      component.fundamentoPuntajeInput = 'corto';

      spyOn(api, 'registrarDecisionCausal');
      component.guardarYVolverDescargo();

      expect(api.registrarDecisionCausal).not.toHaveBeenCalled();
      expect(notifications.warning).toHaveBeenCalled();
      expect(filaPrueba.descargo!.leido).toBeFalse();
    });

    it('exige fundamento en un descargo T03 aunque el puntaje final iguale al pedido (SCRUM-53 CA1)', () => {
      filaPrueba.descargo!.tipo = 'T03_EXTRAORDINARIO';
      component.verDescargo(filaPrueba);
      component.puntajeFinalInput = -3;
      expect(component.esFundamentoObligatorio()).toBeTrue();

      component.puntajeFinalInput = 0;
      expect(component.esFundamentoObligatorio()).toBeTrue();
    });

    it('no guarda un descargo T03 sin fundamento y explica que T03 siempre lo exige', () => {
      filaPrueba.descargo!.tipo = 'T03_EXTRAORDINARIO';
      component.verDescargo(filaPrueba);
      component.puntajeFinalInput = 0;
      component.fundamentoPuntajeInput = 'corto';
      spyOn(api, 'registrarDecisionCausal');

      component.guardarYVolverDescargo();

      expect(api.registrarDecisionCausal).not.toHaveBeenCalled();
      expect(notifications.warning).toHaveBeenCalledWith(
        'La fundamentación escrita es obligatoria (mínimo 20 caracteres) para valorar un descargo T03.'
      );
      expect(component.puedeGuardarDescargo()).toBeFalse();
    });

    [
      { caso: 'un error del servidor', err: { status: 500, error: {} } },
      { caso: 'una falla de red', err: { status: 0, error: null } }
    ].forEach(({ caso, err }) => {
      it(`ante ${caso} no informa éxito ni marca el descargo como evaluado (SCRUM-138 R53-2)`, () => {
        component.verDescargo(filaPrueba);
        component.puntajeFinalInput = 0;
        spyOn(api, 'registrarDecisionCausal').and.returnValue(throwError(() => err));

        component.guardarYVolverDescargo();

        expect(notifications.success).not.toHaveBeenCalled();
        expect(notifications.error).toHaveBeenCalled();
        expect(filaPrueba.descargo!.leido).toBeFalse();
        expect(filaPrueba.descargo!.puntaje_ratificado).toBeUndefined();
        expect(component.modalDescargoAbierto).toBeTrue();
        expect(component.guardandoDescargo).toBeFalse();
      });
    });

    it('exige 20 caracteres de fundamento en un T03 y mantiene 10 en un T02', () => {
      filaPrueba.descargo!.tipo = 'T03_EXTRAORDINARIO';
      component.verDescargo(filaPrueba);
      component.fundamentoPuntajeInput = 'Quince letras.';
      expect(component.minimoFundamento()).toBe(20);
      expect(component.puedeGuardarDescargo()).toBeFalse();
      component.fundamentoPuntajeInput = 'Fundamento con más de veinte letras.';
      expect(component.puedeGuardarDescargo()).toBeTrue();

      filaPrueba.descargo!.tipo = 'T02_CERTIFICADO';
      component.verDescargo(filaPrueba);
      expect(component.minimoFundamento()).toBe(10);
    });

    it('R53-1: al guardar un T03 envía los antecedentes elegidos y conserva la valoración devuelta', () => {
      filaPrueba.descargo!.tipo = 'T03_EXTRAORDINARIO';
      component.verDescargo(filaPrueba);
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).textContent).toContain('Expedientes Antecedentes');
      component.puntajeFinalInput = 0;
      component.fundamentoPuntajeInput = 'Fundamento con más de veinte letras.';
      component.antecedentesT03 = [
        { id: 702, numero: '702/2026', fecha_emision: '', motivo: '', reglamento_invocado: '' } as any
      ];
      const valoracion = { id: 1, version: 1, antecedentes: [{ expediente_id: 702, numero: '702/2026' }] };
      spyOn(api, 'registrarDecisionCausal').and.returnValue(
        of({ id: 99, version: 1, valoracion_t03: valoracion } as any)
      );

      component.guardarYVolverDescargo();

      expect(api.registrarDecisionCausal).toHaveBeenCalledWith('888', 5, jasmine.objectContaining({
        antecedente_ids: [702]
      }));
      expect(filaPrueba.descargo!.valoraciones_t03![0]).toEqual(valoracion as any);
    });

    it('R53-1: al guardar un T02 no envía antecedentes y el selector se muestra solo en T03', () => {
      component.verDescargo(filaPrueba);
      component.puntajeFinalInput = 0;
      spyOn(api, 'registrarDecisionCausal').and.returnValue(of({ id: 99, version: 1 } as any));
      expect(component.esDescargoT03()).toBeFalse();
      fixture.detectChanges();
      const textoT02 = (fixture.nativeElement as HTMLElement).textContent || '';
      expect(textoT02).not.toContain('Expedientes Antecedentes');

      component.guardarYVolverDescargo();

      const payload = (api.registrarDecisionCausal as jasmine.Spy).calls.mostRecent().args[2];
      expect('antecedente_ids' in payload).toBeFalse();
    });

    it('al presionar Guardar y Volver con datos válidos persiste, marca como Leído y regresa al detalle', () => {
      component.verDescargo(filaPrueba);
      component.puntajeFinalInput = 0; // A favor del socio, no exige fundamento
      spyOn(api, 'registrarDecisionCausal').and.returnValue(of({ id: 99, version: 1 } as any));

      component.guardarYVolverDescargo();

      expect(api.registrarDecisionCausal).toHaveBeenCalledWith('888', 5, jasmine.objectContaining({
        puntaje_final: 0
      }));
      expect(filaPrueba.descargo!.leido).toBeTrue();
      expect(filaPrueba.descargo!.puntaje_ratificado).toBe(0);
      expect(component.modalDescargoAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(notifications.success).toHaveBeenCalledWith('Evaluación del descargo guardada con éxito.');
    });

    it('al presionar Volver regresa al detalle sin marcar como Leído', () => {
      component.verDescargo(filaPrueba);
      expect(filaPrueba.descargo!.leido).toBeFalse();

      component.volverADetalleDesdeDescargo();

      expect(component.modalDescargoAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
      expect(filaPrueba.descargo!.leido).toBeFalse();
    });

    it('renderiza botones Guardar y Volver y Volver en el footer de Modal 6 cuando está en revisión', () => {
      component.expedienteSeleccionado = expBase; // estado: 'revision_resolucion'
      component.verDescargo(filaPrueba);
      fixture.detectChanges();

      const modalDescargo = fixture.nativeElement.querySelector('.modal-descargo-backdrop');
      expect(modalDescargo).toBeTruthy();

      const btnGuardar = modalDescargo.querySelector('.btn-guardar-volver');
      const btnVolver = modalDescargo.querySelector('.btn-volver');

      expect(btnGuardar).toBeTruthy();
      expect(btnVolver).toBeTruthy();
      expect(btnGuardar.textContent).toContain('Guardar y Volver');
      expect(btnVolver.textContent).toContain('Volver');
    });

    it('oculta el botón Guardar y Volver cuando no está en revisión', () => {
      component.expedienteSeleccionado = { ...expBase, estado: 'justificando' } as any;
      component.verDescargo(filaPrueba);
      fixture.detectChanges();

      const modalDescargo = fixture.nativeElement.querySelector('.modal-descargo-backdrop');
      expect(modalDescargo).toBeTruthy();

      const btnGuardar = modalDescargo.querySelector('.btn-guardar-volver');
      const btnVolver = modalDescargo.querySelector('.btn-volver');

      expect(btnGuardar).toBeNull();
      expect(btnVolver).toBeTruthy();
    });
  });


  describe('S3-08: Visualización de socios involucrados', () => {
    const expUnicoSocio: Expediente = {
      id: '1',
      numero: 'EXP-001/2026',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia',
      titulo: 'Inasistencia a asamblea',
      creador: 'Gastiaburu, Lucas (74907)',
      fechaCreacion: '2026-03-01',
      estado: 'creado',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -1,
      cantidadSocios: 1,
      sociosInvolucrados: [
        { id: '1', legajo: '74907', nombre: 'Lucas Gastiaburu' }
      ]
    };

    const expMultiplesSocios: Expediente = {
      id: '2',
      numero: 'EXP-002/2026',
      socio: 'Lucas Martín Guillén',
      legajo: '85194',
      subcomision: 'Cómputos',
      motivo: 'Falta de informes',
      titulo: 'Falta de informes cuatrimestrales',
      creador: 'Guillén, Lucas Martín (85194)',
      fechaCreacion: '2026-03-02',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -1.5,
      cantidadSocios: 2,
      sociosInvolucrados: [
        { id: '2', numero_socio: 7011, legajo: '85194', nombre: 'Lucas Martín Guillén', grupo: '59', estado: 'Activo' },
        { id: '3', numero_socio: 7012, legajo: '87414', nombre: 'Diego Gabriel Sánchez', grupo: '59', estado: 'Pasivo' }
      ]
    };

    it('abrirModalSocios debe abrir el modal y seleccionar el expediente deteniendo propagación', () => {
      const dummyEvent = new MouseEvent('click');
      spyOn(dummyEvent, 'stopPropagation');

      component.abrirModalSocios(expMultiplesSocios, dummyEvent);

      expect(component.modalSociosAbierto).toBeTrue();
      expect(component.expedienteSeleccionado).toEqual(expMultiplesSocios);
      expect(dummyEvent.stopPropagation).toHaveBeenCalled();
    });

    it('cerrarModales debe cerrar modalSociosAbierto y reiniciar expedienteSeleccionado', () => {
      component.abrirModalSocios(expMultiplesSocios);
      expect(component.modalSociosAbierto).toBeTrue();

      component.cerrarModales();

      expect(component.modalSociosAbierto).toBeFalse();
      expect(component.expedienteSeleccionado).toBeNull();
    });

    it('las tarjetas kanban no muestran botones en el pie manteniendo simplicidad visual', () => {
      component.expedientes = [expMultiplesSocios];
      component.vistaActual = 'kanban';
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      const kanbanButtons = compiled.querySelectorAll('.card-bottom button');
      expect(kanbanButtons.length).toBe(0);
    });

    it('debe mostrar columna Involucrados en la tabla y Grupo/Estado en el modal al hacer clic', () => {
      component.expedientes = [expMultiplesSocios];
      component.vistaActual = 'tabla';
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      expect(compiled.querySelector('table thead')?.textContent).toContain('Involucrados');
      const tableButton = compiled.querySelector('table tbody tr button[title="Ver Involucrados"]') as HTMLButtonElement;
      expect(tableButton).toBeTruthy();

      tableButton.click();
      fixture.detectChanges();

      expect(component.modalSociosAbierto).toBeTrue();
      expect(component.expedienteSeleccionado?.numero).toBe('EXP-002/2026');
      expect(component.expedienteSeleccionado?.sociosInvolucrados?.length).toBe(2);

      // Verificar contenido del modal renderizado incluyendo Grupo (solo número) y Estado
      const modal = compiled.querySelector('.modal-backdrop-custom');
      expect(modal).toBeTruthy();
      expect(modal?.textContent).toContain('Socios Involucrados');
      expect(modal?.textContent).toContain('7011');
      expect(modal?.textContent).toContain('Lucas Martín Guillén');
      expect(modal?.textContent).toContain('7012');
      expect(modal?.textContent).toContain('Diego Gabriel Sánchez');
      expect(modal?.textContent).toContain('59');
      expect(modal?.textContent).toContain('Senior');
      expect(modal?.textContent).toContain('Junior');
    });

    it('debe mostrar acciones Emitir Resolución y Firmar Resolución según permisos y estado', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const expRevision: Expediente = { ...expMultiplesSocios, estado: 'revision_resolucion' };
      const expFirma: Expediente = { ...expMultiplesSocios, id: '3', estado: 'pendiente_correos' };
      component.expedientes = [expRevision, expFirma];
      component.vistaActual = 'tabla';
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      const btnEmitir = compiled.querySelector('table tbody tr button[title="Emitir Resolución"]') as HTMLButtonElement;
      const btnFirmar = compiled.querySelectorAll('table tbody tr')[1].querySelector('button[title="Firmar Resolución"]') as HTMLButtonElement;

      expect(btnEmitir).toBeTruthy();
      expect(btnFirmar).toBeTruthy();
    });

    it('debe mostrar los involucrados en el cuerpo del modal de detalle', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const expDetalle: Expediente = {
        ...expMultiplesSocios,
        estado: 'revision_resolucion',
        razon: undefined
      };

      component.abrirDetalle(expDetalle);
      component.cargandoJustificaciones = false;
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      expect(compiled.querySelectorAll('.modal-backdrop-custom').length).toBe(1);
      expect(compiled.textContent).toContain('Motivo:');
      expect(compiled.textContent).toContain('Falta de informes');

      const tabla = compiled.querySelector('.tabla-involucrados');
      expect(tabla).toBeTruthy();
      expect(tabla?.textContent).toContain('Lucas Martín Guillén');
      expect(tabla?.textContent).toContain('Diego Gabriel Sánchez');
    });

    it('debe mostrar los detalles adicionales / hoja de anexo en Modal 1 cuando existen', () => {
      const expConAnexo: Expediente = {
        ...expMultiplesSocios,
        estado: 'creado',
        anexoFecha: '2026-10-15',
        anexoLugar: 'Sede Central AVEIT, Sala de Reuniones',
        anexoTestigos: 'María López (11201) - Testigo presencial',
        anexoRelato: 'Relato circunstanciado adicional del hecho.'
      };

      component.abrirDetalle(expConAnexo);
      fixture.detectChanges();

      const modal = (fixture.nativeElement as HTMLElement).querySelector('.modal-backdrop-custom');
      expect(modal?.textContent).toContain('Detalles adicionales / Hoja de anexo:');
      expect(modal?.textContent).toContain('15/10/2026');
      expect(modal?.textContent).toContain('Sede Central AVEIT, Sala de Reuniones');
      expect(modal?.textContent).toContain('María López (11201) - Testigo presencial');
      expect(modal?.textContent).toContain('Relato circunstanciado adicional del hecho.');
    });

    it('no debe renderizar la sección de detalles adicionales cuando el expediente no tiene anexo', () => {
      const expSinAnexo: Expediente = {
        ...expMultiplesSocios,
        estado: 'creado',
        anexoFecha: null,
        anexoLugar: '',
        anexoTestigos: '',
        anexoRelato: ''
      };

      component.abrirDetalle(expSinAnexo);
      fixture.detectChanges();

      const modal = (fixture.nativeElement as HTMLElement).querySelector('.modal-backdrop-custom');
      expect(modal?.textContent).not.toContain('Detalles adicionales / Hoja de anexo:');
    });
  });

  describe('S3-10: Detalle de expediente según formato canónico del Tribunal (SCRUM-81)', () => {
    const expMock: Expediente = {
      id: '419',
      numero: 'EXP-419/2025',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia reiterada a reuniones plenarias de comisión sin aviso previo formal',
      titulo: 'Falta disciplinaria por inasistencias plenarias',
      razon: 'Inasistencia injustificada a reuniones plenarias consecutivas',
      creador: 'Gastiaburu, Lucas (74907)',
      solicitante: 'Comisión Directiva',
      reglamento_asociado: 'Reglamento de Faltas y Sanciones Internas',
      fechaCreacion: '2025-10-15',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -2,
      urgencia: 'urgente',
      cantidadSocios: 1,
      sociosInvolucrados: [
        { id: '1', legajo: '74907', nombre: 'Lucas Gastiaburu', grupo: '10', estado: 'No justificado' }
      ]
    };

    it('debe renderizar exactamente los siete campos canónicos de metadatos en Modal 1', () => {
      component.abrirDetalle(expMock);
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      const modal = compiled.querySelector('.modal-backdrop-custom');
      expect(modal).toBeTruthy();

      // Cabecera: Exp: <n>/<YYYY> + título centrado
      const badgeExp = modal?.querySelector('.modal-badge-exp')?.textContent?.trim();
      expect(badgeExp).toBe('Exp: 419/2025');
      const title = modal?.querySelector('.modal-titulo-central h4')?.textContent?.trim();
      expect(title).toBe('Falta disciplinaria por inasistencias plenarias');

      // 1. Estado
      expect(modal?.textContent).toContain('Estado:');
      expect(modal?.textContent).toContain('En Revisión');

      // 2. Fecha de Solicitud (formato dd/MM/yyyy)
      expect(modal?.textContent).toContain('Fecha de Solicitud:');
      expect(modal?.textContent).toContain('15/10/2025');

      // 3. Motivo
      expect(modal?.textContent).toContain('Motivo:');
      expect(modal?.textContent).toContain('Inasistencia injustificada a reuniones plenarias consecutivas');

      // 4. Puntaje Solicitado
      expect(modal?.textContent).toContain('Puntaje Solicitado:');
      expect(modal?.textContent).toContain('-2');

      // 5. Reglamentación
      expect(modal?.textContent).toContain('Reglamentación:');
      expect(modal?.textContent).toContain('Reglamento de Faltas y Sanciones Internas');

      // 6. Solicitante
      expect(modal?.textContent).toContain('Solicitante:');
      expect(modal?.textContent).toContain('74907 - Gastiaburu, Lucas');

      // Control de Urgencia
      expect(modal?.textContent).toContain('Urgencia:');
    });

    it('debe usar fallback canónico de reglamento sin citas de artículos', () => {
      const expSinReglamento: Expediente = {
        ...expMock,
        reglamento_asociado: undefined,
        reglamentoAsociado: undefined
      };
      expect(component.getReglamentoAsociado(expSinReglamento)).toBe('Reglamento Procesal Disciplinario 2026');
      expect(component.getReglamentoAsociado(null)).toBe('Reglamento Procesal Disciplinario 2026');
    });

    it('formatSolicitante debe formatear legajo - nombre o fallback', () => {
      expect(component.formatSolicitante(expMock)).toBe('74907 - Gastiaburu, Lucas');
      expect(component.formatSolicitante({ ...expMock, creador: 'Comisión Directiva' })).toBe('Comisión Directiva');
      expect(component.formatSolicitante({ ...expMock, creador: '', solicitante: '' })).toBe('Comisión Directiva');
      expect(component.formatSolicitante(null)).toBe('Comisión Directiva');
    });

    it('debe renderizar la tabla de involucrados y las acciones validadas en el pie del modal', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      component.abrirDetalle(expMock);
      component.cargandoJustificaciones = false;
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      expect(compiled.querySelector('.tabla-involucrados')).toBeTruthy();
      expect(compiled.querySelector('.card-footer .btn-cerrar-modal')).toBeTruthy();
    });
  });
  describe('Apelación y adecuación del T01 (PB-02)', () => {
    let api: ExpedienteApiService;
    let socioApi: SocioApiService;
    const motivos = 'El debate acreditó que la falta fue compartida con un tercer socio.';

    const expediente = {
      id: '7',
      numero: 'EXP-0701/2026',
      socio: 'Ana Pérez',
      legajo: '78002',
      subcomision: 'Cómputos',
      motivo: 'Uso indebido del laboratorio',
      fechaCreacion: '2026-10-20',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -2
    } as Expediente;

    const historial = (cambios: Partial<HistorialT01DTO> = {}): HistorialT01DTO => ({
      es_t01: true,
      estado: 'revision_resolucion',
      plazo_dias_vigente: 5,
      puntos_vigentes: '-2.00',
      involucrados: [
        { id: 3, legajo: '78002', nombre: 'Ana Pérez (N° 78002)' },
        { id: 4, legajo: '78003', nombre: 'Bruno Díaz (N° 78003)' }
      ],
      original: {
        numero_t01: 'T01-2026-ABC',
        tipo_accion: 'SANCTION',
        emitido_at: '2026-10-15T10:00:00Z',
        solicitante: 'Carla Gómez (N° 78001)',
        snapshot: { puntos: '-2.00' }
      },
      periodos: [],
      apelaciones: [
        { socio_id: 3, socio: 'Ana Pérez (N° 78002)', numero: 1, texto: 'Primera versión de la apelación.', created_at: '2026-10-16T10:00:00Z' },
        { socio_id: 3, socio: 'Ana Pérez (N° 78002)', numero: 2, texto: 'No estuve presente en el laboratorio.', created_at: '2026-10-17T10:00:00Z' }
      ],
      adecuaciones: [],
      ...cambios
    });

    beforeEach(() => {
      api = TestBed.inject(ExpedienteApiService);
      socioApi = TestBed.inject(SocioApiService);
    });

    function abrirComo(rol: string, dto: HistorialT01DTO = historial(), estado = 'revision_resolucion'): void {
      spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes(rol as any));
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of({ id: 7, numero: 'EXP-0701/2026', estado, socios: [], descargos: [] }));
      spyOn(api, 'obtenerHistorialT01').and.returnValue(of(dto));
      component.abrirDetalle({ ...expediente, estado } as Expediente);
      fixture.detectChanges();
    }

    it('muestra el T01 original y la última versión de cada apelación', () => {
      abrirComo('CD');
      expect(api.obtenerHistorialT01).toHaveBeenCalledWith('7');
      expect(component.historialT01?.original?.numero_t01).toBe('T01-2026-ABC');
      const apelacionesSocio3 = component.apelacionesDe(3);
      expect(apelacionesSocio3.length).toBe(2);
      expect(apelacionesSocio3[apelacionesSocio3.length - 1].texto).toBe('No estuve presente en el laboratorio.');
      expect(component.apelacionesDe(4).length).toBe(0);
      const compiled = fixture.nativeElement as HTMLElement;
      expect(compiled.querySelector('.panel-t01')).toBeNull();
      expect(component.puedeAdecuarT01).toBeFalse();
    });

    it('no muestra el panel en expedientes que no vienen de un T01', () => {
      abrirComo('TD', historial({ es_t01: false }));
      expect((fixture.nativeElement as HTMLElement).querySelector('.panel-t01')).toBeNull();
    });

    it('sólo el TD adecúa y sólo en "Justificaciones en revisión"', () => {
      abrirComo('TD', historial(), 'justificando');
      expect(component.puedeAdecuarT01).toBeFalse();
    });

    it('prepara el borrador con los puntos e involucrados vigentes', () => {
      abrirComo('TD');
      expect(component.puedeAdecuarT01).toBeTrue();
      expect(component.borradorAdecuacion.puntos).toBe(-2);
      expect(component.borradorAdecuacion.socios.map(s => s.id)).toEqual([3, 4]);
    });

    it('busca socios para agregar sin repetir involucrados', fakeAsync(() => {
      abrirComo('TD');
      spyOn(socioApi, 'searchSocios').and.returnValue(of({
        count: 2, next: null, previous: null,
        results: [
          { id: 4, legajo: '78003', first_name: 'Bruno', last_name: 'Díaz' } as SocioListItemDTO,
          { id: 9, legajo: '78004', first_name: 'Dario', last_name: 'Luna' } as SocioListItemDTO
        ]
      }));
      component.buscarSocioAdecuacion('lu');
      tick(300);
      expect(socioApi.searchSocios).not.toHaveBeenCalled();
      component.buscarSocioAdecuacion('luna');
      tick(300);
      expect(component.candidatosAdecuacion.map(s => s.id)).toEqual([9]);

      component.agregarSocioAdecuacion(component.candidatosAdecuacion[0]);
      component.quitarSocioAdecuacion(4);
      expect(component.borradorAdecuacion.socios.map(s => s.id)).toEqual([3, 9]);
    }));

    it('valida involucrados y motivos antes de enviar', () => {
      abrirComo('TD');
      spyOn(api, 'adecuarT01');
      component.borradorAdecuacion.socios = [];
      component.registrarAdecuacion();
      expect(notifications.error).toHaveBeenCalledWith('Debe quedar al menos un involucrado en el expediente.');

      component.borradorAdecuacion.socios = [{ id: 3, legajo: '78002', nombre: 'Ana' }];
      component.borradorAdecuacion.motivos = 'Breve';
      component.registrarAdecuacion();
      expect(notifications.error).toHaveBeenCalledWith('Indicá los motivos de la adecuación con al menos 20 caracteres.');
      expect(api.adecuarT01).not.toHaveBeenCalled();
    });

    it('registra la adecuación con nuevo plazo y actualiza el detalle', () => {
      abrirComo('TD');
      const actualizado = historial({ estado: 'justificando', puntos_vigentes: '-1.50' });
      spyOn(api, 'adecuarT01').and.returnValue(of(actualizado));
      component.borradorAdecuacion.puntos = -1.5;
      component.borradorAdecuacion.motivos = `  ${motivos}  `;
      component.borradorAdecuacion.reabrirPlazo = true;

      component.registrarAdecuacion();

      expect(api.adecuarT01).toHaveBeenCalledWith('7', {
        puntos: -1.5,
        socios: [3, 4],
        motivos,
        reabrir_plazo: true
      });
      expect(component.expedienteSeleccionado?.estado).toBe('justificando');
      expect(component.expedienteSeleccionado?.puntos).toBe(-1.5);
      expect(component.borradorAdecuacion.motivos).toBe('');
      expect(notifications.success).toHaveBeenCalledWith(
        'Adecuación registrada. Se abrió un nuevo plazo de apelación y se notificaron los motivos.'
      );
    });

    it('informa el rechazo del servidor', () => {
      abrirComo('TD');
      spyOn(api, 'adecuarT01').and.returnValue(throwError(() => ({ status: 400, error: { detail: 'Sin cambios.' } })));
      component.borradorAdecuacion.motivos = motivos;
      component.registrarAdecuacion();
      expect(notifications.error).toHaveBeenCalled();
      expect(component.adecuando).toBeFalse();
    });
  });

  describe('SCRUM-70 / PR #64: Modal de Detalle Rediseñado según boceto PO', () => {
    let api: ExpedienteApiService;
    let router: Router;

    const expBase: Expediente = {
      id: '201',
      numero: 'EXP-001/2026',
      socio: 'Lucas Gastiaburu',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia no justificada a reunión plenaria',
      titulo: 'Inasistencia a plenaria',
      fechaCreacion: '2026-03-01',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -1.5,
      urgencia: 'urgente',
      cantidadSocios: 2,
      reglamentos_respaldantes: [
        'Reglamento de Faltas Internas Art. 4',
        'Reglamento General de Miembros'
      ],
      sociosInvolucrados: [
        { id: '10', legajo: '74907', nombre: 'Lucas Gastiaburu', grupo: '59' },
        { id: '11', legajo: '74908', nombre: 'Ana Gómez', grupo: '60' }
      ]
    };

    beforeEach(() => {
      api = TestBed.inject(ExpedienteApiService);
      router = TestBed.inject(Router);
      spyOn(authService, 'tieneRol').and.returnValue(true);
      // Generar y firmar la resolución esperan los responsables calculados (inhibición, S4-04).
      const composicionLibre: ComposicionTribunalDTO = {
        estampada: false,
        estampada_at: null,
        asientos: [],
        apartados: [],
        requiere_ad_hoc: false,
        motivos_ad_hoc: [],
        usuario: { esta_involucrado: false }
      };
      spyOn(api, 'obtenerComposicionTribunal').and.returnValue(of(composicionLibre));
      component.composicion = composicionLibre;
    });

    it('debe renderizar la cabecera con Exp: <n>/<YYYY>, título centrado y botón de cierre', () => {
      component.abrirDetalle(expBase);
      fixture.detectChanges();

      const modal = fixture.nativeElement.querySelector('.modal-backdrop-custom');
      expect(modal).toBeTruthy();

      const badgeExp = modal.querySelector('.modal-badge-exp');
      expect(badgeExp).toBeTruthy();
      expect(badgeExp.textContent.trim()).toBe('Exp: 1/2026');

      const titulo = modal.querySelector('.modal-titulo-central h4');
      expect(titulo).toBeTruthy();
      expect(titulo.textContent.trim()).toBe('Inasistencia a plenaria');

      const btnClose = modal.querySelector('.btn-close-modal');
      expect(btnClose).toBeTruthy();
      spyOn(component, 'cerrarModales');
      btnClose.click();
      expect(component.cerrarModales).toHaveBeenCalled();
    });

    it('debe renderizar metadatos, motivo en recuadro destacado y reglamentación con toggle', () => {
      component.abrirDetalle(expBase);
      fixture.detectChanges();

      const modal = fixture.nativeElement.querySelector('.modal-backdrop-custom');
      expect(modal.textContent).toContain('Estado:');
      expect(modal.textContent).toContain('En Revisión');
      expect(modal.textContent).toContain('Urgencia:');
      expect(modal.textContent).toContain('Urgente');
      expect(modal.textContent).toContain('Puntaje Solicitado:');
      expect(modal.textContent).toContain('-1.5');
      expect(modal.textContent).toContain('Fecha de Solicitud:');
      expect(modal.textContent).toContain('01/03/2026');
      expect(modal.textContent).toContain('Solicitante:');

      // Motivo destacado
      const motivoBox = modal.querySelector('.motivo-box');
      expect(motivoBox).toBeTruthy();
      expect(motivoBox.textContent).toContain('Inasistencia no justificada a reunión plenaria');

      // Reglamentación múltiple (tabla de reglamentos o recuadro normativo)
      const tablaReg = modal.querySelector('app-tabla-reglamentos, .reglamentacion-box');
      expect(tablaReg).toBeTruthy();
    });

    it('debe mostrar tabla de involucrados con 6 columnas y formatear nombres y grupos', () => {
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of({
        id: 201,
        numero: 'EXP-001/2026',
        estado: 'revision_resolucion',
        socios: [
          { id: 10, legajo: '74907', nombre: 'Lucas Gastiaburu', first_name: 'Lucas', last_name: 'Gastiaburu', grupo: '59' },
          { id: 11, legajo: '74908', nombre: 'Ana Gómez', first_name: 'Ana', last_name: 'Gómez', grupo: '60' }
        ],
        descargos: []
      }));

      component.abrirDetalle(expBase);
      fixture.detectChanges();

      const tabla = fixture.nativeElement.querySelector('.tabla-involucrados');
      expect(tabla).toBeTruthy();

      const ths = Array.from(tabla.querySelectorAll('thead th')).map((el: any) => el.textContent.trim());
      expect(ths).toContain('N° de Socio');
      expect(ths).toContain('Apellido');
      expect(ths).toContain('Nombre');
      expect(ths).toContain('Grupo');
      expect(ths).toContain('Estado de Descargo');
      expect(ths).toContain('Puntaje Final');

      const filas = tabla.querySelectorAll('tbody tr');
      expect(filas.length).toBe(2);

      const fila1 = component.involucradosJustificacion[0];
      expect(component.getNombreCompletoInvolucrado(fila1)).toBe('Lucas Gastiaburu');
      expect(component.formatGrupoInvolucrado(fila1.grupo)).toBe('59');
      expect(component.getEstadoDescargo(fila1)).toBe('Sin descargo');
      expect(component.getPuntajeFinalInvolucrado(fila1)).toBe(-1.5);
    });

    it('muestra el número institucional sin usar el legajo como número de socio', () => {
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(of({
        id: 202,
        numero: '7/2026',
        estado: 'revision_resolucion',
        socios: [{
          id: 77,
          numero_socio: 1002,
          legajo: '89123',
          nombre: 'Lucía Gómez',
          first_name: 'Lucía',
          last_name: 'Gómez',
          grupo: '59'
        }],
        descargos: []
      }));

      component.abrirDetalle(expBase);
      fixture.detectChanges();

      const tabla = fixture.nativeElement.querySelector('.tabla-involucrados') as HTMLElement;
      expect(tabla.textContent).toContain('1002');
      expect(tabla.textContent).not.toContain('89123');
    });

    it('debe calcular correctamente Estado de Descargo (Leído, No Leído, Sin descargo) y Puntaje Final', () => {
      const filaSinDescargo: InvolucradoJustificacion = {
        socioId: 1,
        legajo: '1',
        nombre: 'Juan',
        apellido: 'Pérez',
        grupo: '59',
        descargo: null
      };
      expect(component.getEstadoDescargo(filaSinDescargo)).toBe('Sin descargo');

      const filaNoLeido: InvolucradoJustificacion = {
        socioId: 2,
        legajo: '2',
        nombre: 'Pedro',
        apellido: 'Gómez',
        grupo: '59',
        descargo: { id: 1, tipo: 'T02_CERTIFICADO', leido: false, puntaje_ratificado: null } as any
      };
      expect(component.getEstadoDescargo(filaNoLeido)).toBe('No Leído');

      const filaLeido: InvolucradoJustificacion = {
        socioId: 3,
        legajo: '3',
        nombre: 'María',
        apellido: 'López',
        grupo: '59',
        descargo: { id: 2, tipo: 'T02_CERTIFICADO', leido: true, puntaje_ratificado: 0 } as any
      };
      expect(component.getEstadoDescargo(filaLeido)).toBe('Leído');
      expect(component.getPuntajeFinalInvolucrado(filaLeido)).toBe(0);

      const filaRatificado: InvolucradoJustificacion = {
        socioId: 4,
        legajo: '4',
        nombre: 'Carlos',
        apellido: 'Ruiz',
        grupo: '59',
        descargo: { id: 3, tipo: 'T03_EXTRAORDINARIO', leido: true, puntaje_ratificado: -1.5 } as any
      };
      expect(component.getPuntajeFinalInvolucrado(filaRatificado)).toBe(-1.5);
    });

    it('debe controlar la visibilidad del botón Generar Resolución según el estado y si todos los descargos están leídos', () => {
      // Caso 1: Estado no es revision_resolucion ni espera_resolucion
      component.expedienteSeleccionado = { ...expBase, estado: 'justificando' };
      component.involucradosJustificacion = [];
      expect(component.puedeGenerarResolucion).toBeFalse();

      // Caso 2: Estado revision_resolucion pero hay un descargo No Leído
      component.expedienteSeleccionado = { ...expBase, estado: 'revision_resolucion' };
      component.involucradosJustificacion = [
        {
          socioId: 10,
          legajo: '74907',
          nombre: 'Lucas',
          apellido: 'Gastiaburu',
          grupo: '59',
          descargo: { id: 1, tipo: 'T02_CERTIFICADO', leido: false } as any
        }
      ];
      expect(component.todosLosDescargosVistos).toBeFalse();
      expect(component.puedeGenerarResolucion).toBeFalse();

      // Caso 3: Estado revision_resolucion y todos los descargos están en Leído (o sin descargo)
      component.involucradosJustificacion = [
        {
          socioId: 10,
          legajo: '74907',
          nombre: 'Lucas',
          apellido: 'Gastiaburu',
          grupo: '59',
          descargo: { id: 1, tipo: 'T02_CERTIFICADO', leido: true } as any
        },
        {
          socioId: 11,
          legajo: '74908',
          nombre: 'Ana',
          apellido: 'Gómez',
          grupo: '60',
          descargo: null
        }
      ];
      expect(component.todosLosDescargosVistos).toBeTrue();
      expect(component.puedeGenerarResolucion).toBeTrue();

      component.modalDetalleAbierto = true;
      fixture.detectChanges();
      const btnGenerar = fixture.nativeElement.querySelector('.btn-generar-resolucion');
      expect(btnGenerar).toBeTruthy();
      spyOn(component, 'abrirVotacion');
      btnGenerar.click();
      expect(component.abrirVotacion).toHaveBeenCalledWith(component.expedienteSeleccionado);
    });

    it('debe mostrar y accionar Firmar Resolución cuando el estado es pendiente_firma', () => {
      component.expedienteSeleccionado = { ...expBase, estado: 'pendiente_firma' };
      component.modalDetalleAbierto = true;
      fixture.detectChanges();

      expect(component.puedeFirmarResolucion).toBeTrue();
      const btnFirmar = fixture.nativeElement.querySelector('.btn-firmar-resolucion');
      expect(btnFirmar).toBeTruthy();
      spyOn(component, 'abrirFirma');
      btnFirmar.click();
      expect(component.abrirFirma).toHaveBeenCalledWith(component.expedienteSeleccionado);
    });

    it('debe mostrar Ver Resolución en emitido y pendiente_correos y abrir modalResolucionAbierto', () => {
      component.expedienteSeleccionado = { ...expBase, estado: 'emitido' };
      component.modalDetalleAbierto = true;
      fixture.detectChanges();

      expect(component.puedeVerResolucion).toBeTrue();
      const btnVer = fixture.nativeElement.querySelector('.btn-ver-resolucion');
      expect(btnVer).toBeTruthy();

      btnVer.click();
      fixture.detectChanges();

      expect(component.modalResolucionAbierto).toBeTrue();
      const modalResolucion = fixture.nativeElement.querySelector('.modal-resolucion-backdrop');
      expect(modalResolucion).toBeTruthy();
    });

    it('al hacer clic en Ver Descargo debe abrir el modal de descargo sin navegar y sin mutar localmente No Leído a Leído', () => {
      spyOn(router, 'navigate');
      const fila: InvolucradoJustificacion = {
        socioId: 10,
        legajo: '74907',
        nombre: 'Lucas',
        apellido: 'Gastiaburu',
        grupo: '59',
        descargo: { id: 1, tipo: 'T02_CERTIFICADO', leido: false } as any
      };
      component.expedienteSeleccionado = expBase;
      component.involucradosJustificacion = [fila];
      component.modalDetalleAbierto = true;
      fixture.detectChanges();

      const btnDescargo = fixture.nativeElement.querySelector('.btn-ver-descargo');
      expect(btnDescargo).toBeTruthy();

      btnDescargo.click();

      expect(router.navigate).not.toHaveBeenCalled();
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(component.modalDescargoAbierto).toBeTrue();
      expect(component.involucradoSeleccionado).toBe(fila);
      // No debe haber mutado a true por el clic
      expect(fila.descargo!.leido).toBeFalse();

      component.volverADetalleDesdeDescargo();
      expect(component.modalDescargoAbierto).toBeFalse();
      expect(component.modalDetalleAbierto).toBeTrue();
    });
  });

  describe('Filtros en una sola línea y Urgencia sin símbolos', () => {
    const expMock: Expediente = {
      id: '1',
      numero: 'EXP-001/2026',
      socio: 'Lucas Gastiaburu'
    } as any;
    it('debe tener opción "Todos" en los desplegables de estado y urgencia', () => {
      expect(component.estadosDisponibles[0].label).toBe('Todos');
      expect(component.urgenciasDisponibles[0].label).toBe('Todos');
    });

    it('debe inicializar filtroFechaDesde con el año en curso para optimizar el rendimiento inicial', () => {
      expect(component.filtroFechaDesde).toBe(`${new Date().getFullYear()}-01-01`);
    });

    it('en la vista de tabla, debe renderizar la urgencia en texto plano sin iconos ni caracteres extra', () => {
      component.vistaActual = 'tabla';
      fixture.detectChanges();

      const tabla = fixture.nativeElement.querySelector('.explorer-table-container');
      expect(tabla).toBeTruthy();
      const badgeUrgencia = tabla.querySelector('tbody td .badge-mat');
      if (badgeUrgencia) {
        expect(badgeUrgencia.querySelector('i')).toBeNull();
        const texto = badgeUrgencia.textContent.trim();
        expect(['Baja', 'Normal', 'Urgente']).toContain(texto);
      }
    });

    it('la barra de filtros debe contener el input de búsqueda sin etiqueta y los botones con flex-shrink-0', () => {
      const inputBusqueda = fixture.nativeElement.querySelector('#filtro-socio');
      expect(inputBusqueda).toBeTruthy();
      expect(inputBusqueda.getAttribute('placeholder')).toContain('Buscar por socio');

      const labelSocio = fixture.nativeElement.querySelector('label[for="filtro-socio"]');
      expect(labelSocio).toBeNull();

      const contenedorAcciones = fixture.nativeElement.querySelector('.filtro-acciones');
      expect(contenedorAcciones).toBeTruthy();
      expect(contenedorAcciones.classList.contains('flex-shrink-0')).toBeTrue();
    });
    it('debe navegar al visor de sustanciación al invocar abrirVisor', () => {
      const router = TestBed.inject(Router);
      const navigateSpy = spyOn(router, 'navigate');

      component.abrirVisor(expMock);
      expect(navigateSpy).toHaveBeenCalledWith(['/gestionar-expedientes', expMock.id, 'visor']);
    });

    it('debe mantener oculto el botón Sustanciar / Visor en el modal de detalle según requerimiento', () => {
      component.abrirDetalle(expMock);
      fixture.detectChanges();

      const compiled = fixture.nativeElement as HTMLElement;
      const btnVisor = compiled.querySelector('.modal-backdrop-custom .card-footer button[title="Sustanciar / Visor"]');
      expect(btnVisor).toBeNull();
    });

  });
  describe('Tribunal de la causa: inhibición, suplencia y Asamblea (S4-04)', () => {
    let api: ExpedienteApiService;

    const expediente = {
      id: '12',
      numero: 'EXP-0012/2026',
      socio: 'Ana Pérez',
      legajo: '76001',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia',
      fechaCreacion: '2026-10-01',
      estado: 'revision_resolucion',
      horasRestantes: 0,
      tipo: 'falta',
      puntos: -1
    } as Expediente;

    const composicion = (cambios: Partial<ComposicionTribunalDTO> = {}): ComposicionTribunalDTO => ({
      estampada: false,
      estampada_at: null,
      asientos: [
        { anio_social: 4, socio_id: 1, nro_socio: 81004, nombre: 'Giuliano Toselli', grupo: 'G57', condicion: 'TITULAR', firma: '81004 - Giuliano Toselli - G57', reemplaza_a: '' },
        { anio_social: 5, socio_id: 4, nro_socio: 82005, nombre: 'Abril Gusella', grupo: 'G58', condicion: 'SUPLENTE', firma: '82005 - Abril Gusella - G58 (Sup.)', reemplaza_a: 'Catalina Cerda (N° 81005)' },
        { anio_social: 6, socio_id: 5, nro_socio: 81006, nombre: 'Candela Moreno', grupo: 'G59', condicion: 'TITULAR', firma: '81006 - Candela Moreno - G59', reemplaza_a: '' }
      ],
      apartados: [
        { socio_id: 3, nro_socio: 81005, nombre: 'Catalina Cerda', anio_social: 5, condicion: 'TITULAR' }
      ],
      requiere_ad_hoc: false,
      motivos_ad_hoc: [],
      usuario: { esta_involucrado: false },
      ...cambios
    });

    const casoCritico = (cambios: Partial<ComposicionTribunalDTO> = {}) => composicion({
      requiere_ad_hoc: true,
      motivos_ad_hoc: ['El titular y el suplente del 5.º año están involucrados en la causa (Art. 95 del Estatuto).'],
      ...cambios
    });

    beforeEach(() => {
      api = TestBed.inject(ExpedienteApiService);
      spyOn(api, 'obtenerDetalleExpediente').and.returnValue(
        of({ id: 12, numero: 'EXP-0012/2026', estado: 'revision_resolucion', socios: [], descargos: [] })
      );
    });

    function abrirComo(rol: string, dto: ComposicionTribunalDTO = composicion()): void {
      spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes(rol as any));
      spyOn(api, 'obtenerComposicionTribunal').and.returnValue(of(dto));
      component.abrirDetalle(expediente);
      fixture.detectChanges();
    }

    const compiled = (): HTMLElement => fixture.nativeElement as HTMLElement;

    it('no muestra el panel de responsables ni alertas de integrantes faltantes', () => {
      abrirComo('TD');

      expect(api.obtenerComposicionTribunal).toHaveBeenCalledWith('12');
      expect(compiled().querySelector('.panel-composicion')).toBeNull();
      expect(compiled().textContent).not.toContain('Responsables del Tribunal');
      expect(compiled().textContent).not.toContain('Falta el suplente');
    });

    it('no ofrece trámites manuales de apartamiento, ad hoc ni constitución', () => {
      abrirComo('TD');
      expect(compiled().querySelector('.btn-apartarme')).toBeNull();
      expect(compiled().querySelector('.designacion-ad-hoc')).toBeNull();
      expect(compiled().querySelector('.btn-constituir')).toBeNull();
    });

    it('un socio sin rol de autoridad no consulta la composición', () => {
      spyOn(authService, 'tieneRol').and.returnValue(false);
      spyOn(api, 'obtenerComposicionTribunal');
      component.abrirDetalle(expediente);
      expect(api.obtenerComposicionTribunal).not.toHaveBeenCalled();
    });

    it('avisa si no se pudo cargar la composición', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      spyOn(api, 'obtenerComposicionTribunal').and.returnValue(throwError(() => ({ status: 500 })));
      component.abrirDetalle(expediente);
      expect(notifications.error).toHaveBeenCalled();
      expect(component.composicion).toBeNull();
    });

    describe('Apartamiento y autorización por rol TD', () => {
      it('refleja usuarioInvolucrado desde composicion.usuario.esta_involucrado y oculta exclusión/enmienda', () => {
        abrirComo('TD', composicion({ usuario: { esta_involucrado: true } }));

        expect(component.usuarioInvolucrado).toBeTrue();
        expect(component.puedeEnmendarResolucion).toBeFalse();
        expect(component.puedeExcluirInvolucrado({ socio_id: 1, esta_excluido: false } as any)).toBeFalse();
      });

      it('un usuario con rol TD puede evaluar y resolver', () => {
        abrirComo('TD');
        expect(compiled().querySelector('.banner-involucrado')).toBeNull();
        expect(component.puedeEvaluarJustificaciones).toBeTrue();
        expect(component.puedeResolverExpedienteSeleccionado).toBeTrue();
      });
    });

    describe('Casos críticos del Art. 95', () => {
      it('no renderiza paneles ni inputs de acta y mantiene puedeResolverExpedienteSeleccionado activo para TD', () => {
        abrirComo('TD', casoCritico());
        expect(compiled().querySelector('.panel-composicion')).toBeNull();
        expect(compiled().querySelector('input[type="file"]#acta-asamblea')).toBeNull();
        expect(component.puedeResolverExpedienteSeleccionado).toBeTrue();
      });

      it('sin caso crítico no muestra el aviso', () => {
        abrirComo('TD');
        expect(compiled().querySelector('.aviso-asamblea')).toBeNull();
      });
    });
  });

  describe('Escala discreta de puntajes, llamados, felicitaciones y bloqueo de edición', () => {
    let tieneRolSpy: jasmine.Spy;

    const expEnRevision: Expediente = {
      id: '12',
      numero: 'EXP-012/2026',
      estado: 'revision_resolucion',
      puntos: -1.0,
      titulo: 'Falta disciplinaria'
    } as any;

    const expEnTramite: Expediente = {
      id: '13',
      numero: 'EXP-013/2026',
      estado: 'justificando',
      puntos: -1.0,
      titulo: 'En etapa probatoria'
    } as any;

    beforeEach(() => {
      tieneRolSpy = spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
    });

    it('solo permite modificar puntaje a usuarios con rol TD y si el expediente está En Revisión (revision_resolucion o espera_resolucion)', () => {
      component.expedienteSeleccionado = expEnRevision;
      expect(component.puedeModificarPuntaje).toBeTrue();

      component.expedienteSeleccionado = { ...expEnRevision, estado: 'espera_resolucion' } as any;
      expect(component.puedeModificarPuntaje).toBeTrue();

      component.expedienteSeleccionado = expEnTramite;
      expect(component.puedeModificarPuntaje).toBeFalse();

      tieneRolSpy.and.returnValue(false);
      component.expedienteSeleccionado = expEnRevision;
      expect(component.puedeModificarPuntaje).toBeFalse();
    });

    it('recorre la escala discreta con incremento y decremento de puntaje', () => {
      component.expedienteSeleccionado = expEnRevision;
      component.opcionPuntajeFinal = '0.0';

      component.incrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('FELICITACION');

      component.incrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('0.5');

      component.decrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('FELICITACION');

      component.decrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('0.0');

      component.decrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('LLAMADO_ATENCION');

      component.decrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('-0.5');
    });

    it('no permite incrementar o decrementar si el expediente no está En Revisión', () => {
      component.expedienteSeleccionado = expEnTramite;
      component.opcionPuntajeFinal = '0.0';

      component.incrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('0.0');

      component.decrementarPuntaje();
      expect(component.opcionPuntajeFinal).toBe('0.0');
    });

    it('fijarPuntajeCero establece la escala en 0.0 pts (Eximición) y sincroniza puntajeFinalInput', () => {
      component.expedienteSeleccionado = expEnRevision;
      component.opcionPuntajeFinal = '-1.5';
      component.puntajeFinalInput = -1.5;

      component.fijarPuntajeCero();
      expect(component.opcionPuntajeFinal).toBe('0.0');
      expect(component.puntajeFinalInput).toBe(0);
    });

    it('fijarPuntajeCero no opera si el expediente no permite modificar puntaje', () => {
      component.expedienteSeleccionado = expEnTramite;
      component.opcionPuntajeFinal = '-1.5';
      component.puntajeFinalInput = -1.5;

      component.fijarPuntajeCero();
      expect(component.opcionPuntajeFinal).toBe('-1.5');
      expect(component.puntajeFinalInput).toBe(-1.5);
    });

    it('guarda el puntaje seleccionado sin revertir al valor previo al evaluar un descargo', () => {
      component.expedienteSeleccionado = expEnRevision;
      const fila = {
        socioId: 87414,
        legajo: '87414',
        nombre: 'Diego',
        apellido: 'Sánchez',
        grupo: '59',
        descargo: {
          id: 7,
          socio_id: 87414,
          socio_legajo: '87414',
          tipo: 'T02_CERTIFICADO',
          causal: 'Compromiso Laboral Comprobable',
          texto: 'Presento certificado',
          presentado_at: '2026-03-01',
          leido: false,
          puntaje_ratificado: null,
          evidencias: []
        }
      } as any;
      component.verDescargo(fila);
      expect(component.opcionPuntajeFinal).toBe('-1.0');

      // Usuario selecciona 0.0 con el botón fijar o dropdown
      component.fijarPuntajeCero();
      expect(component.opcionPuntajeFinal).toBe('0.0');

      spyOn(expedienteApi, 'registrarDecisionCausal').and.returnValue(of({ id: 101, version: 1 } as any));
      component.guardarYVolverDescargo();

      expect(expedienteApi.registrarDecisionCausal).toHaveBeenCalledWith(
        '12',
        7,
        jasmine.objectContaining({
          puntaje_final: 0
        })
      );
      expect(fila.descargo.puntaje_ratificado).toBe(0);
      expect(fila.descargo.leido).toBeTrue();
    });

    it('getCategoriaPuntajeLabel devuelve la categoría semántica sin duplicar el valor numérico', () => {
      component.opcionPuntajeFinal = '-1.5';
      expect(component.getCategoriaPuntajeLabel()).toBe('Sanción');

      component.opcionPuntajeFinal = 'LLAMADO_ATENCION';
      expect(component.getCategoriaPuntajeLabel()).toBe('Llamado de Atención');

      component.opcionPuntajeFinal = '0.0';
      expect(component.getCategoriaPuntajeLabel()).toBe('Eximición');

      component.opcionPuntajeFinal = 'FELICITACION';
      expect(component.getCategoriaPuntajeLabel()).toBe('Reconocimiento');

      component.opcionPuntajeFinal = '1.5';
      expect(component.getCategoriaPuntajeLabel()).toBe('Mérito');
    });

    it('getTipoDescargoDisplay muestra la causal tipificada como tipo principal', () => {
      const descT02 = {
        id: 1,
        tipo: 'T02_CERTIFICADO',
        causal: 'Examen Académico Universitario en UTN FRC'
      } as any;
      expect(component.getTipoDescargoDisplay(descT02)).toBe('Examen Académico Universitario en UTN FRC');

      const descSinCausal = {
        id: 2,
        tipo: 'T02_CERTIFICADO',
        causal: ''
      } as any;
      expect(component.getTipoDescargoDisplay(descSinCausal)).toBe('Descargo con Certificado');

      const descOtros = {
        id: 3,
        tipo: 'T03_EXTRAORDINARIO',
        causal: 'Otro'
      } as any;
      expect(component.getTipoDescargoDisplay(descOtros)).toBe('Otros');
    });

    it('exige fundamentación obligatoria solo cuando el puntaje final perjudica al socio respecto al pedido', () => {
      // Sanción original de -1.0
      component.expedienteSeleccionado = expEnRevision;

      // Si se fija -0.5 o 0.0 o Felicitación (a favor del socio), NO es obligatoria
      component.opcionPuntajeFinal = '0.0';
      expect(component.esFundamentoObligatorio()).toBeFalse();

      component.opcionPuntajeFinal = 'LLAMADO_ATENCION'; // rank -0.25 > -1.0
      expect(component.esFundamentoObligatorio()).toBeFalse();

      // Si se agrava la sanción a -1.5 (perjudicial), SÍ es obligatoria
      component.opcionPuntajeFinal = '-1.5'; // rank -1.5 < -1.0
      expect(component.esFundamentoObligatorio()).toBeTrue();
    });

    it('formatea correctamente los puntajes y llamados/felicitaciones en getPuntajeFinalInvolucradoDisplay', () => {
      const filaLlamado = {
        descargo: { puntaje_ratificado: 'LLAMADO_ATENCION' }
      } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaLlamado)).toBe('Llamado de Atención');

      const filaFelic = {
        descargo: { puntaje_ratificado: 'FELICITACION' }
      } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaFelic)).toBe('Felicitación');

      const filaNumPos = {
        descargo: { puntaje_ratificado: 1.5 }
      } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaNumPos)).toBe('+1.5');

      // Recuperación desde decisiones_causal si puntaje_ratificado no viniese en caché
      const filaFallbackDecision = {
        descargo: {
          puntaje_ratificado: null,
          decisiones_causal: [{ puntaje_final: -2.5, decision: 'REJECTED' }]
        }
      } as any;
      expect(component.getPuntajeFinalInvolucrado(filaFallbackDecision)).toBe(-2.5);
      expect(component.getPuntajeFinalInvolucradoDisplay(filaFallbackDecision)).toBe('-2.5');
    });

    it('muestra "Llamado de Atención" y "Felicitación" en involucrados sin descargo o con valores numéricos ±0.25', () => {
      component.expedienteSeleccionado = {
        id: 201,
        numero: 'EXP-0201/2026',
        puntos: -0.25,
        puntaje_solicitado: 'LLAMADO_ATENCION',
        esLlamado: true
      } as any;

      // Involucrado sin descargo en expediente de Llamado de Atención (-0.25)
      const filaSinDescargo = { socioId: 10, descargo: null } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaSinDescargo)).toBe('Llamado de Atención');

      // Involucrado con descargo aceptado (eximido) debe seguir mostrando 0
      const filaEximida = {
        socioId: 11,
        descargo: { decisiones_causal: [{ decision: 'ACCEPTED', puntaje_final: null }] }
      } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaEximida)).toBe('0');

      // Valor numérico -0.25 o 0.25 en puntaje_ratificado o puntaje_final
      expect(component.getPuntajeFinalInvolucradoDisplay({ descargo: { puntaje_ratificado: -0.25 } } as any))
        .toBe('Llamado de Atención');
      expect(component.getPuntajeFinalInvolucradoDisplay({ descargo: { puntaje_ratificado: 0.25 } } as any))
        .toBe('Felicitación');

      // Felicitación sin descargo
      component.expedienteSeleccionado = {
        id: 202,
        numero: 'EXP-0202/2026',
        puntos: 0.25,
        puntaje_solicitado: 'FELICITACION',
        esFelicitacion: true
      } as any;
      expect(component.getPuntajeFinalInvolucradoDisplay(filaSinDescargo)).toBe('Felicitación');
    });

    it('verDescargo selecciona LLAMADO_ATENCION/FELICITACION en escalaPuntos cuando el fallo previo es ±0.25', () => {
      component.expedienteSeleccionado = {
        id: 203,
        numero: 'EXP-0203/2026',
        puntos: -0.25,
        puntaje_solicitado: 'LLAMADO_ATENCION',
        esLlamado: true
      } as any;

      component.verDescargo({
        socioId: 10,
        descargo: {
          tipo: 'T03_EXTRAORDINARIO',
          valoraciones_t03: [{ resultado: 'REJECTED', puntaje_final: null }]
        }
      } as any);
      expect(component.opcionPuntajeFinal).toBe('LLAMADO_ATENCION');

      component.verDescargo({
        socioId: 11,
        descargo: {
          tipo: 'T02_CERTIFICADO',
          decisiones_causal: [{ decision: 'REJECTED', puntaje_final: null }]
        }
      } as any);
      expect(component.opcionPuntajeFinal).toBe('LLAMADO_ATENCION');
    });
  });

  describe('Resolución y reglamentos respaldantes vigentes (Milestone 5)', () => {
    const crearExpConReglamentos = (): Expediente => ({
      id: 'EXP-100',
      numero: 'EXP-0100/2026',
      socio: 'Lucas Gómez',
      legajo: '75001',
      subcomision: 'Cómputos',
      motivo: 'Inasistencia a jornada técnica',
      fechaCreacion: '2026-03-15',
      estado: 'revision_resolucion',
      horasRestantes: 48,
      tipo: 'falta',
      puntos: -1,
      reglamentosRespaldantes: [
        'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión'
      ]
    });

    it('llama a listarReglamentos() al iniciar y carga reglamentos disponibles', () => {
      expect(expedienteApi.listarReglamentos).toHaveBeenCalled();
      expect(component.reglamentosDisponibles.length).toBe(2);
      expect(component.reglamentosDisponibles[0]).toContain('Reglamento Interno - Art. 12');
    });

    it('inicializa reglamentosSeleccionadosResolucion con los reglamentos previos al abrir modal de votación', () => {
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);

      expect(component.modalVotacionAbierto).toBeTrue();
      expect(component.expedienteSeleccionado).toBe(exp);
      expect(component.reglamentosSeleccionadosResolucion).toEqual([
        'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión'
      ]);
      expect(component.filtroReglamentosResolucion).toBe('');
    });

    it('inicializa reglamentosSeleccionadosResolucion como array vacío si el expediente no tiene reglamentos previos', () => {
      const expSinReg = { ...crearExpConReglamentos(), reglamentosRespaldantes: undefined, reglamentos_respaldantes: undefined };
      component.abrirModalVotacion(expSinReg);

      expect(component.reglamentosSeleccionadosResolucion).toEqual([]);
      expect(component.considerandosTexto).toBe('');
    });

    it('permite filtrar artículos por texto en el modal de resolución sin deseleccionar los elegidos', () => {
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);
      component.filtroReglamentosResolucion = 'Estatuto';

      const filtrados = component.reglamentosResolucionFiltrados;
      expect(filtrados).toContain('Estatuto - Art. 25: Deberes y obligaciones de los socios');
      expect(filtrados).toContain('Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión');
    });

    it('permite alternar y remover artículos de la resolución en el modal', () => {
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);
      const nuevoArt = 'Estatuto - Art. 25: Deberes y obligaciones de los socios';

      component.toggleReglamentoResolucion(nuevoArt);
      expect(component.reglamentosSeleccionadosResolucion).toContain(nuevoArt);

      component.removerReglamentoResolucion('Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión');
      expect(component.reglamentosSeleccionadosResolucion).toEqual([nuevoArt]);
    });

    it('actualiza los reglamentos respaldantes y persiste la resolución pasando a pendiente_firma en confirmarVotacion', () => {
      spyOn(dataService, 'votarDictamen').and.callThrough();
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);
      component.reglamentosSeleccionadosResolucion = [
        'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión',
        'Estatuto - Art. 25: Deberes y obligaciones de los socios'
      ];
      component.considerandosTexto = 'CONSIDERANDO: mérito y fundamentos de la causa.';

      component.confirmarVotacion();

      expect(exp.reglamentosRespaldantes).toEqual([
        'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión',
        'Estatuto - Art. 25: Deberes y obligaciones de los socios'
      ]);
      expect(dataService.votarDictamen).toHaveBeenCalledWith(
        'EXP-100',
        component.votosJueces,
        component.considerandosTexto,
        jasmine.objectContaining({
          considerandos: 'CONSIDERANDO: mérito y fundamentos de la causa.'
        })
      );
      expect(exp.estado).toBe('pendiente_firma');
      expect(exp.vistos).toContain('VISTO:');
      expect(exp.seResuelve).toContain('ARTÍCULO 1°.-');
      expect(exp.seResuelve).toContain('ARTÍCULO 2°.-');
      expect(notifications.success).toHaveBeenCalledWith(jasmine.stringContaining('Resolución oficial generada con éxito'));
      expect(component.modalVotacionAbierto).toBeFalse();
      expect(component.reglamentosSeleccionadosResolucion).toEqual([]);
    });

    it('impide generar la resolución si no se seleccionaron reglamentos para VISTO o CONSIDERANDO está vacío', () => {
      spyOn(dataService, 'votarDictamen');
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);
      component.reglamentosSeleccionadosResolucion = [];
      component.considerandosTexto = 'Considerandos válidos';

      component.confirmarVotacion();

      expect(notifications.warning).toHaveBeenCalledWith(
        'Seleccioná al menos un artículo reglamentario en VISTO.'
      );
      expect(dataService.votarDictamen).not.toHaveBeenCalled();
      expect(component.modalVotacionAbierto).toBeTrue();

      component.reglamentosSeleccionadosResolucion = ['Estatuto - Art. 25: Deberes'];
      component.considerandosTexto = '   ';
      component.confirmarVotacion();

      expect(notifications.warning).toHaveBeenCalledWith(
        'El campo CONSIDERANDO es obligatorio.'
      );
    });

    it('permite hacer clic en .btn-confirmar-resolucion con considerandosTexto vacío y muestra advertencia', () => {
      spyOn(dataService, 'votarDictamen');
      const exp = crearExpConReglamentos();
      component.abrirModalVotacion(exp);
      component.reglamentosSeleccionadosResolucion = ['Estatuto - Art. 25: Deberes'];
      component.considerandosTexto = '';
      fixture.detectChanges();

      const btn: HTMLButtonElement | null = fixture.nativeElement.querySelector('.btn-confirmar-resolucion');
      expect(btn).toBeTruthy();
      expect(btn?.disabled).toBeFalse();

      btn?.click();

      expect(notifications.warning).toHaveBeenCalledWith(
        'El campo CONSIDERANDO es obligatorio.'
      );
      expect(dataService.votarDictamen).not.toHaveBeenCalled();
      expect(component.modalVotacionAbierto).toBeTrue();
    });

    it('llama a crearResolucion con plantilla_version v1 y persiste pendiente_firma si exp.id es numérico', () => {
      spyOn(expedienteApi, 'crearResolucion').and.returnValue(of({
        id: 1,
        expediente: 12,
        version: 1,
        plantilla_version: 'v1',
        estado: 'DRAFT',
        numero_expediente_snapshot: 'EXP-012/2026',
        vistos: 'Vistos...',
        considerandos: 'Considerandos...',
        articulos_resolutivos: 'Articulos...',
        firmantes_td: [],
        created_by: 1,
        created_at: '',
        updated_at: '',
        contenido_hash: 'sha256-abc'
      }));
      const exp = { ...crearExpConReglamentos(), id: '12' };
      component.abrirModalVotacion(exp);
      component.reglamentosSeleccionadosResolucion = ['Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión'];
      component.considerandosTexto = 'Fundamentos válidos';

      component.confirmarVotacion();

      expect(expedienteApi.crearResolucion).toHaveBeenCalledWith('12', jasmine.objectContaining({
        plantilla_version: 'v1',
        considerandos: 'Fundamentos válidos',
        reglamentos_respaldantes: ['Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión']
      }));
      expect(exp.estado).toBe('pendiente_firma');
      expect(notifications.success).toHaveBeenCalledWith(jasmine.stringContaining('Resolución oficial generada con éxito'));
      expect(component.modalVotacionAbierto).toBeFalse();
    });

    it('muestra error y no altera el estado si crearResolucion falla con error del servidor', () => {
      spyOn(expedienteApi, 'crearResolucion').and.returnValue(throwError(() => ({
        status: 400,
        error: { detail: 'Error de validación en el servidor.' }
      })));
      const exp = { ...crearExpConReglamentos(), id: '12', estado: 'revision_resolucion' as EstadoExpediente };
      component.abrirModalVotacion(exp);
      component.reglamentosSeleccionadosResolucion = ['Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión'];
      component.considerandosTexto = 'Fundamentos válidos';

      component.confirmarVotacion();

      expect(expedienteApi.crearResolucion).toHaveBeenCalled();
      expect(notifications.error).toHaveBeenCalled();
      expect(exp.estado).toBe('revision_resolucion');
      expect(component.modalVotacionAbierto).toBeTrue();
      expect(component.guardandoResolucion).toBeFalse();
    });

    it('Modal 2 renderiza encabezado institucional, selector de catálogo para VISTO, único textarea para CONSIDERANDO, y SE RESUELVE estructurado sin bloque de firmas', () => {
      const exp = crearExpConReglamentos();
      component.involucradosJustificacion = [
        {
          socioId: 10,
          legajo: '75001',
          nombre: 'Lucas',
          apellido: 'Gómez',
          grupo: '59',
          descargo: { id: 1, tipo: 'T02_CERTIFICADO', leido: true, puntaje_ratificado: -1.0 } as any
        }
      ];
      component.abrirModalVotacion(exp);
      fixture.detectChanges();

      const modalEl = fixture.nativeElement.querySelector('.modal-backdrop-custom');
      expect(modalEl).toBeTruthy();

      // Debe contener la tabla de puntajes finales consolidados en Artículo 1°
      const tablaPuntajes = modalEl.querySelector('.tabla-puntajes-consolidados');
      expect(tablaPuntajes).toBeTruthy();
      expect(tablaPuntajes.textContent).toContain('Lucas');
      expect(tablaPuntajes.textContent).toContain('Gómez');
      expect(tablaPuntajes.textContent).toContain('-1');

      // Botón selector de catálogo para VISTO presente, sin textarea libre de Visto
      expect(modalEl.querySelector('.btn-abrir-catalogo')).toBeTruthy();
      expect(modalEl.querySelector('textarea#vistosTexto')).toBeNull();

      // Único textarea presente para CONSIDERANDO
      expect(modalEl.querySelector('textarea#resolucion-considerandos')).toBeTruthy();

      // SE RESUELVE estructurado, sin textarea libre
      expect(modalEl.querySelector('textarea#seResuelveTexto')).toBeNull();
      expect(modalEl.textContent).toContain('ARTÍCULO 1°.-');
      expect(modalEl.textContent).toContain('ARTÍCULO 2°.-');

      // NO debe contener bloque de firmas en Modal 2
      expect(modalEl.querySelector('.resolucion-pie-firmas')).toBeNull();
    });

    it('Modal 3 renderiza los 3 espacios de firma por año social sin nombres hardcodeados y estampa firma digital', () => {
      const exp = crearExpConReglamentos();
      exp.estado = 'pendiente_firma';
      exp.firmas = { juecesFirmantes: [], hashCriptografico: '', timestamp: '' };
      component.abrirFirma(exp);
      fixture.detectChanges();

      expect(component.modalFirmaAbierto).toBeTrue();
      expect(component.espaciosFirmaPorAnioSocial.length).toBe(3);
      expect(component.espaciosFirmaPorAnioSocial[0].etiquetaAnio).toBe('4.º Año Social');
      expect(component.espaciosFirmaPorAnioSocial[1].etiquetaAnio).toBe('5.º Año Social');
      expect(component.espaciosFirmaPorAnioSocial[2].etiquetaAnio).toBe('6.º Año Social');
      expect(component.espaciosFirmaPorAnioSocial[0].firmado).toBeFalse();

      spyOn(dataService, 'firmarResolucion').and.returnValue({ completo: false });
      component.confirmarFirma();

      expect(notifications.success).toHaveBeenCalled();
      expect(component.modalFirmaAbierto).toBeFalse();
    });

    it('Modal 3 muestra condición solo lectura y confirma firma sin enviar overrides ni simular éxito en error', () => {
      const exp = crearExpConReglamentos();
      exp.id = '99';
      exp.estado = 'pendiente_firma';
      exp.firmas = { juecesFirmantes: [], hashCriptografico: '', timestamp: '' };
      component.abrirFirma(exp);
      fixture.detectChanges();

      expect(component.esSuplenteFirma).toBeFalse();
      expect(fixture.nativeElement.querySelectorAll('input[name="condicionFirma"]').length).toBe(0);

      spyOn(expedienteApi, 'firmarResolucionOficial').and.returnValue(of({
        id: 1,
        expediente: 99,
        version: 1,
        estado: 'DRAFT',
        firmantes_td: [{
          legajo: '408917',
          full_name: 'Usuario TD',
          social_year: 4,
          es_suplente: true,
          condicion: 'SUPLENTE',
          etiqueta: '408917 - Usuario TD - G59 (Sup.)'
        }]
      } as any));

      component.confirmarFirma();
      expect(expedienteApi.firmarResolucionOficial).toHaveBeenCalledWith('99', {});
      expect(component.modalFirmaAbierto).toBeFalse();
    });

    it('confirmarFirma muestra error real del servidor sin simular éxito local', () => {
      const exp = crearExpConReglamentos();
      exp.id = '98';
      exp.estado = 'pendiente_firma';
      exp.firmas = { juecesFirmantes: [], hashCriptografico: '', timestamp: '' };
      component.abrirFirma(exp);

      spyOn(expedienteApi, 'firmarResolucionOficial').and.returnValue(
        throwError(() => ({ status: 403, error: { detail: 'Apartamiento obligatorio.' } }))
      );
      const notifyErr = notifications.error as jasmine.Spy;
      notifyErr.calls.reset();

      component.confirmarFirma();
      expect(notifyErr).toHaveBeenCalledWith('Apartamiento obligatorio.');
      expect(component.firmando).toBeFalse();
      expect(component.modalFirmaAbierto).toBeTrue();
    });

    it('confirmarFirma actualiza el estado del expediente a emitido al alcanzar 3 firmas o estadoRes ISSUED', () => {
      const exp = crearExpConReglamentos();
      exp.id = '100';
      exp.estado = 'pendiente_firma';
      exp.firmas = { juecesFirmantes: ['1 - Juez 1 - G57', '2 - Juez 2 - G58'], hashCriptografico: '', timestamp: '' };
      component.abrirFirma(exp);

      spyOn(expedienteApi, 'firmarResolucionOficial').and.returnValue(of({
        id: 2,
        expediente: 100,
        version: 1,
        estado: 'ISSUED',
        contenido_hash: 'sha256-abc',
        issued_at: '2026-11-16T15:00:00Z',
        firmantes_td: [
          { legajo: '1', full_name: 'Juez 1', social_year: 4, es_suplente: false, condicion: 'TITULAR', etiqueta: '1 - Juez 1 - G57' },
          { legajo: '2', full_name: 'Juez 2', social_year: 5, es_suplente: false, condicion: 'TITULAR', etiqueta: '2 - Juez 2 - G58' },
          { legajo: '3', full_name: 'Juez 3', social_year: 6, es_suplente: false, condicion: 'TITULAR', etiqueta: '3 - Juez 3 - G59' }
        ]
      } as any));

      component.confirmarFirma();
      expect(exp.estado).toBe('emitido');
      expect(exp.estadoDisplay).toBe('Emitidos');
      expect(component.modalFirmaAbierto).toBeFalse();
    });

    it('getReglamentosSustento preserva intactas las citas históricas aunque un artículo subyacente se dé de baja', () => {
      const expHistorico: Expediente = {
        id: 'EXP-HIST',
        numero: 'EXP-0001/2025',
        socio: 'Socio Histórico',
        legajo: '70001',
        subcomision: 'Mantenimiento',
        motivo: 'Falta histórica',
        fechaCreacion: '2025-04-10',
        estado: 'emitido',
        horasRestantes: 0,
        tipo: 'falta',
        puntos: -2,
        reglamentosRespaldantes: [
          'Reglamento Interno 2024 - Art. 8 Inc. b (Dado de baja lógica posteriormente)'
        ]
      };

      const resultado = component.getReglamentosSustento(expHistorico);
      expect(resultado).toEqual([
        'Reglamento Interno 2024 - Art. 8 Inc. b (Dado de baja lógica posteriormente)'
      ]);
    });

    it('getReglamentosSustento devuelve el reglamento asociado o valor predeterminado como fallback seguro', () => {
      const expConAsociado: Expediente = {
        id: 'EXP-2',
        numero: 'EXP-0002/2026',
        socio: 'Socio Test',
        legajo: '70002',
        subcomision: 'GVP',
        motivo: 'Motivo prueba',
        fechaCreacion: '2026-01-01',
        estado: 'creado',
        horasRestantes: 72,
        tipo: 'falta',
        puntos: -1,
        reglamentoAsociado: 'Reglamento Interno - Art. 50'
      };

      expect(component.getReglamentosSustento(expConAsociado)).toEqual(['Reglamento Interno - Art. 50']);
      expect(component.getReglamentosSustento(null)).toEqual(['Reglamento Procesal Disciplinario 2026']);
    });

    it('renderiza chips compactos con cita corta y despliega el texto completo al hacer clic en el modal de detalle', () => {
      const expMulti: Expediente = {
        ...crearExpConReglamentos(),
        reglamentosRespaldantes: [
          'Estatuto - Art. 14 Inc. a: Deber de asistir a las asambleas.',
          'Reglamento Interno - Art. 12: Faltas a reuniones de subcomisión.'
        ]
      };
      component.abrirDetalle(expMulti);
      fixture.detectChanges();

      const citas = component.getReglamentosSustentoCitas(expMulti);
      expect(citas.map(c => c.citaCorta)).toEqual([
        'Estatuto · Art. 14 Inc. a',
        'Reglamento Interno · Art. 12'
      ]);

      component.toggleExpandirChipReglamento(expMulti.reglamentosRespaldantes![0]);
      fixture.detectChanges();
      expect(component.reglamentoExpandidoDetalle?.cuerpo).toContain('Deber de asistir a las asambleas.');
    });

it('mostrarConsiderandosEnDetalle devuelve true en pendiente_firma, pendiente_correos y emitido cuando tiene texto', () => {
      const baseExp = crearExpConReglamentos();
      baseExp.considerandos = 'Fundamentos válidos de la sanción.';

      component.expedienteSeleccionado = { ...baseExp, estado: 'pendiente_firma' as EstadoExpediente };
      expect(component.mostrarConsiderandosEnDetalle).toBeTrue();

      component.expedienteSeleccionado = { ...baseExp, estado: 'pendiente_correos' as EstadoExpediente };
      expect(component.mostrarConsiderandosEnDetalle).toBeTrue();

      component.expedienteSeleccionado = { ...baseExp, estado: 'emitido' as EstadoExpediente };
      expect(component.mostrarConsiderandosEnDetalle).toBeTrue();

      // En estados previos no se muestra
      component.expedienteSeleccionado = { ...baseExp, estado: 'revision_resolucion' as EstadoExpediente };
      expect(component.mostrarConsiderandosEnDetalle).toBeFalse();

      component.expedienteSeleccionado = { ...baseExp, estado: 'justificando' as EstadoExpediente };
      expect(component.mostrarConsiderandosEnDetalle).toBeFalse();

      // Con texto vacío o solo espacios no se muestra
      component.expedienteSeleccionado = { ...baseExp, estado: 'pendiente_firma' as EstadoExpediente, considerandos: '   ' };
      expect(component.mostrarConsiderandosEnDetalle).toBeFalse();
    });

    it('Modal 1 renderiza la sección CONSIDERANDO en el DOM cuando mostrarConsiderandosEnDetalle es true', fakeAsync(() => {
      const baseExp = crearExpConReglamentos();
      baseExp.considerandos = 'Que analizadas las actuaciones corresponde aplicar la sanción.';
      baseExp.estado = 'pendiente_firma' as EstadoExpediente;

      spyOn(expedienteApi, 'obtenerDetalleExpediente').and.returnValue(of({
        id: 12,
        numero: 'EXP-100',
        estado: 'pendiente_firma',
        socios: [],
        descargos: [],
        considerandos: baseExp.considerandos,
        reglamentos_respaldantes: ['Reglamento Procesal Disciplinario 2026, Art. 12']
      }));

      component.abrirDetalle(baseExp);
      fixture.detectChanges();
      tick();

      const modal = fixture.nativeElement.querySelector('.modal-backdrop-custom');
      expect(modal).toBeTruthy();
      const seccionConsiderando = modal.querySelector('.seccion-considerandos');
      expect(seccionConsiderando).toBeTruthy();
      expect(seccionConsiderando.textContent).toContain('CONSIDERANDO:');
      expect(seccionConsiderando.textContent).toContain('Que analizadas las actuaciones');
    }));

    it('cargarJustificaciones hidrata considerandos y reglamentosRespaldantes en el expediente seleccionado', () => {
      const baseExp = crearExpConReglamentos();
      component.expedienteSeleccionado = baseExp;
      component.expedientes = [baseExp];

      spyOn(expedienteApi, 'obtenerDetalleExpediente').and.returnValue(of({
        id: Number(baseExp.id),
        numero: baseExp.numero,
        estado: 'pendiente_firma',
        socios: [],
        descargos: [],
        considerandos: 'Considerandos traídos desde el backend.',
        reglamentos_respaldantes: ['Estatuto Social A.V.E.I.T. - Art. 10']
      }));

      component.cargarJustificaciones(baseExp.id);

      expect(component.expedienteSeleccionado.considerandos).toBe('Considerandos traídos desde el backend.');
      expect(component.expedienteSeleccionado.reglamentosRespaldantes).toEqual(['Estatuto Social A.V.E.I.T. - Art. 10']);
      expect(component.expedientes[0].considerandos).toBe('Considerandos traídos desde el backend.');
      expect(component.expedientes[0].reglamentosRespaldantes).toEqual(['Estatuto Social A.V.E.I.T. - Art. 10']);
    });
  });

  describe('Interacción accesible, bloqueo de scroll y foco en modales de expedientes', () => {
    let expEjemplo: Expediente;

    beforeEach(() => {
      expEjemplo = {
        id: 'EXP-10',
        numero: 'EXP-0010/2026',
        socio: 'Juan Perez',
        legajo: '12345',
        subcomision: 'GVP',
        motivo: 'Falta disciplinaria',
        fechaCreacion: '2026-03-01',
        estado: 'creado',
        horasRestantes: 72,
        tipo: 'falta',
        puntos: -1
      };
    });

    it('transfiere el foco al modal al abrirse y lo restaura al elemento disparador al cerrarse', fakeAsync(() => {
      const botonDisparador = document.createElement('button');
      document.body.appendChild(botonDisparador);
      botonDisparador.focus();
      expect(document.activeElement).toBe(botonDisparador);

      component.abrirDetalle(expEjemplo);
      fixture.detectChanges();
      tick();

      expect(component.modalDetalleAbierto).toBeTrue();
      const dialogEl = fixture.nativeElement.querySelector('.modal-dialog-custom') as HTMLElement;
      expect(dialogEl).toBeTruthy();
      expect(document.activeElement === dialogEl || dialogEl.contains(document.activeElement)).toBeTrue();

      component.cerrarModales();
      fixture.detectChanges();
      tick();

      expect(component.modalDetalleAbierto).toBeFalse();
      expect(document.activeElement).toBe(botonDisparador);
      botonDisparador.remove();
    }));

    it('cierra el modal al hacer clic en el backdrop y permanece abierto al hacer clic dentro del diálogo', fakeAsync(() => {
      component.abrirDetalle(expEjemplo);
      fixture.detectChanges();
      tick();

      const dialogEl = fixture.nativeElement.querySelector('.modal-dialog-custom') as HTMLElement;
      expect(dialogEl).toBeTruthy();
      dialogEl.click();
      fixture.detectChanges();
      expect(component.modalDetalleAbierto).toBeTrue();

      const backdropEl = fixture.nativeElement.querySelector('.modal-backdrop-custom') as HTMLElement;
      expect(backdropEl).toBeTruthy();
      backdropEl.click();
      fixture.detectChanges();
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(document.body.classList.contains('modal-open-scroll-lock')).toBeFalse();
    }));

    it('cierra el modal al presionar Escape y desplaza el cuerpo al presionar flechas', fakeAsync(() => {
      component.abrirDetalle(expEjemplo);
      fixture.detectChanges();
      tick();

      const cardBody = fixture.nativeElement.querySelector('.modal-detalle-body') as HTMLElement;
      if (cardBody) {
        let scrollPos = 50;
        Object.defineProperty(cardBody, 'scrollTop', {
          get: () => scrollPos,
          set: (v: number) => { scrollPos = v; },
          configurable: true
        });
        cardBody.scrollTop = 50;
        const downEv = new KeyboardEvent('keydown', { key: 'ArrowDown', cancelable: true });
        component.onModalKeydown(downEv);
        expect(cardBody.scrollTop).toBe(90);

        const upEv = new KeyboardEvent('keydown', { key: 'ArrowUp', cancelable: true });
        component.onModalKeydown(upEv);
        expect(cardBody.scrollTop).toBe(50);
      }

      const escEv = new KeyboardEvent('keydown', { key: 'Escape', cancelable: true });
      component.onModalKeydown(escEv);
      expect(component.modalDetalleAbierto).toBeFalse();
    }));
  });

  describe('expedientes referenciados y descargo extraordinario T03 unificado', () => {
    it('abre el modal de expedientes para VISTO y permite seleccionar y remover', () => {
      component.abrirModalExpedientesResolucion();
      expect(component.modalExpedientesResolucionAbierto).toBeTrue();

      const antecedente: AntecedenteT03DTO = {
        id: 99,
        numero: '99/2026',
        fecha_emision: '2026-03-01',
        motivo: 'Motivo antecedente',
        reglamento_invocado: 'Art. 10'
      };
      component.onExpedientesResolucionChange([antecedente]);
      expect(component.expedientesSeleccionadosResolucion.length).toBe(1);

      component.quitarExpedienteResolucion(99);
      expect(component.expedientesSeleccionadosResolucion.length).toBe(0);
    });

    it('inicializa opcionPuntajeFinal y antecedentes en verDescargo para T03_EXTRAORDINARIO', () => {
      const expTest: Expediente = {
        id: '200',
        numero: '200/2026',
        titulo: 'Causa T03',
        puntos: -1.0,
        estado: 'revision_resolucion',
        urgencia: 'normal',
        fechaCreacion: '2026-03-01',
        socio: 'Juan Pérez',
        legajo: '1001',
        subcomision: 'GVP',
        motivo: 'Causa',
        horasRestantes: 72,
        tipo: 'falta'
      };
      component.expedienteSeleccionado = expTest;

      const fila: InvolucradoJustificacion = {
        socioId: 10,
        legajo: '1001',
        grupo: 'G57',
        nombre: 'Juan',
        apellido: 'Pérez',
        descargo: {
          id: 50,
          socio_id: 10,
          socio_legajo: '1001',
          socio_nombre: 'Juan Pérez',
          tipo: 'T03_EXTRAORDINARIO',
          causal: 'Otro',
          texto: 'Presento descargo extraordinario',
          presentado_at: '2026-03-05',
          leido: false,
          puntaje_ratificado: null,
          evidencias: [],
          valoraciones_t03: [
            {
              id: 1,
              descargo: 50,
              version: 1,
              resultado: 'ACCEPTED',
              resultado_display: 'Aprobada',
              fundamento: 'Fundamento valoracion previa',
              puntaje_final: '0.0',
              antecedentes: [{ expediente_id: 99, numero: '99/2026' }],
              autor: 'TD',
              autor_legajo: '11239',
              autor_rol: 'TD',
              autor_condicion: 'REGULAR',
              autor_condicion_display: 'Titular',
              created_at: '2026-03-06'
            }
          ]
        }
      };

      component.verDescargo(fila);
      expect(component.modalDescargoAbierto).toBeTrue();
      expect(component.opcionPuntajeFinal).toBe('0.0');
      expect(component.fundamentoPuntajeInput).toBe('Fundamento valoracion previa');
      expect(component.antecedentesT03.length).toBe(1);
      expect(component.antecedentesT03[0].id).toBe(99);
    });

    it('registra decision causal y puntaje_final al guardar descargo', () => {
      spyOn(expedienteApi, 'registrarDecisionCausal').and.returnValue(of({
        id: 2,
        descargo: 50,
        version: 2,
        decision: 'ACCEPTED',
        decision_display: 'Aceptado',
        fundamento: 'Fundamento suficiente para validar',
        puntaje_final: '0.0',
        evidencias_valoradas: [],
        regla_sugerida: null,
        regla_sugerida_display: null,
        se_aparta_de_regla: false,
        autor: 'TD',
        autor_legajo: '11239',
        autor_rol: 'TD',
        created_at: '2026-03-06'
      } as any));

      const expTest: Expediente = {
        id: '200',
        numero: '200/2026',
        titulo: 'Causa Descargo',
        puntos: -1.0,
        estado: 'revision_resolucion',
        urgencia: 'normal',
        fechaCreacion: '2026-03-01',
        socio: 'Juan Pérez',
        legajo: '1001',
        subcomision: 'GVP',
        motivo: 'Causa',
        horasRestantes: 72,
        tipo: 'falta'
      };
      component.expedienteSeleccionado = expTest;

      const fila: InvolucradoJustificacion = {
        socioId: 10,
        legajo: '1001',
        grupo: 'G57',
        nombre: 'Juan',
        apellido: 'Pérez',
        descargo: {
          id: 50,
          socio_id: 10,
          socio_legajo: '1001',
          socio_nombre: 'Juan Pérez',
          tipo: 'T02_CERTIFICADO',
          causal: 'Otro',
          texto: 'Presento descargo',
          presentado_at: '2026-03-05',
          leido: false,
          puntaje_ratificado: null,
          evidencias: []
        }
      };
      component.involucradoSeleccionado = fila;
      component.opcionPuntajeFinal = '0.0';
      component.fundamentoPuntajeInput = 'Fundamentación válida con más de diez caracteres';

      component.guardarYVolverDescargo();
      expect(expedienteApi.registrarDecisionCausal).toHaveBeenCalledWith(
        '200',
        50,
        jasmine.objectContaining({
          puntaje_final: 0
        })
      );
      expect(fila.descargo!.leido).toBeTrue();
      expect(component.modalDescargoAbierto).toBeFalse();
    });
  });

  describe('SCRUM-102: Exclusión fundada de involucrados', () => {
    it('debe permitir a miembro TD abrir el modal de exclusión y enviar solicitud con motivo válido', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = { id: '301', numero: 'EXP-301/2026', estado: 'justificando', puntos: -1.0 } as any;
      component.expedienteSeleccionado = exp;
      const fila: InvolucradoJustificacion = {
        socioId: 44,
        legajo: '75044',
        grupo: '59',
        nombre: 'Martín',
        apellido: 'Pérez',
        descargo: null,
        esta_excluido: false
      };
      component.involucradosJustificacion = [fila];

      expect(component.puedeExcluirInvolucrado(fila)).toBeTrue();

      component.abrirModalExclusion(fila);
      expect(component.mostrarModalExclusion).toBeTrue();
      expect(component.involucradoAExcluir).toBe(fila);

      // Con motivo corto falla la validación
      component.motivoExclusion = 'corto';
      component.confirmarExclusion();
      expect(component.errorExclusion).toContain('al menos 10 caracteres');

      // Con motivo válido llama a la API
      spyOn(expedienteApi, 'excluirInvolucrado').and.returnValue(of({
        success: true,
        mensaje: 'Excluido',
        expediente_id: 301,
        expediente_estado: 'justificando',
        expediente_archivado: false,
        activos_restantes_count: 1,
        socio_id: 44,
        socio_legajo: '75044',
        esta_excluido: true,
        motivo_exclusion: 'Exclusión formal por no encontrarse citado.',
        excluido_at: '2026-11-12T16:00:00Z'
      }));

      component.motivoExclusion = 'Exclusión formal por no encontrarse citado.';
      component.confirmarExclusion();

      expect(expedienteApi.excluirInvolucrado).toHaveBeenCalledWith(
        301,
        44,
        'Exclusión formal por no encontrarse citado.'
      );
      expect(fila.esta_excluido).toBeTrue();
      expect(fila.motivo_exclusion).toBe('Exclusión formal por no encontrarse citado.');
      expect(fila.excluido_at).toBe('2026-11-12T16:00:00Z');
      expect(component.mostrarModalExclusion).toBeFalse();
    });

    it('recarga justificaciones en modo silencioso tras exclusión parcial sin ocultar la tabla', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      component.expedienteSeleccionado = { id: '303', numero: 'EXP-303/2026', estado: 'justificando', puntos: -1.0 } as any;
      const fila: InvolucradoJustificacion = {
        socioId: 46,
        legajo: '75046',
        grupo: '59',
        nombre: 'Lucía',
        apellido: 'Fernández',
        descargo: null,
        esta_excluido: false
      };
      component.involucradosJustificacion = [fila];
      component.cargandoJustificaciones = false;

      spyOn(expedienteApi, 'excluirInvolucrado').and.returnValue(of({
        success: true,
        mensaje: 'Excluido',
        expediente_id: 303,
        expediente_estado: 'justificando',
        expediente_archivado: false,
        activos_restantes_count: 1,
        socio_id: 46,
        socio_legajo: '75046',
        esta_excluido: true,
        motivo_exclusion: 'Exclusión formal por error de imputación.',
        excluido_at: '2026-11-12T16:05:00Z'
      }));
      const cargarJustSpy = spyOn(component, 'cargarJustificaciones').and.callThrough();
      spyOn(expedienteApi, 'obtenerDetalleExpediente').and.returnValue(new Subject<any>());

      component.abrirModalExclusion(fila);
      component.motivoExclusion = 'Exclusión formal por error de imputación.';
      component.confirmarExclusion();

      expect(cargarJustSpy).toHaveBeenCalledWith(303, true);
      expect(component.cargandoJustificaciones).toBeFalse();
    });

    it('memoriza getReglamentosSustentoCitas y getExpedientesVisiblesPorEstado y actualiza motivo al escribir', () => {
      const exp = {
        id: '304',
        numero: 'EXP-304/2026',
        estado: 'justificando',
        puntos: -1.0,
        reglamentosRespaldantes: ['Estatuto - Art. 14: Faltas']
      } as any;
      component.expedientes = [exp];

      const citas1 = component.getReglamentosSustentoCitas(exp);
      const citas2 = component.getReglamentosSustentoCitas(exp);
      expect(citas1).toBe(citas2);

      const vis1 = component.getExpedientesVisiblesPorEstado('justificando');
      const vis2 = component.getExpedientesVisiblesPorEstado('justificando');
      expect(vis1).toBe(vis2);

      const textareaMock = document.createElement('textarea');
      textareaMock.value = 'Motivo fundado de prueba';
      component.onMotivoExclusionInput({ target: textareaMock } as unknown as Event);
      expect(component.motivoExclusion).toBe('Motivo fundado de prueba');
    });

    it('archiva administrativamente el expediente a emitido si era el único o último involucrado activo', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = { id: '302', numero: 'EXP-302/2026', estado: 'justificando', puntos: -1.0 } as any;
      component.expedientes = [exp];
      component.expedienteSeleccionado = exp;
      const fila: InvolucradoJustificacion = {
        socioId: 45,
        legajo: '75045',
        grupo: '59',
        nombre: 'Sofía',
        apellido: 'Gómez',
        descargo: null,
        esta_excluido: false
      };
      component.involucradosJustificacion = [fila];

      spyOn(expedienteApi, 'excluirInvolucrado').and.returnValue(of({
        success: true,
        mensaje: 'Excluido y archivado',
        expediente_id: 302,
        expediente_estado: 'emitido',
        expediente_archivado: true,
        activos_restantes_count: 0,
        socio_id: 45,
        socio_legajo: '75045',
        esta_excluido: true,
        motivo_exclusion: 'Exclusión del único socio imputado por error formal.',
        excluido_at: '2026-11-12T16:00:00Z'
      }));

      component.abrirModalExclusion(fila);
      component.motivoExclusion = 'Exclusión del único socio imputado por error formal.';
      component.confirmarExclusion();

      expect(exp.estado).toBe('emitido');
      expect(exp.estadoDisplay).toBe('Emitidos');
      expect(exp.puntos).toBe(0);
      expect(component.modalDetalleAbierto).toBeFalse();
      expect(fila.esta_excluido).toBeTrue();
    });
  });

  describe('SCRUM-103: Enmienda trazable de resoluciones por rol TD', () => {
    it('puedeEnmendarResolucion es true sólo para expedientes emitidos y miembros TD', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      component.expedienteSeleccionado = { id: '401', numero: 'EXP-401/2026', estado: 'emitido' } as any;
      expect(component.puedeEnmendarResolucion).toBeTrue();

      component.expedienteSeleccionado = { id: '401', numero: 'EXP-401/2026', estado: 'pendiente_correos' } as any;
      expect(component.puedeEnmendarResolucion).toBeFalse();
    });

    it('abre modal de enmienda, valida motivo >= 10 caracteres y transiciona a pendiente_firma al confirmar', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = {
        id: '402',
        numero: 'EXP-402/2026',
        estado: 'emitido',
        considerandos: 'Considerandos previos.',
        puntos: -2.0
      } as any;
      component.expedienteSeleccionado = exp;

      component.abrirModalEnmienda(exp);
      expect(component.mostrarModalEnmienda).toBeTrue();
      expect(component.considerandosEnmienda).toBe('Considerandos previos.');

      // Motivo corto
      component.motivoEnmienda = 'corto';
      component.confirmarEnmienda();
      expect(component.errorEnmienda).toContain('al menos 10 caracteres');

      // Llamada exitosa a la API
      spyOn(expedienteApi, 'enmendarResolucion').and.returnValue(of({
        id: 1,
        motivo_enmienda: 'Error material en tipificación de atenuantes.',
        resolucion_nueva_detalle: {
          id: 55,
          version: 2,
          estado: 'DRAFT',
          considerandos: 'Considerandos rectificados.'
        }
      }));

      component.motivoEnmienda = 'Error material en tipificación de atenuantes.';
      component.considerandosEnmienda = 'Considerandos rectificados.';
      component.confirmarEnmienda();

      expect(expedienteApi.enmendarResolucion).toHaveBeenCalledWith(
        402,
        {
          motivo_enmienda: 'Error material en tipificación de atenuantes.',
          considerandos: 'Considerandos rectificados.'
        }
      );
      expect(component.mostrarModalEnmienda).toBeFalse();
      expect(exp.estado).toBe('pendiente_firma');
      expect(exp.considerandos).toBe('Considerandos rectificados.');
      expect(exp.firmas?.juecesFirmantes?.length).toBe(0);
    });

    it('confirmarEnmienda incluye nuevos_puntajes y articulos_resolutivos para involucrados activos usando puntajesEnmiendaPorSocio', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = {
        id: '403',
        numero: 'EXP-403/2026',
        estado: 'emitido',
        considerandos: 'Considerandos previos.',
        puntos: -2.0
      } as any;
      component.expedienteSeleccionado = exp;
      component.involucradosJustificacion = [
        { socioId: 10, numero_socio: 1001, legajo: '75010', grupo: '59', nombre: 'Ana', apellido: 'López', descargo: null, esta_excluido: false },
        { socioId: 11, numero_socio: 1002, legajo: '75011', grupo: '59', nombre: 'Luis', apellido: 'Díaz', descargo: null, esta_excluido: true }
      ];

      component.abrirModalEnmienda(exp);
      spyOn(expedienteApi, 'enmendarResolucion').and.returnValue(of({
        id: 2,
        motivo_enmienda: 'Rectificación de puntaje por atenuante acreditado.',
        resolucion_nueva_detalle: { id: 56, version: 2, estado: 'DRAFT', considerandos: 'Considerandos previos.' }
      }));

      component.motivoEnmienda = 'Rectificación de puntaje por atenuante acreditado.';
      component.puntajesEnmiendaPorSocio[10] = '-1.0';
      component.confirmarEnmienda();

      expect(expedienteApi.enmendarResolucion).toHaveBeenCalledWith(403, jasmine.objectContaining({
        motivo_enmienda: 'Rectificación de puntaje por atenuante acreditado.',
        considerandos: 'Considerandos previos.',
        nuevos_puntajes: [{ socio_id: 10, puntaje: -1.0 }],
        articulos_resolutivos: jasmine.stringContaining('Socio N° 1001')
      }));
    });

    it('confirmarEnmienda soporta LLAMADO_ATENCION y FELICITACION en puntajesEnmiendaPorSocio', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = {
        id: '404',
        numero: 'EXP-404/2026',
        estado: 'emitido',
        considerandos: 'Considerandos previos.',
        puntos: -1.0
      } as any;
      component.expedienteSeleccionado = exp;
      component.involucradosJustificacion = [
        { socioId: 20, numero_socio: 2001, legajo: '75020', grupo: '59', nombre: 'María', apellido: 'Paz', descargo: null, esta_excluido: false }
      ];

      component.abrirModalEnmienda(exp);
      spyOn(expedienteApi, 'enmendarResolucion').and.returnValue(of({ id: 3 }));

      component.motivoEnmienda = 'Rectificación a llamado de atención institucional.';
      component.puntajesEnmiendaPorSocio[20] = 'LLAMADO_ATENCION';
      component.confirmarEnmienda();

      expect(expedienteApi.enmendarResolucion).toHaveBeenCalledWith(404, jasmine.objectContaining({
        nuevos_puntajes: [{ socio_id: 20, puntaje: 'LLAMADO_ATENCION' }],
        articulos_resolutivos: jasmine.stringContaining('Llamado de Atención')
      }));
    });
  });

  describe('Sugerencias y correcciones PO PR #76 (Kanban preview, Mostrar más +, Llamado/Felicitación y refrescarVistaActual)', () => {
    const makeExp = (id: number, overrides: Partial<Expediente> = {}): Expediente => ({
      id: String(id),
      numero: `EXP-${String(id).padStart(4, '0')}/2026`,
      socio: 'Socio Prueba',
      legajo: '74907',
      subcomision: 'Cómputos',
      motivo: `Motivo ${id}`,
      fechaCreacion: '2026-03-01',
      estado: 'justificando',
      urgencia: 'normal',
      horasRestantes: 24,
      tipo: 'falta',
      puntos: -1,
      ...overrides,
    });

    it('renderiza vista previa de 5 tarjetas, total_count real del backend en .col-count y carga más al pulsar + sin duplicar', () => {
      const iniciales = [1, 2, 3, 4, 5].map(id => makeExp(id));
      const mockBoardConConteo: BoardResponseDTO = {
        columns: [
          { key: 'creado', label: 'Expediente Creado', cases: [], total_count: 8, has_more: true },
          {
            key: 'justificando',
            label: 'Justificando',
            total_count: 7,
            has_more: true,
            cases: iniciales.map(e => ({
              id: Number(e.id),
              numero: e.numero,
              socio: 1,
              socio_nombre: e.socio,
              socio_legajo: e.legajo,
              subcomision: e.subcomision,
              estado: 'justificando',
              estado_display: 'Justificando',
              puntos: -1,
              motivo: e.motivo,
              created_at: e.fechaCreacion,
              plazo_limite_at: null,
              transiciones_permitidas: [],
            })),
          },
          { key: 'revision_resolucion', label: 'En Revisión', cases: [], total_count: 0, has_more: false },
          { key: 'espera_resolucion', label: 'Espera Resolución', cases: [], total_count: 0, has_more: false },
          { key: 'pendiente_correos', label: 'Pendiente de Envío', cases: [], total_count: 0, has_more: false },
          { key: 'emitido', label: 'Emitidos', cases: [], total_count: 0, has_more: false },
        ],
      };

      (dataService.obtenerTablero as jasmine.Spy).and.returnValue(of(mockBoardConConteo));
      component.expedientes = iniciales;
      component.cargarDatosTablero();
      fixture.detectChanges();

      const colJustificando = fixture.nativeElement.querySelector('.kanban-col-mat[aria-label="Justificando"]') as HTMLElement;
      expect(colJustificando).toBeTruthy();
      expect(colJustificando.querySelector('.col-count')?.textContent?.trim()).toBe('7');
      expect(colJustificando.querySelectorAll('.kanban-card-mat').length).toBe(5);

      const btnMas = colJustificando.querySelector('button.btn-mostrar-mas') as HTMLButtonElement;
      expect(btnMas).toBeTruthy();
      expect(btnMas.textContent?.trim()).toBe('+');
      expect(btnMas.getAttribute('title')).toBe('Mostrar más');
      expect(btnMas.getAttribute('aria-label')).toBe('Mostrar más');

      const listarSpy = spyOn(dataService, 'listarExpedientes').and.returnValue(of({
        count: 7,
        total_pages: 2,
        current_page: 2,
        page_size: 5,
        next: null,
        previous: null,
        results: [makeExp(5), makeExp(6), makeExp(7)], // incluye ID 5 duplicado para validar deduplicación
      }));

      btnMas.click();
      fixture.detectChanges();

      expect(listarSpy).toHaveBeenCalledWith(jasmine.objectContaining({
        estado: 'justificando',
        page: 2,
        page_size: 5,
        ordering: '-created_at',
      }));
      expect(colJustificando.querySelectorAll('.kanban-card-mat').length).toBe(7);
      expect(colJustificando.querySelector('button.btn-mostrar-mas')).toBeNull();
    });

    it('expande slice local de memoria al pulsar + cuando hay más de 5 tarjetas locales sin llamar a listarExpedientes', () => {
      const listarSpy = spyOn(dataService, 'listarExpedientes');
      component.expedientes = [1, 2, 3, 4, 5, 6, 7].map(id => makeExp(id));
      fixture.detectChanges();

      const colJustificando = fixture.nativeElement.querySelector('.kanban-col-mat[aria-label="Justificando"]') as HTMLElement;
      expect(colJustificando.querySelectorAll('.kanban-card-mat').length).toBe(5);
      const btnMas = colJustificando.querySelector('button.btn-mostrar-mas') as HTMLButtonElement;
      expect(btnMas).toBeTruthy();

      btnMas.click();
      fixture.detectChanges();

      expect(listarSpy).not.toHaveBeenCalled();
      expect(colJustificando.querySelectorAll('.kanban-card-mat').length).toBe(7);
      expect(colJustificando.querySelector('button.btn-mostrar-mas')).toBeNull();
    });

    it('muestra "Llamado de atención" y "Felicitación" para ±0.25 en tarjetas Kanban y vista tabla', () => {
      component.expedientes = [
        makeExp(101, { puntos: -0.25, esLlamado: true, puntaje_solicitado: 'LLAMADO_ATENCION' }),
        makeExp(102, { puntos: 0.25, esFelicitacion: true, puntaje_solicitado: 'FELICITACION' }),
      ];
      component.vistaActual = 'kanban';
      fixture.detectChanges();

      const cards: HTMLElement[] = Array.from(fixture.nativeElement.querySelectorAll('.kanban-card-mat'));
      expect(cards.length).toBe(2);
      const textosCards = cards.map(c => c.querySelector('.card-points')?.textContent?.trim());
      expect(textosCards).toContain('Llamado de atención');
      expect(textosCards).toContain('Felicitación');
      expect(textosCards.join(' ')).not.toContain('0.25');

      component.vistaActual = 'tabla';
      fixture.detectChanges();
      const tablaText = fixture.nativeElement.querySelector('table')?.textContent || '';
      expect(tablaText).toContain('Llamado de atención');
      expect(tablaText).toContain('Felicitación');
      expect(tablaText).not.toContain('0.25');
    });

    it('refrescarVistaActual llama a cargarTablaPaginada en acciones mutadoras cuando vistaActual === "tabla"', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const cargarTablaSpy = spyOn(component, 'cargarTablaPaginada');
      const cargarTableroSpy = spyOn(component, 'cargarDatosTablero');

      component.vistaActual = 'tabla';

      // 1. cambiarUrgenciaExpediente
      spyOn(dataService, 'actualizarUrgencia').and.returnValue(of({}));
      const exp = makeExp(10, { estado: 'pendiente_firma' });
      component.expedienteSeleccionado = exp;
      component.cambiarUrgenciaExpediente('urgente');
      expect(cargarTablaSpy).toHaveBeenCalledTimes(1);
      expect(cargarTableroSpy).not.toHaveBeenCalled();

      // 2. confirmarFirma
      spyOn(expedienteApi, 'firmarResolucionOficial').and.returnValue(of({
        id: 1,
        expediente: 10,
        version: 1,
        plantilla_version: 'v1',
        estado: 'DRAFT',
        numero_expediente_snapshot: 'EXP-0010/2026',
        vistos: '',
        considerandos: '',
        articulos_resolutivos: '',
        firmantes_td: ['74907 - Juez 1 - G1'],
        created_by: 1,
        created_at: '',
        updated_at: '',
        contenido_hash: 'hash-ok',
      }));
      component.expedienteSeleccionado = exp;
      component.confirmarFirma();
      expect(cargarTablaSpy).toHaveBeenCalledTimes(2);
      expect(cargarTableroSpy).not.toHaveBeenCalled();

      // 3. transicionarEstado
      spyOn(dataService, 'transicionarExpediente').and.returnValue(of({ detail: 'Ok' }));
      component.transicionarEstado(exp, 'justificando');
      expect(cargarTablaSpy).toHaveBeenCalledTimes(3);
      expect(cargarTableroSpy).not.toHaveBeenCalled();
    });

    it('decrementarUrgencia e incrementarUrgencia transicionan entre baja, normal y urgente', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const actSpy = spyOn(dataService, 'actualizarUrgencia').and.returnValue(of({}));
      const exp = makeExp(20, { urgencia: 'normal' });
      component.expedienteSeleccionado = exp;

      component.decrementarUrgencia();
      expect(actSpy).toHaveBeenCalledWith('20', 'baja');

      component.expedienteSeleccionado.urgencia = 'baja';
      component.incrementarUrgencia();
      expect(actSpy).toHaveBeenCalledWith('20', 'normal');

      component.expedienteSeleccionado.urgencia = 'normal';
      component.incrementarUrgencia();
      expect(actSpy).toHaveBeenCalledWith('20', 'urgente');
    });

    it('todosLosDescargosVistos ignora socios excluidos y requiere al menos un socio activo leído', () => {
      component.involucradosJustificacion = [
        { socioId: 1, legajo: '101', grupo: 'G58', nombre: 'A', apellido: 'B', descargo: { leido: false } as any, esta_excluido: true },
        { socioId: 2, legajo: '102', grupo: 'G58', nombre: 'C', apellido: 'D', descargo: { leido: true } as any, esta_excluido: false },
      ];
      expect(component.todosLosDescargosVistos).toBeTrue();

      component.involucradosJustificacion = [
        { socioId: 1, legajo: '101', grupo: 'G58', nombre: 'A', apellido: 'B', descargo: { leido: true } as any, esta_excluido: true },
      ];
      expect(component.todosLosDescargosVistos).toBeFalse();
    });

    it('firmantesPieResolucion y espaciosFirmaPorAnioSocial mapean estrictamente por anio_social de firmantesDetalle sin duplicar', () => {
      component.expedienteSeleccionado = makeExp(30, {
        firmas: {
          juecesFirmantes: ['1001 - Vocal 4 - G59', '11737 - Vocal 5 - G58'],
          firmantesDetalle: [
            { anio_social: 4, etiqueta: '1001 - Vocal 4 - G59' },
            { anio_social: 5, etiqueta: '11737 - Vocal 5 - G58' }
          ]
        }
      });

      const pie = component.firmantesPieResolucion;
      expect(pie[0]).toEqual({ anioSocial: 4, etiquetaAnio: '4.º Año Social', firma: '1001 - Vocal 4 - G59' });
      expect(pie[1]).toEqual({ anioSocial: 5, etiquetaAnio: '5.º Año Social', firma: '11737 - Vocal 5 - G58' });
      expect(pie[2]).toEqual({ anioSocial: 6, etiquetaAnio: '6.º Año Social', firma: 'Pendiente de firma' });

      const espacios = component.espaciosFirmaPorAnioSocial;
      expect(espacios[2].firmado).toBeFalse();
      expect(espacios[2].firma).toBeNull();
    });

    it('confirmarVotacion no envía es_suplente ni anio_social y actualiza firmas desde res.firmantes_td', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      const exp = makeExp(40, { estado: 'revision_resolucion' });
      component.expedienteSeleccionado = exp;
      component.reglamentosSeleccionadosResolucion = ['Estatuto - Art. 25'];
      component.considerandosTexto = 'CONSIDERANDO: mérito suficiente.';
      component.esSuplenteFirma = true;
      component.anioSocialFirma = 4;

      const crearSpy = spyOn(expedienteApi, 'crearResolucion').and.returnValue(of({
        id: 99,
        expediente: 40,
        version: 1,
        plantilla_version: 'v1',
        estado: 'DRAFT',
        numero_expediente_snapshot: 'EXP-0040/2026',
        vistos: '',
        considerandos: '',
        articulos_resolutivos: '',
        firmantes_td: [{
          legajo: '11928',
          full_name: 'Suplente 4',
          social_year: 4,
          anio_social: 4,
          grupo: 'G59',
          etiqueta: '11928 - Suplente 4 - G59 (Sup.)'
        }],
        created_by: 1,
        created_at: '',
        updated_at: '',
        contenido_hash: 'abc123'
      }));

      component.confirmarVotacion();

      expect(crearSpy).toHaveBeenCalled();
      const payloadEnviado = crearSpy.calls.mostRecent().args[1] as any;
      expect(payloadEnviado.es_suplente).toBeUndefined();
      expect(payloadEnviado.anio_social).toBeUndefined();
      expect(exp.estado).toBe('pendiente_firma');
      expect(exp.firmas?.juecesFirmantes).toEqual(['11928 - Suplente 4 - G59 (Sup.)']);
      expect(exp.firmas?.firmantesDetalle?.length).toBe(1);
    });

    it('no renderiza el botón Estampar Firma Digital ni el selector de condición cuando usuarioYaFirmoResolucion es true', () => {
      spyOn(authService, 'tieneRol').and.returnValue(true);
      spyOn(authService, 'getCurrentUser').and.returnValue({
        legajo: '85421',
        numero_socio: 1001,
        first_name: 'Esteban',
        last_name: 'Pérez',
        email: '1001@aveit.test',
        role: 'TD',
        category: 'ACTIVE',
        category_display: 'Activo',
        subcomision: null
      });
      const exp = makeExp(50, {
        estado: 'pendiente_firma',
        firmas: {
          juecesFirmantes: ['1001 - Esteban Pérez - G60'],
          firmantesDetalle: [{ anio_social: 4, numero_socio: 1001, legajo: '85421', etiqueta: '1001 - Esteban Pérez - G60' }]
        }
      });

      component.abrirFirma(exp);
      fixture.detectChanges();

      expect(component.usuarioYaFirmoResolucion).toBeTrue();
      const texto = fixture.nativeElement.textContent || '';
      expect(texto).toContain('Ya registraste tu firma para tu año social');
      expect(texto).not.toContain('Estampar Firma Digital');
      expect(fixture.nativeElement.querySelector('.selector-condicion-firma')).toBeNull();
    });

    it('onColumnaWheel detiene la propagación cuando la columna tiene scroll disponible en la dirección del desplazamiento', () => {
      const el = document.createElement('div');
      Object.defineProperty(el, 'scrollHeight', { value: 600, configurable: true });
      Object.defineProperty(el, 'clientHeight', { value: 300, configurable: true });
      Object.defineProperty(el, 'scrollTop', { value: 50, configurable: true });

      const stopPropDown = jasmine.createSpy('stopPropagation');
      component.onColumnaWheel({ currentTarget: el, deltaY: 40, stopPropagation: stopPropDown } as unknown as WheelEvent);
      expect(stopPropDown).toHaveBeenCalled();

      const stopPropUp = jasmine.createSpy('stopPropagation');
      component.onColumnaWheel({ currentTarget: el, deltaY: -40, stopPropagation: stopPropUp } as unknown as WheelEvent);
      expect(stopPropUp).toHaveBeenCalled();
    });
  });
});
