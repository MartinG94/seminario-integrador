import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  HostListener,
  Input,
  OnDestroy,
  Output,
} from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { Observable, of, Subject } from 'rxjs';
import { catchError, finalize, map, switchMap, takeUntil } from 'rxjs/operators';
import {
  AsistenciaEvento,
  ESTADOS_ASISTENCIA_ELEGIBLES,
  EstadoAsistenciaElegibleOption,
  EstadoAsistenciaEvento,
  EventoInstitucional,
  ReportarAsistenciaItemPayload,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../services/notification.service';
import {
  ConfirmDialogComponent,
  ConfirmDialogData,
  ConfirmDialogThreeWayResult,
} from '../shared/confirm-dialog/confirm-dialog.component';
import { horaArt } from '../../../utils/hora-institucional.util';

export interface FilaPlanillaEditable {
  socio_id: number;
  socio_nombre: string;
  socio_apellido: string;
  socio_nombre_pila: string;
  socio_grupo: string | null;
  socio_numero_socio: number | null;
  estado_asistencia: EstadoAsistenciaEvento;
  metodo_captura: 'MANUAL' | 'BIOMETRICO';
  hora_registro: string | null;
  hora_salida: string | null;
  dispositivo_id: string | null;
  motivo: string;
  motivo_reservado: boolean;
  expediente_generado_numero: string | null;
}

interface SnapshotFila {
  estado_asistencia: EstadoAsistenciaEvento;
  motivo: string;
  metodo_captura: 'MANUAL' | 'BIOMETRICO';
}

@Component({
  selector: 'app-evento-planilla',
  templateUrl: './evento-planilla.component.html',
  styleUrls: ['./evento-planilla.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventoPlanillaComponent implements OnDestroy {
  @Input() set evento(value: EventoInstitucional) {
    this._evento = value;
    this.cdr.markForCheck();
  }
  get evento(): EventoInstitucional {
    return this._evento;
  }

  @Input() set asistencias(value: AsistenciaEvento[]) {
    this.inicializarFilas(value || []);
  }

  @Output() guardado = new EventEmitter<AsistenciaEvento[]>();
  @Output() importarLector = new EventEmitter<void>();
  @Output() cerrarAsistencia = new EventEmitter<AsistenciaEvento[]>();

  readonly estadosElegibles = ESTADOS_ASISTENCIA_ELEGIBLES;
  readonly trackBySocio = (_index: number, item: FilaPlanillaEditable): number => item.socio_id;
  readonly trackByEstadoOption = (
    _index: number,
    item: EstadoAsistenciaElegibleOption
  ): EstadoAsistenciaEvento => item.value;

  filas: FilaPlanillaEditable[] = [];
  filtroTexto = '';
  filtroEstado: 'TODOS' | EstadoAsistenciaEvento = 'TODOS';
  guardando = false;

  private _evento!: EventoInstitucional;
  private snapshot = new Map<number, SnapshotFila>();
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

  @HostListener('window:beforeunload', ['$event'])
  onBeforeUnload(event: BeforeUnloadEvent): void {
    if (this.cambiosSinGuardar > 0) {
      event.preventDefault();
      event.returnValue = '';
    }
  }

  get soloLectura(): boolean {
    if (!this._evento) {
      return true;
    }
    if (this._evento.puede_tomar_asistencia !== true) {
      return true;
    }
    return ['CREADO', 'FINALIZADO', 'ANULADO', 'CERRADA', 'CANCELADA'].includes(this._evento.estado);
  }

  /** R18: la causa concreta por la que la planilla no se puede editar. */
  get motivoSoloLectura(): string | null {
    if (!this.soloLectura) {
      return null;
    }
    const estado = this._evento?.estado;
    if (estado === 'FINALIZADO' || estado === 'CERRADA') {
      return 'El evento está finalizado: la asistencia ya no se puede modificar.';
    }
    if (estado === 'ANULADO' || estado === 'CANCELADA') {
      return 'El evento fue anulado: no se registra asistencia.';
    }
    if (estado === 'CREADO') {
      return 'La asistencia se podrá cargar cuando el evento esté notificado.';
    }
    return 'Solo el responsable del evento o la Comisión Directiva pueden cargar la asistencia.';
  }

  get puedeOperarLectorOCierre(): boolean {
    return !this.soloLectura && (this._evento.estado === 'ABIERTO' || this._evento.estado === 'EN_CURSO' || this._evento.estado === 'NOTIFICADO');
  }

  get cambiosSinGuardar(): number {
    let count = 0;
    for (const fila of this.filas) {
      if (this.filaModificada(fila)) {
        count++;
      }
    }
    return count;
  }

  get filasFiltradas(): FilaPlanillaEditable[] {
    const query = this.filtroTexto.trim().toLowerCase();
    return this.filas.filter((f) => {
      if (this.filtroEstado !== 'TODOS' && f.estado_asistencia !== this.filtroEstado) {
        return false;
      }
      if (!query) {
        return true;
      }
      const numStr = f.socio_numero_socio != null ? String(f.socio_numero_socio) : '';
      return f.socio_nombre.toLowerCase().includes(query) || numStr.includes(query);
    });
  }

  estadosDisponiblesPara(fila: FilaPlanillaEditable): ReadonlyArray<EstadoAsistenciaElegibleOption> {
    if (this.fichoEnLector(fila)) {
      return this.estadosElegibles.filter((opt) => opt.value !== 'AUSENTE');
    }
    return this.estadosElegibles;
  }

  onEstadoCambio(fila: FilaPlanillaEditable, nuevoEstado: EstadoAsistenciaEvento): void {
    if (this.fichoEnLector(fila) && nuevoEstado === 'AUSENTE') {
      this.notifications.warning('No podés marcar como Ausente a quien fichó en el lector biométrico.');
      return;
    }
    fila.estado_asistencia = nuevoEstado;
    this.ajustarAusentePorLector(fila);
    if (this.filtroEstado !== 'TODOS' && fila.estado_asistencia !== this.filtroEstado) {
      this.notifications.info(
        `El cambio de ${fila.socio_nombre} se conservó; ya no coincide con el filtro activo y salió de la vista filtrada.`
      );
    }
    this.cdr.markForCheck();
  }

  onMotivoCambio(fila: FilaPlanillaEditable, nuevoMotivo: string): void {
    if (fila.estado_asistencia === 'SIN_REGISTRO') {
      return;
    }
    fila.motivo = nuevoMotivo;
    this.cdr.markForCheck();
  }

  guardarCambios(): void {
    this.ejecutarGuardado().subscribe();
  }

  ejecutarGuardado(): Observable<boolean> {
    if (this.soloLectura || this.guardando || !this._evento) {
      return of(false);
    }
    const items: ReportarAsistenciaItemPayload[] = this.filas
      .filter((f) => f.estado_asistencia !== 'SIN_REGISTRO')
      .map((f) => ({
        socio_id: f.socio_id,
        estado_asistencia: f.estado_asistencia,
        motivo: (f.motivo_reservado ? '' : f.motivo).trim(),
        metodo_captura: f.metodo_captura,
      }));

    if (items.length === 0) {
      this.notifications.warning('Registrá al menos una asistencia válida antes de guardar.');
      return of(false);
    }

    this.guardando = true;
    this.cdr.markForCheck();

    return this.eventoService
      .registrarAsistenciasBulk(this._evento.id, {
        metodo_captura: 'MANUAL',
        cerrar_evento: false,
        asistencias: items,
      })
      .pipe(
        switchMap(() => this.eventoService.getAsistencias(this._evento.id)),
        map((actualizadas) => {
          this.inicializarFilas(actualizadas);
          this.notifications.success('Cambios de asistencia guardados.');
          this.guardado.emit(actualizadas);
          return true;
        }),
        catchError((err) => {
          this.notifications.error(
            httpErrorMessage(err, 'No se pudieron guardar los cambios de asistencia.')
          );
          return of(false);
        }),
        finalize(() => {
          this.guardando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      );
  }

  confirmarSalida(): Observable<boolean> {
    if (this.cambiosSinGuardar === 0) {
      return of(true);
    }

    const data: ConfirmDialogData = {
      titulo: 'Cambios sin guardar en la planilla',
      mensaje: `Tenés ${this.cambiosSinGuardar} cambio(s) sin guardar. ¿Qué querés hacer antes de salir?`,
      modo: 'three-way',
    };

    const ref = this.dialog.open<
      ConfirmDialogComponent,
      ConfirmDialogData,
      ConfirmDialogThreeWayResult
    >(ConfirmDialogComponent, {
      data,
      width: '30rem',
      panelClass: 'aveit-dialog-panel',
    });

    return ref.afterClosed().pipe(
      switchMap((choice) => {
        if (choice === 'discard') {
          this.descartarCambios();
          return of(true);
        }
        if (choice === 'save-and-exit') {
          return this.ejecutarGuardado();
        }
        return of(false);
      })
    );
  }

  solicitarCierre(): void {
    const actuales: AsistenciaEvento[] = this.filas.map((f) => ({
      socio_id: f.socio_id,
      socio_nombre: f.socio_nombre,
      socio_numero_socio: f.socio_numero_socio,
      estado_asistencia: f.estado_asistencia,
      metodo_captura: f.metodo_captura,
      hora_registro: f.hora_registro,
      hora_salida: f.hora_salida,
      dispositivo_id: f.dispositivo_id,
      motivo: f.motivo,
      motivo_reservado: f.motivo_reservado,
      expediente_generado_numero: f.expediente_generado_numero,
    }));
    this.cerrarAsistencia.emit(actuales);
  }

  formatearHora(iso: string | null | undefined): string {
    return horaArt(iso ?? null);
  }

  /** «Apellido, Nombre», como el prototipo aprobado; si faltan los datos, el nombre completo. */
  nombrePlanilla(fila: FilaPlanillaEditable): string {
    const apellido = fila.socio_apellido.trim();
    const nombre = fila.socio_nombre_pila.trim();
    if (apellido && nombre) return `${apellido}, ${nombre}`;
    return fila.socio_nombre;
  }

  private inicializarFilas(asistencias: AsistenciaEvento[]): void {
    this.snapshot.clear();
    this.filas = asistencias.map((a) => {
      const estadoNormalizado = this.normalizarEstadoAsistencia(a.estado_asistencia);
      const fila: FilaPlanillaEditable = {
        socio_id: a.socio_id,
        socio_nombre: a.socio_nombre || 'Socio sin nombre registrado',
        socio_apellido: a.socio_apellido || '',
        socio_nombre_pila: a.socio_nombre_pila || '',
        socio_grupo: a.socio_grupo ?? null,
        socio_numero_socio: a.socio_numero_socio ?? null,
        estado_asistencia: estadoNormalizado,
        metodo_captura: a.metodo_captura === 'BIOMETRICO' ? 'BIOMETRICO' : 'MANUAL',
        hora_registro: a.hora_registro ?? null,
        hora_salida: a.hora_salida ?? null,
        dispositivo_id: a.dispositivo_id ?? null,
        motivo: a.motivo || '',
        motivo_reservado: a.motivo_reservado === true,
        expediente_generado_numero: a.expediente_generado_numero ?? null,
      };
      this.snapshot.set(fila.socio_id, {
        estado_asistencia: fila.estado_asistencia,
        motivo: fila.motivo,
        metodo_captura: fila.metodo_captura,
      });
      return fila;
    });
    this.cdr.markForCheck();
  }

  private descartarCambios(): void {
    this.filas = this.filas.map((f) => {
      const orig = this.snapshot.get(f.socio_id);
      if (!orig) {
        return f;
      }
      return {
        ...f,
        estado_asistencia: orig.estado_asistencia,
        motivo: orig.motivo,
        metodo_captura: orig.metodo_captura,
      };
    });
    this.cdr.markForCheck();
  }

  /** Quien fichó en el lector tiene hora de llegada; no se lo puede pasar a Ausente. */
  private fichoEnLector(fila: FilaPlanillaEditable): boolean {
    return fila.metodo_captura === 'BIOMETRICO' && !!fila.hora_registro;
  }

  /**
   * Ausente por lector: el convocado no figuraba en el archivo. Si el responsable lo
   * corrige, la fila pasa a ser una carga manual con su propio motivo; si vuelve a
   * Ausente, recupera el origen y el motivo que registró el sistema.
   */
  private ajustarAusentePorLector(fila: FilaPlanillaEditable): void {
    const orig = this.snapshot.get(fila.socio_id);
    if (!orig || orig.metodo_captura !== 'BIOMETRICO' || fila.hora_registro) {
      return;
    }
    if (fila.estado_asistencia === 'AUSENTE') {
      // Back to Ausente before saving undoes the correction: reader origin and system motive.
      fila.metodo_captura = 'BIOMETRICO';
      fila.motivo = orig.motivo;
      return;
    }
    fila.metodo_captura = 'MANUAL';
    if (fila.motivo === orig.motivo) {
      fila.motivo = '';
    }
  }

  private filaModificada(fila: FilaPlanillaEditable): boolean {
    const orig = this.snapshot.get(fila.socio_id);
    if (!orig) {
      return false;
    }
    if (fila.estado_asistencia === 'SIN_REGISTRO' && orig.estado_asistencia === 'SIN_REGISTRO') {
      return false;
    }
    return (
      fila.estado_asistencia !== orig.estado_asistencia ||
      fila.motivo.trim() !== orig.motivo.trim()
    );
  }

  private normalizarEstadoAsistencia(estado: EstadoAsistenciaEvento): EstadoAsistenciaEvento {
    const aliasMap: Partial<Record<EstadoAsistenciaEvento, EstadoAsistenciaEvento>> = {
      TARDANZA_LEVE: 'TARDE_LEVE',
      TARDANZA_GRAVE: 'TARDE_GRAVE',
      RETIRO_ANTICIPADO: 'RETIRO_ANTICIPADO_LEVE',
      AUSENTE_INJUSTIFICADO: 'AUSENTE',
    };
    return aliasMap[estado] ?? estado;
  }
}
