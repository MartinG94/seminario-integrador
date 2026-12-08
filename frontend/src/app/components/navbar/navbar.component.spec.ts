import { Location } from '@angular/common';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { async, ComponentFixture, TestBed } from '@angular/core/testing';
import { RouterTestingModule } from '@angular/router/testing';

import { NavbarComponent } from './navbar.component';

describe('NavbarComponent', () => {
  let component: NavbarComponent;
  let fixture: ComponentFixture<NavbarComponent>;

  beforeEach(async(() => {
    TestBed.configureTestingModule({
      imports: [ HttpClientTestingModule, RouterTestingModule ],
      declarations: [ NavbarComponent ]
    })
    .compileComponents();
  }));

  beforeEach(() => {
    fixture = TestBed.createComponent(NavbarComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('muestra numero_socio cuando está definido y — como fallback', () => {
    component.perfil = {
      legajo: '99999',
      numero_socio: 74907,
      first_name: 'Lucas',
      last_name: 'Gastiaburu',
      email: '74907@aveit.test',
      role: 'SOCIO',
      category: 'ACTIVE',
      category_display: 'Socio Activo',
      subcomision: 'Cómputos'
    };
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('N° 74907 · Socio');
    expect(fixture.nativeElement.textContent).toContain('Número de Socio 74907');
    expect(fixture.nativeElement.textContent).toContain('Senior');

    component.perfil = { ...component.perfil, numero_socio: null };
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('N° — · Socio');
    expect(fixture.nativeElement.textContent).toContain('Número de Socio —');
  });

  it('m-12: resuelve título Mis documentos y Eventos & Asistencia en todas las rutas alias', () => {
    const location = TestBed.inject(Location);
    const pathSpy = spyOn(location, 'path');

    pathSpy.and.returnValue('/mis-convocatorias');
    expect(component.getTitle()).toBe('Mis documentos');

    pathSpy.and.returnValue('/mis-expedientes');
    expect(component.getTitle()).toBe('Mis documentos');

    pathSpy.and.returnValue('/mis-expedientes/42');
    expect(component.getTitle()).toBe('Mis documentos');

    pathSpy.and.returnValue('/eventos');
    expect(component.getTitle()).toBe('Eventos & Asistencia');

    pathSpy.and.returnValue('/asistencia-evento');
    expect(component.getTitle()).toBe('Eventos & Asistencia');
  });

  it('rastrea activeLayerElement en sidebarToggle y limpia en ngOnDestroy sin errores', () => {
    const mainPanel = document.createElement('div');
    mainPanel.className = 'main-panel';
    document.body.appendChild(mainPanel);
    try {
      component.sidebarToggle();
      const layer = mainPanel.querySelector('.close-layer') as HTMLElement | null;
      expect(layer).not.toBeNull();
      expect(layer?.onclick).not.toBeNull();

      component.ngOnDestroy();
      expect(layer?.onclick).toBeNull();
    } finally {
      mainPanel.remove();
      document.body.classList.remove('nav-open');
    }
  });

  it('B7: usa aveit-navbar-brand sin clase fija text-dark en el título del navbar', () => {
    const brand = fixture.nativeElement.querySelector('.navbar-brand') as HTMLElement;
    expect(brand.classList.contains('aveit-navbar-brand')).toBeTrue();
    expect(brand.classList.contains('text-dark')).toBeFalse();
  });
});
