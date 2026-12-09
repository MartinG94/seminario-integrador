import { NotificacionCorreoResumen } from '../../../models/evento.model';
import { NotificationService } from '../../../services/notification.service';

const UNSAFE_MESSAGE_PATTERN = /[<>]|\b(traceback|stack trace)\b/i;

function resolvePlainTextMessage(rawMessage: string | null | undefined, fallback: string): string {
  const trimmed = typeof rawMessage === 'string' ? rawMessage.trim() : '';
  if (!trimmed || UNSAFE_MESSAGE_PATTERN.test(trimmed)) {
    return fallback;
  }
  return trimmed;
}

/**
 * Emite el aviso correspondiente en el centro de notificaciones tras crear,
 * notificar o anular un evento, priorizando el detalle de fallos de correo.
 */
export function notifyEventEmailOutcome(
  notifications: NotificationService,
  emailSummary: NotificacionCorreoResumen | null | undefined,
  successMessage: string,
  fallbackErrorMessage: string
): void {
  if (emailSummary?.hubo_error) {
    const message = resolvePlainTextMessage(emailSummary.mensaje, fallbackErrorMessage);
    if (emailSummary.nivel === 'warning') {
      notifications.warning(message);
    } else {
      notifications.error(message);
    }
    return;
  }
  notifications.success(successMessage);
}
