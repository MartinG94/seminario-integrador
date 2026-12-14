import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  Input,
  OnDestroy,
  Output,
  ViewChild,
} from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { Observable, of, Subject } from 'rxjs';
import { finalize, take, takeUntil } from 'rxjs/operators';
import {
  ACTIVIDAD_SUBTIPOS_RI,
  AsistenciaEvento,
  EventoInstitucional,
  REUNION_SUBTIPOS_RI,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../services/notification.service';
import { EventoPlanillaComponent } from '../evento-planilla/evento-planilla.component';
import { notifyEventEmailOutcome } from '../shared/email-notification-feedback.util';
import { sugerirHoraFin } from '../shared/hora-fin.util';
import {
  ConfirmDialogComponent,
  ConfirmDialogConfirmResult,
  ConfirmDialogData,
} from '../shared/confirm-dialog/confirm-dialog.component';
import { fechaHoraArt, instanteDesdeArt, partesInputArt } from '../../../utils/hora-institucional.util';

@Component({
  selector: 'app-evento-detalle',
  templateUrl: './evento-detalle.component.html',
  styleUrls: ['./evento-detalle.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventoDetalleComponent implements OnDestroy {
  @Input() set evento(value: EventoInstitucional) {
    this._evento = value;
    this.sincronizarHoraFinInputs(value);
    this.cdr.markForCheck();
  }
  get evento(): EventoInstitucional {
    return this._evento;
  }

  @Input() asistencias: AsistenciaEvento[] = [];
  @Input() cargando = false;

  @Output() volver = new EventEmitter<void>();
  @Output() eventoActualizado = new EventEmitter<EventoInstitucional>();
  @Output() asistenciasActualizadas = new EventEmitter<AsistenciaEvento[]>();
  @Output() abrirImportarLector = new EventEmitter<void>();
  @Output() abrirResumenCierre = new EventEmitter<AsistenciaEvento[]>();

  @ViewChild(EventoPlanillaComponent) private planillaComponent?: EventoPlanillaComponent;

  horaFinFecha = '';
  horaFinHora = '';
  guardandoHoraFin = false;
  errorHoraFin = '';
  quitandoSocioId: number | null = null;
  ejecutandoAccion = false;

  readonly trackBySocio = (_index: number, item: AsistenciaEvento): number => item.socio_id;

  private _evento!: EventoInstitucional;
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly dialog: MatDialog,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  get esBorrador(): boolean {
    return this.evento?.estado === 'CREADO';
  }

  get puedeAnular(): boolean {
    return this.evento?.estado === 'CREADO' || this.evento?.estado === 'NOTIFICADO';
  }

  get puedeEditarHoraFin(): boolean {
    // N7: un borrador (Creado) nunca se convocó; el backend rechaza su hora de fin.
    const estado = this.evento?.estado;
    if (!estado || estado === 'CREADO' || estado === 'FINALIZADO' || estado === 'ANULADO') {
      return false;
    }
    const inicio = new Date(this.evento.fecha_programada);
    return !Number.isNaN(inicio.getTime()) && inicio <= new Date();
  }

  get muestraPlanilla(): boolean {
    return !!this.evento && this.evento.estado !== 'ANULADO';
  }

  /** R5: `fecha_fin` es la hora prevista hasta que el evento ocurre; después, la real (RF-41 a RF-43). */
  get rotuloFin(): string {
    const sinOcurrir = ['CREADO', 'NOTIFICADO', 'ANULADO', 'CANCELADA'];
    return this.evento && sinOcurrir.includes(this.evento.estado) ? 'Fin previsto:' : 'Fin real:';
  }

  /** R19: mismo rótulo que el diálogo de Mis convocatorias (V6). */
  get tituloDescripcion(): string {
    return this.evento?.categoria === 'REUNION' ? 'Orden del día' : 'Descripción';
  }

  get etiquetaCategoria(): string {
    if (this.evento?.categoria_display?.trim()) {
      return this.evento.categoria_display;
    }
    if (this.evento?.categoria === 'REUNION') {
      return 'Reunión';
    }
    if (this.evento?.categoria === 'ACTIVIDAD') {
      return 'Actividad';
    }
    return 'Evento';
  }

  get etiquetaTipo(): string {
    if (this.evento?.tipo_display?.trim()) {
      return this.evento.tipo_display;
    }
    const found = [...REUNION_SUBTIPOS_RI, ...ACTIVIDAD_SUBTIPOS_RI].find(
      (item) => item.value === this.evento?.tipo
    );
    return found?.label || 'Sin clasificar';
  }

  get etiquetaModalidad(): string {
    if (this.evento?.modalidad_display?.trim()) {
      return this.evento.modalidad_display;
    }
    const labels: Record<string, string> = {
      PRESENCIAL_SEDE: 'Presencial en sede',
      PRESENCIAL_EXTERNA: 'Presencial externa',
      VIRTUAL: 'Virtual (enlace)',
    };
    return (this.evento?.modalidad && labels[this.evento.modalidad]) || 'Sin especificar';
  }

  get lugarFormateado(): string {
    const lugar = (this.evento?.lugar || '').trim();
    const ubicacion = (this.evento?.ubicacion || '').trim();
    if (this.evento?.modalidad === 'PRESENCIAL_EXTERNA' && lugar && ubicacion && lugar !== ubicacion) {
      return `${lugar} · ${ubicacion}`;
    }
    return ubicacion || lugar || 'Sin especificar';
  }

  get etiquetaModoConvocatoria(): string {
    if (this.evento?.modo_convocatoria_display?.trim()) {
      return this.evento.modo_convocatoria_display;
    }
    const labels: Record<string, string> = {
      GRUPO: 'Por grupo',
      SUBCOMISION: 'Por subcomisión',
      ESTADO_SOCIAL: 'Automática institucional',
      PERSONALIZADA: 'Personalizada',
    };
    return (
      (this.evento?.modo_convocatoria && labels[this.evento.modo_convocatoria]) ||
      'Sin especificar'
    );
  }

  onVolverClick(): void {
    this.confirmarSalidaSiCorresponde()
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe((puedeSalir) => {
        if (puedeSalir) {
          this.volver.emit();
        }
      });
  }

  onImportarLector(): void {
    this.confirmarSalidaSiCorresponde()
      .pipe(take(1), takeUntil(this.destroy$))
      .subscribe((puedeSalir) => {
        if (puedeSalir) {
          this.abrirImportarLector.emit();
        }
      });
  }

  confirmarSalidaSiCorresponde(): Observable<boolean> {
    if (!this.planillaComponent || this.planillaComponent.cambiosSinGuardar === 0) {
      return of(true);
    }
    return this.planillaComponent.confirmarSalida();
  }

  notificarEvento(): void {
    if (!this.esBorrador || this.ejecutandoAccion) {
      return;
    }
    const total = this.asistencias.length || this.evento.total_convocados || 0;
    const data: ConfirmDialogData = {
      titulo: 'Notificar convocatoria',
      mensaje: `¿Confirmás el envío de la convocatoria de «${this.evento.titulo}» a ${total} socio(s)?`,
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
        this.ejecutandoAccion = true;
        this.cdr.markForCheck();
        this.eventoService
          .notificarEvento(this.evento.id)
          .pipe(
            finalize(() => {
              this.ejecutandoAccion = false;
              this.cdr.markForCheck();
            }),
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
                  'Al notificarse con menos de 2 días hábiles de anticipación, el evento pasó a no obligatorio.'
                );
              }
              this.eventoActualizado.emit(res.evento);
            },
            error: (err) => {
              this.notifications.error(httpErrorMessage(err, 'No se pudo notificar el evento.'));
            },
          });
      });
  }

  anularEvento(): void {
    if (!this.puedeAnular || this.ejecutandoAccion) {
      return;
    }
    const data: ConfirmDialogData = {
      titulo: 'Anular evento',
      mensaje: `¿Confirmás la anulación de «${this.evento.titulo}»? Esta acción es irreversible.`,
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
        this.ejecutandoAccion = true;
        this.cdr.markForCheck();
        this.eventoService
          .anularEvento(this.evento.id, result.motivo)
          .pipe(
            finalize(() => {
              this.ejecutandoAccion = false;
              this.cdr.markForCheck();
            }),
            takeUntil(this.destroy$)
          )
          .subscribe({
            next: (res) => {
              notifyEventEmailOutcome(
                this.notifications,
                res.notificacion_correo ?? res.evento?.notificacion_correo,
                res.detail || 'Evento anulado correctamente.',
                'El evento se anuló, pero falló el envío de los correos de aviso.'
              );
              this.eventoActualizado.emit(res.evento);
            },
            error: (err) => {
              this.notifications.error(httpErrorMessage(err, 'No se pudo anular el evento.'));
            },
          });
      });
  }

  quitarConvocado(item: AsistenciaEvento): void {
    if (!this.esBorrador || this.quitandoSocioId !== null) {
      return;
    }
    if (this.asistencias.length <= 1) {
      this.notifications.warning('El evento debe mantener al menos un socio convocado.');
      return;
    }

    const data: ConfirmDialogData = {
      titulo: 'Quitar convocado',
      mensaje: `¿Querés quitar a ${item.socio_nombre || 'este socio'} de la nómina de convocados?`,
      confirmLabel: 'Quitar',
      cancelLabel: 'Cancelar',
      confirmTone: 'danger',
    };
    this.dialog
      .open<ConfirmDialogComponent, ConfirmDialogData, ConfirmDialogConfirmResult>(ConfirmDialogComponent, {
        data,
        width: '28rem',
        panelClass: 'aveit-dialog-panel',
      })
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((result) => {
        // N5: quitar es inmediato y sin deshacer, así que se confirma como notificar o anular.
        if (result?.confirmed) {
          this.ejecutarQuitarConvocado(item);
        }
      });
  }

  private ejecutarQuitarConvocado(item: AsistenciaEvento): void {
    this.quitandoSocioId = item.socio_id;
    this.cdr.markForCheck();
    this.eventoService
      .actualizarConvocados(this.evento.id, [item.socio_id])
      .pipe(
        finalize(() => {
          this.quitandoSocioId = null;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          const restantes = this.asistencias.filter((a) => a.socio_id !== item.socio_id);
          this.asistencias = restantes;
          this.asistenciasActualizadas.emit(restantes);
          this.evento = {
            ...this.evento,
            total_convocados: res.total ?? restantes.length,
            // N6: el contador de «Sin registro» acompaña a la nómina, como al volver a cargar el detalle.
            total_sin_registro: restantes.filter((a) => a.estado_asistencia === 'SIN_REGISTRO').length,
          };
          this.eventoActualizado.emit(this.evento);
          this.notifications.success('Convocado quitado de la nómina.');
        },
        error: (err) => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo quitar al socio convocado.'));
        },
      });
  }

  guardarHoraFin(): void {
    if (!this.puedeEditarHoraFin || this.guardandoHoraFin) {
      return;
    }
    this.errorHoraFin = '';
    if (!this.horaFinFecha || !this.horaFinHora) {
      this.errorHoraFin = 'Indicá la fecha y hora real de finalización.';
      this.cdr.markForCheck();
      return;
    }

    const fin = instanteDesdeArt(this.horaFinFecha, this.horaFinHora);
    const inicio = new Date(this.evento.fecha_programada);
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

    this.guardandoHoraFin = true;
    this.cdr.markForCheck();
    this.eventoService
      .fijarHoraFin(this.evento.id, fin.toISOString())
      .pipe(
        finalize(() => {
          this.guardandoHoraFin = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          this.notifications.success(res.detail || 'Hora real de fin registrada.');
          this.evento = res.evento;
          this.eventoActualizado.emit(res.evento);
        },
        error: (err) => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo registrar la hora de fin.'));
        },
      });
  }

  onPlanillaGuardada(actualizadas: AsistenciaEvento[]): void {
    this.asistencias = actualizadas;
    this.asistenciasActualizadas.emit(actualizadas);
    if (this.evento?.id) {
      this.eventoService
        .getEventoById(this.evento.id)
        .pipe(takeUntil(this.destroy$))
        .subscribe({
          next: (detalle) => {
            this.evento = detalle;
            this.eventoActualizado.emit(detalle);
            this.cdr.markForCheck();
          },
          error: () => {
            this.cdr.markForCheck();
          },
        });
    }
    this.cdr.markForCheck();
  }

  formatearFechaHora(iso?: string | null): string {
    return fechaHoraArt(iso, 'Sin definir');
  }

  private sincronizarHoraFinInputs(evento: EventoInstitucional): void {
    if (!evento) {
      return;
    }
    const fin = evento.fecha_fin ? new Date(evento.fecha_fin) : null;
    const base =
      fin && !Number.isNaN(fin.getTime())
        ? fin
        : sugerirHoraFin(new Date(evento.fecha_programada), new Date());
    const partes = partesInputArt(base);
    this.horaFinFecha = partes.fecha;
    this.horaFinHora = partes.hora;
    this.errorHoraFin = '';
  }
}
