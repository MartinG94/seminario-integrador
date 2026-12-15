import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  OnDestroy,
  OnInit
} from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { ActivatedRoute, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { AuthService } from '../../services/auth.service';
import { ClasificacionExpedienteItem } from '../../services/admin-api.service';
import { ParametrosVigentesService } from '../../services/parametros-vigentes.service';
import {
  AdjuntoSolicitudT01DTO,
  AntecedenteT03DTO,
  DecisionCausal,
  DescargoVisorDTO,
  EvidenciaVisorDTO,
  ExpedienteApiService,
  ExpedienteVisorData,
  InvolucradoVisorDTO,
} from '../../services/expediente-api.service';
import { formatCaseNumber } from '../../utils/case-number.util';
import { NotificationService } from '../../services/notification.service';
import { NivelUrgencia } from '../../services/tribunal-data.service';
import {
  parseReglamentoCite,
  parseReglamentosList,
  ReglamentoCiteView
} from '../../utils/reglamento-format.util';
import { TrackByUtils } from '../../utils/track-by.util';
import { formatCategoriaLabel } from '../../utils/categoria-label.util';

@Component({
  selector: 'app-visor-expediente',
  templateUrl: './visor-expediente.component.html',
  styleUrls: ['./visor-expediente.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class VisorExpedienteComponent implements OnInit, OnDestroy {
  private readonly activeTimers = new Set<number>();
  private readonly createdObjectUrls = new Set<string>();
  readonly trackByConcepto = (index: number, c: { codigo: string; nombre: string }): string =>
    c?.codigo ?? String(index);
  readonly trackByVocal = (index: number, v: any): any =>
    v?.legajo ?? v?.nombre ?? index;
  readonly trackByInvolucrado = (index: number, inv: InvolucradoVisorDTO): any =>
    inv?.id ?? inv?.legajo ?? index;
  readonly trackByEvidencia = (index: number, ev: EvidenciaVisorDTO): any =>
    ev?.id ?? index;
  readonly trackByDecision = (index: number, dec: any): any =>
    dec?.id ?? dec?.version ?? index;
  readonly trackByTimeline = (index: number, hito: any): any =>
    hito?.id ?? hito?.fecha_hora ?? index;
  readonly trackByAdjuntoT01 = (index: number, adj: AdjuntoSolicitudT01DTO): string =>
    adj?.id ?? String(index);
  readonly trackByAntecedente = (index: number, ant: AntecedenteT03DTO): any =>
    ant?.id ?? ant?.numero ?? index;
  readonly formatCaseNumber = formatCaseNumber;
  expedienteId: number | null = null;
  visorData: ExpedienteVisorData | null = null;
  cargando = true;
  errorCarga: string | null = null;
  anexoExpandido = false;
  reglamentoExpandido: string | null = null;

  get reglamentosCitas(): ReglamentoCiteView[] {
    return parseReglamentosList(this.visorData?.reglamentos_respaldantes);
  }

  get reglamentoExpandidoDetalle(): ReglamentoCiteView | null {
    if (!this.reglamentoExpandido) return null;
    return parseReglamentoCite(this.reglamentoExpandido);
  }

  toggleExpandirReglamento(raw: string): void {
    this.reglamentoExpandido = this.reglamentoExpandido === raw ? null : raw;
    this.cdr?.markForCheck();
  }

  formatCategoria(value?: string | null): string {
    return formatCategoriaLabel(value);
  }

  // Clasificación institucional dinámica
  catalogoClasificaciones: ClasificacionExpedienteItem[] = [];
  actualizandoConcepto = false;

  // Modal para resolución de causal T02 (integración S4-02)
  modalCausalAbierto = false;
  involucradoSeleccionado: InvolucradoVisorDTO | null = null;
  borradorCausal = {
    decision: '' as DecisionCausal | '',
    fundamento: '',
  };
  registrandoCausal = false;

  // Modal para visualización directa de documentos
  modalPreviewAbierto = false;
  evidenciaPreview: EvidenciaVisorDTO | null = null;
  previewUrlRaw: string | null = null;
  previewUrlSafe: SafeResourceUrl | null = null;
  cargandoPreview = false;

  private destroy$ = new Subject<void>();

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private expedienteApi: ExpedienteApiService,
    private auth: AuthService,
    private notifications: NotificationService,
    private parametrosVigentes: ParametrosVigentesService,
    private sanitizer: DomSanitizer,
    private cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.parametrosVigentes
      .obtenerClasificaciones()
      .pipe(takeUntil(this.destroy$))
      .subscribe((items) => {
        this.catalogoClasificaciones = items || [];
        this.cdr?.markForCheck();
      });

    const idParam = this.route.snapshot.paramMap.get('id');
    if (idParam && !isNaN(Number(idParam))) {
      this.expedienteId = Number(idParam);
      this.cargarDatosVisor();
    } else {
      this.errorCarga = 'Identificador de expediente inválido.';
      this.cargando = false;
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.activeTimers.forEach((timerId) => window.clearTimeout(timerId));
    this.activeTimers.clear();
    if (this.previewUrlRaw) {
      URL.revokeObjectURL(this.previewUrlRaw);
      this.previewUrlRaw = null;
      this.previewUrlSafe = null;
    }
    this.createdObjectUrls.forEach((url) => URL.revokeObjectURL(url));
    this.createdObjectUrls.clear();
  }

  private scheduleTimer(callback: () => void, delayMs: number): void {
    const timerId = window.setTimeout(() => {
      this.activeTimers.delete(timerId);
      callback();
    }, delayMs);
    this.activeTimers.add(timerId);
  }

  cargarDatosVisor(): void {
    if (!this.expedienteId) return;
    this.cargando = true;
    this.errorCarga = null;
    this.cdr?.markForCheck();

    this.expedienteApi
      .obtenerVisorExpediente(this.expedienteId)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (data) => {
          this.visorData = data;
          this.cargando = false;
          this.cdr?.markForCheck();
        },
        error: (err) => {
          this.cargando = false;
          if (err.status === 403) {
            this.errorCarga = 'Acceso denegado: No posee facultades para consultar este expediente reservado.';
            this.notifications.error('No tenés permisos para sustanciar o consultar este expediente.');
          } else if (err.status === 404) {
            this.errorCarga = 'El expediente solicitado no existe o fue archivado.';
            this.notifications.error('Expediente no encontrado.');
          } else {
            this.errorCarga = 'Ocurrió un error al cargar los datos del expediente. Intente nuevamente.';
            this.notifications.error('Error al cargar el expediente disciplinario.');
          }
          this.cdr?.markForCheck();
        },
      });
  }

  volverAlTablero(): void {
    this.router.navigate(['/gestionar-expedientes']);
  }

  toggleAnexo(): void {
    this.anexoExpandido = !this.anexoExpandido;
    this.cdr?.markForCheck();
  }

  descargarAdjuntoT01(adj: AdjuntoSolicitudT01DTO): void {
    const solicitudId = adj.solicitud || this.visorData?.solicitud_t01_id;
    if (!solicitudId || !adj.id) {
      this.notifications.error('No se pudo identificar la solicitud de origen para descargar el adjunto.');
      return;
    }

    this.expedienteApi
      .descargarAdjuntoT01(solicitudId, adj.id)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (blob) => {
          const url = URL.createObjectURL(blob);
          this.createdObjectUrls.add(url);
          const enlace = document.createElement('a');
          enlace.href = url;
          enlace.download = adj.nombre_original || 'adjunto_t01';
          enlace.click();
          this.scheduleTimer(() => {
            URL.revokeObjectURL(url);
            this.createdObjectUrls.delete(url);
          }, 30000);
          this.notifications.info(`Descargando adjunto: ${adj.nombre_original}`);
        },
        error: (err) => {
          if (err.status === 403) {
            this.notifications.error('No está autorizado a descargar este adjunto de solicitud T01.');
          } else {
            this.notifications.error('No se pudo descargar el archivo adjunto.');
          }
          this.cdr?.markForCheck();
        },
      });
  }

  descargarEvidencia(ev: EvidenciaVisorDTO): void {
    if (!this.expedienteId) return;

    this.expedienteApi
      .descargarEvidencia(this.expedienteId, ev.id, 'descarga')
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (blob) => {
          const url = URL.createObjectURL(blob);
          this.createdObjectUrls.add(url);
          const enlace = document.createElement('a');
          enlace.href = url;
          enlace.download = ev.nombre_original || 'evidencia_custodiada';
          enlace.click();
          this.scheduleTimer(() => {
            URL.revokeObjectURL(url);
            this.createdObjectUrls.delete(url);
          }, 30000);
          this.notifications.info(`Descargando comprobante: ${ev.nombre_original}`);
          // Recargar el visor para reflejar la auditoría de descarga en el timeline
          this.scheduleTimer(() => {
            if (this.expedienteId) {
              this.cargarDatosVisor();
            }
          }, 500);
        },
        error: (err) => {
          if (err.status === 403) {
            this.notifications.error('Acceso reservado: no está autorizado a descargar este comprobante médico.');
          } else {
            this.notifications.error('No se pudo descargar el archivo probatorio.');
          }
          this.cdr?.markForCheck();
        },
      });
  }

  verEvidencia(ev: EvidenciaVisorDTO): void {
    if (!this.expedienteId) return;
    if (this.previewUrlRaw) {
      URL.revokeObjectURL(this.previewUrlRaw);
      this.previewUrlRaw = null;
      this.previewUrlSafe = null;
    }
    this.evidenciaPreview = ev;
    this.cargandoPreview = true;
    this.modalPreviewAbierto = true;
    this.cdr?.markForCheck();

    this.expedienteApi
      .descargarEvidencia(this.expedienteId, ev.id, 'ver')
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (blob) => {
          this.cargandoPreview = false;
          const mime = ev.mime_type || (ev.extension === 'pdf' ? 'application/pdf' : 'image/jpeg');
          const blobConMime = new Blob([blob], { type: mime });
          this.previewUrlRaw = URL.createObjectURL(blobConMime);
          this.previewUrlSafe = this.sanitizer.bypassSecurityTrustResourceUrl(this.previewUrlRaw);
          this.cdr?.markForCheck();
          // Actualizar auditoría en timeline
          this.scheduleTimer(() => {
            if (this.expedienteId) this.cargarDatosVisor();
          }, 500);
        },
        error: (err) => {
          this.cargandoPreview = false;
          this.cerrarModalPreview();
          if (err.status === 403) {
            this.notifications.error('Acceso reservado: no está autorizado a visualizar este comprobante médico.');
          } else {
            this.notifications.error('No se pudo abrir el documento probatorio.');
          }
          this.cdr?.markForCheck();
        },
      });
  }

  cerrarModalPreview(): void {
    this.modalPreviewAbierto = false;
    if (this.previewUrlRaw) {
      URL.revokeObjectURL(this.previewUrlRaw);
      this.previewUrlRaw = null;
      this.previewUrlSafe = null;
    }
    this.evidenciaPreview = null;
    this.cdr?.markForCheck();
  }

  esPdf(ev: EvidenciaVisorDTO | null): boolean {
    if (!ev) return false;
    return (ev.extension || '').toLowerCase() === 'pdf' || (ev.mime_type || '').includes('pdf');
  }

  esImagen(ev: EvidenciaVisorDTO | null): boolean {
    if (!ev) return false;
    const ext = (ev.extension || '').toLowerCase();
    const mime = (ev.mime_type || '').toLowerCase();
    return ['png', 'jpg', 'jpeg', 'webp', 'gif'].includes(ext) || mime.startsWith('image/');
  }

  abrirEvaluacionCausal(inv: InvolucradoVisorDTO): void {
    if (!inv.descargo) return;
    this.involucradoSeleccionado = inv;
    const regla = inv.descargo.regla_sugerida || 'REJECTED';
    this.borradorCausal = {
      decision: regla,
      fundamento: '',
    };
    this.modalCausalAbierto = true;
    this.cdr?.markForCheck();
  }

  cerrarModalCausal(): void {
    this.modalCausalAbierto = false;
    this.involucradoSeleccionado = null;
    this.borradorCausal = { decision: '', fundamento: '' };
    this.cdr?.markForCheck();
  }

  guardarDecisionCausal(): void {
    const descargo = this.involucradoSeleccionado?.descargo;
    if (!this.expedienteId || !descargo || this.registrandoCausal) return;

    if (!this.borradorCausal.decision) {
      this.notifications.warning('Seleccioná si aceptás o rechazás la causal.');
      return;
    }

    const regla = descargo.regla_sugerida;
    const seAparta = Boolean(regla && this.borradorCausal.decision !== regla);
    const esRechazo = this.borradorCausal.decision === 'REJECTED';

    if ((esRechazo || seAparta) && (!this.borradorCausal.fundamento || this.borradorCausal.fundamento.trim().length < 20)) {
      this.notifications.warning('El fundamento escrito es obligatorio (mínimo 20 caracteres) al rechazar o apartarse de la regla sugerida.');
      return;
    }

    this.registrandoCausal = true;
    this.cdr?.markForCheck();
    const idsEvidencias = (descargo.evidencias || []).filter((e) => e.es_vigente).map((e) => e.id);

    this.expedienteApi
      .registrarDecisionCausal(this.expedienteId, descargo.id, {
        decision: this.borradorCausal.decision,
        fundamento: this.borradorCausal.fundamento.trim(),
        evidencia_ids: idsEvidencias,
      })
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: () => {
          this.registrandoCausal = false;
          this.cerrarModalCausal();
          this.notifications.success('Decisión de causal registrada correctamente.');
          this.cargarDatosVisor();
          this.cdr?.markForCheck();
        },
        error: (err) => {
          this.registrandoCausal = false;
          const msg = err.error?.detail || err.error?.error || 'No se pudo registrar la decisión.';
          this.notifications.error(msg);
          this.cdr?.markForCheck();
        },
      });
  }

  get esVocalTd(): boolean {
    return this.auth.tieneRol('TD');
  }

  get isTribunalOrAdmin(): boolean {
    return this.auth.tieneRol('TD');
  }

  get opcionesClasificacion(): ClasificacionExpedienteItem[] {
    const actual = this.visorData?.clasificacion || this.visorData?.concepto;
    const activas = this.catalogoClasificaciones.filter((c) => c.activo);
    const existeActual = actual
      ? this.catalogoClasificaciones.find((c) => c.codigo === actual)
      : null;
    if (existeActual && !existeActual.activo) {
      return [...activas, existeActual];
    }
    if (!existeActual && actual) {
      return [
        ...activas,
        {
          codigo: actual,
          etiqueta:
            this.visorData?.clasificacion_display ||
            this.visorData?.concepto_display ||
            actual,
          activo: true,
        },
      ];
    }
    return activas;
  }

  get expediente(): ExpedienteVisorData | null {
    return this.visorData;
  }

  actualizarClasificacion(nuevaClasificacion: string | null): void {
    if (!this.expedienteId || !this.visorData || this.actualizandoConcepto || !nuevaClasificacion) return;
    this.actualizandoConcepto = true;
    this.cdr?.markForCheck();

    this.expedienteApi
      .actualizarClasificacionExpediente(this.expedienteId, nuevaClasificacion)
      .pipe(takeUntil(this.destroy$))
      .subscribe({
        next: (res) => {
          this.actualizandoConcepto = false;
          if (this.visorData) {
            const match = this.catalogoClasificaciones.find((c) => c.codigo === nuevaClasificacion);
            const finalCodigo = res?.clasificacion ?? nuevaClasificacion;
            const finalDisplay =
              res?.clasificacion_display ||
              res?.concepto_display ||
              (match ? match.etiqueta : finalCodigo);
            this.visorData.clasificacion = finalCodigo;
            this.visorData.clasificacion_display = finalDisplay;
            this.visorData.concepto = finalCodigo;
            this.visorData.concepto_display = finalDisplay;
          }
          this.notifications.showSuccess(
            'Clasificación institucional actualizada correctamente.',
            'Tribunal de Disciplina'
          );
          this.cdr?.markForCheck();
        },
        error: (err) => {
          this.actualizandoConcepto = false;
          const msg =
            err.error?.detail ||
            err.error?.clasificacion?.[0] ||
            err.error?.concepto?.[0] ||
            err.error?.error ||
            'No se pudo actualizar la clasificación del expediente.';
          this.notifications.showError(msg);
          this.cdr?.markForCheck();
        },
      });
  }

  actualizarConcepto(nuevoConcepto: string | null): void {
    this.actualizarClasificacion(nuevoConcepto);
  }

  formatBytes(bytes: number): string {
    if (!bytes || bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  }

  getUrgenciaBadgeClass(urgencia?: NivelUrgencia): string {
    switch (urgencia) {
      case 'urgente':
        return 'badge-urgencia-alta';
      case 'baja':
        return 'badge-urgencia-baja';
      default:
        return 'badge-urgencia-normal';
    }
  }

  getEstadoBadgeClass(estado?: string): string {
    switch (estado) {
      case 'creado':
        return 'badge-estado-creado';
      case 'justificando':
        return 'badge-estado-justificando';
      case 'revision_resolucion':
        return 'badge-estado-revision';
      case 'espera_resolucion':
        return 'badge-estado-espera';
      case 'emitido':
        return 'badge-estado-emitido';
      case 'archivado':
        return 'badge-estado-archivado';
      default:
        return 'badge-estado-default';
    }
  }
}
