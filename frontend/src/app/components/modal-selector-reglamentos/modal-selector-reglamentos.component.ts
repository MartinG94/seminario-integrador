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
import { ModalScrollLockService } from '../../services/modal-scroll-lock.service';
import { parseReglamentoCite } from '../../utils/reglamento-format.util';

export type FiltroDocumentoReglamento = 'TODOS' | 'Estatuto' | 'Reglamento Interno';

export interface CatalogoReglamentoItem {
  raw: string;
  citaCorta: string;
  documento: 'Estatuto' | 'Reglamento Interno' | 'Normativa';
  articulo: string;
  inciso: string;
  seccion: string;
  cuerpo: string;
  searchIndex?: string;
}

interface CatalogoReglamentoIndexado {
  item: CatalogoReglamentoItem;
  citaFormateada: string;
  mostrarSeccion: boolean;
  searchIndex: string;
}

@Component({
  selector: 'app-modal-selector-reglamentos',
  templateUrl: './modal-selector-reglamentos.component.html',
  styleUrls: ['./modal-selector-reglamentos.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class ModalSelectorReglamentosComponent implements OnChanges, OnDestroy {
  @Input() abierto = false;
  @Input() tituloModal = 'Seleccionar Reglamento(s) Respaldante';
  @Input() subtituloModal = 'Podés seleccionar uno o varios artículos combinando el Estatuto y el Reglamento Interno.';
  @Input() mensajeVacio = 'Seleccioná al menos 1 artículo para respaldar la solicitud.';
  @Input() maxBusquedaLength = 100;

  private _catalogo: CatalogoReglamentoItem[] = [];
  @Input()
  get catalogo(): CatalogoReglamentoItem[] {
    return this._catalogo;
  }
  set catalogo(value: CatalogoReglamentoItem[]) {
    this._catalogo = value || [];
    this.reconstruirIndiceCatalogo();
    this.reconstruirSeleccionadosCache();
  }

  private _seleccionados: string[] = [];
  @Input()
  get seleccionados(): string[] {
    return this._seleccionados;
  }
  set seleccionados(value: string[]) {
    this._seleccionados = value ? [...value] : [];
    this.reconstruirSeleccionadosCache();
  }

  @Output() seleccionadosChange = new EventEmitter<string[]>();
  @Output() cerrar = new EventEmitter<void>();

  @ViewChild('modalDialog') modalDialogElement?: ElementRef<HTMLElement>;
  @ViewChild('modalBody') modalBodyElement?: ElementRef<HTMLElement>;
  @ViewChild('searchInput') searchInputElement?: ElementRef<HTMLInputElement>;

  private _filtroDocumento: FiltroDocumentoReglamento = 'TODOS';
  get filtroDocumento(): FiltroDocumentoReglamento {
    return this._filtroDocumento;
  }
  set filtroDocumento(value: FiltroDocumentoReglamento) {
    if (this._filtroDocumento !== value) {
      this._filtroDocumento = value;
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

  private catalogoIndexado: CatalogoReglamentoIndexado[] = [];
  private documentoPorRaw = new Map<string, 'Estatuto' | 'Reglamento Interno' | 'Normativa'>();
  private _filtradosIndexadosCache: CatalogoReglamentoIndexado[] | null = null;
  private _filtradosCache: CatalogoReglamentoItem[] | null = null;
  private seleccionadosSet = new Set<string>();

  countEstatuto = 0;
  countReglamentoInterno = 0;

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
        this.filtroTexto = '';
        this.filtroDocumento = 'TODOS';
        this.lockScroll();
        this.programarFocoInicial();
      } else {
        this.cancelarFocoInicial();
        this.unlockScroll();
        this.restaurarFocoPrevio();
      }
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
      if (this.modalBodyElement?.nativeElement) {
        this.modalBodyElement.nativeElement.scrollTop = 0;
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

  private formatCite(item: CatalogoReglamentoItem): string {
    const cite = (item.citaCorta || '').trim();
    const prefijo = `${item.documento} · `;
    return cite.startsWith(prefijo) ? cite.slice(prefijo.length) : cite;
  }

  private isSoloNumero(valor: string | null | undefined): boolean {
    return /^\d+$/.test((valor || '').trim());
  }

  private reconstruirIndiceCatalogo(): void {
    this.documentoPorRaw.clear();
    this.catalogoIndexado = this._catalogo.map(item => {
      this.documentoPorRaw.set(item.raw, item.documento);
      const searchIndex = item.searchIndex
        ? item.searchIndex
        : `${item.raw} ${item.citaCorta} ${item.cuerpo} ${item.seccion} art. ${item.articulo}`.toLowerCase();
      return {
        item,
        citaFormateada: this.formatCite(item),
        mostrarSeccion: Boolean(item.seccion && !this.isSoloNumero(item.seccion)),
        searchIndex
      };
    });
    this.invalidarFiltroCache();
  }

  private reconstruirSeleccionadosCache(): void {
    const set = new Set<string>();
    let estatuto = 0;
    let reglamentoInterno = 0;
    for (const raw of this._seleccionados) {
      if (!raw || set.has(raw)) {
        continue;
      }
      set.add(raw);
      const doc = this.documentoPorRaw.get(raw) ?? parseReglamentoCite(raw).documento;
      if (doc === 'Estatuto') {
        estatuto++;
      } else {
        reglamentoInterno++;
      }
    }
    this.seleccionadosSet = set;
    this.countEstatuto = estatuto;
    this.countReglamentoInterno = reglamentoInterno;
  }

  private invalidarFiltroCache(): void {
    this._filtradosIndexadosCache = null;
    this._filtradosCache = null;
  }

  setFiltroDocumento(doc: FiltroDocumentoReglamento): void {
    this.filtroDocumento = doc;
    this.cdr.markForCheck();
  }

  limpiarBusqueda(): void {
    this.filtroTexto = '';
    this.cdr.markForCheck();
  }

  esSeleccionado(raw: string): boolean {
    return this.seleccionadosSet.has(raw);
  }

  contarSeleccionadosPorDocumento(doc: 'Estatuto' | 'Reglamento Interno'): number {
    return doc === 'Estatuto' ? this.countEstatuto : this.countReglamentoInterno;
  }

  toggleReglamento(raw: string): void {
    const existe = this.seleccionadosSet.has(raw);
    const next = existe
      ? this._seleccionados.filter(r => r !== raw)
      : [...this._seleccionados, raw];
    this._seleccionados = next;
    this.reconstruirSeleccionadosCache();
    this.seleccionadosChange.emit([...next]);
    this.cdr.markForCheck();
  }

  limpiarSeleccion(): void {
    if (this._seleccionados.length === 0) {
      return;
    }
    this._seleccionados = [];
    this.reconstruirSeleccionadosCache();
    this.seleccionadosChange.emit([]);
    this.cdr.markForCheck();
  }

  onCerrar(): void {
    this.cancelarFocoInicial();
    this.unlockScroll();
    this.restaurarFocoPrevio();
    this.cerrar.emit();
  }

  onKeydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      this.onCerrar();
      return;
    }

    if (['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp'].includes(event.key)) {
      const delta = (
        event.key === 'ArrowDown' ? 40 :
        event.key === 'ArrowUp' ? -40 :
        event.key === 'PageDown' ? 200 : -200
      );
      if (this.modalBodyElement?.nativeElement) {
        this.modalBodyElement.nativeElement.scrollTop += delta;
      }
      event.preventDefault();
      event.stopPropagation();
    }
  }

  get articulosFiltradosIndexados(): CatalogoReglamentoIndexado[] {
    if (this._filtradosIndexadosCache !== null) {
      return this._filtradosIndexadosCache;
    }
    let resultado = this.catalogoIndexado;

    if (this._filtroDocumento !== 'TODOS') {
      resultado = resultado.filter(entry => entry.item.documento === this._filtroDocumento);
    }

    const q = this._filtroTexto.trim().toLowerCase();
    if (q) {
      resultado = resultado.filter(entry => entry.searchIndex.includes(q));
    }

    this._filtradosIndexadosCache = resultado;
    return resultado;
  }

  get articulosFiltrados(): CatalogoReglamentoItem[] {
    if (this._filtradosCache === null) {
      this._filtradosCache = this.articulosFiltradosIndexados.map(entry => entry.item);
    }
    return this._filtradosCache;
  }

  trackByIndexado(_index: number, entry: CatalogoReglamentoIndexado): string {
    return entry.item.raw;
  }
}
