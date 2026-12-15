"""Patrón Strategy para captura y procesamiento de asistencia a eventos institucionales (CA10).

Implementa:
- AttendanceCaptureStrategy (interfaz base abstracta).
- ManualAttendanceStrategy (carga manual desde formulario o grilla web).
- BiometricAttendanceStrategy (procesamiento de marcaciones de reloj / lector biométrico).
- AttendanceStrategyFactory (factoría desacoplada según MetodoCapturaAsistenciaEnum).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from expedientes.models import (
    EstadoAsistenciaEventoEnum,
    MetodoCapturaAsistenciaEnum,
)

if TYPE_CHECKING:
    from expedientes.models import EventoInstitucional

# Motivo que registra el sistema cuando un convocado no figura en el archivo del lector.
MOTIVO_AUSENTE_POR_LECTOR = "No registró ingreso en el lector."


@dataclass
class AttendanceRecordDTO:
    """DTO tipado que encapsula el resultado del análisis de asistencia por socio."""

    socio_id: int
    estado_asistencia: str
    hora_registro: datetime | None = None
    hora_salida: datetime | None = None
    minutos_tardanza: int = 0
    minutos_retiro_anticipado: int = 0
    metodo_captura: str = MetodoCapturaAsistenciaEnum.MANUAL
    dispositivo_id: str | None = None
    motivo: str = ""
    observaciones: str = ""


class AttendanceCaptureStrategy(ABC):
    """Estrategia abstracta de captura y tipificación de asistencia."""

    @abstractmethod
    def process(
        self,
        *,
        evento: "EventoInstitucional",
        marcaciones: list[dict[str, Any]],
        convocados_ids: list[int] | None = None,
        **kwargs: Any,
    ) -> list[AttendanceRecordDTO]:
        """Procesa una lista de marcaciones y devuelve lista de AttendanceRecordDTO."""
        raise NotImplementedError


class ManualAttendanceStrategy(AttendanceCaptureStrategy):
    """Estrategia para carga manual de asistencia sin convertir no reportados a AUSENTE."""

    ESTADO_ALIASES: dict[str, str] = {
        "AUSENTE_INJUSTIFICADO": EstadoAsistenciaEventoEnum.AUSENTE,
        "TARDANZA_LEVE": EstadoAsistenciaEventoEnum.TARDE_LEVE,
        "TARDANZA_GRAVE": EstadoAsistenciaEventoEnum.TARDE_GRAVE,
        "RETIRO_ANTICIPADO": EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
    }

    @staticmethod
    def _validate_socio_convocado(socio_id: int, convocados_set: set[int] | None) -> None:
        if convocados_set is not None and socio_id not in convocados_set:
            raise ValueError(
                "No se puede registrar asistencia para socios que no fueron convocados al evento."
            )

    @staticmethod
    def _parse_non_negative_minutes(raw_value: Any, field_name: str) -> int:
        if raw_value in (None, ""):
            return 0
        try:
            value = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"El campo '{field_name}' debe ser un número entero válido.") from exc
        if value < 0:
            raise ValueError(f"El campo '{field_name}' no puede ser negativo.")
        return value

    def process(
        self,
        *,
        evento: "EventoInstitucional",
        marcaciones: list[dict[str, Any]],
        convocados_ids: list[int] | None = None,
        **kwargs: Any,
    ) -> list[AttendanceRecordDTO]:
        records: list[AttendanceRecordDTO] = []
        convocados_set = set(convocados_ids) if convocados_ids is not None else None

        for item in marcaciones:
            socio_id = item["socio_id"]
            ManualAttendanceStrategy._validate_socio_convocado(socio_id, convocados_set)
            raw_estado = item.get("estado_asistencia", EstadoAsistenciaEventoEnum.PRESENTE)
            estado = self.ESTADO_ALIASES.get(str(raw_estado), str(raw_estado))
            if estado not in EstadoAsistenciaEventoEnum.values:
                raise ValueError(f"Estado de asistencia '{raw_estado}' no es válido.")

            minutos_tardanza = ManualAttendanceStrategy._parse_non_negative_minutes(
                item.get("minutos_tardanza"), "minutos_tardanza"
            )
            minutos_retiro = ManualAttendanceStrategy._parse_non_negative_minutes(
                item.get("minutos_retiro_anticipado"), "minutos_retiro_anticipado"
            )

            motivo = str(item.get("motivo", "")).strip()
            observaciones = str(item.get("observaciones", "")).strip()

            records.append(
                AttendanceRecordDTO(
                    socio_id=socio_id,
                    estado_asistencia=estado,
                    hora_registro=None,
                    hora_salida=None,
                    minutos_tardanza=minutos_tardanza,
                    minutos_retiro_anticipado=minutos_retiro,
                    metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                    dispositivo_id=None,
                    motivo=motivo,
                    observaciones=observaciones,
                )
            )

        return records


def calculate_biometric_state(
    *,
    inicio_evento: datetime,
    fin_evento: datetime | None,
    hora_registro: datetime,
    hora_salida: datetime | None,
    tolerancia_leve: int,
    tolerancia_grave: int,
) -> tuple[str, int, int]:
    """Calcula estado biométrico, minutos de tardanza y retiro según tolerancias y RF-64."""
    diff_tardanza_sec = (hora_registro - inicio_evento).total_seconds()
    minutos_tardanza = max(0, int(diff_tardanza_sec // 60))

    if minutos_tardanza <= tolerancia_leve:
        estado = EstadoAsistenciaEventoEnum.PRESENTE
    elif minutos_tardanza <= tolerancia_grave:
        estado = EstadoAsistenciaEventoEnum.TARDE_LEVE
    else:
        estado = EstadoAsistenciaEventoEnum.TARDE_GRAVE

    minutos_retiro = 0
    if hora_salida and fin_evento and hora_salida < fin_evento:
        diff_retiro_sec = (fin_evento - hora_salida).total_seconds()
        minutos_retiro = max(0, int(diff_retiro_sec // 60))
        if minutos_retiro > tolerancia_grave:
            # RF-64 / R3-002: retiro grave prevalece salvo que ya haya llegada tarde grave
            if estado != EstadoAsistenciaEventoEnum.TARDE_GRAVE:
                estado = EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE
        elif minutos_retiro > tolerancia_leve:
            # RF-64: retiro leve solo cuenta si llegó a horario
            if estado == EstadoAsistenciaEventoEnum.PRESENTE:
                estado = EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE

    return estado, minutos_tardanza, minutos_retiro


class BiometricAttendanceStrategy(AttendanceCaptureStrategy):
    """
    Estrategia para lectura de reloj biométrico.
    Calcula deltas de tardanza y retiro anticipado según marcas horarias y tolerancias del evento.
    """

    def process(
        self,
        *,
        evento: "EventoInstitucional",
        marcaciones: list[dict[str, Any]],
        convocados_ids: list[int] | None = None,
        **kwargs: Any,
    ) -> list[AttendanceRecordDTO]:
        records: list[AttendanceRecordDTO] = []
        convocados_set = set(convocados_ids) if convocados_ids is not None else None

        tolerancia_tardanza = evento.tolerancia_tardanza_minutos
        tolerancia_grave = getattr(evento, "tolerancia_grave_minutos", None) or 30
        inicio_evento = evento.fecha_programada
        fin_evento = evento.fecha_fin or evento.fecha_hora_cierre_efectivo

        for item in marcaciones:
            s_id = item["socio_id"]
            ManualAttendanceStrategy._validate_socio_convocado(s_id, convocados_set)
            if not item.get("hora_registro"):
                motivo = str(item.get("motivo") or "").strip()
                records.append(
                    AttendanceRecordDTO(
                        socio_id=s_id,
                        estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE,
                        metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
                        dispositivo_id=item.get("dispositivo_id"),
                        motivo=motivo,
                    )
                )
                continue

            hora_registro = item["hora_registro"]
            if isinstance(hora_registro, str):
                hora_registro = datetime.fromisoformat(hora_registro)

            hora_salida = item.get("hora_salida")
            if isinstance(hora_salida, str):
                hora_salida = datetime.fromisoformat(hora_salida)

            estado, minutos_tardanza, minutos_retiro = calculate_biometric_state(
                inicio_evento=inicio_evento,
                fin_evento=fin_evento,
                hora_registro=hora_registro,
                hora_salida=hora_salida,
                tolerancia_leve=tolerancia_tardanza,
                tolerancia_grave=tolerancia_grave,
            )

            motivo = str(item.get("motivo") or "").strip()
            observaciones = str(item.get("observaciones") or "").strip()

            records.append(
                AttendanceRecordDTO(
                    socio_id=s_id,
                    estado_asistencia=estado,
                    hora_registro=hora_registro,
                    hora_salida=hora_salida,
                    minutos_tardanza=minutos_tardanza,
                    minutos_retiro_anticipado=minutos_retiro,
                    metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
                    dispositivo_id=item.get("dispositivo_id"),
                    motivo=motivo,
                    observaciones=observaciones,
                )
            )

        return records


class AttendanceStrategyFactory:
    """Factoría de instanciación de estrategias de asistencia."""

    _STRATEGIES: dict[str, type[AttendanceCaptureStrategy]] = {
        MetodoCapturaAsistenciaEnum.MANUAL: ManualAttendanceStrategy,
        MetodoCapturaAsistenciaEnum.BIOMETRICO: BiometricAttendanceStrategy,
        "MANUAL": ManualAttendanceStrategy,
        "BIOMETRICO": BiometricAttendanceStrategy,
    }

    @classmethod
    def get_strategy(cls, metodo: str | MetodoCapturaAsistenciaEnum) -> AttendanceCaptureStrategy:
        metodo_key = str(metodo).upper()
        strategy_class = cls._STRATEGIES.get(metodo_key)
        if not strategy_class:
            raise ValueError("El método de captura indicado no es válido.")
        return strategy_class()
