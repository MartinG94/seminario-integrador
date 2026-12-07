import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  OnDestroy,
  OnInit,
  Output,
} from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';
import { MiConvocatoriaDTO } from '../../models/evento.model';
import { EventoService } from '../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../services/notification.service';
import {
  ConvocatoriaDetalleDialogComponent,
  ConvocatoriaDetalleDialogData,
} from './convocatoria-detalle-dialog.component';
import { fechaArt, horaArt } from '../../utils/hora-institucional.util';
import { ExpedienteAResaltar } from '../../mis-expedientes/mis-expedientes.component';

@Component({
  selector: 'app-mis-convocatorias',
  templateUrl: './mis-convocatorias.component.html',
  styleUrls: ['./mis-convocatorias.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MisConvocatoriasComponent implements OnInit, OnDestroy {
  @Output() verExpediente = new EventEmitter<ExpedienteAResaltar>();

  convocatorias: MiConvocatoriaDTO[] = [];
  cargando = false;
  errorCarga = '';

  readonly trackByConvocatoria = (_index: number, item: MiConvocatoriaDTO): number => item.id;

  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly dialog: MatDialog,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.cargarConvocatorias();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cargarConvocatorias(): void {
    this.cargando = true;
    this.errorCarga = '';
    this.cdr.markForCheck();

    this.eventoService
      .getMisConvocatorias()
      .pipe(
        finalize(() => {
          this.cargando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (rows) => {
          this.convocatorias = rows || [];
          this.errorCarga = '';
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.convocatorias = [];
          this.errorCarga = httpErrorMessage(err, 'No se pudieron cargar tus convocatorias.');
          this.notifications.error(this.errorCarga);
          this.cdr.markForCheck();
        },
      });
  }

  abrirDetalle(conv: MiConvocatoriaDTO): void {
    const data: ConvocatoriaDetalleDialogData = { convocatoria: conv };
    this.dialog.open<ConvocatoriaDetalleDialogComponent, ConvocatoriaDetalleDialogData, null>(
      ConvocatoriaDetalleDialogComponent,
      {
        data,
        width: '36rem',
        maxWidth: '95vw',
        panelClass: 'aveit-dialog-panel',
        // N11: el diálogo es de solo lectura; el foco va al diálogo (anuncia el título) y no pinta «Cerrar».
        autoFocus: 'dialog',
      }
    );
  }

  irAExpediente(conv: MiConvocatoriaDTO): void {
    if (conv.expediente_generado_id == null) {
      return;
    }
    this.verExpediente.emit({ id: conv.expediente_generado_id, numero: conv.expediente_generado_numero ?? null });
  }

  formatearFecha(iso: string | null | undefined): string {
    return fechaArt(iso);
  }

  formatearHora(iso: string | null | undefined): string {
    return horaArt(iso);
  }

  formatearLugar(conv: MiConvocatoriaDTO): string {
    const lugar = (conv.lugar || '').trim();
    const ubicacion = (conv.ubicacion || '').trim();
    if (conv.modalidad === 'PRESENCIAL_EXTERNA' && lugar && ubicacion && lugar !== ubicacion) {
      return `${lugar} · ${ubicacion}`;
    }
    return ubicacion || lugar || 'Sin especificar';
  }
}
