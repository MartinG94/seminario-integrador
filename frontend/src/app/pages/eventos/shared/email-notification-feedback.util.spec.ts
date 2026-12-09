import { NotificacionCorreoResumen } from '../../../models/evento.model';
import { NotificationService } from '../../../services/notification.service';
import { notifyEventEmailOutcome } from './email-notification-feedback.util';

describe('notifyEventEmailOutcome', () => {
  let notificationsSpy: jasmine.SpyObj<NotificationService>;

  beforeEach(() => {
    notificationsSpy = jasmine.createSpyObj('NotificationService', ['success', 'error', 'warning']);
  });

  it('muestra error en el centro de notificaciones cuando falla el envío total de correos', () => {
    const summary: NotificacionCorreoResumen = {
      total: 2,
      enviados: 0,
      pendientes: 2,
      fallidos: 0,
      hubo_error: true,
      nivel: 'error',
      motivo: 'error de autenticación con el servidor de correo',
      mensaje:
        'El evento se registró, pero falló el envío del correo de convocatoria (2 pendientes de reintento) por error de autenticación con el servidor de correo.',
    };

    notifyEventEmailOutcome(
      notificationsSpy,
      summary,
      'Evento guardado y notificado correctamente.',
      'Fallback de error.'
    );

    expect(notificationsSpy.error).toHaveBeenCalledWith(summary.mensaje);
    expect(notificationsSpy.warning).not.toHaveBeenCalled();
    expect(notificationsSpy.success).not.toHaveBeenCalled();
  });

  it('muestra advertencia cuando el envío de correos falla parcialmente', () => {
    const summary: NotificacionCorreoResumen = {
      total: 3,
      enviados: 2,
      pendientes: 1,
      fallidos: 0,
      hubo_error: true,
      nivel: 'warning',
      motivo: 'no se pudo conectar con el servidor de correo',
      mensaje:
        'El evento se registró, se enviaron 2 correos y 1 quedó pendiente de reintento por no se pudo conectar con el servidor de correo.',
    };

    notifyEventEmailOutcome(
      notificationsSpy,
      summary,
      'Evento notificado correctamente.',
      'Fallback de error.'
    );

    expect(notificationsSpy.warning).toHaveBeenCalledWith(summary.mensaje);
    expect(notificationsSpy.error).not.toHaveBeenCalled();
    expect(notificationsSpy.success).not.toHaveBeenCalled();
  });

  it('usa el fallback en texto plano si el mensaje contiene HTML o trazas internas', () => {
    const summary: NotificacionCorreoResumen = {
      total: 1,
      enviados: 0,
      pendientes: 1,
      fallidos: 0,
      hubo_error: true,
      nivel: 'error',
      motivo: 'error',
      mensaje: '<b>Traceback</b>: SMTPSenderRefused',
    };

    notifyEventEmailOutcome(
      notificationsSpy,
      summary,
      'Evento notificado correctamente.',
      'El evento se registró, pero falló el envío de los correos.'
    );

    expect(notificationsSpy.error).toHaveBeenCalledWith(
      'El evento se registró, pero falló el envío de los correos.'
    );
    expect(notificationsSpy.success).not.toHaveBeenCalled();
  });

  it('muestra éxito cuando no hubo errores de correo o el resumen es nulo', () => {
    notifyEventEmailOutcome(
      notificationsSpy,
      null,
      'Evento guardado sin notificar.',
      'Fallback de error.'
    );

    expect(notificationsSpy.success).toHaveBeenCalledWith('Evento guardado sin notificar.');
    expect(notificationsSpy.error).not.toHaveBeenCalled();
    expect(notificationsSpy.warning).not.toHaveBeenCalled();
  });
});
