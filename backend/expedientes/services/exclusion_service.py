"""Servicio de dominio para la exclusión fundada de socios involucrados (SCRUM-102, EARS-102)."""

import logging
import sys
import threading
from typing import Any

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections, transaction
from django.utils import timezone

from expedientes.models import (
    CambioEstadoExpediente,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    TipoDescargoEnum,
)
from notifications.models import EmailOutbox
from notifications.services import EmailDispatcherService, render_institutional_email_html
from socios.models import Role, Socio

logger = logging.getLogger(__name__)


class ExclusionInvolucradoService:
    """Gestiona la exclusión fundada de socios imputados por el Tribunal de Disciplina."""

    @classmethod
    @transaction.atomic
    def excluir_involucrado(
        cls,
        *,
        expediente_id: int,
        socio_id: int,
        user: Any,
        motivo: str,
    ) -> dict[str, Any]:
        """Excluye de forma fundada a un socio imputado en un expediente."""
        # 1. Validar permisos: Rol TD o Staff/Superuser
        if not user or not user.is_authenticated:
            raise PermissionDenied("Debe autenticarse para excluir involucrados.")

        socio_user = getattr(user, "socio", None)
        rol = getattr(socio_user, "role", "") if socio_user else ""
        es_td = (
            (socio_user and getattr(socio_user, "is_enabled", True) and rol == Role.TD)
            or user.is_staff
            or user.is_superuser
        )
        if not es_td:
            raise PermissionDenied(
                "Solo integrantes del Tribunal de Disciplina pueden excluir involucrados."
            )

        # 2. Validar motivo obligatorio (>= 10 caracteres)
        if not motivo or len(motivo.strip()) < 10:
            raise ValidationError(
                "El motivo de exclusión es obligatorio y debe tener al menos 10 caracteres."
            )

        motivo_limpio = motivo.strip()

        # 3. Obtener expediente con lock transaccional
        try:
            expediente = (
                Expediente.objects.select_for_update()
                .prefetch_related("socios", "descargos")
                .get(pk=expediente_id)
            )
        except Expediente.DoesNotExist:
            raise ValidationError(f"No existe el expediente con ID {expediente_id}.")

        from expedientes.permissions import INVOLVED_MESSAGE, is_involved

        if is_involved(expediente, user):
            raise PermissionDenied(INVOLVED_MESSAGE)

        # Estados permitidos: previo a EMITIDO
        if expediente.estado == EstadoExpedienteEnum.EMITIDO:
            raise ValidationError(
                "No se puede excluir un socio de un expediente ya emitido o cerrado."
            )

        # 4. Validar pertenencia del socio al expediente
        todos_socios = list(expediente.socios.all())
        if not todos_socios and expediente.socio:
            todos_socios = [expediente.socio]

        socio_imputado = next((s for s in todos_socios if s.id == socio_id), None)
        if socio_imputado is None:
            socio_db = Socio.objects.filter(pk=socio_id).first()
            if not socio_db or (
                socio_db.id != expediente.socio_id and socio_db not in expediente.socios.all()
            ):
                raise ValidationError(
                    "El socio especificado no se encuentra involucrado en este expediente."
                )
            socio_imputado = socio_db

        # 5. Obtener o crear DescargoExpediente para persistir la exclusión
        descargo, _ = DescargoExpediente.objects.select_for_update().get_or_create(
            expediente=expediente,
            socio=socio_imputado,
            defaults={
                "tipo": TipoDescargoEnum.T02_CERTIFICADO,
                "es_vigente": False,
                "texto": "",
            },
        )

        nro_socio = getattr(socio_imputado, "numero_socio", None) or socio_imputado.legajo
        if descargo.esta_excluido:
            raise ValidationError(
                f"El socio {nro_socio} ya fue excluido previamente de este expediente."
            )

        # Registrar la exclusión inmutable
        descargo.esta_excluido = True
        descargo.motivo_exclusion = motivo_limpio
        descargo.excluido_por = user
        descargo.excluido_at = timezone.now()
        descargo.es_vigente = False
        descargo.puntaje_ratificado = "0.00"
        descargo.save()

        # 6. Despacho de notificaciones vía EmailOutbox (Socio imputado y Solicitante)
        cls._despachar_notificaciones_exclusion(
            expediente=expediente,
            socio=socio_imputado,
            motivo=motivo_limpio,
        )

        # 7. Verificar involucrados activos restantes
        todos_socios_ids = {s.id for s in todos_socios}
        if expediente.socio_id:
            todos_socios_ids.add(expediente.socio_id)

        excluidos_ids = set(
            DescargoExpediente.objects.filter(
                expediente=expediente,
                socio_id__in=todos_socios_ids,
                esta_excluido=True,
            ).values_list("socio_id", flat=True)
        )
        activos_restantes = todos_socios_ids - excluidos_ids
        expediente_archivado = False

        # El excluido ya no debe descargo: si era el único pendiente, la causa queda completa.
        descargo_presentado = expediente.todos_presentaron_descargo()
        if expediente.descargo_presentado != descargo_presentado:
            expediente.descargo_presentado = descargo_presentado
            expediente.save(update_fields=["descargo_presentado", "updated_at"])

        if len(activos_restantes) == 0:
            # Cierre administrativo directo a EMITIDO como causa archivada (Decisión PO 12/11/2026)
            estado_anterior = expediente.estado
            expediente.estado = EstadoExpedienteEnum.EMITIDO
            expediente.puntos = 0
            expediente.save(update_fields=["estado", "puntos", "updated_at"])

            actor_nro = (
                (getattr(socio_user, "numero_socio", None) or getattr(socio_user, "legajo", ""))
                if socio_user
                else getattr(user, "username", str(user))
            )
            actor_str = f"Socio {actor_nro}" if actor_nro else "Tribunal de Disciplina"

            CambioEstadoExpediente.objects.create(
                expediente=expediente,
                estado_anterior=estado_anterior,
                estado_nuevo=EstadoExpedienteEnum.EMITIDO,
                actor=actor_str,
                motivo=(
                    "Sin efecto / Expediente archivado por exclusión fundada de la totalidad "
                    f"de involucrados. Fundamento: {motivo_limpio}"
                ),
            )

            # Si existía una resolución borrador, archivarla; si no, crear resolución administrativa
            from expedientes.models import Resolucion

            resolucion_draft = expediente.resoluciones.filter(
                estado=EstadoResolucionEnum.DRAFT
            ).first()
            if resolucion_draft:
                resolucion_draft.vistos = (
                    resolucion_draft.vistos or ""
                ) + "\nExclusión fundada de imputados."
                resolucion_draft.considerandos = (
                    f"Exclusión fundada de la totalidad de involucrados: {motivo_limpio}."
                )
                resolucion_draft.articulos_resolutivos = (
                    "Artículo 1°: Archivar el presente expediente sin sanción ni impacto en puntos."
                )
                resolucion_draft.puntos_finales = 0
                resolucion_draft.estado = EstadoResolucionEnum.ISSUED
                resolucion_draft.issued_by = user
                resolucion_draft.issued_at = timezone.now()
                resolucion_draft.save()
            elif not expediente.resoluciones.filter(estado=EstadoResolucionEnum.ISSUED).exists():
                Resolucion.objects.create(
                    expediente=expediente,
                    version=1,
                    plantilla_version="v1",
                    estado=EstadoResolucionEnum.ISSUED,
                    numero_expediente_snapshot=expediente.numero,
                    vistos=(
                        f"Las actuaciones obrantes en el Expediente {expediente.numero} "
                        "y la exclusión fundada de la totalidad de los socios involucrados."
                    ),
                    considerandos=(
                        f"Sin efecto / Expediente archivado por exclusión fundada: {motivo_limpio}."
                    ),
                    articulos_resolutivos=(
                        "Artículo 1°: Archivar el presente expediente sin sanción "
                        "ni impacto en puntos."
                    ),
                    puntos_finales=0,
                    created_by=user,
                    issued_by=user,
                    issued_at=timezone.now(),
                )

            expediente_archivado = True

        return {
            "expediente": expediente,
            "descargo": descargo,
            "socio": socio_imputado,
            "expediente_archivado": expediente_archivado,
            "activos_restantes_count": len(activos_restantes),
        }

    @classmethod
    def _despachar_notificaciones_exclusion(
        cls,
        *,
        expediente: Expediente,
        socio: Socio,
        motivo: str,
    ) -> None:
        """Despacha notificaciones atómicas en EmailOutbox hacia el socio y el solicitante."""
        # 1. Notificación al socio imputado excluido
        socio_email = (
            getattr(getattr(socio, "user", None), "email", None)
            or getattr(socio, "email", None)
            or f"socio.{socio.legajo}@aveit.test"
        )

        idempotency_socio = f"exclusion-expediente-{expediente.id}-socio-{socio.id}-notif"
        subject_socio = (
            f"[AVEIT] Expediente {expediente.numero}: Desestimación e imputación sin efecto"
        )
        body_socio = (
            f"Estimado/a {socio.first_name} {socio.last_name}:\n\n"
            "Por disposición formal del Tribunal de Disciplina de A.V.E.I.T. en el marco del "
            f"expediente {expediente.numero}, se ha resuelto su EXCLUSIÓN FUNDADA.\n\n"
            f"Fundamento del Tribunal:\n{motivo}\n\n"
            "En consecuencia, se deja sin efecto todo cargo u obligación procesal respecto a su "
            "persona en estas actuaciones.\n\n"
            "Atentamente,\nTribunal de Disciplina — A.V.E.I.T."
        )

        body_socio_html = render_institutional_email_html(
            subtitle="Exclusión Fundada de Expediente Disciplinario",
            greeting=f"Estimado/a {socio.first_name} {socio.last_name}:",
            intro_paragraphs=[
                "Por disposición formal del Tribunal de Disciplina de A.V.E.I.T. en el marco del "
                f"expediente {expediente.numero}, se ha resuelto su exclusión fundada."
            ],
            detail_rows=[
                ("Expediente", str(expediente.numero), None),
                ("Resolución", "Exclusión fundada / Imputación sin efecto", "#1b5e20"),
                ("Fundamento del Tribunal", motivo, None),
            ],
            closing_paragraphs=[
                "En consecuencia, se deja sin efecto todo cargo u obligación procesal respecto a "
                "su persona en estas actuaciones."
            ],
        )

        outboxes_a_despachar: list[EmailOutbox] = []

        try:
            outbox_socio, _ = EmailDispatcherService.create_or_get_outbox(
                {
                    "to": [socio_email],
                    "subject": subject_socio,
                    "body_text": body_socio,
                    "body_html": body_socio_html,
                    "idempotency_key": idempotency_socio,
                    "metadata": {
                        "tipo": "EXCLUSION_INVOLUCRADO",
                        "expediente_id": expediente.id,
                        "socio_id": socio.id,
                    },
                }
            )
            outboxes_a_despachar.append(outbox_socio)
        except Exception as exc:
            logger.warning("Fallo al encolar notificación de exclusión al socio: %s", exc)

        # 2. Notificación al solicitante de la causa si existe
        solicitante_email = None
        solicitud = getattr(expediente, "solicitud_t01", None)
        if solicitud and getattr(solicitud, "solicitante", None):
            sol = solicitud.solicitante
            solicitante_email = (
                getattr(getattr(sol, "user", None), "email", None)
                or getattr(sol, "email", None)
                or f"solicitante.{sol.legajo}@aveit.test"
            )

        if solicitante_email:
            idempotency_sol = f"exclusion-expediente-{expediente.id}-solicitante-socio-{socio.id}"
            subject_sol = f"[AVEIT] Expediente {expediente.numero}: Exclusión de socio imputado"
            nombre_soc = f"{socio.first_name} {socio.last_name}".strip()
            nro_socio_msg = getattr(socio, "numero_socio", None) or socio.legajo
            body_sol = (
                "Estimado/a solicitante:\n\n"
                "Se le notifica que el TD ha dispuesto la exclusión fundada del socio "
                f"{nro_socio_msg} ({nombre_soc}) en el expediente {expediente.numero}.\n\n"
                f"Fundamento:\n{motivo}\n\n"
                "Atentamente,\nTribunal de Disciplina — A.V.E.I.T."
            )
            body_sol_html = render_institutional_email_html(
                subtitle="Notificación de Exclusión de Socio Imputado",
                greeting="Estimado/a solicitante:",
                intro_paragraphs=[
                    "Se le notifica que el Tribunal de Disciplina ha dispuesto la exclusión "
                    f"fundada de un socio imputado en el expediente {expediente.numero}."
                ],
                detail_rows=[
                    ("Expediente", str(expediente.numero), None),
                    ("Socio excluido", f"N.º {nro_socio_msg} ({nombre_soc})", None),
                    ("Fundamento", motivo, None),
                ],
            )
            try:
                outbox_sol, _ = EmailDispatcherService.create_or_get_outbox(
                    {
                        "to": [solicitante_email],
                        "subject": subject_sol,
                        "body_text": body_sol,
                        "body_html": body_sol_html,
                        "idempotency_key": idempotency_sol,
                        "metadata": {
                            "tipo": "EXCLUSION_INVOLUCRADO_SOLICITANTE",
                            "expediente_id": expediente.id,
                            "socio_id": socio.id,
                        },
                    }
                )
                outboxes_a_despachar.append(outbox_sol)
            except Exception as exc:
                logger.warning("Fallo al encolar notificación de exclusión al solicitante: %s", exc)

        if outboxes_a_despachar:
            cls._programar_despacho_outboxes(outboxes_a_despachar)

    @staticmethod
    def _debe_despachar_sincrono() -> bool:
        """Conserva el despacho síncrono en entorno de tests (pytest/locmem)."""
        return "pytest" in sys.modules or (
            getattr(settings, "EMAIL_BACKEND", "")
            == "django.core.mail.backends.locmem.EmailBackend"
        )

    @classmethod
    def _programar_despacho_outboxes(cls, outboxes: list[EmailOutbox]) -> None:
        """Despacha inmediatamente en tests o en segundo plano tras confirmar la transacción."""
        if cls._debe_despachar_sincrono():
            for outbox in outboxes:
                try:
                    EmailDispatcherService.dispatch(outbox)
                except Exception as exc:
                    logger.warning("Fallo al despachar notificación de exclusión: %s", exc)
            return

        outbox_ids = [outbox.id for outbox in outboxes if outbox.id]
        if not outbox_ids:
            return

        if connection.in_atomic_block:
            transaction.on_commit(lambda ids=list(outbox_ids): cls._lanzar_despacho_async(ids))
        else:
            cls._lanzar_despacho_async(outbox_ids)

    @classmethod
    def _lanzar_despacho_async(cls, outbox_ids: list[int]) -> None:
        """Inicia un hilo demonio para enviar correos SMTP sin bloquear la respuesta HTTP."""
        thread = threading.Thread(
            target=cls._ejecutar_despacho_outbox,
            args=(list(outbox_ids),),
            daemon=True,
        )
        thread.start()

    @classmethod
    def _ejecutar_despacho_outbox(cls, outbox_ids: list[int]) -> None:
        """Ejecuta el despacho de registros EmailOutbox cerrando conexiones DB al finalizar."""
        try:
            for outbox in EmailOutbox.objects.filter(pk__in=outbox_ids).order_by("id"):
                try:
                    EmailDispatcherService.dispatch(outbox)
                except Exception as exc:
                    logger.warning(
                        "Fallo al despachar notificación de exclusión (outbox_id=%s): %s",
                        outbox.id,
                        exc,
                    )
        except Exception as exc:
            logger.warning("Error inesperado al despachar notificaciones de exclusión: %s", exc)
        finally:
            connections.close_all()
