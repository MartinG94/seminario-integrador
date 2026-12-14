import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { of, throwError } from 'rxjs';

import { ExpedienteApiService, ExpedienteRankingDetalle } from '../../services/expediente-api.service';
import { ModalScrollLockService } from '../../services/modal-scroll-lock.service';
import { ExpedientesSocioDialogComponent } from './expedientes-socio-dialog.component';

describe('ExpedientesSocioDialogComponent', () => {
  let component: ExpedientesSocioDialogComponent;
  let fixture: ComponentFixture<ExpedientesSocioDialogComponent>;
  let expedienteApiSpy: jasmine.SpyObj<ExpedienteApiService>;
  let dialogRefSpy: jasmine.SpyObj<MatDialogRef<ExpedientesSocioDialogComponent>>;

  const expedientesMock: ExpedienteRankingDetalle[] = [
    {
      id: 1,
      numero: 'EXP-0001/2026',
      motivo: 'Falta reglamentaria',
      puntos: '-2.00',
      estado: 'creado',
      urgencia: 'normal',
      urgencia_display: 'Normal',
      created_at: '2026-10-11T08:00:00Z'
    },
    {
      id: 2,
      numero: 'EXP-0002/2026',
      motivo: 'Reconocimiento institucional',
      puntos: '3.00',
      estado: 'emitido',
      urgencia: 'baja',
      urgencia_display: 'Baja',
      created_at: '2026-10-10T08:00:00Z'
    }
  ];

  beforeEach(async () => {
    expedienteApiSpy = jasmine.createSpyObj(
      'ExpedienteApiService',
      ['listarPorSocio']
    );

    dialogRefSpy = jasmine.createSpyObj(
      'MatDialogRef',
      ['close']
    );

    expedienteApiSpy.listarPorSocio.and.returnValue(of(expedientesMock));

    await TestBed.configureTestingModule({
      imports: [CommonModule, MatDialogModule],
      declarations: [ExpedientesSocioDialogComponent],
      providers: [
        {
          provide: ExpedienteApiService,
          useValue: expedienteApiSpy
        },
        {
          provide: MatDialogRef,
          useValue: dialogRefSpy
        },
        {
          provide: MAT_DIALOG_DATA,
          useValue: {
            numeroSocio: '74907',
            nombreSocio: 'Lucas Gastiaburu'
          }
        }
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(ExpedientesSocioDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('debe consultar los expedientes usando el número de socio recibido', () => {
    expect(expedienteApiSpy.listarPorSocio).toHaveBeenCalledWith('74907');
    expect(component.expedientes).toEqual(expedientesMock);
    expect(component.cargando).toBeFalse();
    expect(component.error).toBeNull();
  });

  it('debe mostrar los expedientes recibidos', () => {
    const contenido = fixture.nativeElement.textContent as string;

    expect(contenido).toContain('Detalle de expedientes');
    expect(contenido).toContain('1/2026');
    expect(contenido).toContain('Falta reglamentaria');
    expect(contenido).toContain('2/2026');
    expect(contenido).toContain('Reconocimiento institucional');
  });

  it('debe mostrar el estado vacío y los mensajes de carga con la terminología de expedientes', () => {
    expedienteApiSpy.listarPorSocio.and.returnValue(of([]));

    component.cargarExpedientes();
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain(
      'Este socio no posee expedientes registrados.'
    );
    expect(fixture.nativeElement.textContent).not.toContain('causas');
  });

  it('debe informar cuando el socio no posee expedientes', () => {
    expedienteApiSpy.listarPorSocio.and.returnValue(of([]));

    component.cargarExpedientes();
    fixture.detectChanges();

    expect(component.expedientes).toEqual([]);
    expect(fixture.nativeElement.textContent).toContain(
      'Este socio no posee expedientes registrados.'
    );
  });

  it('debe manejar un error al cargar los expedientes', () => {
    expedienteApiSpy.listarPorSocio.and.returnValue(
      throwError(() => new Error('Error al cargar'))
    );

    component.cargarExpedientes();
    fixture.detectChanges();

    expect(component.error).toBe(
      'No se pudieron cargar los expedientes del socio.'
    );

    expect(fixture.nativeElement.textContent).toContain(
      'No se pudieron cargar los expedientes del socio.'
    );
  });

  it('debe convertir los puntos recibidos a número', () => {
    expect(component.puntosNumero(expedientesMock[0])).toBe(-2);
    expect(component.puntosNumero(expedientesMock[1])).toBe(3);
  });

  it('debe mostrar "Llamado de Atención" y "Felicitación" en lugar de -0.25 o +0.25', () => {
    const mockEspeciales: ExpedienteRankingDetalle[] = [
      {
        id: 10,
        numero: 'EXP-0010/2026',
        motivo: 'Impuntualidad',
        puntos: '-0.25',
        puntaje_solicitado: 'LLAMADO_ATENCION',
        estado: 'emitido',
        urgencia: 'normal',
        urgencia_display: 'Normal',
        created_at: '2026-10-10T10:00:00Z'
      },
      {
        id: 11,
        numero: 'EXP-0011/2026',
        motivo: 'Colaboración destacada',
        puntos: '0.25',
        puntaje_solicitado: 'FELICITACION',
        estado: 'emitido',
        urgencia: 'normal',
        urgencia_display: 'Normal',
        created_at: '2026-10-11T10:00:00Z'
      }
    ];
    expedienteApiSpy.listarPorSocio.and.returnValue(of(mockEspeciales));

    component.cargarExpedientes();
    fixture.detectChanges();

    const text = fixture.nativeElement.textContent;
    expect(text).toContain('Llamado de Atención');
    expect(text).toContain('Felicitación');
    expect(text).not.toContain('0.25');
  });

  it('debe cerrar el modal', () => {
    component.cerrar();

    expect(dialogRefSpy.close).toHaveBeenCalled();
  });

  it('debe renderizar el cuerpo scrolleable (.dialog-body) y el pie fijo (.dialog-footer) con directivas de MatDialog', () => {
    const dialogBody = fixture.nativeElement.querySelector('mat-dialog-content.dialog-body');
    const dialogFooter = fixture.nativeElement.querySelector('[mat-dialog-actions].dialog-footer');

    expect(dialogBody).toBeTruthy();
    expect(dialogFooter).toBeTruthy();
  });

  it('debe renderizar correctamente con 1 expediente sin romper el contenedor', () => {
    expedienteApiSpy.listarPorSocio.and.returnValue(of([expedientesMock[0]]));

    component.cargarExpedientes();
    fixture.detectChanges();

    const lista = fixture.nativeElement.querySelector('mat-dialog-content.dialog-body') as HTMLElement | null;
    const cards = fixture.nativeElement.querySelectorAll('.causa-card');

    expect(lista).not.toBeNull();
    expect(cards.length).toBe(1);
    expect(getComputedStyle(lista!).overflowY).toBe('auto');
  });

  it('debe habilitar desplazamiento vertical cuando hay muchos expedientes', () => {
    const muchosExpedientes: ExpedienteRankingDetalle[] = Array.from({ length: 20 }, (_, i) => ({
      id: i + 1,
      numero: `EXP-${String(i + 1).padStart(4, '0')}/2026`,
      motivo: `Motivo de expediente ${i + 1}`,
      puntos: i % 2 === 0 ? '-1.00' : '2.00',
      estado: 'emitido',
      urgencia: 'normal',
      urgencia_display: 'Normal',
      created_at: '2026-10-11T08:00:00Z'
    }));

    expedienteApiSpy.listarPorSocio.and.returnValue(of(muchosExpedientes));

    component.cargarExpedientes();
    fixture.detectChanges();

    const dialog = fixture.nativeElement.querySelector('.causas-dialog') as HTMLElement;
    const lista = fixture.nativeElement.querySelector('mat-dialog-content.dialog-body') as HTMLElement;
    const cards = fixture.nativeElement.querySelectorAll('.causa-card');

    expect(cards.length).toBe(20);
    expect(getComputedStyle(lista).overflowY).toBe('auto');
    expect(getComputedStyle(dialog).display).toBe('flex');
    expect(getComputedStyle(dialog).flexDirection).toBe('column');

    // Simular altura acotada para verificar que el contenedor permite scroll vertical
    dialog.style.height = '300px';
    expect(lista.scrollHeight).toBeGreaterThan(lista.clientHeight);
    lista.scrollTop = 120;
    expect(lista.scrollTop).toBeGreaterThan(0);
  });

  it('debe bloquear el scroll de fondo al abrir el modal y liberarlo al destruirse', () => {
    const scrollLock = TestBed.inject(ModalScrollLockService);

    expect(scrollLock.isLocked).toBeTrue();
    expect(document.body.classList.contains('modal-open-scroll-lock')).toBeTrue();

    fixture.destroy();
    expect(scrollLock.isLocked).toBeFalse();
    expect(document.body.classList.contains('modal-open-scroll-lock')).toBeFalse();
  });
});
