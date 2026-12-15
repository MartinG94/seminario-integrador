"""Servicios transaccionales para apertura y transiciones de expedientes."""

import logging
import re
import unicodedata
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.services.system_parameters import SystemParameterService
from expedientes.domain.calendar import compute_business_deadline
from expedientes.domain.holiday_provider import DbHolidayProvider
from expedientes.models import (
    CambioEstadoExpediente,
    ClasificacionExpedienteEnum,
    EstadoExpedienteEnum,
    Expediente,
    ExpedienteNumberSequence,
    UrgenciaExpedienteEnum,
)
from expedientes.services.tribunal_composition_service import TribunalCompositionService
from socios.models import Socio

logger = logging.getLogger(__name__)

_SUBCOMISION_TO_CLASIFICACION: dict[str, str] = {
    "comision directiva": "CD",
    "recursos humanos": "RRHH",
    "prensa": "PRENSA",
    "prensa y difusion": "PRENSA",
    "eventos": "OYE",
    "organizacion y eventos": "OYE",
    "gestion social y ambiental": "GSA",
    "relaciones institucionales": "RII",
    "computos": "COMPUTOS",
    "tribunal de disciplina": "TD",
    "rifas": "CR",
    "comision rifaria": "CR",
    "mantenimiento": "MANTENIMIENTO",
    "revisores de cuentas": "RC",
    "grupo de viaje y permanencia": "GVP",
}


def _normalize_label(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.strip().lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def resolve_clasificacion_for_subcomision(subcomision_name: str | None) -> str:
    """Resuelve el código de clasificación activo según la subcomisión del creador."""
    if not subcomision_name or not subcomision_name.strip():
        return ClasificacionExpedienteEnum.GENERAL

    normalized = _normalize_label(subcomision_name)
    if normalized in ("", "sin subcomision"):
        return ClasificacionExpedienteEnum.GENERAL

    active_map = SystemParameterService.get_clasificaciones_map(only_active=True)

    # 1. Coincidencia directa por código o etiqueta activa del catálogo
    for code, label in active_map.items():
        if _normalize_label(code) == normalized or _normalize_label(label) == normalized:
            return code

    # 2. Equivalencia canónica desde nombres de `socios_subcomision`
    mapped_code = _SUBCOMISION_TO_CLASIFICACION.get(normalized)
    if mapped_code and mapped_code in active_map:
        return mapped_code

    return ClasificacionExpedienteEnum.GENERAL


class ExpedienteWorkflowService:
    """Aplica el ciclo secuencial y auditable del Art. 12."""

    NEXT_STATE = {
        EstadoExpedienteEnum.CREADO: EstadoExpedienteEnum.JUSTIFICANDO,
        EstadoExpedienteEnum.JUSTIFICANDO: EstadoExpedienteEnum.REVISION_RESOLUCION,
        EstadoExpedienteEnum.REVISION_RESOLUCION: EstadoExpedienteEnum.ESPERA_RESOLUCION,
        EstadoExpedienteEnum.ESPERA_RESOLUCION: EstadoExpedienteEnum.PENDIENTE_CORREOS,
        EstadoExpedienteEnum.PENDIENTE_CORREOS: EstadoExpedienteEnum.EMITIDO,
    }

    @staticmethod
    def format_numero(value: int, year: int) -> str:
        return f"{value}/{year}"

    @classmethod
    def reserve_numero(cls, year: int | None = None) -> str:
        """Reserva un número canónico compartido por solicitudes y expedientes."""
        target_year = year or timezone.localdate().year
        while True:
            numero = cls.format_numero(
                ExpedienteNumberSequence.next_value(target_year), target_year
            )
            if not Expediente.objects.filter(numero=numero).exists():
                from expedientes.models import SolicitudT01

                if not SolicitudT01.objects.filter(numero_expediente=numero).exists():
                    return numero

    @classmethod
    @transaction.atomic
    def open_expediente(
        cls,
        *,
        motivo: str,
        socio_ids: list[int],
        actor: str,
        urgencia: str = UrgenciaExpedienteEnum.NORMAL,
        points: Decimal = Decimal("-1.0"),
        titulo: str = "",
        numero: str | None = None,
        clasificacion: str | None = None,
    ) -> Expediente:
        if not motivo.strip():
            raise ValidationError({"motivo": "El motivo de apertura es obligatorio."})
        if not socio_ids:
            raise ValidationError({"socios": "Debe asociarse al menos un socio."})
        if numero is not None and not re.fullmatch(r"\d+/\d{4}", numero):
            raise ValidationError({"numero": "El número debe tener formato N/YYYY."})
        if Socio.objects.filter(pk__in=socio_ids).count() != len(set(socio_ids)):
            raise ValidationError({"socios": "Uno o más socios no existen."})

        year = timezone.localdate().year
        numero_canonico = numero or cls.reserve_numero(year)
        expediente = Expediente.objects.create(
            numero=numero_canonico,
            socio_id=socio_ids[0],
            motivo=motivo.strip(),
            titulo=(titulo or motivo).strip()[:255],
            estado=EstadoExpedienteEnum.CREADO,
            urgencia=urgencia,
            puntos=points,
            clasificacion=clasificacion or ClasificacionExpedienteEnum.GENERAL,
        )
        expediente.socios.set(socio_ids)
        CambioEstadoExpediente.objects.create(
            expediente=expediente,
            estado_anterior=EstadoExpedienteEnum.CREADO,
            estado_nuevo=EstadoExpedienteEnum.CREADO,
            actor=actor,
            motivo=motivo.strip(),
        )
        TribunalCompositionService.notify_if_ad_hoc(expediente)
        if getattr(settings, "AUTO_DISPATCH_OPENING_EMAIL", False):
            exp_id = expediente.id
            transaction.on_commit(lambda: cls._auto_dispatch_opening(exp_id))
        return expediente

    @classmethod
    def _auto_dispatch_opening(cls, expediente_id: int) -> None:
        """Transiciona automáticamente Creado -> Justificando y despacha la notificación formal.

        Se ejecuta tras el commit de apertura para nunca abortar ni hacer rollback de la
        creación del expediente ante falta de email o fallas de transporte SMTP.
        """
        from expedientes.services.opening_notification_service import (
            InvalidCaseStatusError,
            MissingSocioEmailError,
            OpeningNotificationService,
        )

        try:
            OpeningNotificationService.dispatch_opening(
                expediente_id=expediente_id,
                actor="SISTEMA",
            )
        except (InvalidCaseStatusError, MissingSocioEmailError) as exc:
            logger.warning(
                "Despacho automático omitido para expediente %s (%s).",
                expediente_id,
                type(exc).__name__,
            )
        except Exception as exc:
            logger.warning(
                "Error inesperado en despacho automático de expediente %s (%s).",
                expediente_id,
                type(exc).__name__,
            )

    @classmethod
    @transaction.atomic
    def transition(
        cls,
        *,
        expediente_id: int,
        estado_nuevo: str,
        actor: str,
        motivo: str,
        ahora: datetime | None = None,
        recalcular_plazo_vencido: bool = False,
    ) -> Expediente:
        if not motivo.strip():
            raise ValidationError({"motivo": "El motivo de transición es obligatorio."})
        if estado_nuevo not in EstadoExpedienteEnum.values:
            raise ValidationError({"estado": "El estado solicitado no es válido."})

        expediente = Expediente.objects.select_for_update().get(pk=expediente_id)
        estado_esperado = cls.NEXT_STATE.get(expediente.estado)
        if estado_nuevo != estado_esperado:
            raise ValidationError(
                {"estado": "La transición debe avanzar exactamente al siguiente estado."}
            )
        if estado_nuevo == EstadoExpedienteEnum.EMITIDO and not expediente.concepto:
            raise ValidationError(
                {
                    "concepto": (
                        "El Tribunal debe clasificar el concepto del expediente "
                        "(GSA, GVP, CD, etc.) antes de emitirlo."
                    )
                }
            )
        momento = ahora or timezone.now()
        # En los T01 el plazo efectivo es el último período de apelación abierto (PB-02).
        from expedientes.services.t01_appeal_service import T01AppealService

        plazo_efectivo = T01AppealService.effective_deadline(expediente)
        if expediente.estado == EstadoExpedienteEnum.JUSTIFICANDO and (
            not plazo_efectivo or momento < plazo_efectivo
        ):
            raise ValidationError(
                {
                    "estado": (
                        "El expediente permanece en período de justificaciones hasta que "
                        f"venza el plazo de {SystemParameterService.descargo_business_days()} "
                        "días hábiles."
                    )
                }
            )

        if estado_nuevo == EstadoExpedienteEnum.PENDIENTE_CORREOS:
            # Adoptar la resolución estampa los responsables no involucrados (Art. 95).
            TribunalCompositionService.stamp_for_resolution(expediente)

        estado_anterior = expediente.estado
        expediente.estado = estado_nuevo
        fields_to_update = ["estado", "updated_at"]
        debe_recalcular = not expediente.plazo_limite_at or (
            recalcular_plazo_vencido and expediente.plazo_limite_at <= momento
        )
        if estado_nuevo == EstadoExpedienteEnum.JUSTIFICANDO and debe_recalcular:
            start_at = momento
            expediente.plazo_inicio_at = start_at
            expediente.plazo_limite_at = T01AppealService.open_initial_periods(
                expediente, start_at
            ) or compute_business_deadline(
                start_at=start_at,
                business_days=SystemParameterService.descargo_business_days(),
                holiday_provider=DbHolidayProvider(),
            )
            fields_to_update.extend(["plazo_inicio_at", "plazo_limite_at"])
        expediente.save(update_fields=fields_to_update)
        CambioEstadoExpediente.objects.create(
            expediente=expediente,
            estado_anterior=estado_anterior,
            estado_nuevo=estado_nuevo,
            actor=actor,
            motivo=motivo.strip(),
        )
        return expediente

    @classmethod
    @transaction.atomic
    def reopen_appeal_period(cls, *, expediente_id: int, actor: str, motivo: str) -> Expediente:
        """Devuelve un T01 en revisión al período de justificaciones (PB-02, CA5).

        Única excepción al avance secuencial del Art. 12: la invoca la adecuación aprobada
        por el TD para garantizar el derecho de defensa de los socios afectados.
        """
        expediente = Expediente.objects.select_for_update().get(pk=expediente_id)
        if expediente.estado != EstadoExpedienteEnum.REVISION_RESOLUCION:
            raise ValidationError(
                {"estado": "Sólo un expediente en revisión puede reabrir el período de apelación."}
            )
        expediente.estado = EstadoExpedienteEnum.JUSTIFICANDO
        expediente.save(update_fields=["estado", "updated_at"])
        CambioEstadoExpediente.objects.create(
            expediente=expediente,
            estado_anterior=EstadoExpedienteEnum.REVISION_RESOLUCION,
            estado_nuevo=EstadoExpedienteEnum.JUSTIFICANDO,
            actor=actor,
            motivo=motivo,
        )
        return expediente
