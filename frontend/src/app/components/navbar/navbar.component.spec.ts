import { Location } from '@angular/common';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { async, ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { RouterTestingModule } from '@angular/router/testing';

import { AuthService } from '../../services/auth.service';
import { TribunalDataService } from '../../services/tribunal-data.service';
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

    pathSpy.and.returnValue('/403');
    expect(component.getTitle()).toBe('Acceso Denegado');

    pathSpy.and.returnValue('/acceso-denegado');
    expect(component.getTitle()).toBe('Acceso Denegado');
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

  it('renderiza aveit-navbar-mobile-actions fuera de .navbar-collapse con tema y cierre de sesión, sin búsqueda ni notificaciones ficticias', () => {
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

    const host: HTMLElement = fixture.nativeElement;
    const collapse = host.querySelector('.navbar-collapse');
    const mobileActions = host.querySelector('.aveit-navbar-mobile-actions');

    expect(mobileActions).toBeTruthy();
    expect(collapse?.contains(mobileActions)).toBeFalse();
    expect(mobileActions?.classList.contains('d-lg-none')).toBeTrue();
    expect(host.querySelector('form.navbar-form')).toBeNull();
    expect(host.querySelector('a[href="javascript:void(0)"]')).toBeNull();
    expect(host.textContent).not.toContain('EXP-001/2026');

    const themeBtn = mobileActions?.querySelector('.aveit-navbar-theme-btn') as HTMLButtonElement | null;
    const sesionBtn = mobileActions?.querySelector('.aveit-navbar-session-btn') as HTMLButtonElement | null;
    const logoutBtn = mobileActions?.querySelector('.aveit-navbar-logout-btn') as HTMLButtonElement | null;

    expect(themeBtn).toBeTruthy();
    expect(sesionBtn).toBeTruthy();
    expect(sesionBtn?.textContent).toContain('N° 74907');
    expect(logoutBtn).toBeTruthy();
    expect(logoutBtn?.textContent).toContain('Cerrar sesión');
    expect(mobileActions?.textContent).toContain('Senior');
  });

  it('abre y cierra el menú desplegable móvil de sesión por clic, Escape y clic fuera', () => {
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

    const sesionBtn = fixture.nativeElement.querySelector('#navbarMobileSesionBtn') as HTMLButtonElement;

    sesionBtn.click();
    fixture.detectChanges();
    expect(component.sesionMenuAbierto).toBeTrue();

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();
    expect(component.sesionMenuAbierto).toBeFalse();

    sesionBtn.click();
    fixture.detectChanges();
    expect(component.sesionMenuAbierto).toBeTrue();

    document.body.click();
    fixture.detectChanges();
    expect(component.sesionMenuAbierto).toBeFalse();
  });

  it('cierra el drawer móvil con Escape y al redimensionar a desktop (>= 992px)', () => {
    const mainPanel = document.createElement('div');
    mainPanel.className = 'main-panel';
    document.body.appendChild(mainPanel);
    try {
      component.sidebarToggle();
      expect(document.body.classList.contains('nav-open')).toBeTrue();
      expect(component.mobile_menu_visible).toBe(1);

      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
      expect(document.body.classList.contains('nav-open')).toBeFalse();
      expect(component.mobile_menu_visible).toBe(0);
      expect(mainPanel.querySelector('.close-layer')).toBeNull();

      component.sidebarToggle();
      expect(document.body.classList.contains('nav-open')).toBeTrue();
      spyOnProperty(window, 'innerWidth', 'get').and.returnValue(1440);
      component.onWindowResize();
      expect(document.body.classList.contains('nav-open')).toBeFalse();
      expect(component.mobile_menu_visible).toBe(0);
    } finally {
      mainPanel.remove();
      document.body.classList.remove('nav-open');
      document.body.classList.remove('modal-open-scroll-lock');
      document.documentElement.classList.remove('modal-open-scroll-lock');
    }
  });

  it('alterna el tema desde el botón móvil', () => {
    const dataService = TestBed.inject(TribunalDataService);
    const spy = spyOn(dataService, 'toggleDarkMode');
    const themeBtn = fixture.nativeElement.querySelector('.aveit-navbar-mobile-actions .aveit-navbar-theme-btn') as HTMLButtonElement;
    themeBtn.click();
    expect(spy).toHaveBeenCalled();
  });

  it('cerrarSesion invoca auth.logout() y navega a /login', () => {
    const authService = TestBed.inject(AuthService);
    const router = TestBed.inject(Router);
    const logoutSpy = spyOn(authService, 'logout');
    const navSpy = spyOn(router, 'navigate').and.returnValue(Promise.resolve(true));

    component.cerrarSesion();

    expect(logoutSpy).toHaveBeenCalled();
    expect(navSpy).toHaveBeenCalledWith(['/login']);
  });
});
