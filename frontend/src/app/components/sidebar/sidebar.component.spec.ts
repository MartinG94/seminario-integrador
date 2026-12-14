import { Component } from '@angular/core';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { async, ComponentFixture, TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { RouterTestingModule } from '@angular/router/testing';

import { AuthService } from '../../services/auth.service';
import { EventoService } from '../../services/evento.service';
import { ROUTES, SidebarComponent } from './sidebar.component';

@Component({ template: '' })
class DummyRouteComponent {}

describe('SidebarComponent', () => {
  let component: SidebarComponent;
  let fixture: ComponentFixture<SidebarComponent>;

  beforeEach(async(() => {
    TestBed.configureTestingModule({
      imports: [
        HttpClientTestingModule,
        RouterTestingModule.withRoutes([
          { path: 'mis-documentos', component: DummyRouteComponent },
          { path: 'mis-convocatorias', component: DummyRouteComponent },
          { path: 'mis-expedientes', component: DummyRouteComponent },
          { path: 'eventos-asistencia', component: DummyRouteComponent },
          { path: 'eventos', component: DummyRouteComponent },
        ]),
      ],
      declarations: [SidebarComponent, DummyRouteComponent],
    })
    .compileComponents();
  }));

  beforeEach(() => {
    fixture = TestBed.createComponent(SidebarComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('oculta Gestionar Expedientes para un socio ordinario', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('SOCIO'));
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).not.toContain('Gestionar Expedientes');
  });

  it('muestra Gestionar Expedientes para miembros del TD y CD', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).toContain('Gestionar Expedientes');
  });

  it('incluye Reportes & Balance y Eventos & Asistencia en el menú de Tribunal', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).toContain('Reportes & Balance');
    expect(titulos).toContain('Eventos & Asistencia');
  });

  it('oculta Crear Expediente para un socio ordinario', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('SOCIO'));
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).not.toContain('Crear Expediente');
  });

  it('muestra Crear Expediente para autoridades procesales', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('CD'));
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).toContain('Crear Expediente');
  });

  it('muestra Administración sólo al rol ADMIN', () => {
    const authService = TestBed.inject(AuthService);
    const spy = spyOn(authService, 'tieneRol').and.callFake((...roles) => roles.includes('TD'));
    component.actualizarMenu();
    expect(component.menuItems.map(m => m.title)).not.toContain('Administración');

    spy.and.callFake((...roles) => roles.includes('ADMIN'));
    component.actualizarMenu();
    expect(component.menuItems.map(m => m.title)).toContain('Administración');
    expect(ROUTES.find(item => item.path === '/admin/parametros')?.roles).toEqual(['ADMIN']);
  });

  it('declara los roles procesales para Crear Expediente', () => {
    const route = ROUTES.find(item => item.path === '/solicitar-puntos');
    expect(route?.roles).toEqual(['AUTORIDAD_SC', 'REVISORES', 'CD', 'TD']);
  });

  it('incluye Crear Expediente en el menu para un rol autorizado', () => {
    const authService = TestBed.inject(AuthService);
    spyOn(authService, 'tieneRol').and.returnValue(true);
    component.actualizarMenu();
    const titulos = component.menuItems.map(m => m.title);
    expect(titulos).toContain('Crear Expediente');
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
    expect(fixture.nativeElement.querySelector('.user-role')?.textContent).toContain('N° de Socio 74907 · Socio');

    component.perfil = { ...component.perfil, numero_socio: null };
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.user-role')?.textContent).toContain('N° de Socio — · Socio');
  });

  it('m-12: marca activo el ítem del menú en rutas alias (/mis-convocatorias, /mis-expedientes, /eventos)', async () => {
    const authService = TestBed.inject(AuthService);
    const router = TestBed.inject(Router);
    spyOn(authService, 'tieneRol').and.returnValue(true);
    component.actualizarMenu();

    await fixture.ngZone!.run(() => router.navigateByUrl('/mis-convocatorias'));
    fixture.detectChanges();
    let activeText = (fixture.nativeElement.querySelector('li.active')?.textContent || '').trim();
    expect(activeText).toContain('Mis documentos');

    await fixture.ngZone!.run(() => router.navigateByUrl('/eventos'));
    fixture.detectChanges();
    activeText = (fixture.nativeElement.querySelector('li.active')?.textContent || '').trim();
    expect(activeText).toContain('Eventos & Asistencia');
  });

  it('F11: identifica los ítems del menú por su ruta o título para trackBy', () => {
    expect(component.trackByRuta(0, { path: '/eventos-asistencia' } as never)).toBe('/eventos-asistencia');
    expect(component.trackByTitulo(0, { title: 'Biblioteca' } as never)).toBe('Biblioteca');
  });

  it('al hacer clic en Eventos & Asistencia estando ya activo solicita volver al listado', async () => {
    const router = TestBed.inject(Router);
    const eventoService = TestBed.inject(EventoService);
    const spy = spyOn(eventoService, 'solicitarVolverAlListado');

    await fixture.ngZone!.run(() => router.navigateByUrl('/eventos-asistencia'));
    const eventosItem = ROUTES.find((r) => r.path === '/eventos-asistencia')!;
    component.onMenuItemClick(eventosItem);
    expect(spy).toHaveBeenCalledTimes(1);
  });
});
