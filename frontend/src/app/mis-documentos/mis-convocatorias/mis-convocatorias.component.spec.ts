import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { of, throwError } from 'rxjs';
import { MiConvocatoriaDTO } from '../../models/evento.model';
import { EventoEstadoBadgeComponent } from '../../pages/eventos/shared/evento-estado-badge/evento-estado-badge.component';
import { EventoService } from '../../services/evento.service';
import { NotificationService } from '../../services/notification.service';
import { MisConvocatoriasComponent } from './mis-convocatorias.component';

describe('MisConvocatoriasComponent', () => {
  let fixture: ComponentFixture<MisConvocatoriasComponent>;
  let component: MisConvocatoriasComponent;
  let eventoServiceSpy: jasmine.SpyObj<EventoService>;
  let notificationSpy: jasmine.SpyObj<NotificationService>;
  let dialogSpy: jasmine.SpyObj<MatDialog>;

  const convocatoriasMock: MiConvocatoriaDTO[] = [
    {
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
    },
    {
      id: 2,
      evento_id: 41,
      titulo: 'Jornada de Mantenimiento',
      categoria: 'ACTIVIDAD',
      categoria_display: 'Actividad',
      tipo: 'MANTENIMIENTO_GENERAL',
      tipo_display: 'Mantenimiento General',
      modalidad: 'PRESENCIAL_SEDE',
      modalidad_display: 'Presencial en sede',
      lugar: 'Sede AVEIT',
      ubicacion: 'Sede AVEIT',
      enlace_virtual: null,
      descripcion: '',
      detalle_tarea: 'Pintura y orden de depósito',
      fecha_programada: '2026-11-29T10:00:00Z',
      fecha_fin: null,
      es_obligatoria: false,
      estado: 'NOTIFICADO',
      estado_display: 'Notificado',
      motivo_cancelacion: '',
      mi_asistencia: 'SIN_REGISTRO',
      mi_asistencia_display: 'Sin registro',
      mi_motivo: '',
      expediente_generado_id: null,
      expediente_generado_numero: null,
    },
  ];

  beforeEach(async () => {
    eventoServiceSpy = jasmine.createSpyObj('EventoService', ['getMisConvocatorias']);
    notificationSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning', 'info']);
    dialogSpy = jasmine.createSpyObj('MatDialog', ['open']);
    dialogSpy.open.and.returnValue({ afterClosed: () => of(null) } as never);
    eventoServiceSpy.getMisConvocatorias.and.returnValue(of(convocatoriasMock));

    await TestBed.configureTestingModule({
      imports: [CommonModule, MatButtonModule],
      declarations: [MisConvocatoriasComponent, EventoEstadoBadgeComponent],
      providers: [
        { provide: EventoService, useValue: eventoServiceSpy },
        { provide: NotificationService, useValue: notificationSpy },
        { provide: MatDialog, useValue: dialogSpy },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(MisConvocatoriasComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('muestra la nómina de convocatorias notificadas en solo lectura (RF-69, RF-72)', () => {
    const text = (fixture.nativeElement as HTMLElement).textContent || '';
    expect(text).toContain('Reunión Virtual de Comisión');
    expect(text).toContain('Jornada de Mantenimiento');
    expect(text).toContain('Sede AVEIT');
  });

  it('M15 y M8: abre el detalle con MatDialog accesible y presenta tarjeta institucional con aria-label', () => {
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('.card > .card-header.card-header-primary h4.card-title')).not.toBeNull();
    // V4: la pestaña y el título ya dicen qué es la sección; sin leyenda redundante debajo del título.
    expect(root.querySelector('.card-header .card-category')).toBeNull();
    expect(root.textContent).not.toContain('a los que fuiste convocado');
    expect(root.querySelector('table.aveit-conv-table')?.getAttribute('aria-label')).toBeTruthy();

    component.abrirDetalle(convocatoriasMock[0]);
    fixture.detectChanges();

    expect(dialogSpy.open).toHaveBeenCalledWith(
      jasmine.any(Function),
      jasmine.objectContaining({
        panelClass: 'aveit-dialog-panel',
        data: jasmine.objectContaining({ convocatoria: convocatoriasMock[0] }),
      })
    );
    expect(root.querySelector('.aveit-conv-modal-overlay')).toBeNull();
  });

  it('m-06: ofrece Ver expediente solo cuando expediente_generado_id existe y emite su ID y número', () => {
    const emitSpy = spyOn(component.verExpediente, 'emit');
    const buttons = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'));
    const verExpBtns = buttons.filter((b) => (b.textContent || '').includes('Ver expediente'));

    expect(verExpBtns.length).toBe(1);
    verExpBtns[0].click();
    expect(emitSpy).toHaveBeenCalledWith({ id: 901, numero: 'EXP-2026-0901' } as never);
  });

  it('m-16: ante error HTTP muestra panel de error con botón Reintentar en lugar de estado vacío', () => {
    eventoServiceSpy.getMisConvocatorias.and.returnValue(
      throwError(() => ({ status: 500 }))
    );

    component.cargarConvocatorias();
    fixture.detectChanges();

    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('.aveit-conv-empty')).toBeNull();
    const errPanel = root.querySelector('.aveit-conv-error');
    expect(errPanel).not.toBeNull();
    // F5: el aviso ya sale por toast; el panel permanente no se anuncia como alerta.
    expect(errPanel?.getAttribute('role')).toBe('status');

    const retryBtn = root.querySelector('.btn-reintentar-convocatorias') as HTMLButtonElement | null;
    expect(retryBtn).not.toBeNull();

    eventoServiceSpy.getMisConvocatorias.and.returnValue(of(convocatoriasMock));
    retryBtn!.click();
    fixture.detectChanges();

    expect(root.querySelector('.aveit-conv-error')).toBeNull();
    expect(root.textContent || '').toContain('Reunión Virtual de Comisión');
  });

  it('S19: fecha y hora de la convocatoria en hora argentina', () => {
    expect(component.formatearFecha('2026-12-05T01:30:00Z')).toBe('04/12/2026');
    expect(component.formatearHora('2026-12-05T01:30:00Z')).toBe('22:30');
  });

  it('N9: el texto de «Ver detalle» empieza en la misma línea que el encabezado «Acciones»', () => {
    const root = fixture.nativeElement as HTMLElement;
    const ths = Array.from(root.querySelectorAll('thead th'));
    const th = ths.find((el) => el.textContent?.trim() === 'Acciones') as HTMLElement;
    const boton = Array.from(root.querySelectorAll('tbody tr:first-child button')).find((b) =>
      (b.textContent || '').includes('Ver detalle')
    ) as HTMLElement;
    expect(th).withContext('encabezado Acciones').toBeTruthy();
    expect(boton).withContext('botón Ver detalle').toBeTruthy();

    const inicioEncabezado = th.getBoundingClientRect().left + parseFloat(getComputedStyle(th).paddingLeft);
    // Se mide el nodo de texto: el overlay del ripple ocupa todo el botón.
    const walker = document.createTreeWalker(boton, NodeFilter.SHOW_TEXT);
    let nodoTexto: Node | null = walker.nextNode();
    while (nodoTexto && !(nodoTexto.textContent || '').trim()) {
      nodoTexto = walker.nextNode();
    }
    const rango = document.createRange();
    const contenido = (nodoTexto as Text).data;
    const desde = contenido.search(/\S/);
    rango.setStart(nodoTexto as Node, desde);
    rango.setEnd(nodoTexto as Node, desde + 1);
    const inicioTexto = rango.getBoundingClientRect().left;
    const celda = boton.closest('td') as HTMLElement;

    expect(Math.abs(inicioTexto - inicioEncabezado)).toBeLessThanOrEqual(1);
    // El fondo del hover no se sale de la celda.
    expect(boton.getBoundingClientRect().left).toBeGreaterThanOrEqual(celda.getBoundingClientRect().left - 0.5);
  });

  it('N10: «Ver detalle» y «Ver expediente» solo consultan, así que comparten el mismo botón de texto', () => {
    const fila = (fixture.nativeElement as HTMLElement).querySelector('tbody tr:first-child') as HTMLElement;
    const botones = Array.from(fila.querySelectorAll('td[data-label="Acciones"] button')) as HTMLElement[];
    const detalle = botones.find((b) => (b.textContent || '').includes('Ver detalle')) as HTMLElement;
    const expediente = botones.find((b) => (b.textContent || '').includes('Ver expediente')) as HTMLElement;
    expect(detalle).withContext('Ver detalle').toBeTruthy();
    expect(expediente).withContext('Ver expediente').toBeTruthy();

    expect(expediente.hasAttribute('mat-stroked-button')).toBeFalse();
    const estilo = (b: HTMLElement) => {
      const c = getComputedStyle(b);
      return {
        borde: c.borderTopStyle,
        fondo: c.backgroundColor,
        color: c.color,
        peso: c.fontWeight,
        margen: c.marginInlineStart,
        relleno: c.paddingInlineStart,
      };
    };
    expect(estilo(expediente)).toEqual(estilo(detalle));
  });

  it('N11: el detalle enfoca el diálogo (no el botón «Cerrar») y devuelve el foco a «Ver detalle» al cerrar', () => {
    component.abrirDetalle(convocatoriasMock[0]);
    const config = dialogSpy.open.calls.mostRecent().args[1] as { autoFocus?: unknown; restoreFocus?: unknown };
    expect(config.autoFocus).toBe('dialog');
    expect(config.restoreFocus).not.toBeFalse();
  });

  it('formatearLugar combina lugar y ubicacion en PRESENCIAL_EXTERNA', () => {
    expect(
      component.formatearLugar({
        ...convocatoriasMock[0],
        modalidad: 'PRESENCIAL_EXTERNA',
        lugar: 'Predio Norte',
        ubicacion: 'Ruta 9 Km 712',
      })
    ).toBe('Predio Norte · Ruta 9 Km 712');
  });
});
