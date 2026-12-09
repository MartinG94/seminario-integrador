import { ChangeDetectionStrategy, ChangeDetectorRef, Component, Inject, OnDestroy } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';
import { EventoInstitucional } from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../../services/notification.service';
import { sugerirHoraFin } from '../../shared/hora-fin.util';
import { instanteDesdeArt, partesInputArt } from '../../../../utils/hora-institucional.util';

export interface HoraFinDialogData {
  evento: EventoInstitucional;
}

@Component({
  selector: 'app-hora-fin-dialog',
  template: `
    <h2 mat-dialog-title class="aveit-horafin-title">Cargar hora real de fin</h2>
    <mat-dialog-content class="aveit-horafin-body">
      <p class="aveit-horafin-evento">{{ data.evento.titulo }}</p>
      <div class="aveit-horafin-inputs">
        <mat-form-field appearance="outline">
          <mat-label>Fecha de finalización</mat-label>
          <input type="date" matInput name="dialogHoraFinFecha" [(ngModel)]="horaFinFecha" />
        </mat-form-field>
        <mat-form-field appearance="outline">
          <mat-label>Hora real de fin</mat-label>
          <input type="time" matInput name="dialogHoraFinHora" [(ngModel)]="horaFinHora" />
        </mat-form-field>
      </div>
      <p *ngIf="errorHoraFin" class="aveit-horafin-error" role="alert">{{ errorHoraFin }}</p>
    </mat-dialog-content>
    <mat-dialog-actions align="end" class="aveit-horafin-actions">
      <button type="button" mat-button (click)="cancelar()" [disabled]="guardando">
        Cancelar
      </button>
      <button
        type="button"
        mat-raised-button
        class="btn btn-primary btn-guardar-horafin"
        (click)="guardar()"
        [disabled]="guardando"
      >
        {{ guardando ? 'Guardando…' : 'Guardar hora de fin' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: [`
    .aveit-horafin-title {
      color: var(--color-text-primary);
      margin-bottom: 0.25rem;
    }
    .aveit-horafin-body {
      max-height: 65vh;
      overflow-y: auto;
      color: var(--color-text-primary);
    }
    .aveit-horafin-evento {
      color: var(--color-text-secondary);
      margin: 0 0 1rem;
    }
    .aveit-horafin-inputs {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 0.75rem;
    }
    .aveit-horafin-error {
      color: var(--color-danger);
      font-size: 0.88rem;
      margin: 0.25rem 0 0;
    }
    .aveit-horafin-actions {
      gap: 0.5rem;
    }
    @media (max-width: 600px) {
      .aveit-horafin-inputs {
        grid-template-columns: 1fr;
      }
    }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class HoraFinDialogComponent implements OnDestroy {
  horaFinFecha = '';
  horaFinHora = '';
  guardando = false;
  errorHoraFin = '';

  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly dialogRef: MatDialogRef<HoraFinDialogComponent, boolean>,
    @Inject(MAT_DIALOG_DATA) public readonly data: HoraFinDialogData,
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly cdr: ChangeDetectorRef
  ) {
    const sugerida = sugerirHoraFin(new Date(data.evento.fecha_programada), new Date());
    const partes = partesInputArt(sugerida);
    this.horaFinFecha = partes.fecha;
    this.horaFinHora = partes.hora;
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cancelar(): void {
    this.dialogRef.close(false);
  }

  guardar(): void {
    if (this.guardando) {
      return;
    }
    this.errorHoraFin = '';
    if (!this.horaFinFecha || !this.horaFinHora) {
      this.errorHoraFin = 'Indicá la fecha y hora real de finalización.';
      this.cdr.markForCheck();
      return;
    }

    const fin = instanteDesdeArt(this.horaFinFecha, this.horaFinHora);
    const inicio = new Date(this.data.evento.fecha_programada);
    const ahora = new Date();

    if (!fin || fin <= inicio) {
      this.errorHoraFin = 'La hora de fin debe ser posterior al inicio del evento.';
      this.cdr.markForCheck();
      return;
    }
    if (fin > ahora) {
      this.errorHoraFin = 'La hora de fin no puede ser futura respecto al momento actual.';
      this.cdr.markForCheck();
      return;
    }

    this.guardando = true;
    // F2: mientras se guarda, Escape y el fondo no deben cerrar el diálogo.
    const disableCloseAnterior = this.dialogRef.disableClose ?? false;
    this.dialogRef.disableClose = true;
    this.cdr.markForCheck();
    this.eventoService
      .fijarHoraFin(this.data.evento.id, fin.toISOString())
      .pipe(
        finalize(() => {
          this.guardando = false;
          this.dialogRef.disableClose = disableCloseAnterior;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          this.notifications.success(res.detail || 'Hora real de fin registrada.');
          this.dialogRef.close(true);
        },
        error: (err) => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la hora de fin.'));
        },
      });
  }

}
