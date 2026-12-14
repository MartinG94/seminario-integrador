import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MiConvocatoriaDTO } from '../../models/evento.model';
import { EventoEstadoBadgeComponent } from '../../pages/eventos/shared/evento-estado-badge/evento-estado-badge.component';
import { ConvocatoriaDetalleDialogComponent } from './convocatoria-detalle-dialog.component';

describe('ConvocatoriaDetalleDialogComponent', () => {
  const base: MiConvocatoriaDTO = {
    id: 1,
    evento_id: 40,
    titulo: 'Reunión Virtual de Comisión',
    categoria: 'REUNION',
    categoria_display: 'Reunión',
    tipo: 'DE_SUBCOMISION',
    tipo_display: 'Reunión de Subcomisión',
    modalidad: 'VIRTUAL',
    modalidad_display: 'Virtual',
    lugar: 'Sala Virtual',
    ubicacion: 'Meet Institucional',
    enlace_virtual: 'https://meet.aveit.org/sala-40',
    descripcion: 'Tratamiento del reglamento interno',
    detalle_tarea: '',
    fecha_programada: '2026-11-18T19:00:00Z',
    fecha_fin: '2026-11-18T21:00:00Z',
    es_obligatoria: true,
    estado: 'FINALIZADO',
    estado_display: 'Finalizado',
    motivo_cancelacion: '',
    mi_asistencia: 'AUSENTE',
    mi_asistencia_display: 'Ausente',
    mi_motivo: 'Sin aviso registrado',
    expediente_generado_id: 901,
    expediente_generado_numero: 'EXP-2026-0901',
  };

  let fixture: ComponentFixture<ConvocatoriaDetalleDialogComponent>;
  let dialogRef: jasmine.SpyObj<MatDialogRef<ConvocatoriaDetalleDialogComponent>>;

  function render(overrides: Partial<MiConvocatoriaDTO> = {}): HTMLElement {
    dialogRef = jasmine.createSpyObj('MatDialogRef', ['close']);
    TestBed.configureTestingModule({
      imports: [CommonModule, MatDialogModule],
      declarations: [ConvocatoriaDetalleDialogComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: MatDialogRef, useValue: dialogRef },
        { provide: MAT_DIALOG_DATA, useValue: { convocatoria: { ...base, ...overrides } } },
      ],
    });
    fixture = TestBed.createComponent(ConvocatoriaDetalleDialogComponent);
    fixture.detectChanges();
    return fixture.nativeElement;
  }

  function dato(root: HTMLElement, rotulo: string): string | undefined {
    const terminos = Array.from(root.querySelectorAll('dl.aveit-conv-datos dt')) as HTMLElement[];
    const dt = terminos.find((t) => t.textContent?.trim() === rotulo);
    return dt?.nextElementSibling?.textContent?.trim();
  }

  it('V6: el encabezado muestra título, categoría y tipo, y los badges de estado y de mi asistencia', () => {
    const root = render();
    expect(root.querySelector('h2')?.textContent?.trim()).toBe('Reunión Virtual de Comisión');
    expect(root.querySelector('.aveit-conv-dialog-sub')?.textContent?.trim()).toBe('Reunión · Reunión de Subcomisión');
    const badges = Array.from(root.querySelectorAll('.aveit-conv-dialog-estados .aveit-estado-badge')).map((b) =>
      b.textContent?.trim()
    );
    expect(badges).toEqual(['Finalizado', 'Ausente']);
  });

  it('V6: presenta los datos como una grilla de rótulo y valor, en hora institucional', () => {
    const root = render();
    expect(dato(root, 'Fecha')).toBe('18/11/2026');
    expect(dato(root, 'Hora')).toBe('16:00');
    expect(dato(root, 'Obligatorio')).toBe('Sí');
    expect(dato(root, 'Modalidad y lugar')).toBe('Virtual · Meet Institucional');
    expect(dato(root, 'Expediente asociado')).toBe('EXP-2026-0901');
    expect(root.querySelector('.aveit-conv-dialog-body strong')).toBeNull();
  });

  it('V6: el enlace virtual se abre en otra pestaña sin acceso a la ventana de origen (RF-70)', () => {
    const root = render();
    const enlace = root.querySelector('dl.aveit-conv-datos a') as HTMLAnchorElement;
    expect(enlace.getAttribute('href')).toBe('https://meet.aveit.org/sala-40');
    expect(enlace.getAttribute('target')).toBe('_blank');
    expect(enlace.getAttribute('rel')).toBe('noopener noreferrer');
  });

  it('V6: los textos largos van en bloques con su título y se omiten los vacíos (RF-70)', () => {
    const root = render();
    const bloques = Array.from(root.querySelectorAll('.aveit-conv-bloque')).map((b) => ({
      titulo: b.querySelector('.aveit-conv-bloque__titulo')?.textContent?.trim(),
      texto: b.querySelector('.aveit-conv-bloque__texto')?.textContent?.trim(),
    }));
    expect(bloques).toEqual([
      { titulo: 'Orden del día', texto: 'Tratamiento del reglamento interno' },
      { titulo: 'Motivo registrado en tu asistencia', texto: 'Sin aviso registrado' },
    ]);
  });

  it('V6: una actividad muestra el detalle de la tarea y, si fue anulada, el motivo destacado', () => {
    const root = render({
      categoria: 'ACTIVIDAD',
      descripcion: '',
      detalle_tarea: 'Limpieza de la cancha 2',
      mi_motivo: '',
      motivo_cancelacion: 'Lluvia',
      enlace_virtual: null,
      expediente_generado_id: null,
      expediente_generado_numero: null,
    });
    const titulos = Array.from(root.querySelectorAll('.aveit-conv-bloque__titulo')).map((t) => t.textContent?.trim());
    expect(titulos).toEqual(['Detalle de la tarea', 'Motivo de anulación']);
    expect(root.querySelector('.aveit-conv-bloque--anulado')?.textContent).toContain('Lluvia');
    expect(dato(root, 'Enlace virtual')).toBeUndefined();
    expect(dato(root, 'Expediente asociado')).toBeUndefined();
    expect(root.textContent).not.toContain('Ver expediente');
  });

  it('«Ver expediente» queda solo en la fila: el diálogo muestra el número y su única acción es Cerrar (RF-71)', () => {
    const root = render();
    expect(dato(root, 'Expediente asociado')).toBe('EXP-2026-0901');
    const botones = Array.from(root.querySelectorAll('mat-dialog-actions button')) as HTMLButtonElement[];
    expect(botones.map((b) => b.textContent?.trim())).toEqual(['Cerrar']);
    botones[0].click();
    expect(dialogRef.close).toHaveBeenCalledWith(null);
  });
  it('V6: en modo oscuro los bloques y la división del encabezado se distinguen del fondo del diálogo', () => {
    document.body.classList.add('dark-edition');
    try {
      const root = render();
      const fondoDialogo = getComputedStyle(document.body).getPropertyValue('--color-surface-elevated').trim();
      expect(fondoDialogo).not.toBe('');
      const probe = document.createElement('div');
      probe.style.backgroundColor = fondoDialogo;
      document.body.appendChild(probe);
      const fondo = getComputedStyle(probe).backgroundColor;
      probe.style.backgroundColor = getComputedStyle(document.body).getPropertyValue('--color-border-main').trim();
      const bordeTema = getComputedStyle(probe).backgroundColor;
      probe.remove();
      const bloque = root.querySelector('.aveit-conv-bloque') as HTMLElement;
      expect(getComputedStyle(bloque).backgroundColor).not.toBe(fondo);
      expect(getComputedStyle(bloque).backgroundColor).not.toBe('rgba(0, 0, 0, 0)');
      const header = root.querySelector('.aveit-conv-dialog-header') as HTMLElement;
      expect(getComputedStyle(header).borderBottomColor).not.toBe(fondo);
      expect(getComputedStyle(header).borderBottomColor).not.toBe(bordeTema);
    } finally {
      document.body.classList.remove('dark-edition');
    }
  });

  it('N11: «Cerrar» informa a Material si se cerró con el mouse, para devolver el foco sin el sombreado', () => {
    const root = render();
    const cerrar = root.querySelector('mat-dialog-actions button') as HTMLButtonElement;
    expect(cerrar.textContent?.trim()).toBe('Cerrar');

    cerrar.dispatchEvent(new MouseEvent('click', { bubbles: true, screenX: 120, screenY: 340 }));
    expect(dialogRef.close).toHaveBeenCalledWith(null);
    expect((dialogRef as unknown as { _closeInteractionType: string })._closeInteractionType).toBe('mouse');
  });

  it('muestra lugar y ubicacion juntos cuando modalidad es PRESENCIAL_EXTERNA', () => {
    const root = render({
      modalidad: 'PRESENCIAL_EXTERNA',
      lugar: 'Salón Externo',
      ubicacion: 'Bv. San Juan 500',
    });
    expect(root.textContent).toContain('Salón Externo · Bv. San Juan 500');
  });
});
