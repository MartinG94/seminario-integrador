"""Servicio de notificación automática de convocatorias (CA7 / Art. 95 R.I.).

Implementa:
- Resolución de convocados por Grupo Social (G57-G60), Subcomisión o Lista Personalizada.
- Construcción de contenido formal con fecha, hora, modalidad y carácter reglamentario.
- Persistencia transaccional en la cola EmailOutbox mediante EmailDispatcherService.
- Clave de idempotencia por evento y socio (f"meeting_notice_{evento.id}_socio_{socio.id}").
"""

import logging
from typing import Any

from django.conf import settings
from django.utils import timezone

from expedientes.domain.convocatoria import (
    GroupMembershipPort,
    SocioCandidate,
    resolve_convocados_domain,
)
from expedientes.domain.event_types import get_subtipo_label
from expedientes.models import (
    EventoInstitucional,
    ModalidadEventoEnum,
)
from expedientes.services.group_membership_adapter import DbGroupMembershipAdapter
from notifications.models import EmailOutbox
from notifications.services import EmailDispatcherService
from socios.models import Socio

logger = logging.getLogger(__name__)


def frontend_link(path: str) -> str:
    """Construye una URL absoluta compatible con el HashRouter del frontend (DA-5)."""
    raw_base = str(getattr(settings, "FRONTEND_URL", None) or "").strip().rstrip("/")
    base_url = raw_base or "http://localhost:4200"
    clean_path = path.lstrip("/")
    return f"{base_url}/#/{clean_path}"


def _format_local_datetime(dt: Any) -> str:
    """Convierte un datetime (aware o naive) a zona local ART legible."""
    aware_dt = dt if timezone.is_aware(dt) else timezone.make_aware(dt)
    return timezone.localtime(aware_dt).strftime("%d/%m/%Y a las %H:%M hs")


class MeetingNoticeNotificationService:
    """Gestiona el encolado y despacho de citaciones institucionales a eventos obligatorios."""

    @classmethod
    def preview_convocados(
        cls,
        *,
        tipo: str | None = None,
        modo_convocatoria: str | None = None,
        grupo_convocado: str | None = None,
        subcomision_id: int | None = None,
        socios_ids: list[int] | None = None,
        excluidos_ids: list[int] | None = None,
        group_port: GroupMembershipPort | None = None,
        current_year: int | None = None,
        allow_empty: bool = False,
    ) -> tuple[list[Socio], int, dict[int, int | None]]:
        """Resuelve la nómina de convocados usando el dominio puro y `GroupMembershipPort`."""
        port = group_port or DbGroupMembershipAdapter()
        year = current_year or timezone.localdate().year

        socios_qs = Socio.objects.select_related("subcomision").filter(is_enabled=True)
        socios_all = list(socios_qs.order_by("last_name", "first_name", "id"))
        candidates = [
            SocioCandidate(
                socio_id=s.id,
                is_enabled=s.is_enabled,
                subcomision_id=s.subcomision_id,
            )
            for s in socios_all
        ]

        result = resolve_convocados_domain(
            candidates=candidates,
            group_port=port,
            current_year=year,
            tipo=tipo,
            modo_convocatoria=modo_convocatoria,
            grupo_convocado=grupo_convocado,
            subcomision_id=subcomision_id,
            socios_ids=socios_ids,
            excluidos_ids=excluidos_ids,
            allow_empty=allow_empty,
        )

        socios_by_id = {s.id: s for s in socios_all}
        selected_socios = [socios_by_id[sid] for sid in result.socio_ids if sid in socios_by_id]
        groups_map = port.group_by_socio_id([s.id for s in selected_socios])
        return selected_socios, result.omitidos_sin_grupo, groups_map

    @classmethod
    def resolve_convocados(
        cls,
        evento: EventoInstitucional,
        socios_ids: list[int] | None = None,
        *,
        excluidos_ids: list[int] | None = None,
        group_port: GroupMembershipPort | None = None,
        current_year: int | None = None,
    ) -> list[Socio]:
        """Resuelve la lista de socios a convocar según la nómina o el criterio único del evento."""
        if evento.pk and not socios_ids and not excluidos_ids and evento.convocados.exists():
            convocados_ids = list(evento.convocados.values_list("socio_id", flat=True))
            return list(
                Socio.objects.select_related("subcomision")
                .filter(pk__in=convocados_ids, is_enabled=True)
                .order_by("last_name", "first_name", "id")
            )

        selected, _, _ = cls.preview_convocados(
            tipo=evento.tipo,
            modo_convocatoria=evento.modo_convocatoria,
            grupo_convocado=evento.grupo_convocado,
            subcomision_id=evento.subcomision_id,
            socios_ids=socios_ids,
            excluidos_ids=excluidos_ids,
            group_port=group_port,
            current_year=current_year,
            allow_empty=True,
        )
        if selected:
            return selected

        if evento.pk:
            asistencias_socios = list(evento.asistencias.values_list("socio_id", flat=True))
            if asistencias_socios:
                return list(
                    Socio.objects.select_related("subcomision")
                    .filter(pk__in=asistencias_socios, is_enabled=True)
                    .order_by("last_name", "first_name", "id")
                )

        return []

    @classmethod
    def format_modalidad_desc(cls, evento: EventoInstitucional) -> str:
        """Formatea la descripción de la modalidad para el correo."""
        if evento.modalidad == ModalidadEventoEnum.PRESENCIAL_SEDE:
            return f"Presencial en {evento.lugar or 'Sede Central AVEIT'}"
        elif evento.modalidad == ModalidadEventoEnum.PRESENCIAL_EXTERNA:
            loc = evento.ubicacion or evento.lugar or "Lugar a confirmar"
            return f"Presencial Fuera de Sede — Ubicación: {loc}"
        elif evento.modalidad == ModalidadEventoEnum.VIRTUAL:
            enlace = evento.ubicacion or "Enlace pendiente de envío"
            return f"Virtual por Videoconferencia — Acceso: {enlace}"
        return evento.get_modalidad_display()

    @classmethod
    def build_notice_payload(
        cls,
        evento: EventoInstitucional,
        socio: Socio,
    ) -> dict[str, Any]:
        """Construye el payload para el encolador de salida Outbox."""
        evento_url = frontend_link("mis-convocatorias")

        tipo_label = get_subtipo_label(evento.tipo)
        fecha_str = _format_local_datetime(evento.fecha_programada)
        modalidad_str = cls.format_modalidad_desc(evento)
        caracter_str = (
            "Asistencia obligatoria"
            if (evento.es_obligatoria and evento.es_sancionable)
            else "Informativa (sin asistencia obligatoria)"
        )

        subject = f"Convocatoria Institucional — {tipo_label}: {evento.titulo}"
        socio_identificador = str(socio.numero_socio or socio.legajo)
        socio_nombre = f"{socio.first_name} {socio.last_name}".strip()

        body_text = (
            f"Estimado/a {socio_nombre} "
            f"(N.º de socio: {socio_identificador}):\n\n"
            f"Se le notifica formalmente la citación para el siguiente evento institucional:\n\n"
            f"• Denominación: {evento.titulo}\n"
            f"• Tipo: {tipo_label}\n"
            f"• Fecha y Hora de Inicio: {fecha_str}\n"
            f"• Modalidad / Locación: {modalidad_str}\n"
            f"• Tolerancia de Tardanza: {evento.tolerancia_tardanza_minutos} minutos\n"
            f"• Carácter: {caracter_str}\n\n"
            f"Puede consultar los detalles y la nómina de convocados en la plataforma:\n"
            f"{evento_url}\n\n"
            f"Atentamente,\n"
            f"Comisión Directiva / Autoridades de Subcomisión\n"
            f"Asociación Vocacional de Estudiantes e Ingenieros Tecnológicos (A.V.E.I.T.)"
        )

        from notifications.services import render_institutional_email_html

        body_html = render_institutional_email_html(
            header_title="A.V.E.I.T. — Convocatoria Institucional",
            subtitle=f"{tipo_label}: {evento.titulo}",
            greeting=f"Estimado/a {socio_nombre} (N.º de socio: {socio_identificador}):",
            intro_paragraphs=[
                "Se le notifica formalmente la citación para el siguiente evento institucional:"
            ],
            detail_rows=[
                ("Denominación", str(evento.titulo), None),
                ("Tipo", tipo_label, None),
                ("Fecha y Hora", fecha_str, None),
                ("Modalidad", modalidad_str, None),
                ("Tolerancia", f"{evento.tolerancia_tardanza_minutos} minutos", None),
                ("Carácter", caracter_str, "#b71c1c" if evento.es_sancionable else None),
            ],
            cta_label="Ver Convocatoria",
            cta_url=evento_url,
        )

        idempotency_key = f"meeting_notice_{evento.id}_socio_{socio.id}"

        return {
            "to": [socio.email],
            "subject": subject,
            "body_text": body_text,
            "body_html": body_html,
            "idempotency_key": idempotency_key,
            "metadata": {
                "tipo_notificacion": "CONVOCATORIA_EVENTO",
                "evento_id": evento.id,
                "socio_id": socio.id,
                "categoria": evento.categoria,
                "tipo": evento.tipo,
                "es_disciplinario": bool(evento.es_sancionable),
            },
        }

    @classmethod
    def enqueue_meeting_notices(
        cls,
        evento: EventoInstitucional,
        socios_ids: list[int] | None = None,
        auto_dispatch: bool = False,
    ) -> list[EmailOutbox]:
        """
        Encola las notificaciones por correo para cada socio convocado.

        Retorna:
            Lista de instancias de EmailOutbox generadas o recuperadas por idempotencia.
        """
        convocados = cls.resolve_convocados(evento, socios_ids=socios_ids)
        if not convocados:
            logger.info("No se encontraron socios convocados para el evento ID %s.", evento.id)
            return []

        outbox_items: list[EmailOutbox] = []
        for socio in convocados:
            payload = cls.build_notice_payload(evento, socio)
            outbox, created = EmailDispatcherService.create_or_get_outbox(payload)
            if auto_dispatch:
                EmailDispatcherService.dispatch(outbox)
            outbox_items.append(outbox)

        logger.info(
            "Encoladas %d notificaciones de convocatoria para evento ID %s.",
            len(outbox_items),
            evento.id,
        )
        return outbox_items

    @classmethod
    def send_cancellation_notices(
        cls,
        evento: EventoInstitucional,
        motivo: str | None = None,
        auto_dispatch: bool = False,
    ) -> list[EmailOutbox]:
        """
        Encola y despacha avisos formales de cancelación a todos los socios citados,
        pidiendo disculpas institucionales e informando el motivo si fue especificado.
        """
        convocados = cls.resolve_convocados(evento)
        if not convocados:
            logger.info(
                "No se encontraron convocados para notificar cancelación del evento %s.", evento.id
            )
            return []

        motivo_texto = (
            motivo.strip()
            if (motivo and motivo.strip())
            else "Razones operativas y de fuerza mayor comunicadas por la autoridad convocante."
        )
        evento_url = frontend_link("mis-convocatorias")
        tipo_label = get_subtipo_label(evento.tipo)
        fecha_str = _format_local_datetime(evento.fecha_programada)
        subject = f"[AVISO FORMAL] Cancelación de Convocatoria: {evento.titulo}"

        outbox_items: list[EmailOutbox] = []
        for socio in convocados:
            socio_identificador = str(socio.numero_socio or socio.legajo)
            socio_nombre = f"{socio.first_name} {socio.last_name}".strip()
            body_text = (
                f"Estimado/a {socio_nombre} "
                f"(N.º de socio: {socio_identificador}):\n\n"
                "Le notificamos formalmente que la convocatoria al siguiente evento institucional "
                "ha sido CANCELADA:\n\n"
                f"• Denominación: {evento.titulo}\n"
                f"• Tipo: {tipo_label}\n"
                f"• Fecha prevista: {fecha_str}\n"
                f"• Motivo de Cancelación: {motivo_texto}\n\n"
                "Pedimos sinceras disculpas por los inconvenientes y cambios de agenda "
                "ocasionados.\n\n"
                f"Puede consultar sus convocatorias en la plataforma:\n{evento_url}\n\n"
                "Atentamente,\n"
                "Comisión Directiva / Autoridades Convocantes\n"
                "Asociación Vocacional de Estudiantes e Ingenieros Tecnológicos (A.V.E.I.T.)"
            )

            from notifications.services import render_institutional_email_html

            body_html = render_institutional_email_html(
                header_title="A.V.E.I.T. — Aviso Formal de Cancelación",
                subtitle=f"Cancelación de Convocatoria: {evento.titulo}",
                greeting=f"Estimado/a {socio_nombre} (N.º de socio: {socio_identificador}):",
                intro_paragraphs=[
                    "Le informamos que la siguiente convocatoria institucional ha sido "
                    "CANCELADA y queda sin efecto:"
                ],
                detail_rows=[
                    ("Denominación", str(evento.titulo), None),
                    ("Tipo", tipo_label, None),
                    ("Fecha prevista", fecha_str, None),
                    ("Motivo informado", motivo_texto, "#b71c1c"),
                ],
                closing_paragraphs=[
                    "Pedimos sinceras disculpas por los inconvenientes que esta cancelación "
                    "pudiera ocasionarle."
                ],
                cta_label="Ver Mis Convocatorias",
                cta_url=evento_url,
                accent_color="#b71c1c",
            )

            idempotency_key = f"meeting_cancellation_{evento.id}_socio_{socio.id}"
            payload = {
                "to": [socio.email],
                "subject": subject,
                "body_text": body_text,
                "body_html": body_html,
                "idempotency_key": idempotency_key,
                "metadata": {
                    "tipo_notificacion": "CANCELACION_EVENTO",
                    "evento_id": evento.id,
                    "socio_id": socio.id,
                    "motivo": motivo_texto,
                    "es_disciplinario": bool(evento.es_sancionable),
                },
            }
            outbox, _ = EmailDispatcherService.create_or_get_outbox(payload)
            if auto_dispatch:
                EmailDispatcherService.dispatch(outbox)
            outbox_items.append(outbox)

        logger.info(
            "Encoladas %d notificaciones de cancelación para evento ID %s.",
            len(outbox_items),
            evento.id,
        )
        return outbox_items

    @classmethod
    def summarize_dispatch(
        cls,
        outbox_items: list[EmailOutbox],
        *,
        context: str = "creacion",
        fallback_error: str | None = None,
    ) -> dict[str, Any]:
        """Devuelve el resumen estructurado del resultado de envío para el frontend."""
        return EmailDispatcherService.summarize_dispatch(
            outbox_items,
            context=context,
            fallback_error=fallback_error,
        )
