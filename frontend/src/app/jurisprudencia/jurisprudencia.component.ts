import { Component, OnDestroy, OnInit } from '@angular/core';
import { PageEvent } from '@angular/material/paginator';
import { Subject, timer } from 'rxjs';
import { debounceTime, distinctUntilChanged, takeUntil } from 'rxjs/operators';

import {
  ExpedienteApiService,
  JurisprudenceCatalogItemDTO,
  ResolucionPublicadaDTO
} from '../services/expediente-api.service';
import { NotificationService, httpErrorMessage } from '../services/notification.service';

@Component({
  selector: 'app-jurisprudencia',
  templateUrl: './jurisprudencia.component.html',
  styleUrls: ['./jurisprudencia.component.scss']
})
export class JurisprudenciaComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private readonly busqueda$ = new Subject<string>();
  private readonly cancelarCatalogo$ = new Subject<void>();
  private readonly cancelarDetalle$ = new Subject<void>();

  expedientes: JurisprudenceCatalogItemDTO[] = [];
  resolucion: ResolucionPublicadaDTO | null = null;
  expedienteDetalleId: number | null = null;
  busqueda = '';
  tipo: 'TODOS' | 'SANCTION' | 'MERIT' = 'TODOS';
  desde = '';
  hasta = '';
  cargando = false;
  cargandoDetalle = false;
  descargandoPdf = false;
  total = 0;
  pagina = 0;
  tamanoPagina = 20;

  constructor(
    private readonly api: ExpedienteApiService,
    private readonly notifications: NotificationService
  ) {}

  ngOnInit(): void {
    this.busqueda$.pipe(debounceTime(300), distinctUntilChanged(), takeUntil(this.destroy$))
      .subscribe(() => this.cargarCatalogo(0));
    this.cargarCatalogo();
  }

  ngOnDestroy(): void {
    this.cancelarCatalogo$.next();
    this.cancelarDetalle$.next();
    this.destroy$.next();
    this.cancelarCatalogo$.complete();
    this.cancelarDetalle$.complete();
    this.destroy$.complete();
  }

  onBusqueda(value: string): void {
    this.busqueda = value;
    this.busqueda$.next(value);
  }

  cargarCatalogo(pagina = this.pagina): void {
    this.cancelarCatalogo$.next();
    this.cargando = true;
    this.pagina = pagina;
    this.api.listarJurisprudencia({
      page: pagina + 1,
      page_size: this.tamanoPagina,
      search: this.busqueda.trim(),
      tipo: this.tipo,
      desde: this.desde,
      hasta: this.hasta
    }).pipe(takeUntil(this.cancelarCatalogo$), takeUntil(this.destroy$)).subscribe({
      next: response => {
        this.expedientes = response.results;
        this.total = response.count;
        this.cargando = false;
        if (this.expedienteDetalleId !== null &&
            !this.expedientes.some(item => item.expediente_id === this.expedienteDetalleId)) {
          this.cerrarDetalle();
        }
      },
      error: error => {
        this.expedientes = [];
        this.total = 0;
        this.cargando = false;
        this.notifications.error(httpErrorMessage(error, 'No se pudo cargar el repositorio.'));
      }
    });
  }

  aplicarFiltros(): void {
    this.cargarCatalogo(0);
  }

  limpiarFiltros(): void {
    this.busqueda = '';
    this.tipo = 'TODOS';
    this.desde = '';
    this.hasta = '';
    this.cargarCatalogo(0);
  }

  cambiarPagina(event: PageEvent): void {
    this.tamanoPagina = event.pageSize;
    this.cargarCatalogo(event.pageIndex);
  }

  abrirDetalle(item: JurisprudenceCatalogItemDTO): void {
    if (this.expedienteDetalleId === item.expediente_id) {
      this.cerrarDetalle();
      return;
    }
    this.cancelarDetalle$.next();
    this.expedienteDetalleId = item.expediente_id;
    this.resolucion = null;
    this.cargandoDetalle = true;
    this.api.obtenerResolucionPublicada(item.expediente_id)
      .pipe(takeUntil(this.cancelarDetalle$), takeUntil(this.destroy$)).subscribe({
      next: value => {
        this.resolucion = value;
        this.cargandoDetalle = false;
      },
      error: error => {
        this.cerrarDetalle();
        this.notifications.error(httpErrorMessage(error, 'No se pudo abrir la resolución publicada.'));
      }
    });
  }

  cerrarDetalle(): void {
    this.cancelarDetalle$.next();
    this.expedienteDetalleId = null;
    this.resolucion = null;
    this.cargandoDetalle = false;
  }

  descargarPdf(): void {
    const resolucion = this.resolucion;
    if (!resolucion || this.descargandoPdf) return;
    this.descargandoPdf = true;
    this.api.descargarResolucionPublicadaPdf(resolucion.expediente_id)
      .pipe(takeUntil(this.destroy$)).subscribe({
        next: blob => {
          this.descargandoPdf = false;
          const url = URL.createObjectURL(blob);
          const enlace = document.createElement('a');
          enlace.href = url;
          enlace.download = `resolucion-${this.nombreSeguro(resolucion.expediente_numero)}.pdf`;
          enlace.click();
          timer(30000).pipe(takeUntil(this.destroy$)).subscribe(() => URL.revokeObjectURL(url));
        },
        error: error => {
          this.descargandoPdf = false;
          this.notifications.error(httpErrorMessage(error, 'No se pudo descargar el PDF.'));
        }
      });
  }

  tipoAccionLabel(tipo: string): string {
    return tipo === 'SANCTION' ? 'Sanción' : 'Mérito';
  }

  private nombreSeguro(numero: string): string {
    return (numero || 'expediente').replace(/[^A-Za-z0-9_-]+/g, '-').replace(/^-|-$/g, '') || 'expediente';
  }
}
