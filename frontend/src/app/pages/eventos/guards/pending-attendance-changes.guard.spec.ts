import { of } from 'rxjs';
import {
  HasPendingAttendanceChanges,
  PendingAttendanceChangesGuard,
} from './pending-attendance-changes.guard';

describe('PendingAttendanceChangesGuard', () => {
  let guard: PendingAttendanceChangesGuard;

  beforeEach(() => {
    guard = new PendingAttendanceChangesGuard();
  });

  it('permite salir si el componente no tiene método canDeactivate o devuelve true', () => {
    expect(guard.canDeactivate(null)).toBeTrue();
    const compOk: HasPendingAttendanceChanges = { canDeactivate: () => true };
    expect(guard.canDeactivate(compOk)).toBeTrue();
  });

  it('delega la decisión observable al componente cuando hay cambios pendientes (B6)', (done) => {
    const compDirty: HasPendingAttendanceChanges = {
      canDeactivate: () => of(false),
    };
    const res = guard.canDeactivate(compDirty);
    if (typeof res === 'boolean') {
      fail('Se esperaba Observable<boolean>');
      return;
    }
    res.subscribe((allowed) => {
      expect(allowed).toBeFalse();
      done();
    });
  });
});
