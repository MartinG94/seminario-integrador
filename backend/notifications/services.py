"""
Servicios de dominio para el encolado, renderizado y despacho de notificaciones por correo.
"""

import base64
import html
import logging
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.utils import timezone

from notifications.models import EmailAttachment, EmailOutbox, EmailOutboxStatus

logger = logging.getLogger(__name__)


class EmailDispatcherService:
    """Orquestador de persistencia Outbox y despacho de correos electrónicos."""

    @staticmethod
    def resolve_disciplinary_bcc(
        bcc_list: list[str] | None = None,
        *,
        is_disciplinary: bool = False,
    ) -> list[str]:
        """Construye la lista BCC e incorpora EMAIL_BCC_INSTITUCIONAL en correos disciplinarios."""
        resolved: list[str] = []
        for addr in bcc_list or []:
            clean = str(addr).strip()
            if clean and clean not in resolved:
                resolved.append(clean)

        if is_disciplinary:
            institucional_bcc = (getattr(settings, "EMAIL_BCC_INSTITUCIONAL", "") or "").strip()
            if institucional_bcc and institucional_bcc not in resolved:
                resolved.append(institucional_bcc)

        return resolved

    @classmethod
    def create_or_get_outbox(cls, validated_data: dict[str, Any]) -> tuple[EmailOutbox, bool]:
        """
        Persiste atómicamente el mensaje y sus adjuntos en la cola Outbox.
        Respeta la clave de idempotencia: si ya existe un registro con esa clave,
        lo retorna sin duplicar la creación en base de datos.
        """
        data = dict(validated_data)
        idempotency_key = data.get("idempotency_key")

        if idempotency_key:
            existing = EmailOutbox.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                logger.info(
                    "Idempotencia detectada para clave '%s'. Reutilizando registro %s.",
                    idempotency_key,
                    existing.id,
                )
                return existing, False

        attachments_data = data.pop("attachments", [])
        metadata = dict(data.get("metadata", {}) or {})
        is_disciplinary = bool(metadata.get("es_disciplinario"))
        bcc_list = cls.resolve_disciplinary_bcc(
            data.get("bcc", []), is_disciplinary=is_disciplinary
        )

        try:
            with transaction.atomic():
                outbox = EmailOutbox.objects.create(
                    to=data["to"],
                    cc=data.get("cc", []),
                    bcc=bcc_list,
                    subject=data["subject"],
                    body_text=data["body_text"],
                    body_html=data.get("body_html"),
                    idempotency_key=idempotency_key,
                    metadata=metadata,
                    status=EmailOutboxStatus.PENDING,
                )

                for att in attachments_data:
                    EmailAttachment.objects.create(
                        email=outbox,
                        filename=att["filename"],
                        content_base64=att["content_base64"],
                        mimetype=att.get("mimetype", "application/octet-stream"),
                    )

            return outbox, True
        except IntegrityError:
            if idempotency_key:
                existing = EmailOutbox.objects.filter(idempotency_key=idempotency_key).first()
                if existing:
                    logger.info(
                        "Idempotencia por concurrencia para clave '%s'. Reutilizando registro %s.",
                        idempotency_key,
                        existing.id,
                    )
                    return existing, False
            raise

    @classmethod
    def dispatch(cls, outbox: EmailOutbox) -> bool:
        """
        Intenta el envío inmediato del correo mediante el backend de Django configurado.
        Si la conexión SMTP es exitosa, marca el registro como SENT y fija sent_at.
        Si ocurre una falla de red/conexión, programa el próximo reintento con backoff exponencial.
        """
        if outbox.status == EmailOutboxStatus.SENT:
            return True

        if outbox.status == EmailOutboxStatus.FAILED or outbox.retry_count >= outbox.max_retries:
            if outbox.status != EmailOutboxStatus.FAILED:
                outbox.status = EmailOutboxStatus.FAILED
                outbox.save(update_fields=["status"])
            return False

        from_email = (
            getattr(settings, "DEFAULT_FROM_EMAIL", "notificaciones@aveit.utn.edu.ar")
            or "notificaciones@aveit.utn.edu.ar"
        )
        to_list = outbox.to if isinstance(outbox.to, list) else [outbox.to]
        cc_list = outbox.cc if isinstance(outbox.cc, list) else []
        is_disciplinary = bool((outbox.metadata or {}).get("es_disciplinario"))
        raw_bcc = outbox.bcc if isinstance(outbox.bcc, list) else []
        bcc_list = cls.resolve_disciplinary_bcc(raw_bcc, is_disciplinary=is_disciplinary)

        msg = EmailMultiAlternatives(
            subject=outbox.subject,
            body=outbox.body_text,
            from_email=from_email,
            to=to_list,
            cc=cc_list,
            bcc=bcc_list,
        )

        if outbox.body_html:
            msg.attach_alternative(outbox.body_html, "text/html")

        try:
            # Adjuntar archivos: si falla la decodificación de un adjunto probatorio,
            # abortar el envío para no despachar el correo incompleto.
            for att in outbox.attachments.all():
                try:
                    decoded_content = base64.b64decode(att.content_base64, validate=True)
                    msg.attach(att.filename, decoded_content, att.mimetype)
                except Exception as att_err:
                    logger.error("Error al decodificar adjunto %s: %s", att.filename, att_err)
                    raise ValueError(
                        f"Adjunto '{att.filename}' corrupto o inválido: {att_err}"
                    ) from att_err

            msg.send(fail_silently=False)
            outbox.status = EmailOutboxStatus.SENT
            outbox.sent_at = timezone.now()
            outbox.last_error = None
            outbox.save(update_fields=["status", "sent_at", "last_error"])
            logger.info("Correo despachado con éxito: outbox_id=%s, to=%s", outbox.id, to_list)
            return True
        except Exception as exc:
            outbox.retry_count += 1
            error_message = f"{type(exc).__name__}: {str(exc)}"
            outbox.last_error = error_message

            if outbox.retry_count >= outbox.max_retries:
                outbox.status = EmailOutboxStatus.FAILED
                logger.warning(
                    "Correo %s agotó los %s reintentos máximos. Estado: FAILED. Error: %s",
                    outbox.id,
                    outbox.max_retries,
                    error_message,
                )
            else:
                outbox.status = EmailOutboxStatus.PENDING
                # Backoff exponencial: 2 ** retry_count minutos (máx 60 min)
                backoff_seconds = min((2**outbox.retry_count) * 60, 3600)
                outbox.next_retry_at = timezone.now() + timedelta(seconds=backoff_seconds)
                logger.info(
                    "Falla de envío para correo %s (intento %s/%s). "
                    "Reintento programado para %s. Error: %s",
                    outbox.id,
                    outbox.retry_count,
                    outbox.max_retries,
                    outbox.next_retry_at,
                    error_message,
                )

            outbox.save(update_fields=["retry_count", "last_error", "status", "next_retry_at"])
            return False

    @classmethod
    def process_pending_queue(cls, batch_size: int = 50, force: bool = False) -> dict[str, int]:
        """
        Recupera mensajes pendientes de envío o reintento y ejecuta el despacho.
        """
        now = timezone.now()
        qs = EmailOutbox.objects.filter(status=EmailOutboxStatus.PENDING)
        if not force:
            qs = qs.filter(next_retry_at__lte=now)

        eligible_items = list(qs.order_by("created_at")[:batch_size])

        processed_count = 0
        sent_count = 0
        failed_count = 0

        for item in eligible_items:
            processed_count += 1
            success = cls.dispatch(item)
            if success:
                sent_count += 1
            else:
                # Recargar para verificar si pasó a FAILED o sigue PENDING
                item.refresh_from_db(fields=["status"])
                if item.status == EmailOutboxStatus.FAILED:
                    failed_count += 1

        pending_remaining = EmailOutbox.objects.filter(status=EmailOutboxStatus.PENDING).count()

        return {
            "processed": processed_count,
            "sent": sent_count,
            "failed": failed_count,
            "pending": pending_remaining,
        }

    @staticmethod
    def classify_email_error_reason(raw_error: str | None) -> str:
        """Traduce un error técnico de SMTP/red a un motivo en texto plano para el usuario."""
        text = (raw_error or "").lower()
        if not text:
            return "no se pudo completar el envío con el servidor de correo"

        if any(token in text for token in ("timeout", "timed out")):
            return "tiempo de espera agotado al conectar con el servidor de correo"

        if any(
            token in text
            for token in (
                "smtpauthenticationerror",
                "username and password not accepted",
                "authentication",
                "auth required",
                "535",
                "534",
                "530",
                "application-specific password",
                "badcredentials",
                "credentials",
            )
        ):
            return "error de autenticación con el servidor de correo"

        if "smtpsenderrefused" in text:
            return "rechazo del remitente por parte del servidor de correo"

        if any(token in text for token in ("smtprecipientsrefused", "550", "recipient")):
            return "rechazo de la dirección de correo destinataria"

        if any(
            token in text
            for token in (
                "connectionrefused",
                "connectionerror",
                "connectionreset",
                "smtpconnecterror",
                "smtpserverdisconnected",
                "gaierror",
                "oserror",
                "network is unreachable",
                "name or service not known",
                "getaddrinfo",
            )
        ):
            return "no se pudo conectar con el servidor de correo"

        return "no se pudo completar el envío con el servidor de correo"

    @classmethod
    def summarize_dispatch(
        cls,
        outbox_items: list[EmailOutbox],
        *,
        context: str = "creacion",
        fallback_error: str | None = None,
    ) -> dict[str, Any]:
        """Construye el resumen estructurado del despacho de correos para respuestas HTTP."""
        total = len(outbox_items)
        enviados = 0
        pendientes = 0
        fallidos = 0
        raw_error: str | None = None

        for item in outbox_items:
            if item.status == EmailOutboxStatus.SENT:
                enviados += 1
            elif item.status == EmailOutboxStatus.FAILED:
                fallidos += 1
                if not raw_error and item.last_error:
                    raw_error = item.last_error
            else:
                pendientes += 1
                if not raw_error and item.last_error:
                    raw_error = item.last_error

        if not raw_error and fallback_error:
            raw_error = fallback_error

        hubo_error = bool(pendientes > 0 or fallidos > 0 or fallback_error)

        if not hubo_error:
            if total == 0:
                mensaje = "No hubo destinatarios para notificar por correo."
            elif context == "cancelacion":
                mensaje = (
                    "Se envió correctamente el aviso de cancelación por correo."
                    if enviados == 1
                    else "Se enviaron correctamente los avisos de cancelación por correo."
                )
            else:
                mensaje = (
                    "Se envió correctamente el correo de convocatoria."
                    if enviados == 1
                    else "Se enviaron correctamente los correos de convocatoria."
                )
            return {
                "total": total,
                "enviados": enviados,
                "pendientes": pendientes,
                "fallidos": fallidos,
                "hubo_error": False,
                "nivel": "success",
                "motivo": None,
                "mensaje": mensaje,
            }

        motivo = cls.classify_email_error_reason(raw_error)
        nivel = "warning" if enviados > 0 else "error"

        partes_estado: list[str] = []
        if pendientes == 1:
            partes_estado.append("1 pendiente de reintento")
        elif pendientes > 1:
            partes_estado.append(f"{pendientes} pendientes de reintento")
        if fallidos == 1:
            partes_estado.append("1 fallido")
        elif fallidos > 1:
            partes_estado.append(f"{fallidos} fallidos")
        detalle_estado = " y ".join(partes_estado)

        if context == "cancelacion":
            if enviados > 0:
                mensaje = (
                    "El evento se anuló, pero algunos avisos de cancelación no pudieron "
                    f"enviarse ({enviados} de {total} enviados; {detalle_estado}): {motivo}."
                )
            elif detalle_estado:
                mensaje = (
                    "El evento se anuló, pero falló el envío del aviso de cancelación por "
                    f"correo ({detalle_estado}): {motivo}."
                )
            else:
                mensaje = (
                    "El evento se anuló, pero falló el envío del aviso de cancelación por "
                    f"correo: {motivo}."
                )
        elif context == "notificacion":
            if enviados > 0:
                mensaje = (
                    "La convocatoria se registró como notificada, pero algunos correos no "
                    f"pudieron enviarse ({enviados} de {total} enviados; {detalle_estado}): "
                    f"{motivo}."
                )
            elif detalle_estado:
                mensaje = (
                    "La convocatoria se registró como notificada, pero falló el envío del "
                    f"correo ({detalle_estado}): {motivo}."
                )
            else:
                mensaje = (
                    "La convocatoria se registró como notificada, pero falló el envío del "
                    f"correo: {motivo}."
                )
        else:
            if enviados > 0:
                mensaje = (
                    "El evento se registró, pero algunos correos de convocatoria no pudieron "
                    f"enviarse ({enviados} de {total} enviados; {detalle_estado}): {motivo}."
                )
            elif detalle_estado:
                mensaje = (
                    "El evento se registró, pero falló el envío del correo de convocatoria "
                    f"({detalle_estado}): {motivo}."
                )
            else:
                mensaje = (
                    "El evento se registró, pero falló el envío del correo de convocatoria: "
                    f"{motivo}."
                )

        return {
            "total": total,
            "enviados": enviados,
            "pendientes": pendientes,
            "fallidos": fallidos,
            "hubo_error": True,
            "nivel": nivel,
            "motivo": motivo,
            "mensaje": mensaje,
        }


def process_email_outbox(batch_size: int = 50, force: bool = False) -> dict[str, int]:
    """Procesa la cola transaccional EmailOutbox aplicando reintentos con backoff exponencial."""
    return EmailDispatcherService.process_pending_queue(batch_size=batch_size, force=force)


def render_institutional_email_html(
    *,
    header_title: str = "A.V.E.I.T. — Tribunal de Disciplina",
    subtitle: str,
    greeting: str,
    intro_paragraphs: list[str],
    detail_rows: list[tuple[str, str, str | None]] | None = None,
    closing_paragraphs: list[str] | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    note: str | None = None,
    accent_color: str = "#0b3c5d",
) -> str:
    """Renderiza plantilla HTML institucional unificada para notificaciones SGD-AVEIT."""
    intro_html = "".join(f"<p>{html.escape(p)}</p>" for p in intro_paragraphs if p and p.strip())

    rows_html = ""
    if detail_rows:
        items = []
        for label, value, color in detail_rows:
            val_style = f" color: {html.escape(color)};" if color else ""
            items.append(
                f'<p style="margin: 4px 0;{val_style}">'
                f"<strong>{html.escape(label)}:</strong> {html.escape(value)}</p>"
            )
        accent = html.escape(accent_color)
        rows_html = (
            f'<div style="background-color: #f8f9fa; border-left: 4px solid {accent}; '
            f'padding: 12px; margin: 16px 0;">{"".join(items)}</div>'
        )

    closing_html = "".join(
        f"<p>{html.escape(p)}</p>" for p in (closing_paragraphs or []) if p and p.strip()
    )

    cta_html = ""
    if cta_label and cta_url:
        cta_html = (
            '<div style="text-align: center; margin: 24px 0;">'
            f'<a href="{html.escape(cta_url, quote=True)}" '
            f'style="background-color: {html.escape(accent_color)}; color: #ffffff; '
            "padding: 12px 24px; text-decoration: none; border-radius: 4px; "
            f'font-weight: bold; display: inline-block;">{html.escape(cta_label)}</a>'
            "</div>"
        )

    note_html = (
        f'<p style="font-size: 12px; color: #7f8c8d;">{html.escape(note)}</p>' if note else ""
    )

    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"></head><body>'
        '<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; '
        'color: #2c3e50;">'
        f'<div style="background-color: {html.escape(accent_color)}; padding: 20px; '
        'text-align: center; color: #ffffff;">'
        f'<h2 style="margin: 0;">{html.escape(header_title)}</h2>'
        f'<p style="margin: 5px 0 0 0; font-size: 14px;">{html.escape(subtitle)}</p>'
        "</div>"
        '<div style="padding: 24px; border: 1px solid #e0e0e0; background-color: #ffffff;">'
        f"<p>{html.escape(greeting)}</p>"
        f"{intro_html}"
        f"{rows_html}"
        f"{closing_html}"
        f"{cta_html}"
        f"{note_html}"
        "</div>"
        '<div style="background-color: #f1f1f1; padding: 12px; text-align: center; '
        'font-size: 12px; color: #7f8c8d;">'
        "Asociación Vocacional de Estudiantes e Ingenieros Tecnológicos — UTN FRC"
        "</div>"
        "</div></body></html>"
    )
