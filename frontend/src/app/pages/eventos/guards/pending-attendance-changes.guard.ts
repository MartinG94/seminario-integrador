import { Injectable } from '@angular/core';
import { CanDeactivate } from '@angular/router';
import { Observable } from 'rxjs';

export interface HasPendingAttendanceChanges {
  canDeactivate(): boolean | Observable<boolean>;
}

@Injectable({
  providedIn: 'root',
})
export class PendingAttendanceChangesGuard implements CanDeactivate<HasPendingAttendanceChanges> {
  canDeactivate(component: HasPendingAttendanceChanges | null | undefined): boolean | Observable<boolean> {
    if (!component || typeof component.canDeactivate !== 'function') {
      return true;
    }
    return component.canDeactivate();
  }
}
