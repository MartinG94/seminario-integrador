import { ROUTES } from '../../components/sidebar/sidebar.component';
import { PendingAttendanceChangesGuard } from '../../pages/eventos/guards/pending-attendance-changes.guard';
import { AdminLayoutRoutes } from './admin-layout.routing';

describe('AdminLayoutRoutes y Sidebar ROUTES (SCRUM-86)', () => {
  it('registra mis-documentos, mis-convocatorias y alias de mis-expedientes (RF-73, RF-75)', () => {
    const docs = AdminLayoutRoutes.find((r) => r.path === 'mis-documentos');
    const conv = AdminLayoutRoutes.find((r) => r.path === 'mis-convocatorias');
    const exp = AdminLayoutRoutes.find((r) => r.path === 'mis-expedientes');
    const expId = AdminLayoutRoutes.find((r) => r.path === 'mis-expedientes/:id');

    expect(docs).toBeTruthy();
    expect(conv?.data?.tab).toBe('convocatorias');
    expect(exp).toBeTruthy();
    expect(expId).toBeTruthy();
  });

  it('aplica PendingAttendanceChangesGuard en las rutas de gestión de eventos (RF-53)', () => {
    for (const path of ['eventos-asistencia', 'asistencia-evento', 'eventos']) {
      const route = AdminLayoutRoutes.find((r) => r.path === path);
      expect(route).toBeTruthy();
      expect(route?.canDeactivate).toContain(PendingAttendanceChangesGuard);
      expect(route?.data?.roles).toEqual(['AUTORIDAD_SC', 'CD', 'TD', 'ADMIN']);
    }
  });

  it('muestra Mis documentos en el sidebar y restringe Eventos & Asistencia (RF-1, RF-73)', () => {
    const docsMenu = ROUTES.find((r) => r.path === '/mis-documentos');
    const eventosMenu = ROUTES.find((r) => r.path === '/eventos-asistencia');

    expect(docsMenu?.title).toBe('Mis documentos');
    expect(docsMenu?.roles).toBeUndefined();
    expect(eventosMenu?.roles).toEqual(['AUTORIDAD_SC', 'CD', 'TD', 'ADMIN']);
  });
});
