import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Component } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { RouterTestingModule } from '@angular/router/testing';
import { Subject } from 'rxjs';

import { AdminLayoutComponent } from './admin-layout.component';

@Component({ selector: 'app-sidebar', template: '<div class="sidebar-wrapper"></div>' })
class SidebarStubComponent {}
@Component({ selector: 'app-navbar', template: '' })
class NavbarStubComponent {}
@Component({ selector: 'app-footer', template: '' })
class FooterStubComponent {}

describe('AdminLayoutComponent', () => {
  let component: AdminLayoutComponent;
  let fixture: ComponentFixture<AdminLayoutComponent>;

  beforeEach(async () => {
    document.body.classList.add('perfect-scrollbar-on');

    await TestBed.configureTestingModule({
      imports: [RouterTestingModule],
      declarations: [AdminLayoutComponent, SidebarStubComponent, NavbarStubComponent, FooterStubComponent]
    }).compileComponents();
  });

  beforeEach(() => {
    fixture = TestBed.createComponent(AdminLayoutComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  afterEach(() => {
    document.body.classList.remove('perfect-scrollbar-on', 'perfect-scrollbar-off');
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('no debe agregar perfect-scrollbar-on al body y debe removerlo defensivamente en ngOnInit', () => {
    expect(document.body.classList.contains('perfect-scrollbar-on')).toBeFalse();
    expect(document.body.classList.contains('perfect-scrollbar-off')).toBeFalse();
  });

  it('debe recortar (clamp) el scrollTop excedido de .main-panel al maximo valido ante window resize', () => {
    const elemMainPanel = fixture.nativeElement.querySelector('.main-panel') as HTMLElement;
    expect(elemMainPanel).toBeTruthy();

    let currentScrollTop = 2500;
    Object.defineProperty(elemMainPanel, 'scrollHeight', { value: 1200, configurable: true });
    Object.defineProperty(elemMainPanel, 'clientHeight', { value: 800, configurable: true });
    Object.defineProperty(elemMainPanel, 'scrollTop', {
      get: () => currentScrollTop,
      set: (val: number) => { currentScrollTop = val; },
      configurable: true
    });

    window.dispatchEvent(new Event('resize'));

    expect(currentScrollTop).toBe(400);
  });

  it('debe recortar scrollTop a 0 cuando scrollHeight es menor o igual a clientHeight tras resize', () => {
    const elemMainPanel = fixture.nativeElement.querySelector('.main-panel') as HTMLElement;
    let currentScrollTop = 900;
    Object.defineProperty(elemMainPanel, 'scrollHeight', { value: 600, configurable: true });
    Object.defineProperty(elemMainPanel, 'clientHeight', { value: 800, configurable: true });
    Object.defineProperty(elemMainPanel, 'scrollTop', {
      get: () => currentScrollTop,
      set: (val: number) => { currentScrollTop = val; },
      configurable: true
    });

    window.dispatchEvent(new Event('resize'));

    expect(currentScrollTop).toBe(0);
  });

  it('debe resetear el scroll del documento si window.scrollY es mayor a 0 tras resize', () => {
    const scrollToSpy = spyOn(window, 'scrollTo');
    Object.defineProperty(window, 'scrollY', { value: 120, configurable: true });

    window.dispatchEvent(new Event('resize'));

    expect(scrollToSpy).toHaveBeenCalledWith(0, 0);
    Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
  });

  it('debe completar destroy$ en ngOnDestroy y dejar de reaccionar a eventos resize', () => {
    const elemMainPanel = fixture.nativeElement.querySelector('.main-panel') as HTMLElement;
    let currentScrollTop = 1800;
    Object.defineProperty(elemMainPanel, 'scrollHeight', { value: 1200, configurable: true });
    Object.defineProperty(elemMainPanel, 'clientHeight', { value: 800, configurable: true });
    Object.defineProperty(elemMainPanel, 'scrollTop', {
      get: () => currentScrollTop,
      set: (val: number) => { currentScrollTop = val; },
      configurable: true
    });

    const destroySubject = (component as unknown as { destroy$: Subject<void> }).destroy$;
    fixture.destroy();

    expect(destroySubject.isStopped).toBeTrue();

    window.dispatchEvent(new Event('resize'));
    expect(currentScrollTop).toBe(1800);
  });

  it('debe resetear scrollTop de .main-panel y .sidebar-wrapper en NavigationEnd', () => {
    const router = TestBed.inject(Router);
    const elemMainPanel = fixture.nativeElement.querySelector('.main-panel') as HTMLElement;
    const elemSidebar = fixture.nativeElement.querySelector('.sidebar .sidebar-wrapper') as HTMLElement;

    let mainScrollTop = 500;
    let sidebarScrollTop = 150;
    Object.defineProperty(elemMainPanel, 'scrollTop', {
      get: () => mainScrollTop,
      set: (val: number) => { mainScrollTop = val; },
      configurable: true
    });
    Object.defineProperty(elemSidebar, 'scrollTop', {
      get: () => sidebarScrollTop,
      set: (val: number) => { sidebarScrollTop = val; },
      configurable: true
    });

    (router.events as unknown as Subject<unknown>).next(new NavigationEnd(1, '/reglamentos', '/reglamentos'));

    expect(mainScrollTop).toBe(0);
    expect(sidebarScrollTop).toBe(0);
  });
});
