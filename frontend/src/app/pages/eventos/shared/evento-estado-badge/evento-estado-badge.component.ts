import { ChangeDetectionStrategy, Component, Input } from '@angular/core';

interface BadgeMeta {
  label: string;
  variant: 'primary' | 'info' | 'success' | 'warning' | 'danger' | 'muted';
}

const EVENTO_BADGE_MAP: Record<string, BadgeMeta> = {
  CREADO: { label: 'Creado', variant: 'muted' },
  NOTIFICADO: { label: 'Notificado', variant: 'info' },
  PROGRAMADA: { label: 'Notificado', variant: 'info' },
  ABIERTO: { label: 'Falta hora de fin', variant: 'warning' },
  EN_CURSO: { label: 'En curso', variant: 'primary' },
  FINALIZADO: { label: 'Finalizado', variant: 'success' },
  CERRADA: { label: 'Finalizado', variant: 'success' },
  ANULADO: { label: 'Anulado', variant: 'danger' },
  CANCELADA: { label: 'Anulado', variant: 'danger' },
};

const ASISTENCIA_BADGE_MAP: Record<string, BadgeMeta> = {
  SIN_REGISTRO: { label: 'Sin registro', variant: 'muted' },
  PRESENTE: { label: 'Presente', variant: 'success' },
  TARDE_LEVE: { label: 'Llegada tarde leve', variant: 'warning' },
  TARDANZA_LEVE: { label: 'Llegada tarde leve', variant: 'warning' },
  TARDE_GRAVE: { label: 'Llegada tarde grave', variant: 'danger' },
  TARDANZA_GRAVE: { label: 'Llegada tarde grave', variant: 'danger' },
  RETIRO_ANTICIPADO_LEVE: { label: 'Retiro anticipado leve', variant: 'warning' },
  RETIRO_ANTICIPADO_GRAVE: { label: 'Retiro anticipado grave', variant: 'danger' },
  RETIRO_ANTICIPADO: { label: 'Retiro anticipado grave', variant: 'danger' },
  AUSENTE: { label: 'Ausente', variant: 'danger' },
  AUSENTE_INJUSTIFICADO: { label: 'Ausente', variant: 'danger' },
  JUSTIFICADO: { label: 'Justificado', variant: 'info' },
};

@Component({
  selector: 'app-evento-estado-badge',
  template: `
    <span class="aveit-estado-badge" [ngClass]="'aveit-estado-badge--' + meta.variant">{{ displayLabel }}</span>
  `,
  styles: [`
    /* RF-6: nombre claro + color, sin íconos (como los estados de Mis expedientes). */
    /* R20: ancho mínimo común para que los estados cortos no se vean más chicos en una columna.
       R3: fondo de tarjeta para cumplir AA (4,5:1) en todas las variantes y en ambos temas. */
    .aveit-estado-badge {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 5.75rem;
      padding: 0.25rem 0.65rem;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      line-height: 1.2;
      border: 1px solid var(--color-border-main);
      background-color: var(--color-surface-card);
      color: var(--color-text-primary);
      white-space: nowrap;
    }
    .aveit-estado-badge--primary {
      border-color: var(--color-primary);
      color: var(--color-primary);
    }
    .aveit-estado-badge--info {
      border-color: var(--color-info);
      color: var(--color-info);
    }
    .aveit-estado-badge--success {
      border-color: var(--color-success);
      color: var(--color-success);
    }
    .aveit-estado-badge--warning {
      border-color: var(--color-warning);
      color: var(--color-warning);
    }
    .aveit-estado-badge--danger {
      border-color: var(--color-danger);
      color: var(--color-danger);
    }
    .aveit-estado-badge--muted {
      border-color: var(--color-border-main);
      color: var(--color-text-secondary);
    }
  `],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventoEstadoBadgeComponent {
  @Input() estado = '';
  @Input() tipo: 'evento' | 'asistencia' = 'evento';
  @Input() label?: string;

  get meta(): BadgeMeta {
    const map = this.tipo === 'asistencia' ? ASISTENCIA_BADGE_MAP : EVENTO_BADGE_MAP;
    return (
      map[this.estado] ?? {
        label: this.estado || 'Desconocido',
        variant: 'muted',
      }
    );
  }

  get displayLabel(): string {
    return this.label?.trim() || this.meta.label;
  }
}
