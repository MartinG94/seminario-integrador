import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild
} from '@angular/core';
import { AntecedenteT03DTO } from '../../services/expediente-api.service';
import { ModalScrollLockService } from '../../services/modal-scroll-lock.service';
import { formatCaseNumber } from '../../utils/case-number.util';

export type FiltroTipoExpediente = 'TODOS' | 'SANCTION' | 'MERIT';

interface CatalogoExpedienteIndexado {
  item: AntecedenteT03DTO;
  esSancion: boolean;
  numeroFormateado: string;
  searchIndex: string;
}

@Component({
  selector: 'app-modal-selector-expedientes',
  templateUrl: './modal-selector-expedientes.component.html',
  styleUrls: ['./modal-selector-expedientes.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class ModalSelectorExpedientesComponent implements OnChanges, OnDestroy {
  @Input() abierto = false;
  @Input() tituloModal = 'Seleccionar Expediente(s) de Referencia';
  @Input() subtituloModal = 'Podés seleccionar uno o varios expedientes emitidos como referencia o antecedente.';
  @Input() cargando = false;
  @Input() seleccionados: AntecedenteT03DTO[] = [];
  @Input() maxBusquedaLength = 100;

  private _catalogo: AntecedenteT03DTO[] = [];
  @Input()
  get catalogo(): AntecedenteT03DTO[] {
    return this._catalogo;
  }
  set catalogo(value: AntecedenteT03DTO[]) {
    this._catalogo = value || [];
    this.reconstruirIndiceCatalogo();
  }

  @Output() seleccionadosChange = new EventEmitter<AntecedenteT03DTO[]>();
  @Output() cerrar = new EventEmitter<void>();

  @ViewChild('searchInput') searchInputElement?: ElementRef<HTMLInputElement>;
  @ViewChild('modalDialog') modalDialogElement?: ElementRef<HTMLElement>;

  private _filtroTipo: FiltroTipoExpediente = 'TODOS';
  get filtroTipo(): FiltroTipoExpediente {
    return this._filtroTipo;
  }
  set filtroTipo(value: FiltroTipoExpediente) {
    if (this._filtroTipo !== value) {
      this._filtroTipo = value;
      this.invalidarFiltroCache();
    }
  }

  private _filtroTexto = '';
  get filtroTexto(): string {
    return this._filtroTexto;
  }
  set filtroTexto(value: string) {
    const next = value ?? '';
    if (this._filtroTexto !== next) {
      this._filtroTexto = next;
      this.invalidarFiltroCache();
    }
  }

  private _seleccionadosLocales: AntecedenteT03DTO[] = [];
  get seleccionadosLocales(): AntecedenteT03DTO[] {
    return this._seleccionadosLocales;
  }
  set seleccionadosLocales(value: AntecedenteT03DTO[]) {
    this._seleccionadosLocales = value || [];
    this.reconstruirSeleccionadosCache();
  }

  private catalogoIndexado: CatalogoExpedienteIndexado[] = [];
  private _filtradosIndexadosCache: CatalogoExpedienteIndexado[] | null = null;
  private _filtradosCache: AntecedenteT03DTO[] | null = null;
  private seleccionadosIds = new Set<number>();

  totalSanciones = 0;
  totalMeritos = 0;
  seleccionadosSanciones = 0;
  seleccionadosMeritos = 0;

  private isLocked = false;
  private elementoFocoPrevio: HTMLElement | null = null;
  private focusTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private modalScrollLock: ModalScrollLockService,
    private cdr: ChangeDetectorRef
  ) {}

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['abierto']) {
      if (this.abierto) {
        this.elementoFocoPrevio = (typeof document !== 'undefined' ? document.activeElement as HTMLElement : null);
        this.sincronizarSeleccionados();
        this.filtroTexto = '';
        this.filtroTipo = 'TODOS';
        this.lockScroll();
        this.programarFocoInicial();
      } else {
        this.cancelarFocoInicial();
        this.unlockScroll();
        this.restaurarFocoPrevio();
      }
    }
    if (changes['seleccionados'] && !this.abierto) {
      this.sincronizarSeleccionados();
    }
    this.cdr.markForCheck();
  }

  ngOnDestroy(): void {
    this.cancelarFocoInicial();
    this.unlockScroll();
    this.elementoFocoPrevio = null;
  }

  private programarFocoInicial(): void {
    this.cancelarFocoInicial();
    this.focusTimer = setTimeout(() => {
      this.focusTimer = null;
      if (!this.abierto) {
        return;
      }
      this.modalDialogElement?.nativeElement?.focus({ preventScroll: true });
      if (this.searchInputElement?.nativeElement) {
        this.searchInputElement.nativeElement.focus({ preventScroll: true });
      }
      this.cdr.markForCheck();
    }, 0);
  }

  private cancelarFocoInicial(): void {
    if (this.focusTimer !== null) {
      clearTimeout(this.focusTimer);
      this.focusTimer = null;
    }
  }

  private restaurarFocoPrevio(): void {
    if (this.elementoFocoPrevio && typeof this.elementoFocoPrevio.focus === 'function') {
      this.elementoFocoPrevio.focus({ preventScroll: true });
    }
    this.elementoFocoPrevio = null;
  }

  private lockScroll(): void {
    if (!this.isLocked) {
      this.modalScrollLock.lock();
      this.isLocked = true;
    }
  }

  private unlockScroll(): void {
    if (this.isLocked) {
      this.modalScrollLock.unlock();
      this.isLocked = false;
    }
  }

  private reconstruirIndiceCatalogo(): void {
    let sanciones = 0;
    let meritos = 0;
    this.catalogoIndexado = this._catalogo.map(item => {
      const sancion = this.esSancion(item);
      if (sancion) {
        sanciones++;
      } else {
        meritos++;
      }
      const numeroFormateado = formatCaseNumber(item.numero);
      const matchNumero = /^(\d+)\/(\d{4})$/.exec(numeroFormateado);
      const numeroLegacy = matchNumero
        ? `EXP-${matchNumero[1].padStart(4, '0')}/${matchNumero[2]}`
        : '';
      const searchIndex = [
        item.numero || '',
        numeroFormateado,
        numeroLegacy,
        item.titulo || '',
        item.motivo || '',
        item.reglamento_invocado || ''
      ]
        .join(' ')
        .toLowerCase();
      return {
        item,
        esSancion: sancion,
        numeroFormateado,
        searchIndex
      };
    });
    this.totalSanciones = sanciones;
    this.totalMeritos = meritos;
    this.invalidarFiltroCache();
  }

  private reconstruirSeleccionadosCache(): void {
    const ids = new Set<number>();
    let sanciones = 0;
    let meritos = 0;
    for (const exp of this._seleccionadosLocales) {
      if (exp && exp.id !== undefined && exp.id !== null) {
        ids.add(exp.id);
      }
      if (this.esSancion(exp)) {
        sanciones++;
      } else {
        meritos++;
      }
    }
    this.seleccionadosIds = ids;
    this.seleccionadosSanciones = sanciones;
    this.seleccionadosMeritos = meritos;
  }

  private invalidarFiltroCache(): void {
    this._filtradosIndexadosCache = null;
    this._filtradosCache = null;
  }

  sincronizarSeleccionados(): void {
    this.seleccionadosLocales = [...(this.seleccionados || [])];
  }

  onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      this.onCerrar();
    }
  }

  setFiltroTipo(tipo: FiltroTipoExpediente): void {
    this.filtroTipo = tipo;
    this.cdr.markForCheck();
  }

  limpiarBusqueda(): void {
    this.filtroTexto = '';
    this.cdr.markForCheck();
  }

  esSancion(exp: AntecedenteT03DTO): boolean {
    if (exp.tipo_accion === 'SANCTION') return true;
    if (exp.tipo_accion === 'MERIT') return false;
    if (exp.puntos !== undefined && exp.puntos !== null) {
      return Number(exp.puntos) < 0;
    }
    return true;
  }

  formatCaseNumber(numero?: string | null): string {
    return formatCaseNumber(numero);
  }

  estaSeleccionado(id: number): boolean {
    return this.seleccionadosIds.has(id);
  }

  toggleExpediente(exp: AntecedenteT03DTO): void {
    if (this.seleccionadosIds.has(exp.id)) {
      this.seleccionadosLocales = this._seleccionadosLocales.filter(e => e.id !== exp.id);
    } else {
      this.seleccionadosLocales = [...this._seleccionadosLocales, exp];
    }
    this.cdr.markForCheck();
  }

  limpiarSeleccion(): void {
    this.seleccionadosLocales = [];
    this.cdr.markForCheck();
  }

  confirmar(): void {
    this.seleccionadosChange.emit([...this._seleccionadosLocales]);
    this.onCerrar();
  }

  onCerrar(): void {
    this.unlockScroll();
    this.cerrar.emit();
  }

  contarPorTipo(tipo: 'SANCTION' | 'MERIT'): number {
    return tipo === 'SANCTION' ? this.totalSanciones : this.totalMeritos;
  }

  contarSeleccionadosPorTipo(tipo: 'SANCTION' | 'MERIT'): number {
    return tipo === 'SANCTION' ? this.seleccionadosSanciones : this.seleccionadosMeritos;
  }

  get expedientesFiltradosIndexados(): CatalogoExpedienteIndexado[] {
    if (this._filtradosIndexadosCache !== null) {
      return this._filtradosIndexadosCache;
    }
    let resultado = this.catalogoIndexado;

    if (this._filtroTipo === 'SANCTION') {
      resultado = resultado.filter(entry => entry.esSancion);
    } else if (this._filtroTipo === 'MERIT') {
      resultado = resultado.filter(entry => !entry.esSancion);
    }

    const q = this._filtroTexto.trim().toLowerCase();
    if (q) {
      resultado = resultado.filter(entry => entry.searchIndex.includes(q));
    }

    this._filtradosIndexadosCache = resultado;
    return resultado;
  }

  get expedientesFiltrados(): AntecedenteT03DTO[] {
    if (this._filtradosCache === null) {
      this._filtradosCache = this.expedientesFiltradosIndexados.map(entry => entry.item);
    }
    return this._filtradosCache;
  }

  trackById(index: number, item: AntecedenteT03DTO): number {
    return item.id ?? index;
  }

  trackByIndexado(index: number, entry: CatalogoExpedienteIndexado): number {
    return entry.item.id ?? index;
  }
}
