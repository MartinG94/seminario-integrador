import { ChangeDetectionStrategy, Component, Inject } from '@angular/core';
import { FormControl, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';

export type ConfirmDialogThreeWayResult = 'stay' | 'discard' | 'save-and-exit';

export interface ConfirmDialogConfirmResult {
  confirmed: boolean;
  motivo?: string;
}

export interface ConfirmDialogData {
  titulo: string;
  mensaje: string;
  modo?: 'confirm' | 'three-way';
  confirmLabel?: string;
  cancelLabel?: string;
  confirmTone?: 'primary' | 'danger' | 'warning';
  requiereMotivo?: boolean;
  motivoLabel?: string;
  motivoPlaceholder?: string;
  motivoMinLength?: number;
  threeWayLabels?: {
    stay: string;
    discard: string;
    saveAndExit: string;
  };
}

@Component({
  selector: 'app-confirm-dialog',
  template: `
    <h2 mat-dialog-title class="aveit-confirm-title">{{ data.titulo }}</h2>
    <mat-dialog-content class="aveit-confirm-body">
      <p class="aveit-confirm-message">{{ data.mensaje }}</p>

      <mat-form-field *ngIf="data.requiereMotivo" appearance="outline" class="aveit-confirm-field">
        <mat-label>{{ data.motivoLabel || 'Motivo' }}</mat-label>
        <textarea
          matInput
          rows="3"
          [formControl]="motivoControl"
          [placeholder]="data.motivoPlaceholder || 'Describí el motivo (mínimo ' + minLength + ' caracteres)...'"
        ></textarea>
        <mat-error *ngIf="motivoControl.hasError('required') || motivoControl.hasError('minLengthTrimmed')">
          Ingresá un motivo de al menos {{ minLength }} caracteres.
        </mat-error>
      </mat-form-field>
    </mat-dialog-content>

    <mat-dialog-actions align="end" class="aveit-confirm-actions">
      <ng-container *ngIf="data.modo === 'three-way'; else confirmActions">
        <button type="button" mat-button (click)="elegir('stay')">
          {{ data.threeWayLabels?.stay || 'Quedarme' }}
        </button>
        <button type="button" mat-stroked-button color="warn" (click)="elegir('discard')">
          {{ data.threeWayLabels?.discard || 'Salir sin guardar' }}
        </button>
        <button type="button" mat-raised-button class="btn btn-primary" (click)="elegir('save-and-exit')">
          {{ data.threeWayLabels?.saveAndExit || 'Guardar y salir' }}
        </button>
      </ng-container>

      <ng-template #confirmActions>
        <button type="button" mat-button (click)="cancelar()">
          {{ data.cancelLabel || 'Cancelar' }}
        </button>
        <button
          type="button"
          mat-raised-button
          [ngClass]="confirmBtnClass"
          [disabled]="data.requiereMotivo && !motivoValido"
          (click)="confirmar()"
        >
          {{ data.confirmLabel || 'Confirmar' }}
        </button>
      </ng-template>
    </mat-dialog-actions>
  `,
  styles: [`
    .aveit-confirm-title {
      color: var(--color-text-primary);
      margin-bottom: 0.25rem;
    }
    .aveit-confirm-message {
      color: var(--color-text-secondary);
      margin: 0 0 0.75rem;
      line-height: 1.5;
    }
    .aveit-confirm-field {
      width: 100%;
    }
    .aveit-confirm-actions {
      gap: 0.5rem;
      flex-wrap: wrap;
    }
    .btn-danger-tone {
      background-color: var(--color-danger);
      color: var(--color-on-danger);
    }
    .btn-warning-tone {
      background-color: var(--color-warning);
      color: var(--color-on-primary);
    }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConfirmDialogComponent {
  readonly minLength: number;
  readonly motivoControl: FormControl<string>;

  constructor(
    private readonly dialogRef: MatDialogRef<
      ConfirmDialogComponent,
      ConfirmDialogConfirmResult | ConfirmDialogThreeWayResult
    >,
    @Inject(MAT_DIALOG_DATA) public readonly data: ConfirmDialogData
  ) {
    this.minLength = data.motivoMinLength ?? 5;
    this.motivoControl = new FormControl('', {
      nonNullable: true,
      validators: data.requiereMotivo
        ? [
            Validators.required,
            (control) => {
              const trimmed = String(control.value || '').trim();
              return trimmed.length >= this.minLength ? null : { minLengthTrimmed: true };
            },
          ]
        : [],
    });
  }

  get motivoValido(): boolean {
    return this.motivoControl.value.trim().length >= this.minLength;
  }

  get confirmBtnClass(): string {
    if (this.data.confirmTone === 'danger') {
      return 'btn-danger-tone';
    }
    if (this.data.confirmTone === 'warning') {
      return 'btn-warning-tone';
    }
    return 'btn btn-primary';
  }

  cancelar(): void {
    this.dialogRef.close({ confirmed: false });
  }

  confirmar(): void {
    if (this.data.requiereMotivo) {
      this.motivoControl.markAsTouched();
      if (!this.motivoValido) {
        return;
      }
      this.dialogRef.close({
        confirmed: true,
        motivo: this.motivoControl.value.trim(),
      });
      return;
    }
    this.dialogRef.close({ confirmed: true });
  }

  elegir(choice: ConfirmDialogThreeWayResult): void {
    this.dialogRef.close(choice);
  }
}
