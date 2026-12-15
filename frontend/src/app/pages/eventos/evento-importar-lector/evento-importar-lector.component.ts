import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  Input,
  OnDestroy,
  Output,
} from '@angular/core';
import { Subject } from 'rxjs';
import { finalize, takeUntil } from 'rxjs/operators';
import {
  EventoInstitucional,
  ImportarLectorAplicarResponse,
  ImportarLectorFilaDTO,
  ImportarLectorPreviewResponse,
  MapaColumnasLector,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { NotificationService, httpErrorMessage } from '../../../services/notification.service';

@Component({
  selector: 'app-evento-importar-lector',
  templateUrl: './evento-importar-lector.component.html',
  styleUrls: ['./evento-importar-lector.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventoImportarLectorComponent implements OnDestroy {
  @Input() evento!: EventoInstitucional;

  @Output() volver = new EventEmitter<void>();
  @Output() importacionAplicada = new EventEmitter<ImportarLectorAplicarResponse>();

  paso: 1 | 2 | 3 = 1;
  archivo: File | null = null;
  nombreArchivo = '';
  cargando = false;
  aplicando = false;

  preview: ImportarLectorPreviewResponse | null = null;
  columnasDisponibles: string[] = [];
  mapa: MapaColumnasLector = {
    numero: '',
    entrada: '',
    salida: '',
    equipo: '',
  };

  readonly trackByFila = (index: number, item: ImportarLectorFilaDTO): string =>
    `${index}-${item.ubicacion}-${item.numero_socio ?? 'sn'}`;
  readonly trackByColumna = (_index: number, col: string): string => col;

  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly notifications: NotificationService,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  get puedeCalcularVistaPrevia(): boolean {
    return !!this.archivo && !!this.mapa.numero.trim() && !!this.mapa.entrada.trim() && !this.cargando;
  }

  get puedeAplicar(): boolean {
    return !!this.preview && this.preview.filas_validas > 0 && !this.aplicando;
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input?.files && input.files.length > 0 ? input.files[0] : null;
    this.seleccionarArchivo(file);
  }

  seleccionarArchivo(file: File | null): void {
    this.preview = null;
    this.columnasDisponibles = [];

    if (!file) {
      this.archivo = null;
      this.nombreArchivo = '';
      this.cdr.markForCheck();
      return;
    }

    const nombre = file.name.toLowerCase();
    const valido = nombre.endsWith('.csv') || nombre.endsWith('.xlsx') || nombre.endsWith('.json');
    if (!valido) {
      this.archivo = null;
      this.nombreArchivo = '';
      this.notifications.error('Formato no admitido. Seleccioná un archivo .csv, .xlsx o .json.');
      this.cdr.markForCheck();
      return;
    }

    this.archivo = file;
    this.nombreArchivo = file.name;
    this.cdr.markForCheck();
  }

  analizarArchivo(): void {
    if (!this.archivo || this.cargando) {
      return;
    }
    this.cargando = true;
    this.cdr.markForCheck();

    this.eventoService
      .vistaPreviaImportacionLector(this.evento.id, this.archivo)
      .pipe(
        finalize(() => {
          this.cargando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          this.cargarRespuestaPreview(res);
          this.paso = 2;
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo leer el archivo del lector.'));
        },
      });
  }

  generarVistaPreviaConMapa(): void {
    if (!this.archivo || !this.puedeCalcularVistaPrevia) {
      return;
    }
    this.cargando = true;
    this.cdr.markForCheck();

    this.eventoService
      .vistaPreviaImportacionLector(this.evento.id, this.archivo, this.construirMapaLimpio())
      .pipe(
        finalize(() => {
          this.cargando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          this.cargarRespuestaPreview(res);
          this.paso = 3;
          this.cdr.markForCheck();
        },
        error: (err) => {
          this.notifications.error(httpErrorMessage(err, 'No se pudo procesar el mapeo de columnas.'));
        },
      });
  }

  aplicarFichajes(): void {
    if (!this.archivo || !this.puedeAplicar) {
      return;
    }
    this.aplicando = true;
    this.cdr.markForCheck();

    this.eventoService
      .aplicarImportacionLector(this.evento.id, this.archivo, this.construirMapaLimpio())
      .pipe(
        finalize(() => {
          this.aplicando = false;
          this.cdr.markForCheck();
        }),
        takeUntil(this.destroy$)
      )
      .subscribe({
        next: (res) => {
          const ausentes = res.ausentes_por_lector ?? 0;
          const detalleAusentes =
            ausentes > 0
              ? ` ${ausentes} convocado(s) sin registro en el lector quedaron Ausentes.`
              : '';
          this.notifications.success(
            `Importación aplicada: ${res.aplicadas} fichaje(s) incorporado(s) a la planilla.${detalleAusentes}`
          );
          this.importacionAplicada.emit(res);
        },
        error: (err) => {
          this.notifications.error(
            httpErrorMessage(err, 'No se pudieron aplicar los fichajes del lector.')
          );
        },
      });
  }

  irAPaso(destino: 1 | 2 | 3): void {
    if (destino === 2 && !this.preview) {
      return;
    }
    if (destino === 3 && !this.preview) {
      return;
    }
    this.paso = destino;
    this.cdr.markForCheck();
  }

  private cargarRespuestaPreview(res: ImportarLectorPreviewResponse): void {
    this.preview = res;
    this.columnasDisponibles = res.columnas || [];
    const tieneMapaAplicado = !!res.mapa_aplicado && Object.keys(res.mapa_aplicado).length > 0;
    const origen = tieneMapaAplicado ? res.mapa_aplicado : res.mapa_sugerido || {};
    this.mapa = {
      numero: origen.numero || '',
      entrada: origen.entrada || '',
      salida: origen.salida ?? '',
      equipo: origen.equipo ?? '',
    };
  }

  private construirMapaLimpio(): MapaColumnasLector {
    return {
      numero: this.mapa.numero.trim(),
      entrada: this.mapa.entrada.trim(),
      salida: this.mapa.salida?.trim() || null,
      equipo: this.mapa.equipo?.trim() || null,
    };
  }
}
