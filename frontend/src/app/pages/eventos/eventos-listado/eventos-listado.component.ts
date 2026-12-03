import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  EventEmitter,
  Input,
  OnDestroy,
  OnInit,
  Output,
} from '@angular/core';
import { FormControl } from '@angular/forms';
import { PageEvent } from '@angular/material/paginator';
import { EMPTY, Subject } from 'rxjs';
import { catchError, debounceTime, distinctUntilChanged, switchMap, takeUntil } from 'rxjs/operators';
import {
  CategoriaEvento,
  EstadoEvento,
  EventoFiltros,
  EventoInstitucional,
} from '../../../models/evento.model';
import { EventoService } from '../../../services/evento.service';
import { horaArt } from '../../../utils/hora-institucional.util';

@Component({
  selector: 'app-eventos-listado',
  templateUrl: './eventos-listado.component.html',
  styleUrls: ['./eventos-listado.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventosListadoComponent implements OnInit, OnDestroy {
  @Input() set refreshTrigger(value: number) {
    if (value > 0 && this.inicializado) {
      this.cargarEventos();
    }
  }

  @Output() crearEvento = new EventEmitter<void>();
  @Output() verDetalle = new EventEmitter<EventoInstitucional>();
  @Output() notificar = new EventEmitter<EventoInstitucional>();
  @Output() cargarHoraFin = new EventEmitter<EventoInstitucional>();
  @Output() anular = new EventEmitter<EventoInstitucional>();

  readonly searchControl = new FormControl('', { nonNullable: true });
  readonly pageSizeOptions = [10, 20, 50];
  readonly estadosFiltro: Array<{ value: '' | EstadoEvento; label: string }> = [
    { value: '', label: 'Todos los estados' },
    { value: 'CREADO', label: 'Creado' },
    { value: 'NOTIFICADO', label: 'Notificado' },
    { value: 'ABIERTO', label: 'Falta hora de fin' },
    { value: 'EN_CURSO', label: 'En curso' },
    { value: 'FINALIZADO', label: 'Finalizado' },
    { value: 'ANULADO', label: 'Anulado' },
  ];
  readonly categoriasFiltro: Array<{ value: '' | CategoriaEvento; label: string }> = [
    { value: '', label: 'Todas las categorías' },
    { value: 'REUNION', label: 'Reunión' },
    { value: 'ACTIVIDAD', label: 'Actividad' },
  ];

  readonly trackByEvento = (_index: number, item: EventoInstitucional): number | string => item.id;
  readonly trackByOptionValue = (_index: number, item: { value: string }): string => item.value;

  eventos: EventoInstitucional[] = [];
  estadoFiltro: '' | EstadoEvento = '';
  categoriaFiltro: '' | CategoriaEvento = '';
  page = 1;
  pageSize = 20;
  totalCount = 0;
  pendientesHoraFin = 0;
  cargando = false;
  errorMsg = '';

  private inicializado = false;
  private readonly recargar$ = new Subject<void>();
  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly eventoService: EventoService,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.inicializado = true;

    this.recargar$
      .pipe(
        switchMap(() => {
          const filtros: EventoFiltros = {
            page: this.page,
            page_size: this.pageSize,
          };
          const search = this.searchControl.value.trim();
          if (search) {
            filtros.search = search;
          }
          if (this.estadoFiltro) {
            filtros.estado = this.estadoFiltro;
          }
          if (this.categoriaFiltro) {
            filtros.categoria = this.categoriaFiltro;
          }
          return this.eventoService.getEventos(filtros).pipe(
            catchError(() => {
              this.eventos = [];
              this.totalCount = 0;
              this.errorMsg =
                'No se pudieron cargar los eventos e instancias institucionales. Verificá tu conexión e intentá nuevamente.';
              this.cargando = false;
              this.cdr.markForCheck();
              return EMPTY;
            })
          );
        }),
        takeUntil(this.destroy$)
      )
      .subscribe((res) => {
        this.eventos = res.results || [];
        this.totalCount = res.count ?? this.eventos.length;
        this.pendientesHoraFin = res.pendientes_hora_fin ?? 0;
        this.cargando = false;
        this.cdr.markForCheck();
      });

    this.searchControl.valueChanges
      .pipe(debounceTime(300), distinctUntilChanged(), takeUntil(this.destroy$))
      .subscribe(() => {
        this.page = 1;
        this.cargarEventos();
      });

    this.cargarEventos();
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  cargarEventos(): void {
    this.cargando = true;
    this.errorMsg = '';
    this.cdr.markForCheck();
    this.recargar$.next();
  }

  onFiltroCambio(): void {
    this.page = 1;
    this.cargarEventos();
  }

  filtrarPendientesHoraFin(): void {
    this.estadoFiltro = 'ABIERTO';
    this.page = 1;
    this.cargarEventos();
  }

  onPageChange(event: PageEvent): void {
    this.page = event.pageIndex + 1;
    this.pageSize = event.pageSize;
    this.cargarEventos();
  }

  puedeNotificar(ev: EventoInstitucional): boolean {
    return ev.estado === 'CREADO';
  }

  puedeCargarHoraFin(ev: EventoInstitucional): boolean {
    return ev.estado === 'ABIERTO';
  }

  puedeAnular(ev: EventoInstitucional): boolean {
    return ev.estado === 'CREADO' || ev.estado === 'NOTIFICADO';
  }

  formatearHorario(ev: EventoInstitucional): string {
    const inicio = this.formatearHora(ev.fecha_programada);
    if (ev.fecha_fin) {
      return `${inicio} a ${this.formatearHora(ev.fecha_fin)}`;
    }
    return `${inicio} · sin fin`;
  }

  formatearLugar(ev: EventoInstitucional): string {
    if (ev.modalidad === 'VIRTUAL') {
      return ev.ubicacion || 'Modalidad virtual';
    }
    return ev.lugar || ev.ubicacion || '—';
  }

  private formatearHora(iso: string): string {
    return horaArt(iso);
  }
}
