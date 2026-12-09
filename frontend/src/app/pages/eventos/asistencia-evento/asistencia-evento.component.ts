import { ChangeDetectionStrategy, ChangeDetectorRef, Component, OnDestroy, ViewChild } from '@angular/core';
import { OverlayContainer } from '@angular/cdk/overlay';
import { MatDialog } from '@angular/material/dialog';
import { EMPTY, forkJoin, Observable, Subject } from 'rxjs';
import { catchError, finalize, switchMap, takeUntil } from 'rxjs/operators';
import {
  AsistenciaEvento,
  EventoInstitucional,
  ImportarLectorAplicarResponse,
  ReportarAsistenciaResponse,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../services/notification.service';
import { ResumenCierreDialogComponent, ResumenCierreDialogData } from '../dialogs/resumen-cierre-dialog/resumen-cierre-dialog.component';
import { EventoDetalleComponent } from '../evento-detalle/evento-detalle.component';
import {
  HoraFinDialogComponent,
  HoraFinDialogData,
} from '../dialogs/hora-fin-dialog/hora-fin-dialog.component';
import { HasPendingAttendanceChanges } from '../guards/pending-attendance-changes.guard';
import {
  ConfirmDialogComponent,
  ConfirmDialogConfirmResult,
  ConfirmDialogData,
} from '../shared/confirm-dialog/confirm-dialog.component';
import { notifyEventEmailOutcome } from '../shared/email-notification-feedback.util';

const EVENTOS_OVERLAY_CLASS = 'aveit-eventos-overlay';

@Component({
  selector: 'app-asistencia-evento',
  templateUrl: './asistencia-evento.component.html',
  styleUrls: ['./asistencia-evento.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AsistenciaEventoComponent implements OnDestroy, HasPendingAttendanceChanges {
  @ViewChild(EventoDetalleComponent) private detalleComponent?: EventoDetalleComponent;

  vistaActiva: 'listado' | 'wizard' | 'detalle' | 'importar-lector' = 'listado';
  refreshCounter = 0;

  eventoSeleccionado: EventoInstitucional | null = null;
  asistenciasSeleccionadas: AsistenciaEvento[] = [];
  cargandoDetalle = false;

  private readonly cargarDetalle$ = new Subject<EventoInstitucional | null>();
  private readonly notificandoIds = new Set<number | string>();
  private readonly destroy$ = new Subject<void>();
  private readonly activeTimers = new Set<number>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly dialog: MatDialog,
    private readonly cdr: ChangeDetectorRef,
    private readonly overlayContainer: OverlayContainer
  ) {
    // N3: los desplegables se abren fuera del componente (overlay); esta clase acota su modo oscuro al módulo.
    this.overlayContainer.getContainerElement().classList.add(EVENTOS_OVERLAY_CLASS);
    this.cargarDetalle$
      .pipe(
        switchMap((ev) => {
          if (!ev) {
            this.cargandoDetalle = false;
            this.cdr.markForCheck();
            return EMPTY;
          }
          return forkJoin({
            detalle: this.eventoService.getEventoById(ev.id),
            asistencias: this.eventoService.getAsistencias(ev.id),
          }).pipe(
            catchError((err) => {
              this.cargandoDetalle = false;
              this.notifications.error(httpErrorMessage(err, 'No se pudo cargar el detalle del evento.'));
              this.cdr.markForCheck();
              return EMPTY;
            })
          );
        }),
        takeUntil(this.destroy$)
      )
      .subscribe(({ detalle, asistencias }) => {
        this.eventoSeleccionado = detalle;
        this.asistenciasSeleccionadas = asistencias || [];
        this.cargandoDetalle = false;
        this.cdr.markForCheck();
      });

    this.eventoService.volverAlListadoSolicitud$
      ?.pipe(takeUntil(this.destroy$))
      .subscribe(() => {
        if (this.vistaActiva === 'detalle' && this.detalleComponent) {
          this.detalleComponent.onVolverClick();
        } else if (this.vistaActiva !== 'listado') {
          this.volverAlListado(false);
        }
      });
  }

  ngOnDestroy(): void {
    this.overlayContainer.getContainerElement().classList.remove(EVENTOS_OVERLAY_CLASS);
    this.activeTimers.forEach((id) => window.clearTimeout(id));
    this.activeTimers.clear();
    this.destroy$.next();
    this.destroy$.complete();
  }

  protected scheduleTimer(fn: () => void, ms: number): number {
    const id = window.setTimeout(() => {
      this.activeTimers.delete(id);
      fn();
    }, ms);
    this.activeTimers.add(id);
    return id;
  }

  abrirWizard(): void {
    this.cargarDetalle$.next(null);
    this.eventoSeleccionado = null;
    this.vistaActiva = 'wizard';
    this.cdr.markForCheck();
  }

  volverAlListado(refrescar = false): void {
    this.cargarDetalle$.next(null);
    this.vistaActiva = 'listado';
    this.eventoSeleccionado = null;
    this.asistenciasSeleccionadas = [];
    if (refrescar) {
      this.refreshCounter++;
    }
    this.cdr.markForCheck();
  }

  canDeactivate(): boolean | Observable<boolean> {
    if (this.vistaActiva !== 'detalle' || !this.detalleComponent) {
      return true;
    }
    return this.detalleComponent.confirmarSalidaSiCorresponde();
  }

  onEventoGuardado(): void {
    this.volverAlListado(true);
  }

  onDetalleActualizado(eventoActualizado: EventoInstitucional): void {
    this.eventoSeleccionado = eventoActualizado;
    this.refreshCounter++;
    this.cdr.markForCheck();
  }

  onAsistenciasActualizadas(asistencias: AsistenciaEvento[]): void {
    this.asistenciasSeleccionadas = asistencias;
    this.cdr.markForCheck();
  }

  abrirImportarLector(): void {
    if (!this.eventoSeleccionado) {
      return;
    }
    this.vistaActiva = 'importar-lector';
    this.cdr.markForCheck();
  }

  volverADetalleDesdeLector(): void {
    if (!this.eventoSeleccionado) {
      this.volverAlListado(false);
      return;
    }
    this.vistaActiva = 'detalle';
    this.cdr.markForCheck();
  }

  onImportacionAplicada(_res: ImportarLectorAplicarResponse): void {
    if (!this.eventoSeleccionado) {
      this.volverAlListado(true);
      return;
    }
    this.refreshCounter++;
    this.abrirDetalle(this.eventoSeleccionado);
  }

  abrirResumenCierre(asistencias: AsistenciaEvento[]): void {
    if (!this.eventoSeleccionado) {
      return;
    }
    const data: ResumenCierreDialogData = {
      evento: this.eventoSeleccionado,
      asistencias,
    };
    const ref = this.dialog.open<
      ResumenCierreDialogComponent,
      ResumenCierreDialogData,
      ReportarAsistenciaResponse | null
    >(ResumenCierreDialogComponent, {
      data,
      width: '56rem',
      maxWidth: '95vw',
      panelClass: 'aveit-dialog-panel',
    });

    ref
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((res) => {
        if (!res) {
          return;
        }
        this.refreshCounter++;
        if (this.eventoSeleccionado) {
          this.abrirDetalle(this.eventoSeleccionado);
        }
      });
  }

  abrirDetalle(ev: EventoInstitucional): void {
    this.vistaActiva = 'detalle';
    this.eventoSeleccionado = ev;
    this.asistenciasSeleccionadas = ev.asistencias || [];
    this.cargandoDetalle = true;
    this.cdr.markForCheck();
    this.cargarDetalle$.next(ev);
  }

  confirmarNotificar(ev: EventoInstitucional): void {
    // F12: mientras se envía la notificación de un evento, otro clic no repite el pedido.
    if (this.notificandoIds.has(ev.id)) {
      return;
    }
    const total = ev.total_convocados ?? 0;
    const data: ConfirmDialogData = {
      titulo: 'Notificar convocatoria',
      mensaje: `¿Querés enviar la notificación formal de «${ev.titulo}» a ${total} convocado(s)?`,
      confirmLabel: 'Notificar',
      cancelLabel: 'Cancelar',
      confirmTone: 'primary',
    };

    const ref = this.dialog.open<ConfirmDialogComponent, ConfirmDialogData, ConfirmDialogConfirmResult>(
      ConfirmDialogComponent,
      { data, width: '28rem', panelClass: 'aveit-dialog-panel' }
    );

    ref
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((result) => {
        if (!result?.confirmed) {
          return;
        }
        this.notificandoIds.add(ev.id);
        this.eventoService
          .notificarEvento(ev.id)
          .pipe(
            finalize(() => this.notificandoIds.delete(ev.id)),
            takeUntil(this.destroy$)
          )
          .subscribe({
            next: (res) => {
              notifyEventEmailOutcome(
                this.notifications,
                res.notificacion_correo ?? res.evento?.notificacion_correo,
                res.detail || 'Evento notificado correctamente.',
                'El evento se registró como notificado, pero falló el envío de los correos de convocatoria.'
              );
              if (res.perdio_obligatoriedad) {
                this.notifications.warning(
                  'Al notificarse con menos de 2 días hábiles, el evento pasó a no obligatorio.'
                );
              }
              this.refreshCounter++;
              this.cdr.markForCheck();
            },
            error: (err) => {
              this.notifications.error(httpErrorMessage(err, 'No se pudo notificar el evento.'));
            },
          });
      });
  }

  confirmarAnular(ev: EventoInstitucional): void {
    const data: ConfirmDialogData = {
      titulo: 'Anular evento',
      mensaje: `¿Confirmás la anulación de «${ev.titulo}»? Si ya fue notificado se enviará aviso por correo.`,
      confirmLabel: 'Anular evento',
      cancelLabel: 'Volver',
      confirmTone: 'danger',
      requiereMotivo: true,
      motivoLabel: 'Motivo de anulación',
      motivoMinLength: 5,
    };

    const ref = this.dialog.open<ConfirmDialogComponent, ConfirmDialogData, ConfirmDialogConfirmResult>(
      ConfirmDialogComponent,
      { data, width: '30rem', panelClass: 'aveit-dialog-panel' }
    );

    ref
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((result) => {
        if (!result?.confirmed || !result.motivo) {
          return;
        }
        this.eventoService
          .anularEvento(ev.id, result.motivo)
          .pipe(takeUntil(this.destroy$))
          .subscribe({
            next: (res) => {
              notifyEventEmailOutcome(
                this.notifications,
                res.notificacion_correo ?? res.evento?.notificacion_correo,
                res.detail || 'Evento anulado correctamente.',
                'El evento se anuló, pero falló el envío de los correos de aviso.'
              );
              this.refreshCounter++;
              this.cdr.markForCheck();
            },
            error: (err) => {
              this.notifications.error(httpErrorMessage(err, 'No se pudo anular el evento.'));
            },
          });
      });
  }

  abrirModalHoraFin(ev: EventoInstitucional): void {
    const data: HoraFinDialogData = { evento: ev };
    const ref = this.dialog.open<HoraFinDialogComponent, HoraFinDialogData, boolean>(
      HoraFinDialogComponent,
      {
        data,
        width: '28rem',
        maxWidth: '95vw',
        panelClass: 'aveit-dialog-panel',
      }
    );

    ref
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((saved) => {
        if (saved) {
          this.refreshCounter++;
          this.cdr.markForCheck();
        }
      });
  }
}
