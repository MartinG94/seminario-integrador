import { ComponentFixture, discardPeriodicTasks, fakeAsync, flush, TestBed, tick } from '@angular/core/testing';
import { ReactiveFormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { OverlayContainer } from '@angular/cdk/overlay';
import { of } from 'rxjs';
import { SocioBusquedaEventoDTO } from '../../../../models/evento.model';
import { EventoService } from '../../../../services/evento.service';
import { NotificationService } from '../../../../services/notification.service';
import { SocioAutocompleteComponent } from './socio-autocomplete.component';

describe('SocioAutocompleteComponent', () => {
  let fixture: ComponentFixture<SocioAutocompleteComponent>;
  let component: SocioAutocompleteComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let overlayContainer: OverlayContainer;

  const mockSocios: SocioBusquedaEventoDTO[] = [
    {
      id: 11,
      numero_socio: 1205,
      first_name: 'Sofía',
      last_name: 'Alvarez',
      grupo: 'G62',
      social_year: 1,
      subcomision: 'Eventos',
    },
    {
      id: 12,
      numero_socio: 1008,
      first_name: 'Marcos',
      last_name: 'Benitez',
      grupo: 'G58',
      social_year: 5,
      subcomision: 'Cómputos',
    },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['buscarSocios']);
    const notifSpy = jasmine.createSpyObj('NotificationService', ['error']);

    await TestBed.configureTestingModule({
      imports: [
        ReactiveFormsModule,
        MatAutocompleteModule,
        MatFormFieldModule,
        MatInputModule,
        NoopAnimationsModule,
      ],
      declarations: [SocioAutocompleteComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notifSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(SocioAutocompleteComponent);
    component = fixture.componentInstance;
    overlayContainer = TestBed.inject(OverlayContainer);
    fixture.detectChanges();
  });

  it('consulta buscarSocios con debounce, muestra Número de Socio y Senior/Junior sin términos prohibidos y emite selección', fakeAsync(() => {
    eventoServiceSpy.buscarSocios.and.returnValue(
      of({
        count: 2,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: mockSocios,
      })
    );

    const emitted: SocioBusquedaEventoDTO[] = [];
    component.socioSelected.subscribe((s) => emitted.push(s));

    const input: HTMLInputElement = fixture.nativeElement.querySelector('input');
    input.dispatchEvent(new Event('focusin'));
    component.searchControl.setValue('Alva');
    tick(350);
    fixture.detectChanges();

    expect(eventoServiceSpy.buscarSocios).toHaveBeenCalledWith('Alva');
    const text = overlayContainer.getContainerElement().textContent || '';
    expect(text).toContain('Alvarez, Sofía');
    expect(text).toContain('Número de Socio: 1205');
    expect(text).toContain('Junior');
    expect(text).toContain('Senior');
    expect(text.toLowerCase()).not.toContain('legajo');
    expect(text.toLowerCase()).not.toContain('pasivo');
    expect(text.toLowerCase()).not.toContain('activo');

    component.onSelect({ option: { value: mockSocios[0] } } as never);
    expect(emitted).toEqual([mockSocios[0]]);
    flush();
    discardPeriodicTasks();
  }));

  it('m-14: clasifica Senior solo en años 3 a 6, Junior en 1 a 2 y oculta null o >= 7 sin separador colgante', fakeAsync(() => {
    expect(component.categoriaSocio(1)).toBe('Junior');
    expect(component.categoriaSocio(2)).toBe('Junior');
    expect(component.categoriaSocio(3)).toBe('Senior');
    expect(component.categoriaSocio(6)).toBe('Senior');
    expect(component.categoriaSocio(7)).toBe('');
    expect(component.categoriaSocio(0)).toBe('');
    expect(component.categoriaSocio(null)).toBe('');
    expect(component.categoriaSocio(undefined)).toBe('');

    eventoServiceSpy.buscarSocios.and.returnValue(
      of({
        count: 2,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: [
          {
            id: 21,
            numero_socio: 1301,
            first_name: 'Lucía',
            last_name: 'Rojas',
            grupo: 'G64',
            social_year: null,
            subcomision: null,
          },
          {
            id: 22,
            numero_socio: 1002,
            first_name: 'Carlos',
            last_name: 'Vega',
            grupo: 'G54',
            social_year: 8,
            subcomision: null,
          },
        ],
      })
    );

    const input: HTMLInputElement = fixture.nativeElement.querySelector('input');
    input.dispatchEvent(new Event('focusin'));
    component.searchControl.setValue('Rojas');
    tick(350);
    fixture.detectChanges();

    const metas = Array.from(
      overlayContainer.getContainerElement().querySelectorAll('.aveit-socio-opt__meta')
    ).map((el) => (el.textContent || '').trim());
    expect(metas.length).toBe(2);
    expect(metas[0]).toBe('Número de Socio: 1301 · G64');
    expect(metas[1]).toBe('Número de Socio: 1002 · G54');

    flush();
    discardPeriodicTasks();
  }));

  it('m-14: permite volver a buscar exactamente el mismo término luego de seleccionar un socio', fakeAsync(() => {
    eventoServiceSpy.buscarSocios.and.returnValue(
      of({
        count: 1,
        total_pages: 1,
        current_page: 1,
        page_size: 20,
        next: null,
        previous: null,
        results: [mockSocios[0]],
      })
    );

    component.searchControl.setValue('Alva');
    tick(350);
    expect(eventoServiceSpy.buscarSocios).toHaveBeenCalledTimes(1);

    component.onSelect({ option: { value: mockSocios[0] } } as never);
    tick(50);

    component.searchControl.setValue('Alva');
    tick(350);
    expect(eventoServiceSpy.buscarSocios).toHaveBeenCalledTimes(2);

    flush();
    discardPeriodicTasks();
  }));

  it('F8: el texto del socio elegido usa «Número de Socio» y no «N°»', () => {
    const texto = component.displayFn({
      id: 1,
      numero_socio: 1205,
      first_name: 'Ana',
      last_name: 'Pérez',
      grupo: 'G58',
      social_year: 4,
      subcomision: null,
    });
    expect(texto).toBe('Pérez, Ana (Número de Socio: 1205)');
  });
});
