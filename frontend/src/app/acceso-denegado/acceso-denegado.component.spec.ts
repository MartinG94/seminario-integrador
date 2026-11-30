import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RouterTestingModule } from '@angular/router/testing';
import { AccesoDenegadoComponent } from './acceso-denegado.component';

describe('AccesoDenegadoComponent', () => {
  let component: AccesoDenegadoComponent;
  let fixture: ComponentFixture<AccesoDenegadoComponent>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      declarations: [AccesoDenegadoComponent],
      imports: [RouterTestingModule],
    }).compileComponents();
  });

  beforeEach(() => {
    fixture = TestBed.createComponent(AccesoDenegadoComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('debe crearse correctamente', () => {
    expect(component).toBeTruthy();
  });

  it('muestra el encabezado h1 de Acceso Denegado (403) y enlace a /mis-expedientes', () => {
    const compiled = fixture.nativeElement as HTMLElement;
    const heading = compiled.querySelector('h1.card-title');
    const link = compiled.querySelector('a');
    expect(heading?.textContent).toContain('Acceso Denegado (403)');
    expect(link?.textContent).toContain('Volver a Mis Expedientes');
    expect(link?.getAttribute('href')).toBe('/mis-expedientes');
    expect(compiled.querySelector('i.material-icons')?.getAttribute('aria-hidden')).toBe('true');
  });
});
