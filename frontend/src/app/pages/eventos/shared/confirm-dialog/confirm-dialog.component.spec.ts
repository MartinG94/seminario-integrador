import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ReactiveFormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { ConfirmDialogComponent, ConfirmDialogData } from './confirm-dialog.component';

describe('ConfirmDialogComponent', () => {
  let dialogRefSpy: jasmine.SpyObj<MatDialogRef<ConfirmDialogComponent>>;

  function setup(data: ConfirmDialogData): ComponentFixture<ConfirmDialogComponent> {
    dialogRefSpy = jasmine.createSpyObj('MatDialogRef', ['close']);
    TestBed.configureTestingModule({
      imports: [
        ReactiveFormsModule,
        MatDialogModule,
        MatFormFieldModule,
        MatInputModule,
        NoopAnimationsModule,
      ],
      declarations: [ConfirmDialogComponent],
      providers: [
        { provide: MatDialogRef, useValue: dialogRefSpy },
        { provide: MAT_DIALOG_DATA, useValue: data },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(ConfirmDialogComponent);
    fixture.detectChanges();
    return fixture;
  }

  it('valida motivo mínimo de 5 caracteres al requerir motivo y cierra solo su MatDialogRef', () => {
    const fixture = setup({
      titulo: 'Anular evento',
      mensaje: 'Indicá el motivo de anulación.',
      requiereMotivo: true,
      motivoMinLength: 5,
      confirmTone: 'danger',
    });
    const comp = fixture.componentInstance;
    const matDialog = TestBed.inject(MatDialog);
    const closeAllSpy = spyOn(matDialog, 'closeAll');

    comp.motivoControl.setValue('abc');
    comp.confirmar();
    expect(dialogRefSpy.close).not.toHaveBeenCalled();

    comp.motivoControl.setValue('  Suspensión por lluvia intensa  ');
    fixture.detectChanges();
    comp.confirmar();
    expect(dialogRefSpy.close).toHaveBeenCalledWith({
      confirmed: true,
      motivo: 'Suspensión por lluvia intensa',
    });
    expect(closeAllSpy).not.toHaveBeenCalled();
  });

  it('soporta modo three-way con Quedarme, Salir sin guardar y Guardar y salir', () => {
    const fixture = setup({
      titulo: 'Cambios sin guardar',
      mensaje: 'Tenés cambios pendientes.',
      modo: 'three-way',
    });
    const root: HTMLElement = fixture.nativeElement;
    expect(root.textContent).toContain('Quedarme');
    expect(root.textContent).toContain('Salir sin guardar');
    expect(root.textContent).toContain('Guardar y salir');

    fixture.componentInstance.elegir('discard');
    expect(dialogRefSpy.close).toHaveBeenCalledWith('discard');
  });
});
