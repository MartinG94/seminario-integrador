import { CommonModule } from '@angular/common';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorModule } from '@angular/material/paginator';
import { MatSelectModule } from '@angular/material/select';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { of } from 'rxjs';

import {
  ExpedienteApiService,
  JurisprudenceCatalogItemDTO,
  ResolucionPublicadaDTO
} from '../services/expediente-api.service';
import { PaginatedResponse } from '../models/paginated-response.model';
import { NotificationService } from '../services/notification.service';
import { JurisprudenciaComponent } from './jurisprudencia.component';

describe('JurisprudenciaComponent', () => {
  let fixture: ComponentFixture<JurisprudenciaComponent>;
  let component: JurisprudenciaComponent;
  let api: jasmine.SpyObj<ExpedienteApiService>;
  let notifications: jasmine.SpyObj<NotificationService>;

  const item: JurisprudenceCatalogItemDTO = {
    expediente_id: 42,
    numero: '7/2026',
    titulo: 'Resolución de prueba',
    fecha_emision: '2026-10-10T12:00:00Z',
    resolucion_version: 2,
    tipo_accion: 'SANCTION',
    puntos_finales: '-1.00',
    medidas: []
  };

  const catalog: PaginatedResponse<JurisprudenceCatalogItemDTO> = {
    count: 1,
    total_pages: 1,
    current_page: 1,
    page_size: 20,
    next: null,
    previous: null,
    results: [item]
  };

  const publication: ResolucionPublicadaDTO = {
    identificador: 'RESOLUCIÓN 7/2026',
    expediente_id: 42,
    expediente_numero: '7/2026',
    titulo: 'Resolución de prueba',
    version: 2,
    fecha_emision: '2026-10-10T12:00:00Z',
    vistos: 'Vistos publicados.',
    considerandos: 'Considerandos publicados.',
    articulos_resolutivos: 'Artículo resolutivo público.',
    reglamentos_respaldantes: [],
    medidas: [],
    firmantes: [],
    impactos: [],
    contiene_datos_reservados: false,
    contenido_hash: 'hash',
    integridad_verificada: true
  };

  beforeEach(async () => {
    api = jasmine.createSpyObj<ExpedienteApiService>('ExpedienteApiService', [
      'listarJurisprudencia',
      'obtenerResolucionPublicada',
      'descargarResolucionPublicadaPdf'
    ]);
    notifications = jasmine.createSpyObj<NotificationService>('NotificationService', ['error']);
    api.listarJurisprudencia.and.returnValue(of(catalog));
    api.obtenerResolucionPublicada.and.returnValue(of(publication));

    await TestBed.configureTestingModule({
      imports: [
        CommonModule,
        FormsModule,
        NoopAnimationsModule,
        MatButtonModule,
        MatFormFieldModule,
        MatInputModule,
        MatPaginatorModule,
        MatSelectModule
      ],
      declarations: [JurisprudenciaComponent],
      providers: [
        { provide: ExpedienteApiService, useValue: api },
        { provide: NotificationService, useValue: notifications }
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(JurisprudenciaComponent);
    component = fixture.componentInstance;
  });

  it('carga el catálogo paginado y muestra sus metadatos', () => {
    fixture.detectChanges();

    expect(api.listarJurisprudencia).toHaveBeenCalledWith({
      page: 1,
      page_size: 20,
      search: '',
      tipo: 'TODOS',
      desde: '',
      hasta: ''
    });
    expect(fixture.nativeElement.textContent).toContain('Repositorio de jurisprudencia');
    expect(fixture.nativeElement.textContent).toContain('Exp 7/2026');
    expect(fixture.nativeElement.textContent).toContain('Resolución de prueba');
    expect(fixture.nativeElement.textContent).toContain('Sanción');
  });

  it('abre el detalle mediante la publicación oficial existente', () => {
    fixture.detectChanges();
    component.abrirDetalle(item);
    fixture.detectChanges();

    expect(api.obtenerResolucionPublicada).toHaveBeenCalledWith(42);
    expect(fixture.nativeElement.textContent).toContain('Vistos publicados.');
    expect(fixture.nativeElement.textContent).toContain('Artículo resolutivo público.');
  });
});
