import { ChangeDetectionStrategy, Component, Inject } from '@angular/core';
import { MAT_DIALOG_DATA } from '@angular/material/dialog';
import { ACTIVIDAD_SUBTIPOS_RI, MiConvocatoriaDTO, REUNION_SUBTIPOS_RI } from '../../models/evento.model';
import { fechaArt, horaArt } from '../../utils/hora-institucional.util';

export interface ConvocatoriaDetalleDialogData {
  convocatoria: MiConvocatoriaDTO;
}

@Component({
  selector: 'app-convocatoria-detalle-dialog',
  template: `
    <header class="aveit-conv-dialog-header">
      <h2 mat-dialog-title class="aveit-conv-dialog-title">{{ conv.titulo }}</h2>
      <p class="aveit-conv-dialog-sub">{{ etiquetaCategoria }} · {{ etiquetaTipo }}</p>
      <div class="aveit-conv-dialog-estados">
        <app-evento-estado-badge [estado]="conv.estado" [label]="conv.estado_display" tipo="evento"></app-evento-estado-badge>
        <app-evento-estado-badge
          [estado]="conv.mi_asistencia"
          [label]="conv.mi_asistencia_display"
          tipo="asistencia"
        ></app-evento-estado-badge>
      </div>
    </header>

    <mat-dialog-content class="aveit-conv-dialog-body">
      <dl class="aveit-conv-datos">
        <div class="aveit-conv-dato">
          <dt>Fecha</dt>
          <dd class="tabular-nums">{{ formatearFecha(conv.fecha_programada) }}</dd>
        </div>
        <div class="aveit-conv-dato">
          <dt>Hora</dt>
          <dd class="tabular-nums">{{ formatearHora(conv.fecha_programada) }}</dd>
        </div>
        <div class="aveit-conv-dato">
          <dt>Obligatorio</dt>
          <dd>{{ conv.es_obligatoria ? 'Sí' : 'No' }}</dd>
        </div>
        <div class="aveit-conv-dato aveit-conv-dato--ancho">
          <dt>Modalidad y lugar</dt>
          <dd>{{ etiquetaModalidad }} · {{ lugarFormateado }}</dd>
        </div>
        <div *ngIf="conv.enlace_virtual" class="aveit-conv-dato aveit-conv-dato--ancho">
          <dt>Enlace virtual</dt>
          <dd>
            <a [href]="conv.enlace_virtual" target="_blank" rel="noopener noreferrer">{{ conv.enlace_virtual }}</a>
          </dd>
        </div>
        <div *ngIf="conv.expediente_generado_numero" class="aveit-conv-dato aveit-conv-dato--ancho">
          <dt>Expediente asociado</dt>
          <dd>{{ conv.expediente_generado_numero }}</dd>
        </div>
      </dl>

      <section *ngIf="conv.descripcion" class="aveit-conv-bloque">
        <h3 class="aveit-conv-bloque__titulo">{{ conv.categoria === 'REUNION' ? 'Orden del día' : 'Descripción' }}</h3>
        <p class="aveit-conv-bloque__texto">{{ conv.descripcion }}</p>
      </section>
      <section *ngIf="conv.detalle_tarea" class="aveit-conv-bloque">
        <h3 class="aveit-conv-bloque__titulo">Detalle de la tarea</h3>
        <p class="aveit-conv-bloque__texto">{{ conv.detalle_tarea }}</p>
      </section>
      <section *ngIf="conv.mi_motivo" class="aveit-conv-bloque">
        <h3 class="aveit-conv-bloque__titulo">Motivo registrado en tu asistencia</h3>
        <p class="aveit-conv-bloque__texto">{{ conv.mi_motivo }}</p>
      </section>
      <section *ngIf="conv.motivo_cancelacion" class="aveit-conv-bloque aveit-conv-bloque--anulado">
        <h3 class="aveit-conv-bloque__titulo">Motivo de anulación</h3>
        <p class="aveit-conv-bloque__texto">{{ conv.motivo_cancelacion }}</p>
      </section>
    </mat-dialog-content>

    <mat-dialog-actions align="end" class="aveit-conv-dialog-actions">
      <!-- «Ver expediente» vive en la fila de la tabla, como en el prototipo aprobado (PR-3). -->
      <!-- N11: mat-dialog-close informa a Material si se cerró con mouse o teclado al devolver el foco. -->
      <button type="button" mat-button [mat-dialog-close]="null">Cerrar</button>
    </mat-dialog-actions>
  `,
  styles: [`
    .aveit-conv-dialog-header {
      padding-bottom: 1rem;
      margin-bottom: 1rem;
      /* En oscuro el borde del tema coincide con el fondo del diálogo: se usa el texto secundario atenuado. */
      border-bottom: 1px solid var(--color-border-main);
      border-bottom-color: color-mix(in srgb, var(--color-text-secondary) 35%, transparent);
    }
    .aveit-conv-dialog-title {
      color: var(--color-text-primary);
      margin: 0 0 0.25rem;
    }
    .aveit-conv-dialog-sub {
      color: var(--color-text-secondary);
      font-size: 0.875rem;
      margin: 0 0 0.75rem;
    }
    .aveit-conv-dialog-estados {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
    }
    .aveit-conv-dialog-body {
      display: flex;
      flex-direction: column;
      gap: 1rem;
      max-height: 65dvh;
      overflow-y: auto;
      overscroll-behavior: contain;
      color: var(--color-text-primary);
    }
    .aveit-conv-datos {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 1rem 1.5rem;
      margin: 0;
    }
    .aveit-conv-dato--ancho {
      grid-column: 1 / -1;
    }
    .aveit-conv-dato dt {
      color: var(--color-text-secondary);
      font-size: 0.75rem;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin-bottom: 0.25rem;
    }
    .aveit-conv-dato dd {
      margin: 0;
      overflow-wrap: anywhere;
    }
    .aveit-conv-dato a {
      color: var(--color-primary);
    }
    .aveit-conv-bloque {
      background: var(--color-surface-card);
      border: 1px solid var(--color-border-main);
      border-radius: 8px;
      padding: 0.75rem 1rem;
    }
    .aveit-conv-bloque__titulo {
      color: var(--color-text-secondary);
      font-size: 0.75rem;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin: 0 0 0.375rem;
    }
    .aveit-conv-bloque__texto {
      margin: 0;
      white-space: pre-line;
    }
    .aveit-conv-bloque--anulado {
      border-color: var(--color-danger);
    }
    .aveit-conv-bloque--anulado .aveit-conv-bloque__titulo {
      color: var(--color-danger);
    }
    .aveit-conv-dialog-actions {
      gap: 0.5rem;
      flex-wrap: wrap;
    }
    @media (max-width: 575.98px) {
      .aveit-conv-datos {
        grid-template-columns: repeat(2, minmax(0, 1fr));
      }
    }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ConvocatoriaDetalleDialogComponent {
  readonly conv: MiConvocatoriaDTO;

  constructor(@Inject(MAT_DIALOG_DATA) data: ConvocatoriaDetalleDialogData) {
    this.conv = data.convocatoria;
  }

  get etiquetaCategoria(): string {
    if (this.conv.categoria_display?.trim()) {
      return this.conv.categoria_display;
    }
    return this.conv.categoria === 'ACTIVIDAD' ? 'Actividad' : 'Reunión';
  }

  get etiquetaTipo(): string {
    if (this.conv.tipo_display?.trim()) {
      return this.conv.tipo_display;
    }
    const found = [...REUNION_SUBTIPOS_RI, ...ACTIVIDAD_SUBTIPOS_RI].find(
      (item) => item.value === this.conv.tipo
    );
    return found?.label || 'Evento institucional';
  }

  get etiquetaModalidad(): string {
    if (this.conv.modalidad_display?.trim()) {
      return this.conv.modalidad_display;
    }
    const labels: Record<string, string> = {
      PRESENCIAL_SEDE: 'Presencial en sede',
      PRESENCIAL_EXTERNA: 'Presencial externa',
      VIRTUAL: 'Virtual',
    };
    return labels[this.conv.modalidad] || 'Sin especificar';
  }

  formatearFecha(iso: string | null | undefined): string {
    return fechaArt(iso);
  }

  formatearHora(iso: string | null | undefined): string {
    return horaArt(iso);
  }

  get lugarFormateado(): string {
    const lugar = (this.conv.lugar || '').trim();
    const ubicacion = (this.conv.ubicacion || '').trim();
    if (this.conv.modalidad === 'PRESENCIAL_EXTERNA' && lugar && ubicacion && lugar !== ubicacion) {
      return `${lugar} · ${ubicacion}`;
    }
    return ubicacion || lugar || 'Sin especificar';
  }
}
