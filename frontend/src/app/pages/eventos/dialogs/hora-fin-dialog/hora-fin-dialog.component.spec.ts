import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of, Subject, throwError } from 'rxjs';
import { EventoInstitucional } from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService } from '../../../../services/notification.service';
import { HoraFinDialogComponent } from './hora-fin-dialog.component';

describe('HoraFinDialogComponent', () => {
  let fixture: ComponentFixture<HoraFinDialogComponent>;
  let component: HoraFinDialogComponent;
  let dialogRefSpy: jasmine.SpyObj<MatDialogRef<HoraFinDialogComponent, boolean>>;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;

  const eventoAbierto: EventoInstitucional = {
    id: 7,
    titulo: 'Reunión sin fin registrado',
    categoria: 'REUNION',
    tipo: 'DE_GRUPO',
    modalidad: 'PRESENCIAL_SEDE',
    // 18:00 hora argentina.
    fecha_programada: '2026-11-20T21:00:00Z',
    estado: 'ABIERTO',
    modo_convocatoria: 'GRUPO',
  };

  beforeEach(async () => {
    dialogRefSpy = jasmine.createSpyObj('MatDialogRef', ['close']);
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['fijarHoraFin']);
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error']);

    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        FormsModule,
        MatDialogModule,
        MatFormFieldModule,
        MatInputModule,
        NoopAnimationsModule,
      ],
      declarations: [HoraFinDialogComponent],
      providers: [
        { provide: MatDialogRef, useValue: dialogRefSpy },
        { provide: MAT_DIALOG_DATA, useValue: { evento: eventoAbierto } },
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(HoraFinDialogComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('m-11: valida campos inline y reporta errores HTTP únicamente por NotificationService', () => {
    component.horaFinFecha = '2026-11-20';
    component.horaFinHora = '17:00';
    component.guardar();
    fixture.detectChanges();
    expect(component.errorHoraFin).toContain('posterior');

    component.horaFinHora = '20:00';
    eventoServiceSpy.fijarHoraFin.and.returnValue(
      throwError(() => ({ status: 400, error: { detail: 'Fin inválido.' } }))
    );
    component.guardar();
    fixture.detectChanges();

    expect(notificationSpy.error).toHaveBeenCalledWith('Fin inválido.');
    expect(component.errorHoraFin).toBe('');
    expect(dialogRefSpy.close).not.toHaveBeenCalled();

    eventoServiceSpy.fijarHoraFin.and.returnValue(
      of({ detail: 'Hora guardada.', evento: { ...eventoAbierto, estado: 'EN_CURSO' } })
    );
    component.guardar();
    expect(dialogRefSpy.close).toHaveBeenCalledWith(true);
  });

  it('F2: no se puede cerrar con Escape ni con el fondo mientras se guarda la hora de fin', () => {
    const pendiente$ = new Subject<{ detail: string; evento: EventoInstitucional }>();
    eventoServiceSpy.fijarHoraFin.and.returnValue(pendiente$);
    dialogRefSpy.disableClose = false;
    component.horaFinFecha = '2026-11-20';
    component.horaFinHora = '23:30';

    component.guardar();
    expect(dialogRefSpy.disableClose).toBeTrue();

    pendiente$.next({ detail: 'Hora guardada.', evento: { ...eventoAbierto, estado: 'EN_CURSO' } });
    pendiente$.complete();
    expect(dialogRefSpy.disableClose).toBeFalse();
    expect(dialogRefSpy.close).toHaveBeenCalledWith(true);
  });

  it('S19: la hora de fin ingresada se interpreta como hora argentina', () => {
    eventoServiceSpy.fijarHoraFin.and.returnValue(
      of({ detail: 'Hora guardada.', evento: { ...eventoAbierto, estado: 'EN_CURSO' } })
    );
    component.horaFinFecha = '2026-11-20';
    component.horaFinHora = '20:00';
    component.guardar();
    expect(eventoServiceSpy.fijarHoraFin).toHaveBeenCalledWith(7, '2026-11-20T23:00:00.000Z');
  });
});
