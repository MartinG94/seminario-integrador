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
import { EMPTY, Observable, of, Subject } from 'rxjs';
import { catchError, finalize, map, switchMap, takeUntil } from 'rxjs/operators';
import {
  ACTIVIDAD_SUBTIPOS_RI,
  CategoriaEvento,
  ConvocadoPreviewDTO,
  CrearEventoPayload,
  EventoInstitucional,
  ModalidadEvento,
  ModoConvocatoria,
  ParametrosEventosDTO,
  REUNION_SUBTIPOS_RI,
  SocioBusquedaEventoDTO,
  GrupoConvocableDTO,
  SubcomisionConvocableDTO,
  SubtipoCatalogoItem,
  SubtipoEvento,
  VerificarPreavisoResponse,
  VistaPreviaConvocadosPayload,
  VistaPreviaConvocadosResponse,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../services/notification.service';
import { ParametrosVigentesService } from '../../../services/parametros-vigentes.service';
import {
  ConfirmDialogComponent,
  ConfirmDialogConfirmResult,
  ConfirmDialogData,
} from '../shared/confirm-dialog/confirm-dialog.component';
import { notifyEventEmailOutcome } from '../shared/email-notification-feedback.util';
import { fechaArt, instanteDesdeArt } from '../../../utils/hora-institucional.util';

export type WizardStep = 1 | 2 | 3 | 4 | 5;
export type CriterioConvocatoriaWizard = 'GRUPO' | 'SUBCOMISION' | 'PERSONALIZADA';

interface SolicitudVistaPrevia {
  payload: VistaPreviaConvocadosPayload;
  grupoConsultado: string;
}

interface ResultadoVistaPrevia {
  solicitud: SolicitudVistaPrevia;
  res: VistaPreviaConvocadosResponse | null;
  err: unknown;
}

@Component({
  selector: 'app-evento-wizard',
  templateUrl: './evento-wizard.component.html',
  styleUrls: ['./evento-wizard.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventoWizardComponent implements OnInit, OnDestroy {
  @Output() cancelar = new EventEmitter<void>();
  @Output() guardado = new EventEmitter<{ evento: EventoInstitucional; notificado: boolean }>();

  readonly pasos = [
    { numero: 1 as WizardStep, titulo: 'Tipo y puntaje' },
    { numero: 2 as WizardStep, titulo: 'Datos generales' },
    { numero: 3 as WizardStep, titulo: 'Horario y aviso' },
    { numero: 4 as WizardStep, titulo: 'Convocados' },
    { numero: 5 as WizardStep, titulo: 'Resumen' },
  ];
  readonly reunionSubtipos = REUNION_SUBTIPOS_RI;
  readonly actividadSubtipos = ACTIVIDAD_SUBTIPOS_RI;
  readonly modalidades: Array<{ value: ModalidadEvento; label: string }> = [
    { value: 'PRESENCIAL_SEDE', label: 'Presencial en sede' },
    { value: 'PRESENCIAL_EXTERNA', label: 'Presencial externa' },
    { value: 'VIRTUAL', label: 'Virtual (enlace)' },
  ];
  readonly criterios: Array<{ value: CriterioConvocatoriaWizard; label: string }> = [
    { value: 'GRUPO', label: 'Por grupo' },
    { value: 'SUBCOMISION', label: 'Por subcomisión' },
    { value: 'PERSONALIZADA', label: 'Personalizada' },
  ];

  readonly trackByPaso = (_index: number, item: { numero: WizardStep }): WizardStep => item.numero;
  readonly trackBySubtipo = (_index: number, item: SubtipoCatalogoItem): string => item.value;
  readonly trackBySubcomision = (_index: number, item: SubcomisionConvocableDTO): number => item.id;
  readonly trackByGrupo = (_index: number, item: GrupoConvocableDTO): number => item.grupo;
  readonly trackByConvocado = (_index: number, item: ConvocadoPreviewDTO): number => item.socio_id;
  readonly trackByOptionValue = (_index: number, item: { value: string }): string => item.value;

  get fechaResumenArt(): string {
    if (!this.fecha) {
      return '';
    }
    const instante = instanteDesdeArt(this.fecha, this.horaInicio || '00:00');
    return instante ? fechaArt(instante) : this.fecha;
  }

  pasoActual: WizardStep = 1;
  intentoAvanzar: Record<WizardStep, boolean> = {
    1: false,
    2: false,
    3: false,
    4: false,
    5: false,
  };

  // Paso 1
  puntajesVigentes: ParametrosEventosDTO | null = null;
  cargandoParametros = false;
  errorParametros = false;
  categoria: CategoriaEvento | '' = '';
  tipo: SubtipoEvento | '' = '';
  puntosActividad: string = '';

  // Paso 2 (cero precargas)
  titulo = '';
  descripcion = '';
  detalleTarea = '';
  modalidad: ModalidadEvento | '' = '';
  private modalidadAnterior: ModalidadEvento | '' = '';
  lugar = '';
  ubicacion = '';

  // Paso 3
  fecha = '';
  horaInicio = '';
  horaFin = '';
  toleranciaLeve: number | null = null;
  toleranciaGrave: number | null = null;
  esObligatoria = false;
  preavisoInfo: VerificarPreavisoResponse | null = null;
  verificandoPreaviso = false;

  // Paso 4
  criterio: CriterioConvocatoriaWizard | '' = '';
  grupoTexto = '';
  subcomisiones: SubcomisionConvocableDTO[] = [];
  grupos: GrupoConvocableDTO[] = [];
  gruposSeleccionados: number[] = [];
  subcomisionId: number | null = null;
  sociosPersonalizadosIds: number[] = [];
  excluidosIds: number[] = [];
  convocadosPreview: ConvocadoPreviewDTO[] = [];
  omitidosSinGrupo = 0;
  cargandoPreview = false;
  errorPreview = '';
  /** R13: la última verificación del preaviso falló y se ofrece reintentar. */
  errorPreaviso = false;
  private grupoConsultado = '';

  // Paso 5
  guardando = false;

  private readonly verificarPreaviso$ = new Subject<string | null>();
  private readonly vistaPrevia$ = new Subject<SolicitudVistaPrevia | null>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly parametrosVigentes: ParametrosVigentesService,
    private readonly notifications: NotificationService,
    private readonly dialog: MatDialog,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.vistaPrevia$
      .pipe(
        switchMap((solicitud) => this.resolverVistaPrevia(solicitud)),
        takeUntil(this.destroy$)
      )
      .subscribe((resultado) => this.aplicarVistaPrevia(resultado));

    this.verificarPreaviso$
      .pipe(
        switchMap((inicioIso) => {
          if (!inicioIso) {
            this.verificandoPreaviso = false;
            this.preavisoInfo = null;
            this.esObligatoria = false;
            this.cdr.markForCheck();
            return EMPTY;
          }
          return this.eventoService.verificarPreaviso(inicioIso).pipe(
            catchError((err) => {
              this.preavisoInfo = null;
              this.esObligatoria = false;
              this.verificandoPreaviso = false;
              this.errorPreaviso = true;
              this.notifications.error(httpErrorMessage(err, 'No se pudo verificar el preaviso.'));
              this.cdr.markForCheck();
              return EMPTY;
            })
          );
        }),
        takeUntil(this.destroy$)
      )
      .subscribe((info) => {
        this.preavisoInfo = info;
        this.errorPreaviso = false;
        if (!info.permite_obligatoria) {
          this.esObligatoria = false;
        }
        this.verificandoPreaviso = false;
        this.cdr.markForCheck();
      });

    this.cargarParametrosEventos();

    this.eventoService
      .subcomisionesConvocables()
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (list) => {
          this.subcomisiones = list || [];
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.subcomisiones = [];
          this.notifications.error(httpErrorMessage(err, 'No se pudieron cargar las subcomisiones.'));
          this.cdr.markForCheck();
        },
      });

    this.eventoService
      .gruposConvocables()
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (list) => {
          this.grupos = list || [];
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.grupos = [];
          this.notifications.error(httpErrorMessage(err, 'No se pudieron cargar los grupos.'));
          this.cdr.markForCheck();
        },
      });
  }

  cargarParametrosEventos(): void {
    this.cargandoParametros = true;
    this.errorParametros = false;
    this.cdr.markForCheck();

    this.parametrosVigentes
      .puntajesEventos()
      .pipe(
        finalize(() => {
          this.cargandoParametros = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (puntajes) => {
          this.puntajesVigentes = puntajes;
          this.errorParametros = false;
          if (this.categoria === 'ACTIVIDAD' && this.tipo && !this.puntosActividad) {
            this.puntosActividad = this.puntajeParametroActual();
          }
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.puntajesVigentes = null;
          this.errorParametros = true;
          this.notifications.error(
            httpErrorMessage(err, 'No se pudieron cargar los puntajes vigentes de eventos.')
          );
          this.cdr.markForCheck();
        },
      });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  get subtiposActuales(): ReadonlyArray<SubtipoCatalogoItem> {
    if (this.categoria === 'REUNION') {
      return this.reunionSubtipos;
    }
    if (this.categoria === 'ACTIVIDAD') {
      return this.actividadSubtipos;
    }
    return [];
  }

  get esReunionInstitucional(): boolean {
    return this.categoria === 'REUNION' && this.tipo === 'INSTITUCIONAL';
  }

  get puntajeLabel(): string {
    if (this.categoria === 'REUNION') {
      if (this.errorParametros) {
        return 'No disponible';
      }
      if (this.cargandoParametros && !this.puntajesVigentes) {
        return 'Cargando…';
      }
      const rawReunion = this.puntajeParametroActual();
      return rawReunion ? `${String(rawReunion).replace('.', ',')} puntos` : 'No disponible';
    }
    if (!this.puntosActividad) {
      return '—';
    }
    return `${String(this.puntosActividad).replace('.', ',')} puntos`;
  }

  get etiquetaTipoSeleccionado(): string {
    const found = [...this.reunionSubtipos, ...this.actividadSubtipos].find(
      (item) => item.value === this.tipo
    );
    return found?.label || String(this.tipo || '—');
  }

  get etiquetaModalidadSeleccionada(): string {
    const found = this.modalidades.find((m) => m.value === this.modalidad);
    return found?.label || '—';
  }

  get etiquetaCriterioSeleccionado(): string {
    if (this.esReunionInstitucional) {
      return 'Automática institucional (socios activos)';
    }
    const found = this.criterios.find((c) => c.value === this.criterio);
    return found?.label || '—';
  }

  get excludedIdsPersonalizada(): number[] {
    return this.sociosPersonalizadosIds;
  }

  get toleranciaLeveEfectiva(): number {
    return this.normalizarTolerancia(this.toleranciaLeve) ?? 15;
  }

  get toleranciaGraveEfectiva(): number {
    return this.normalizarTolerancia(this.toleranciaGrave) ?? 30;
  }

  seleccionarCategoria(cat: CategoriaEvento): void {
    if (this.categoria === cat) {
      return;
    }
    this.categoria = cat;
    this.tipo = '';
    this.puntosActividad = '';
    this.invalidarVistaPrevia(true);
    this.cdr.markForCheck();
  }

  /** Patrón ARIA radiogroup: las flechas mueven la selección y el foco (F6). */
  onCategoriaKeydown(
    event: KeyboardEvent,
    radioReunion: HTMLElement,
    radioActividad: HTMLElement
  ): void {
    const siguientes = ['ArrowRight', 'ArrowDown'];
    const anteriores = ['ArrowLeft', 'ArrowUp'];
    let destino: CategoriaEvento | null = null;
    if (siguientes.includes(event.key)) {
      destino = this.categoria === 'ACTIVIDAD' ? 'REUNION' : 'ACTIVIDAD';
    } else if (anteriores.includes(event.key)) {
      destino = this.categoria === 'REUNION' ? 'ACTIVIDAD' : 'REUNION';
    } else if (event.key === 'Home') {
      destino = 'REUNION';
    } else if (event.key === 'End') {
      destino = 'ACTIVIDAD';
    }
    if (!destino) {
      return;
    }
    event.preventDefault();
    this.seleccionarCategoria(destino);
    (destino === 'REUNION' ? radioReunion : radioActividad).focus();
  }

  seleccionarTipo(tipoValue: SubtipoEvento): void {
    const cambioTipo = this.tipo !== tipoValue;
    this.tipo = tipoValue;
    if (this.categoria === 'ACTIVIDAD') {
      this.puntosActividad = this.puntajeParametroActual();
    }
    if (cambioTipo) {
      this.invalidarVistaPrevia(true);
    }
    this.cdr.markForCheck();
  }

  onModalidadChange(): void {
    // `ubicacion` es el enlace en VIRTUAL y la dirección en PRESENCIAL_EXTERNA: al pasar de
    // una a otra (o a la sede) no se reutiliza (F9).
    const anterior = this.modalidadAnterior;
    const ubicacionTeniaSentido = anterior === 'VIRTUAL' || anterior === 'PRESENCIAL_EXTERNA';
    if (anterior !== this.modalidad && ubicacionTeniaSentido) {
      this.ubicacion = '';
    }
    if (this.modalidad === 'VIRTUAL') {
      this.lugar = '';
    } else if (this.modalidad === 'PRESENCIAL_SEDE') {
      this.ubicacion = '';
    }
    this.modalidadAnterior = this.modalidad;
    this.cdr.markForCheck();
  }

  onFechaHoraChange(): void {
    this.errorPreaviso = false;
    if (!this.fecha || !this.horaInicio) {
      this.verificarPreaviso$.next(null);
      return;
    }
    const inicioIso = this.buildInicioIso();
    if (!inicioIso) {
      this.verificarPreaviso$.next(null);
      return;
    }
    this.verificandoPreaviso = true;
    this.cdr.markForCheck();
    this.verificarPreaviso$.next(inicioIso);
  }

  onCriterioChange(nuevo: CriterioConvocatoriaWizard): void {
    this.criterio = nuevo;
    this.invalidarVistaPrevia(true);
    this.cdr.markForCheck();
  }

  /** R9: los grupos elegidos se envían con el mismo formato que acepta la API («58, 59»). */
  onGruposChange(grupos: number[]): void {
    this.gruposSeleccionados = [...(grupos || [])].sort((a, b) => a - b);
    this.grupoTexto = this.gruposSeleccionados.join(', ');
    this.invalidarVistaPrevia();
    this.cdr.markForCheck();
  }

  consultarPreviewGrupos(): void {
    const grupoSolicitado = this.grupoTexto.trim();
    this.cargarVistaPrevia(
      {
        tipo: this.tipo || undefined,
        modo_convocatoria: 'GRUPO',
        grupo_convocado: grupoSolicitado,
        excluidos_ids: this.excluidosIds,
      },
      grupoSolicitado
    );
  }

  onSubcomisionChange(): void {
    this.invalidarVistaPrevia();
    if (this.subcomisionId == null) {
      this.cdr.markForCheck();
      return;
    }
    this.cargarVistaPrevia({
      tipo: this.tipo || undefined,
      modo_convocatoria: 'SUBCOMISION',
      subcomision: this.subcomisionId,
      excluidos_ids: this.excluidosIds,
    });
  }

  agregarSocioPersonalizado(socio: SocioBusquedaEventoDTO): void {
    if (this.sociosPersonalizadosIds.includes(socio.id)) {
      return;
    }
    this.sociosPersonalizadosIds = [...this.sociosPersonalizadosIds, socio.id];
    this.cargarVistaPrevia({
      tipo: this.tipo || undefined,
      modo_convocatoria: 'PERSONALIZADA',
      socios_ids: this.sociosPersonalizadosIds,
      excluidos_ids: this.excluidosIds,
    });
  }

  quitarConvocado(socioId: number): void {
    const convocado = this.convocadosPreview.find((c) => c.socio_id === socioId);
    const nombre = convocado ? `${convocado.apellido}, ${convocado.nombre}` : 'este socio';
    const data: ConfirmDialogData = {
      titulo: 'Quitar convocado',
      mensaje: `¿Querés quitar a ${nombre} de la nómina de convocados?`,
      confirmLabel: 'Quitar',
      cancelLabel: 'Cancelar',
      confirmTone: 'danger',
    };
    // N8: igual que en el detalle (N5), quitar se confirma; reponer a un socio obliga a recalcular la nómina.
    this.dialog
      .open<ConfirmDialogComponent, ConfirmDialogData, ConfirmDialogConfirmResult>(ConfirmDialogComponent, {
        data,
        width: '28rem',
        panelClass: 'aveit-dialog-panel',
      })
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((res) => {
        if (res?.confirmed) {
          this.ejecutarQuitarConvocado(socioId);
        }
      });
  }

  private ejecutarQuitarConvocado(socioId: number): void {
    if (this.criterio === 'PERSONALIZADA' && !this.esReunionInstitucional) {
      this.sociosPersonalizadosIds = this.sociosPersonalizadosIds.filter((id) => id !== socioId);
    } else if (!this.excluidosIds.includes(socioId)) {
      this.excluidosIds = [...this.excluidosIds, socioId];
    }
    this.convocadosPreview = this.convocadosPreview.filter((c) => c.socio_id !== socioId);
    this.cdr.markForCheck();
  }

  errorPaso1(): string | null {
    if (!this.categoria) {
      return 'Seleccioná una categoría (Reunión o Actividad).';
    }
    if (!this.tipo) {
      return 'Seleccioná el tipo de evento según el Reglamento Interno.';
    }
    if (this.categoria === 'ACTIVIDAD') {
      if (this.errorParametros || !this.puntajesVigentes) {
        return 'No se pudieron cargar los parámetros de puntaje vigentes. Reintentá antes de continuar.';
      }
      const num = Number(String(this.puntosActividad).replace(',', '.'));
      if (!Number.isFinite(num) || num >= 0) {
        return 'El puntaje de la actividad debe ser estrictamente negativo (menor a 0).';
      }
    }
    return null;
  }

  errorTitulo(): string | null {
    return this.titulo.trim().length < 3 ? 'Ingresá un nombre de al menos 3 caracteres.' : null;
  }

  errorDetalleTarea(): string | null {
    if (this.categoria !== 'ACTIVIDAD') {
      return null;
    }
    return this.detalleTarea.trim().length < 5
      ? 'Indicá la tarea a realizar (mínimo 5 caracteres).'
      : null;
  }

  errorUbicacionOLugar(): string | null {
    if (!this.modalidad) {
      return 'Seleccioná una modalidad.';
    }
    if (this.modalidad === 'VIRTUAL') {
      return this.ubicacion.trim().startsWith('https://')
        ? null
        : 'Ingresá un enlace válido que empiece con https://.';
    }
    if (this.lugar.trim().length === 0) {
      return 'Indicá el lugar exacto de realización.';
    }
    if (this.modalidad === 'PRESENCIAL_EXTERNA' && this.ubicacion.trim().length === 0) {
      return 'Indicá la dirección o ubicación del evento.';
    }
    return null;
  }

  errorPaso2(): string | null {
    return this.errorTitulo() || this.errorDetalleTarea() || this.errorUbicacionOLugar();
  }

  errorHorario(): string | null {
    if (!this.fecha || !this.horaInicio) {
      return 'Indicá la fecha y la hora de inicio.';
    }
    if (this.horaFin) {
      const inicio = instanteDesdeArt(this.fecha, this.horaInicio);
      const fin = instanteDesdeArt(this.fecha, this.horaFin);
      if (!inicio || !fin || fin <= inicio) {
        return 'La hora de fin debe ser posterior a la hora de inicio.';
      }
    }
    return null;
  }

  errorTolerancias(): string | null {
    const leveIngresada = this.normalizarTolerancia(this.toleranciaLeve);
    const graveIngresada = this.normalizarTolerancia(this.toleranciaGrave);
    if (leveIngresada !== null && (!Number.isInteger(leveIngresada) || leveIngresada < 0)) {
      return 'La tolerancia de tardanza leve debe ser un número entero mayor o igual a 0 minutos.';
    }
    if (graveIngresada !== null && (!Number.isInteger(graveIngresada) || graveIngresada <= 0)) {
      return 'La tolerancia grave debe ser un número entero mayor a 0 minutos.';
    }
    const leveEfectiva = leveIngresada ?? 15;
    const graveEfectiva = graveIngresada ?? 30;
    if (leveEfectiva >= graveEfectiva) {
      return 'La tolerancia de tardanza leve debe ser menor que la tolerancia grave.';
    }
    return null;
  }

  errorPaso3(): string | null {
    return this.errorHorario() || this.errorTolerancias();
  }

  errorPaso4(): string | null {
    if (this.cargandoPreview) {
      return 'Esperá a que termine de calcularse la nómina de convocados.';
    }
    if (this.errorPreview) {
      return this.errorPreview;
    }
    if (!this.esReunionInstitucional && !this.criterio) {
      return 'Seleccioná un criterio de convocatoria.';
    }
    if (
      !this.esReunionInstitucional &&
      this.criterio === 'GRUPO' &&
      (!this.grupoTexto.trim() || this.grupoTexto.trim() !== this.grupoConsultado)
    ) {
      return 'Presioná «Ver convocados» para calcular la nómina vigente de los grupos indicados.';
    }
    if (this.convocadosPreview.length === 0) {
      return 'La nómina debe tener al menos un socio convocado.';
    }
    return null;
  }

  siguiente(): void {
    this.intentoAvanzar[this.pasoActual] = true;
    const error = this.validarPasoActual();
    if (error) {
      this.cdr.markForCheck();
      return;
    }
    if (this.pasoActual < 5) {
      this.pasoActual = (this.pasoActual + 1) as WizardStep;
      if (this.pasoActual === 4 && this.esReunionInstitucional && this.convocadosPreview.length === 0) {
        this.cargarVistaPrevia({
          tipo: 'INSTITUCIONAL',
          modo_convocatoria: 'ESTADO_SOCIAL',
          excluidos_ids: this.excluidosIds,
        });
      }
      this.cdr.markForCheck();
    }
  }

  anterior(): void {
    if (this.pasoActual > 1) {
      this.pasoActual = (this.pasoActual - 1) as WizardStep;
      this.cdr.markForCheck();
    }
  }

  guardarSinNotificar(): void {
    this.ejecutarGuardado(false);
  }

  guardarYNotificar(): void {
    if (this.convocadosPreview.length === 0 || this.guardando) {
      return;
    }
    const total = this.convocadosPreview.length;
    const data: ConfirmDialogData = {
      titulo: 'Confirmar guardado y notificación',
      mensaje: `Se guardará el evento y se enviarán ${total} correo(s) de notificación a los convocados. ¿Deseás continuar?`,
      confirmLabel: 'Guardar y notificar',
      cancelLabel: 'Cancelar',
      confirmTone: 'primary',
    };

    const ref = this.dialog.open<ConfirmDialogComponent, ConfirmDialogData, ConfirmDialogConfirmResult>(
      ConfirmDialogComponent,
      { data, width: '30rem', panelClass: 'aveit-dialog-panel' }
    );

    ref
      .afterClosed()
      .pipe(takeUntil(this.destroy$))
      .subscribe((res) => {
        if (res?.confirmed) {
          this.ejecutarGuardado(true);
        }
      });
  }

  private ejecutarGuardado(notificar: boolean): void {
    if (this.convocadosPreview.length === 0 || this.guardando) {
      return;
    }
    const payload = this.construirPayload(notificar);
    this.guardando = true;
    this.cdr.markForCheck();

    this.eventoService
      .crearEvento(payload)
      .pipe(
        finalize(() => {
          this.guardando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (evento) => {
          notifyEventEmailOutcome(
            this.notifications,
            notificar ? evento.notificacion_correo : null,
            notificar
              ? 'Evento guardado y notificado correctamente.'
              : 'Evento guardado sin notificar.',
            'El evento se registró, pero falló el envío de los correos de convocatoria.'
          );
          this.guardado.emit({ evento, notificado: notificar });
        },
        error: (err) => {
          this.notifications.error(
            httpErrorMessage(err, 'No se pudo guardar el evento. Revisá los datos e intentá nuevamente.')
          );
        },
      });
  }

  private construirPayload(notificar: boolean): CrearEventoPayload {
    const modo: ModoConvocatoria = this.esReunionInstitucional
      ? 'ESTADO_SOCIAL'
      : (this.criterio as ModoConvocatoria);
    const payload: CrearEventoPayload = {
      titulo: this.titulo.trim(),
      descripcion: this.descripcion.trim(),
      categoria: this.categoria as CategoriaEvento,
      tipo: this.tipo as SubtipoEvento,
      modalidad: this.modalidad as ModalidadEvento,
      fecha_programada: this.buildInicioIso() || '',
      fecha_fin: this.horaFin ? this.buildFinIso() : null,
      tolerancia_tardanza_minutos: this.toleranciaLeveEfectiva,
      tolerancia_grave_minutos: this.toleranciaGraveEfectiva,
      es_obligatoria: this.esObligatoria,
      modo_convocatoria: modo,
      notificar,
    };
    if (this.modalidad === 'VIRTUAL') {
      payload.ubicacion = this.ubicacion.trim();
    } else {
      payload.lugar = this.lugar.trim();
      if (this.modalidad === 'PRESENCIAL_EXTERNA') {
        payload.ubicacion = this.ubicacion.trim();
      }
    }
    if (this.categoria === 'ACTIVIDAD') {
      payload.detalle_tarea = this.detalleTarea.trim();
      payload.puntos_sancion = Number(String(this.puntosActividad).replace(',', '.'));
    }
    if (modo === 'GRUPO') {
      payload.grupo_convocado = this.grupoTexto.trim();
    } else if (modo === 'SUBCOMISION') {
      payload.subcomision = this.subcomisionId;
    } else if (modo === 'PERSONALIZADA') {
      payload.socios_ids = [...this.sociosPersonalizadosIds];
    }
    if (this.excluidosIds.length > 0 && modo !== 'PERSONALIZADA') {
      payload.excluidos_ids = [...this.excluidosIds];
    }
    return payload;
  }

  private cargarVistaPrevia(payload: VistaPreviaConvocadosPayload, grupoConsultado = ''): void {
    this.cargandoPreview = true;
    this.errorPreview = '';
    this.cdr.markForCheck();
    this.vistaPrevia$.next({ payload, grupoConsultado });
  }

  /** Una solicitud nueva (o `null`) cancela la anterior: solo aplica la última respuesta (F1). */
  private resolverVistaPrevia(
    solicitud: SolicitudVistaPrevia | null
  ): Observable<ResultadoVistaPrevia | null> {
    if (!solicitud) {
      return of(null);
    }
    return this.eventoService.vistaPreviaConvocados(solicitud.payload).pipe(
      map((res) => ({ solicitud, res, err: null })),
      catchError((err: unknown) => of({ solicitud, res: null, err }))
    );
  }

  private aplicarVistaPrevia(resultado: ResultadoVistaPrevia | null): void {
    if (!resultado) {
      return;
    }
    this.cargandoPreview = false;
    if (resultado.res) {
      this.convocadosPreview = resultado.res.convocados || [];
      this.omitidosSinGrupo = resultado.res.omitidos_sin_grupo ?? 0;
      this.errorPreview = '';
      this.grupoConsultado = resultado.solicitud.grupoConsultado;
    } else {
      this.convocadosPreview = [];
      this.omitidosSinGrupo = 0;
      this.grupoConsultado = '';
      this.errorPreview = httpErrorMessage(
        resultado.err,
        'No se pudo calcular la nómina de convocados para el criterio elegido.'
      );
      this.notifications.error(this.errorPreview);
    }
    this.cdr.markForCheck();
  }

  private invalidarVistaPrevia(limpiarPersonalizados = false): void {
    if (this.cargandoPreview) {
      this.vistaPrevia$.next(null);
      this.cargandoPreview = false;
    }
    this.convocadosPreview = [];
    this.excluidosIds = [];
    this.omitidosSinGrupo = 0;
    this.errorPreview = '';
    this.grupoConsultado = '';
    if (limpiarPersonalizados) {
      this.sociosPersonalizadosIds = [];
    }
  }

  private normalizarTolerancia(valor: number | string | null | undefined): number | null {
    if (valor === null || valor === undefined || valor === '') {
      return null;
    }
    const num = Number(valor);
    return Number.isFinite(num) ? num : null;
  }

  private validarPasoActual(): string | null {
    switch (this.pasoActual) {
      case 1:
        return this.errorPaso1();
      case 2:
        return this.errorPaso2();
      case 3:
        return this.errorPaso3();
      case 4:
        return this.errorPaso4();
      default:
        return null;
    }
  }

  private puntajeParametroActual(): string {
    if (!this.puntajesVigentes) {
      return '';
    }
    const found = this.subtiposActuales.find((item) => item.value === this.tipo);
    if (!found) {
      return '';
    }
    return this.puntajesVigentes[found.parameterKey] || '';
  }

  private buildInicioIso(): string | null {
    return instanteDesdeArt(this.fecha, this.horaInicio)?.toISOString() ?? null;
  }

  private buildFinIso(): string | null {
    return instanteDesdeArt(this.fecha, this.horaFin)?.toISOString() ?? null;
  }
}
