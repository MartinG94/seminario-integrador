import { ChangeDetectionStrategy, Component, ViewChild } from '@angular/core';
import { Observable } from 'rxjs';
import { AsistenciaEventoComponent } from '../pages/eventos/asistencia-evento/asistencia-evento.component';
import { HasPendingAttendanceChanges } from '../pages/eventos/guards/pending-attendance-changes.guard';

@Component({
  selector: 'app-eventos-asistencia',
  templateUrl: './eventos-asistencia.component.html',
  styleUrls: ['./eventos-asistencia.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class EventosAsistenciaComponent implements HasPendingAttendanceChanges {
  @ViewChild(AsistenciaEventoComponent) private asistenciaEventoComponent?: AsistenciaEventoComponent;

  canDeactivate(): boolean | Observable<boolean> {
    if (!this.asistenciaEventoComponent) {
      return true;
    }
    return this.asistenciaEventoComponent.canDeactivate();
  }
}
