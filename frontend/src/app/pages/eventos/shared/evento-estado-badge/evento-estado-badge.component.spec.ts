import { ComponentFixture, TestBed } from '@angular/core/testing';
import { CommonModule } from '@angular/common';
import { EventoEstadoBadgeComponent } from './evento-estado-badge.component';

describe('EventoEstadoBadgeComponent', () => {
  let fixture: ComponentFixture<EventoEstadoBadgeComponent>;
  let component: EventoEstadoBadgeComponent;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [CommonModule],
      declarations: [EventoEstadoBadgeComponent],
    }).compileComponents();

    fixture = TestBed.createComponent(EventoEstadoBadgeComponent);
    component = fixture.componentInstance;
  });

  function render(tipo: 'evento' | 'asistencia', estado: string): HTMLElement {
    fixture = TestBed.createComponent(EventoEstadoBadgeComponent);
    component = fixture.componentInstance;
    component.tipo = tipo;
    component.estado = estado;
    fixture.detectChanges();
    return fixture.nativeElement;
  }

  it('RF-6: muestra cada estado del evento solo con su nombre claro y su color, sin íconos', () => {
    const casos: Array<[string, string, string]> = [
      ['CREADO', 'Creado', 'muted'],
      ['NOTIFICADO', 'Notificado', 'info'],
      ['ABIERTO', 'Falta hora de fin', 'warning'],
      ['EN_CURSO', 'En curso', 'primary'],
      ['FINALIZADO', 'Finalizado', 'success'],
      ['ANULADO', 'Anulado', 'danger'],
    ];

    for (const [estado, texto, variante] of casos) {
      const root = render('evento', estado);
      expect(root.textContent?.trim()).toBe(texto);
      expect(root.querySelector('.material-icons')).toBeNull();
      expect(root.querySelector(`.aveit-estado-badge--${variante}`)).not.toBeNull();
    }
  });

  it('RF-6: los estados de asistencia tampoco llevan íconos (Sin registro no muestra un «?»)', () => {
    for (const [estado, texto] of [['SIN_REGISTRO', 'Sin registro'], ['PRESENTE', 'Presente'], ['AUSENTE', 'Ausente']]) {
      const root = render('asistencia', estado);
      expect(root.textContent?.trim()).toBe(texto);
      expect(root.querySelector('.material-icons')).toBeNull();
    }
  });

  it('renderiza los estados de asistencia incluido SIN_REGISTRO', () => {
    component.tipo = 'asistencia';
    component.estado = 'SIN_REGISTRO';
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    expect(root.textContent).toContain('Sin registro');
    expect(root.querySelector('.aveit-estado-badge--muted')).toBeTruthy();
  });

  describe('revisión visual por roles (02/12)', () => {
    const rgb = (color: string): number[] => (color.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
    const luminance = (color: string): number => {
      const [r, g, b] = rgb(color).map((v) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const contraste = (el: HTMLElement): number => {
      const cs = getComputedStyle(el);
      const [a, b] = [luminance(cs.color), luminance(cs.backgroundColor)].sort((x, y) => y - x);
      return (a + 0.05) / (b + 0.05);
    };
    const estados = ['CREADO', 'NOTIFICADO', 'ABIERTO', 'EN_CURSO', 'FINALIZADO', 'ANULADO'];

    for (const tema of ['claro', 'oscuro']) {
      it(`R3: todas las variantes cumplen contraste AA (4,5:1) en modo ${tema}`, () => {
        if (tema === 'oscuro') {
          document.body.classList.add('dark-edition');
        }
        try {
          for (const estado of estados) {
            const badge = render('evento', estado).querySelector('.aveit-estado-badge') as HTMLElement;
            document.body.appendChild(fixture.nativeElement);
            expect(contraste(badge)).withContext(`${estado} en ${tema}`).toBeGreaterThanOrEqual(4.5);
            fixture.nativeElement.remove();
          }
        } finally {
          document.body.classList.remove('dark-edition');
        }
      });
    }

    it('R20: los estados cortos y largos ocupan el mismo ancho mínimo en una columna', () => {
      const anchos = ['CREADO', 'FINALIZADO', 'ANULADO'].map((estado) => {
        const host = render('evento', estado);
        document.body.appendChild(host);
        const ancho = (host.querySelector('.aveit-estado-badge') as HTMLElement).getBoundingClientRect().width;
        host.remove();
        return Math.round(ancho);
      });
      expect(new Set(anchos).size).withContext(`anchos: ${anchos.join(', ')}`).toBe(1);
    });
  });
});
