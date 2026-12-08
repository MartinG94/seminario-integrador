import { ChangeDetectionStrategy, ChangeDetectorRef, Component, Inject, OnDestroy, OnInit, Optional } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { Subject } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';
import {
  ACTIVIDAD_SUBTIPOS_RI,
  AsistenciaEvento,
  EstadoAsistenciaEvento,
  EventoInstitucional,
  REUNION_SUBTIPOS_RI,
  ReportarAsistenciaItemPayload,
  ReportarAsistenciaResponse,
} from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../../services/notification.service';
import { fechaArt, horaArt, mismoDiaArt } from '../../../../utils/hora-institucional.util';

export interface ActuacionPrevista {
  socioId: number;
  socioNombre: string;
  socioNumeroSocio: number | null;
  estadoAsistencia: EstadoAsistenciaEvento;
  estadoDisplay: string;
  tipoActuacion: 'EXPEDIENTE' | 'LLAMADO_ATENCION' | 'NINGUNA';
  actuacionLabel: string;
  puntos: number | null;
  puntosLabel: string;
  motivo: string;
  motivoReservado: boolean;
}

export interface ResumenCierreDialogData {
  evento: EventoInstitucional;
  asistencias: AsistenciaEvento[];
}

@Component({
  selector: 'app-resumen-cierre-dialog',
  templateUrl: './resumen-cierre-dialog.component.html',
  styleUrls: ['./resumen-cierre-dialog.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ResumenCierreDialogComponent implements OnInit, OnDestroy {
  actuacionesPrevistas: ActuacionPrevista[] = [];
  totalConformes = 0;
  totalExpedientes = 0;
  totalLlamadosAtencion = 0;
  sinRegistroCount = 0;
  sinMotivoCount = 0;
  faltaHoraFin = false;
  horaFinFutura = false;
  horaFinHabilitadaMensaje = '';
  cerrando = false;

  readonly trackBySocio = (_index: number, item: ActuacionPrevista): number => item.socioId;

  private readonly destroy$ = new Subject<void>();

  constructor(
    @Optional() public readonly dialogRef: MatDialogRef<ResumenCierreDialogComponent, ReportarAsistenciaResponse | null>,
    @Optional() @Inject(MAT_DIALOG_DATA) public data: ResumenCierreDialogData,
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.recalcular();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  get eventoGeneraActuaciones(): boolean {
    const evento = this.data?.evento;
    return evento?.es_obligatoria !== false && evento?.es_sancionable !== false;
  }

  get motivoSinActuaciones(): string {
    const motivo = this.data?.evento?.motivo_no_sancionable?.trim();
    if (motivo) {
      return motivo;
    }
    if (this.data?.evento?.es_obligatoria === false) {
      return 'El evento figura como no obligatorio.';
    }
    return 'El evento cerrará sin generar actuaciones disciplinarias.';
  }

  get etiquetaTipoEvento(): string {
    const ev = this.data?.evento;
    if (ev?.tipo_display?.trim()) {
      return ev.tipo_display;
    }
    const found = [...REUNION_SUBTIPOS_RI, ...ACTIVIDAD_SUBTIPOS_RI].find(
      (item) => item.value === ev?.tipo
    );
    return found?.label || 'Evento institucional';
  }

  /** Bloqueos reales del cierre; no incluye el pedido en curso (F3). */
  get hayBloqueos(): boolean {
    return (
      this.faltaHoraFin ||
      this.horaFinFutura ||
      this.sinRegistroCount > 0 ||
      this.sinMotivoCount > 0
    );
  }

  get puedeConfirmar(): boolean {
    return !this.hayBloqueos && !this.cerrando;
  }

  recalcular(): void {
    const evento = this.data?.evento;
    const asistencias = this.data?.asistencias || [];
    if (!evento) {
      return;
    }

    const finIso = evento.fecha_fin;
    const finDate = finIso ? new Date(finIso) : null;
    const ahora = new Date();
    this.faltaHoraFin = !finDate || Number.isNaN(finDate.getTime());
    this.horaFinFutura = !!finDate && !Number.isNaN(finDate.getTime()) && finDate > ahora;
    this.horaFinHabilitadaMensaje =
      this.horaFinFutura && finDate ? this.construirMensajeHoraFinFutura(finDate, ahora) : '';

    this.totalConformes = 0;
    this.totalExpedientes = 0;
    this.totalLlamadosAtencion = 0;
    this.sinRegistroCount = 0;
    this.sinMotivoCount = 0;

    this.actuacionesPrevistas = asistencias.map((a) => {
      const estado = a.estado_asistencia;
      const tieneMotivo = !!a.motivo?.trim() || a.motivo_reservado === true;
      if (estado === 'SIN_REGISTRO') {
        this.sinRegistroCount++;
      }
      if (!tieneMotivo) {
        this.sinMotivoCount++;
      }

      const detalle = this.resolverActuacion(evento, estado);
      if (detalle.tipoActuacion === 'EXPEDIENTE') {
        this.totalExpedientes++;
      } else if (detalle.tipoActuacion === 'LLAMADO_ATENCION') {
        this.totalLlamadosAtencion++;
      } else {
        this.totalConformes++;
      }

      return {
        socioId: a.socio_id,
        socioNombre: a.socio_nombre || 'Socio sin nombre registrado',
        socioNumeroSocio: a.socio_numero_socio ?? null,
        estadoAsistencia: estado,
        estadoDisplay: a.estado_asistencia_display || this.formatearEstado(estado),
        tipoActuacion: detalle.tipoActuacion,
        actuacionLabel: detalle.label,
        puntos: detalle.puntos,
        puntosLabel: detalle.puntosLabel,
        motivo: a.motivo_reservado ? 'Reservado' : a.motivo || 'Sin motivo',
        motivoReservado: a.motivo_reservado === true,
      };
    });
    this.cdr.markForCheck();
  }

  cancelar(): void {
    this.dialogRef?.close(null);
  }

  confirmar(): void {
    if (!this.puedeConfirmar || !this.data?.evento) {
      return;
    }
    this.cerrando = true;
    // F2: mientras el servidor cierra el evento, Escape y el fondo no deben cerrar el diálogo.
    const disableCloseAnterior = this.dialogRef?.disableClose ?? false;
    if (this.dialogRef) {
      this.dialogRef.disableClose = true;
    }
    this.cdr.markForCheck();

    const payloadAsistencias: ReportarAsistenciaItemPayload[] = (this.data.asistencias || []).map((a) => ({
      socio_id: a.socio_id,
      estado_asistencia: a.estado_asistencia,
      motivo: (a.motivo_reservado ? '' : a.motivo || '').trim(),
    }));

    this.eventoService
      .registrarAsistenciasBulk(this.data.evento.id, {
        estrategia: 'MANUAL',
        metodo_captura: 'MANUAL',
        asistencias: payloadAsistencias,
        cerrar_evento: true,
      })
      .pipe(
        finalize(() => {
          this.cerrando = false;
          if (this.dialogRef) {
            this.dialogRef.disableClose = disableCloseAnterior;
          }
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          this.notifications.success(this.construirMensajeResultadoCierre(res));
          this.dialogRef?.close(res);
        },
        error: (err) => {
          this.notifications.error(
            httpErrorMessage(err, 'No se pudo cerrar la asistencia del evento.')
          );
        },
      });
  }

  private resolverActuacion(
    evento: EventoInstitucional,
    estado: EstadoAsistenciaEvento
  ): {
    tipoActuacion: 'EXPEDIENTE' | 'LLAMADO_ATENCION' | 'NINGUNA';
    label: string;
    puntos: number | null;
    puntosLabel: string;
  } {
    if (estado === 'SIN_REGISTRO') {
      return {
        tipoActuacion: 'NINGUNA',
        label: 'Pendiente de registro',
        puntos: null,
        puntosLabel: '0',
      };
    }
    if (estado === 'PRESENTE' || estado === 'JUSTIFICADO') {
      return {
        tipoActuacion: 'NINGUNA',
        label: estado === 'PRESENTE' ? 'Asistencia conforme' : 'Inasistencia justificada',
        puntos: null,
        puntosLabel: '0',
      };
    }
    if (!this.eventoGeneraActuaciones) {
      return {
        tipoActuacion: 'NINGUNA',
        label: 'Sin actuación',
        puntos: null,
        puntosLabel: '0',
      };
    }

    if (estado === 'TARDE_LEVE' || estado === 'TARDANZA_LEVE' || estado === 'RETIRO_ANTICIPADO_LEVE') {
      return {
        tipoActuacion: 'LLAMADO_ATENCION',
        label: 'Llamado de atención (cada tres, −1 punto)',
        puntos: 0,
        puntosLabel: '0',
      };
    }

    if (
      estado === 'TARDE_GRAVE' ||
      estado === 'TARDANZA_GRAVE' ||
      estado === 'RETIRO_ANTICIPADO' ||
      estado === 'RETIRO_ANTICIPADO_GRAVE'
    ) {
      return {
        tipoActuacion: 'EXPEDIENTE',
        label: 'Expediente por tardanza o retiro grave',
        puntos: -0.5,
        puntosLabel: this.formatearPuntos(-0.5),
      };
    }

    const puntos = this.calcularPuntosInasistencia(evento);
    return {
      tipoActuacion: 'EXPEDIENTE',
      label: 'Expediente por ausencia injustificada',
      puntos,
      puntosLabel: puntos === null ? 'Según configuración' : this.formatearPuntos(puntos),
    };
  }

  private calcularPuntosInasistencia(evento: EventoInstitucional): number | null {
    if (evento.puntos_sancion !== null && evento.puntos_sancion !== undefined && evento.puntos_sancion !== '') {
      const parsed = Number(evento.puntos_sancion);
      if (Number.isFinite(parsed) && parsed !== 0) {
        return -Math.abs(parsed);
      }
    }
    return null;
  }

  private formatearPuntos(puntos: number): string {
    const absText = String(Math.abs(puntos)).replace('.', ',');
    return `−${absText} pts`;
  }

  private construirMensajeHoraFinFutura(finDate: Date, ahora: Date): string {
    const hhmm = horaArt(finDate);
    if (mismoDiaArt(finDate, ahora)) {
      return `El evento todavía no finalizó. Podrás cerrarlo desde las ${hhmm}.`;
    }
    return `El evento todavía no finalizó. Podrás cerrarlo desde el ${fechaArt(finDate)} a las ${hhmm}.`;
  }

  private construirMensajeResultadoCierre(res: ReportarAsistenciaResponse): string {
    const exp = res.expedientes_generados ?? 0;
    const aperc = res.apercibimientos_generados ?? 0;
    if (exp === 0 && aperc === 0) {
      const motivo = res.motivo_no_sancionable?.trim();
      return motivo
        ? `Asistencia cerrada sin actuaciones: ${motivo}`
        : 'Asistencia cerrada sin actuaciones.';
    }
    const partes: string[] = [];
    if (exp > 0) {
      partes.push(`${exp} expediente(s)`);
    }
    if (aperc > 0) {
      partes.push(`${aperc} llamado(s) de atención`);
    }
    return `Asistencia cerrada: se emitieron ${partes.join(' y ')}.`;
  }

  private formatearEstado(estado: EstadoAsistenciaEvento): string {
    const map: Record<string, string> = {
      SIN_REGISTRO: 'Sin registro',
      PRESENTE: 'Presente',
      AUSENTE: 'Ausente',
      AUSENTE_INJUSTIFICADO: 'Ausente',
      TARDE_LEVE: 'Llegada tarde leve',
      TARDANZA_LEVE: 'Llegada tarde leve',
      TARDE_GRAVE: 'Llegada tarde grave',
      TARDANZA_GRAVE: 'Llegada tarde grave',
      RETIRO_ANTICIPADO: 'Retiro anticipado grave',
      RETIRO_ANTICIPADO_LEVE: 'Retiro anticipado leve',
      RETIRO_ANTICIPADO_GRAVE: 'Retiro anticipado grave',
      JUSTIFICADO: 'Justificado',
    };
    return map[estado] || 'Sin clasificar';
  }
}
