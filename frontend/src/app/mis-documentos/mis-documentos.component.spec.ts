import { NO_ERRORS_SCHEMA } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { ActivatedRoute, Router } from '@angular/router';
import { of } from 'rxjs';
import { MisDocumentosComponent } from './mis-documentos.component';

describe('MisDocumentosComponent', () => {
  let fixture: ComponentFixture<MisDocumentosComponent>;
  let component: MisDocumentosComponent;
  let routeData: { tab?: string };
  let routerUrl: string;

  beforeEach(async () => {
    routeData = {};
    routerUrl = '/mis-documentos';

    await TestBed.configureTestingModule({
      imports: [CommonModule],
      declarations: [MisDocumentosComponent],
      providers: [
        { provide: ActivatedRoute, useValue: { data: of(routeData) } },
        {
          provide: Router,
          useValue: {
            get url(): string {
              return routerUrl;
            },
          },
        },
      ],
      schemas: [NO_ERRORS_SCHEMA],
    }).compileComponents();
  });

  function init(): void {
    fixture = TestBed.createComponent(MisDocumentosComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('inicia en Mis expedientes por defecto y embebe app-mis-expedientes (RF-73)', () => {
    init();
    expect(component.tabActiva).toBe('expedientes');
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('app-mis-expedientes')).toBeTruthy();
    expect(root.querySelector('app-mis-convocatorias')).toBeNull();
  });

  it('inicia en Mis convocatorias cuando la ruta lo indica (RF-40)', () => {
    routeData.tab = 'convocatorias';
    init();
    expect(component.tabActiva).toBe('convocatorias');
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('app-mis-convocatorias')).toBeTruthy();
  });

  it('«Ver expediente» cambia a Mis expedientes y le indica qué expediente resaltar (RF-71, prototipo PR-3)', () => {
    routeData.tab = 'convocatorias';
    init();
    component.irAMisExpedientes({ id: 901, numero: '10/2026' });
    fixture.detectChanges();

    expect(component.tabActiva).toBe('expedientes');
    const hijo = fixture.debugElement.query(By.css('app-mis-expedientes'));
    expect(hijo).toBeTruthy();
    expect(hijo.properties['resaltarExpediente']).toEqual({ id: 901, numero: '10/2026' });
  });

  it('al volver a Mis expedientes por la pestaña no repite el resaltado', () => {
    routeData.tab = 'convocatorias';
    init();
    component.irAMisExpedientes({ id: 901, numero: '10/2026' });
    component.seleccionarTab('convocatorias');
    component.seleccionarTab('expedientes');
    fixture.detectChanges();

    const hijo = fixture.debugElement.query(By.css('app-mis-expedientes'));
    expect(hijo.properties['resaltarExpediente']).toBeNull();
  });

  it('M7 y m-19: no renderiza h2 propio, enlaza aria-controls y soporta navegación por flechas entre pestañas', () => {
    init();
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('h2')).toBeNull();
    expect(root.querySelector('.aveit-docs-header')).toBeNull();

    const btnExp = root.querySelector('#tab-btn-expedientes') as HTMLButtonElement;
    const btnConv = root.querySelector('#tab-btn-convocatorias') as HTMLButtonElement;
    // F11: solo la pestaña activa referencia un panel, y ese panel existe en el DOM.
    const panelExpId = btnExp.getAttribute('aria-controls');
    expect(panelExpId).toBe('panel-expedientes');
    expect(btnConv.getAttribute('aria-controls')).toBeNull();
    expect(root.querySelector(`#${panelExpId}[role="tabpanel"]`)).not.toBeNull();

    btnExp.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    fixture.detectChanges();
    expect(component.tabActiva).toBe('convocatorias');
    const panelConvId = btnConv.getAttribute('aria-controls');
    expect(panelConvId).toBe('panel-convocatorias');
    expect(btnExp.getAttribute('aria-controls')).toBeNull();
    expect(root.querySelector(`#${panelConvId}[role="tabpanel"]`)).not.toBeNull();

    btnConv.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    fixture.detectChanges();
    expect(component.tabActiva).toBe('expedientes');
  });
  it('V1: no muestra una leyenda propia; las pestañas son lo primero de la vista, como en el resto del sistema', () => {
    init();
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('.aveit-docs-subtitle')).toBeNull();
    expect(root.textContent).not.toContain('Consultá tus expedientes disciplinarios');
    const contenedor = root.querySelector('.container-fluid') as HTMLElement;
    expect(contenedor.firstElementChild?.getAttribute('role')).toBe('tablist');
  });

  it('V1: a 375 px las dos pestañas comparten un solo renglón', () => {
    init();
    const root: HTMLElement = fixture.nativeElement;
    // 375 px de pantalla menos el padding lateral del contenedor de la página.
    const tablist = root.querySelector('[role="tablist"]') as HTMLElement;
    tablist.style.width = '315px';
    const [exp, conv] = Array.from(tablist.querySelectorAll('[role="tab"]')) as HTMLElement[];
    expect(Math.round(exp.getBoundingClientRect().top)).toBe(Math.round(conv.getBoundingClientRect().top));
    expect(conv.getBoundingClientRect().right).toBeLessThanOrEqual(tablist.getBoundingClientRect().right + 0.5);
  });
});
