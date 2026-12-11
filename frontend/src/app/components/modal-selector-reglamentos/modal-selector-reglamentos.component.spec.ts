import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { A11yModule } from '@angular/cdk/a11y';
import { SimpleChange } from '@angular/core';
import {
  CatalogoReglamentoItem,
  ModalSelectorReglamentosComponent
} from './modal-selector-reglamentos.component';
import { ModalScrollLockService } from '../../services/modal-scroll-lock.service';

describe('ModalSelectorReglamentosComponent', () => {
  let component: ModalSelectorReglamentosComponent;
  let fixture: ComponentFixture<ModalSelectorReglamentosComponent>;
  let scrollLockServiceSpy: jasmine.SpyObj<ModalScrollLockService>;

  const mockCatalogo: CatalogoReglamentoItem[] = [
    {
      raw: 'Estatuto - Art. 14 Inc. a: Es deber de todo socio activo asistir a las asambleas.',
      citaCorta: 'Estatuto · Art. 14 Inc. a',
      documento: 'Estatuto',
      articulo: '14',
      inciso: 'a',
      seccion: 'Deberes y derechos',
      cuerpo: 'Es deber de todo socio activo asistir a las asambleas.'
    },
    {
      raw: 'Estatuto - Art. 25: Obligaciones generales del socio.',
      citaCorta: 'Estatuto · Art. 25',
      documento: 'Estatuto',
      articulo: '25',
      inciso: '',
      seccion: '25',
      cuerpo: 'Obligaciones generales del socio.'
    },
    {
      raw: 'Reglamento Interno - Art. 5: Puntualidad en reuniones de subcomisión.',
      citaCorta: 'Reglamento Interno · Art. 5',
      documento: 'Reglamento Interno',
      articulo: '5',
      inciso: '',
      seccion: 'Reuniones',
      cuerpo: 'Puntualidad en reuniones de subcomisión.'
    }
  ];

  beforeEach(async () => {
    scrollLockServiceSpy = jasmine.createSpyObj('ModalScrollLockService', ['lock', 'unlock']);

    await TestBed.configureTestingModule({
      imports: [FormsModule, A11yModule],
      declarations: [ModalSelectorReglamentosComponent],
      providers: [
        { provide: ModalScrollLockService, useValue: scrollLockServiceSpy }
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(ModalSelectorReglamentosComponent);
    component = fixture.componentInstance;
  });

  it('debe crearse correctamente', () => {
    expect(component).toBeTruthy();
  });

  it('bloquea el scroll al abrirse, enfoca el buscador y desbloquea/restaura foco al cerrarse', fakeAsync(() => {
    const disparador = document.createElement('button');
    document.body.appendChild(disparador);
    disparador.focus();

    component.catalogo = mockCatalogo;
    component.abierto = true;
    component.ngOnChanges({ abierto: new SimpleChange(false, true, true) });
    fixture.detectChanges();
    tick();

    expect(scrollLockServiceSpy.lock).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(component.searchInputElement!.nativeElement);

    component.abierto = false;
    component.ngOnChanges({ abierto: new SimpleChange(true, false, false) });
    fixture.detectChanges();
    tick();

    expect(scrollLockServiceSpy.unlock).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(disparador);
    disparador.remove();
  }));

  it('desbloquea el scroll al destruirse si estaba abierto', () => {
    component.abierto = true;
    component.ngOnChanges({ abierto: new SimpleChange(false, true, true) });
    expect(scrollLockServiceSpy.lock).toHaveBeenCalledTimes(1);

    component.ngOnDestroy();
    expect(scrollLockServiceSpy.unlock).toHaveBeenCalledTimes(1);
  });

  it('aplica maxlength="100" por defecto en la barra de búsqueda', () => {
    component.catalogo = mockCatalogo;
    component.abierto = true;
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector('input.search-input-modal') as HTMLInputElement;
    expect(input).toBeTruthy();
    expect(input.getAttribute('maxlength')).toBe('100');
  });

  it('filtra por pestañas TODOS, Estatuto y Reglamento Interno y por texto', () => {
    component.catalogo = mockCatalogo;
    component.abierto = true;
    fixture.detectChanges();

    expect(component.articulosFiltrados.length).toBe(3);

    component.setFiltroDocumento('Estatuto');
    expect(component.articulosFiltrados.length).toBe(2);

    component.setFiltroDocumento('Reglamento Interno');
    expect(component.articulosFiltrados.length).toBe(1);
    expect(component.articulosFiltrados[0].articulo).toBe('5');

    component.setFiltroDocumento('TODOS');
    component.filtroTexto = 'asambleas';
    expect(component.articulosFiltrados.length).toBe(1);
    expect(component.articulosFiltrados[0].articulo).toBe('14');

    component.limpiarBusqueda();
    expect(component.articulosFiltrados.length).toBe(3);
  });

  it('omite secciones puramente numéricas y quita el prefijo del documento en la cita formateada', () => {
    component.catalogo = mockCatalogo;
    const indexados = component.articulosFiltradosIndexados;

    expect(indexados[0].citaFormateada).toBe('Art. 14 Inc. a');
    expect(indexados[0].mostrarSeccion).toBeTrue();
    expect(indexados[1].citaFormateada).toBe('Art. 25');
    expect(indexados[1].mostrarSeccion).toBeFalse();
  });

  it('emite seleccionadosChange al alternar artículos y al limpiar selección, manteniendo contadores por documento', () => {
    component.catalogo = mockCatalogo;
    const emisiones: string[][] = [];
    component.seleccionadosChange.subscribe(v => emisiones.push(v));

    component.toggleReglamento(mockCatalogo[0].raw);
    component.toggleReglamento(mockCatalogo[2].raw);

    expect(component.contarSeleccionadosPorDocumento('Estatuto')).toBe(1);
    expect(component.contarSeleccionadosPorDocumento('Reglamento Interno')).toBe(1);
    expect(emisiones[emisiones.length - 1]).toEqual([mockCatalogo[0].raw, mockCatalogo[2].raw]);

    component.toggleReglamento(mockCatalogo[0].raw);
    expect(component.contarSeleccionadosPorDocumento('Estatuto')).toBe(0);
    expect(component.contarSeleccionadosPorDocumento('Reglamento Interno')).toBe(1);

    component.limpiarSeleccion();
    expect(component.seleccionados).toEqual([]);
    expect(component.countEstatuto).toBe(0);
    expect(component.countReglamentoInterno).toBe(0);
    expect(emisiones[emisiones.length - 1]).toEqual([]);
  });

  it('cierra al presionar Escape y desplaza el cuerpo con flechas', () => {
    component.catalogo = mockCatalogo;
    component.abierto = true;
    fixture.detectChanges();

    const cerrarSpy = spyOn(component.cerrar, 'emit');
    const bodyEl = component.modalBodyElement!.nativeElement;
    let scrollValue = 100;
    Object.defineProperty(bodyEl, 'scrollTop', {
      get: () => scrollValue,
      set: (v: number) => { scrollValue = v; },
      configurable: true
    });

    component.onKeydown(new KeyboardEvent('keydown', { key: 'ArrowDown', cancelable: true }));
    expect(bodyEl.scrollTop).toBe(140);

    component.onKeydown(new KeyboardEvent('keydown', { key: 'ArrowUp', cancelable: true }));
    expect(bodyEl.scrollTop).toBe(100);

    component.onKeydown(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }));
    expect(cerrarSpy).toHaveBeenCalledTimes(1);
  });

  it('cierra al hacer clic en el backdrop y permanece abierto al hacer clic dentro del diálogo', () => {
    component.catalogo = mockCatalogo;
    component.abierto = true;
    fixture.detectChanges();

    const cerrarSpy = spyOn(component.cerrar, 'emit');
    const dialogEl = fixture.nativeElement.querySelector('.modal-reglamentos-dialog') as HTMLElement;
    const backdropEl = fixture.nativeElement.querySelector('.modal-reglamentos-backdrop') as HTMLElement;

    dialogEl.click();
    expect(cerrarSpy).not.toHaveBeenCalled();

    backdropEl.click();
    expect(cerrarSpy).toHaveBeenCalledTimes(1);
  });

  it('usa cdkTrapFocus, input type="search" y contraste WCAG AA en cabecera', () => {
    component.catalogo = mockCatalogo;
    component.abierto = true;
    fixture.detectChanges();

    const dialogEl = fixture.nativeElement.querySelector('.modal-reglamentos-dialog') as HTMLElement;
    const searchInput = fixture.nativeElement.querySelector('input.search-input-modal') as HTMLInputElement;
    expect(dialogEl.hasAttribute('cdkTrapFocus')).toBeTrue();
    expect(searchInput.type).toBe('search');
    expect(fixture.nativeElement.querySelector('.text-white-50')).toBeNull();
    expect(fixture.nativeElement.querySelectorAll('.text-white-85').length).toBeGreaterThan(0);
  });
});
