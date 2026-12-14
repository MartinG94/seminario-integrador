"""Políticas puras de autorización y privacidad para registros de asistencia (SCRUM-86)."""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from expedientes.models import EstadoAsistenciaEventoEnum
from socios.models import Role


def _extract_socio(user: Any) -> Any | None:
    """Obtiene el Socio asociado al usuario autenticado si existe y está habilitado."""
    if not user or not getattr(user, "is_authenticated", False):
        return None
    socio = getattr(user, "socio", None)
    if socio is None or not getattr(socio, "is_enabled", False):
        return None
    return socio


def can_record_attendance(user: Any, evento: Any) -> bool:
    """Solo Comisión Directiva (Role.CD) o el responsable (convocante) del evento (RF-46)."""
    socio = _extract_socio(user)
    if socio is None:
        return False
    return socio.role == Role.CD or evento.convocante_id == socio.id


def can_view_attendance_reason(user: Any, evento: Any, asistencia: Any) -> bool:
    """Determina si el usuario puede ver el motivo completo de una asistencia (RF-67, RF-68).

    Pueden ver el motivo:
    - Comisión Directiva (Role.CD).
    - Responsable / convocante del evento.
    - Tribunal de Disciplina (Role.TD) únicamente si esa asistencia generó expediente.
    - El propio socio titular de la asistencia.
    """
    socio = _extract_socio(user)
    if socio is None:
        return False

    if socio.role == Role.CD:
        return True

    if evento.convocante_id == socio.id:
        return True

    asistencia_socio_id = getattr(asistencia, "socio_id", None)
    if asistencia_socio_id is not None and asistencia_socio_id == socio.id:
        return True

    expediente_id = getattr(asistencia, "expediente_generado_id", None)
    if socio.role == Role.TD and expediente_id is not None:
        return True

    return False


def build_neutral_caratula(tipo_falta: str, evento: Any) -> str:
    """Construye carátula neutra sin motivo privado ni artículos (B2, RF-68, RF-76)."""
    fecha_prog = getattr(evento, "fecha_programada", None)
    if fecha_prog is not None:
        if timezone.is_aware(fecha_prog):
            fecha_prog = timezone.localtime(fecha_prog)
        fecha_str = fecha_prog.strftime("%d/%m/%Y")
    else:
        fecha_str = "fecha sin especificar"

    titulo = getattr(evento, "titulo", None) or "evento institucional"
    labels = {
        EstadoAsistenciaEventoEnum.AUSENTE: "Inasistencia sin justificar a",
        EstadoAsistenciaEventoEnum.TARDE_GRAVE: "Llegada tarde grave a",
        EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE: "Retiro anticipado grave de",
        EstadoAsistenciaEventoEnum.TARDE_LEVE: "Llegada tarde leve a",
        EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE: "Retiro anticipado leve de",
    }
    prefijo = labels.get(tipo_falta, "Incumplimiento de asistencia a")
    return f"{prefijo} {titulo} ({fecha_str})."
