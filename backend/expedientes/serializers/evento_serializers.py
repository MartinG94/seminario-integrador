"""Serializadores para Eventos Institucionales, Asistencias y Apercibimientos (CA1 a CA10).

Implementa:
- EventoInstitucionalSerializer: Serialización completa con totales y convocados.
- EventoInstitucionalCreateSerializer: Validación de categorías, coherencia de subtipos,
  modalidad, ubicación requerida según modalidad, fecha fin opcional >= fecha programada,
  y despacho transaccional de convocatorias y notificaciones outbox.
- AsistenciaEventoSerializer: Serialización individual con motivo circunstanciado (CA10).
- AsistenciaEventoBulkUpdateSerializer / ReportarAsistenciaSerializer: Validación de motivo
  obligatorio/editable por convocado y procesamiento con AttendanceProcessingService.
- RegistroApercibimientoSerializer: Serialización del libro mayor de apercibimientos y regla 3:1.
"""

import logging
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from core.services.system_parameters import SystemParameterService
from expedientes.domain.attendance_policy import (
    can_record_attendance,
    can_view_attendance_reason,
)
from expedientes.domain.event_lifecycle import effective_state
from expedientes.domain.event_types import (
    SUBTIPO_TO_PARAMETER_KEY,
    get_subtipo_label,
    is_valid_subtipo_for_categoria,
    validate_activity_penalty_points,
)
from expedientes.models import (
    AsistenciaEvento,
    AtencionFelicitacion,
    CategoriaEventoEnum,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EventoConvocado,
    EventoInstitucional,
    MetodoCapturaAsistenciaEnum,
    ModalidadEventoEnum,
    ModoConvocatoriaEnum,
    SubtipoReunionEnum,
)
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from expedientes.services.meeting_notice_notification_service import (
    MeetingNoticeNotificationService,
)
from socios.models import Role, Socio

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Asistencias Serializers
# ---------------------------------------------------------------------------


class AsistenciaEventoSerializer(serializers.ModelSerializer):
    """Serializador para registros individuales de asistencia con motivo circunstanciado (CA10)."""

    evento_id = serializers.IntegerField(source="evento.id", read_only=True)
    evento_titulo = serializers.CharField(source="evento.titulo", read_only=True)
    socio_id = serializers.IntegerField(source="socio.id", read_only=True)
    socio_nombre = serializers.SerializerMethodField()
    # SCRUM-138 A-15: la planilla muestra un dato por columna (notasPO) y el Grupo.
    socio_apellido = serializers.CharField(source="socio.last_name", read_only=True)
    socio_nombre_pila = serializers.CharField(source="socio.first_name", read_only=True)
    socio_grupo = serializers.SerializerMethodField()
    socio_numero_socio = serializers.IntegerField(
        source="socio.numero_socio", allow_null=True, read_only=True
    )
    socio_legajo = serializers.CharField(source="socio.legajo", read_only=True)
    socio_subcomision = serializers.CharField(
        source="socio.subcomision.name", default="", read_only=True
    )
    estado_asistencia_display = serializers.SerializerMethodField()
    metodo_captura_display = serializers.SerializerMethodField()
    expediente_generado_numero = serializers.CharField(
        source="expediente_generado.numero", default=None, read_only=True
    )
    apercibimiento_generado_id = serializers.SerializerMethodField()
    motivo_reservado = serializers.SerializerMethodField()

    class Meta:
        model = AsistenciaEvento
        fields = [
            "id",
            "evento_id",
            "evento_titulo",
            "socio_id",
            "socio_nombre",
            "socio_apellido",
            "socio_nombre_pila",
            "socio_grupo",
            "socio_numero_socio",
            "socio_legajo",
            "socio_subcomision",
            "estado_asistencia",
            "estado_asistencia_display",
            "hora_registro",
            "hora_salida",
            "minutos_tardanza",
            "minutos_retiro_anticipado",
            "metodo_captura",
            "metodo_captura_display",
            "dispositivo_id",
            "motivo",
            "motivo_reservado",
            "observaciones",
            "procesado_disciplinario",
            "expediente_generado",
            "expediente_generado_numero",
            "apercibimiento_generado_id",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "evento_id",
            "evento_titulo",
            "socio_id",
            "socio_nombre",
            "socio_apellido",
            "socio_nombre_pila",
            "socio_grupo",
            "socio_numero_socio",
            "socio_legajo",
            "socio_subcomision",
            "estado_asistencia_display",
            "metodo_captura_display",
            "motivo_reservado",
            "procesado_disciplinario",
            "expediente_generado",
            "expediente_generado_numero",
            "apercibimiento_generado_id",
            "created_at",
        ]

    def get_socio_nombre(self, obj: Any) -> str:
        socio = obj.socio
        return f"{socio.first_name} {socio.last_name}".strip()

    def get_socio_grupo(self, obj: Any) -> str | None:
        """Grupo (Gxx) del mapa que arma la vista en lote; sin mapa no consulta por fila."""
        grupo = (self.context.get("groups_map") or {}).get(obj.socio_id)
        return f"G{grupo}" if grupo is not None else None

    def get_estado_asistencia_display(self, obj: Any) -> str:
        if getattr(obj, "estado_asistencia", None) == "SIN_REGISTRO":
            return "Sin registro"
        if hasattr(obj, "get_estado_asistencia_display"):
            return obj.get_estado_asistencia_display()
        return str(
            dict(EstadoAsistenciaEventoEnum.choices).get(
                obj.estado_asistencia, obj.estado_asistencia
            )
        )

    def get_metodo_captura_display(self, obj: Any) -> str:
        if hasattr(obj, "get_metodo_captura_display"):
            return obj.get_metodo_captura_display()
        return str(
            dict(MetodoCapturaAsistenciaEnum.choices).get(obj.metodo_captura, obj.metodo_captura)
        )

    def get_apercibimiento_generado_id(self, obj: Any) -> int | None:
        return 1 if getattr(obj, "notificado", False) else None

    def get_motivo_reservado(self, obj: Any) -> bool:
        if (
            getattr(obj, "estado_asistencia", None) == "SIN_REGISTRO"
            or getattr(obj, "id", None) is None
        ):
            return False
        request = self.context.get("request")
        if request is None:
            return False
        return not can_view_attendance_reason(request.user, obj.evento, obj)

    def to_representation(self, instance: Any) -> dict[str, Any]:
        data = super().to_representation(instance)
        if (
            getattr(instance, "estado_asistencia", None) == "SIN_REGISTRO"
            or getattr(instance, "id", None) is None
        ):
            data["motivo"] = ""
            data["observaciones"] = ""
            data["motivo_reservado"] = False
            return data
        if data.get("motivo_reservado"):
            data["motivo"] = "Reservado"
            data["observaciones"] = ""
        return data


class AsistenciaItemInputSerializer(serializers.Serializer):
    """Valida cada registro de asistencia con motivo circunstanciado obligatorio (CA10)."""

    ESTADO_ALIASES: dict[str, str] = {
        "AUSENTE_INJUSTIFICADO": EstadoAsistenciaEventoEnum.AUSENTE,
        "TARDANZA_LEVE": EstadoAsistenciaEventoEnum.TARDE_LEVE,
        "TARDANZA_GRAVE": EstadoAsistenciaEventoEnum.TARDE_GRAVE,
        "RETIRO_ANTICIPADO": EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
    }

    socio_id = serializers.IntegerField(
        required=True,
        help_text="ID del socio convocado.",
    )
    estado_asistencia = serializers.CharField(
        required=True,
        help_text="Estado tipificado de la asistencia.",
    )
    motivo = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
        help_text=(
            "Motivo u observación circunstanciada (opcional en guardado parcial, "
            "obligatorio al cerrar el evento - RF-48)."
        ),
    )
    minutos_tardanza = serializers.IntegerField(required=False, default=0, min_value=0)
    minutos_retiro_anticipado = serializers.IntegerField(required=False, default=0, min_value=0)
    observaciones = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_estado_asistencia(self, value: str) -> str:
        normalized = self.ESTADO_ALIASES.get(value, value)
        if normalized not in EstadoAsistenciaEventoEnum.values:
            etiquetas = ", ".join(label for _, label in EstadoAsistenciaEventoEnum.choices)
            raise serializers.ValidationError(
                f"El estado de asistencia ingresado no es válido. Valores permitidos: {etiquetas}."
            )
        return normalized

    def validate_socio_id(self, value: int) -> int:
        if not Socio.objects.filter(pk=value).exists():
            raise serializers.ValidationError(
                f"El socio con ID {value} no existe en el padrón institucional."
            )
        return value

    def validate_motivo(self, value: str) -> str:
        return (value or "").strip()


class AsistenciaEventoBulkUpdateSerializer(serializers.Serializer):
    """Payload para cargar, actualizar o reportar asistencias masivamente en un evento."""

    asistencias = AsistenciaItemInputSerializer(
        many=True,
        required=False,
        default=list,
        allow_empty=True,
        help_text="Lista de asistencias por socio convocado.",
    )
    metodo_captura = serializers.ChoiceField(
        choices=MetodoCapturaAsistenciaEnum.choices,
        default=MetodoCapturaAsistenciaEnum.MANUAL,
        required=False,
        help_text="Estrategia de captura empleada.",
    )
    estrategia = serializers.ChoiceField(
        choices=MetodoCapturaAsistenciaEnum.choices,
        required=False,
        write_only=True,
        help_text="Alias de estrategia de captura empleada.",
    )
    cerrar_evento = serializers.BooleanField(
        required=False,
        default=True,
        help_text="Indica si debe marcarse el evento como CERRADO tras el procesamiento.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        estrategia = attrs.pop("estrategia", None)
        metodo_captura = attrs.get("metodo_captura", MetodoCapturaAsistenciaEnum.MANUAL)
        if (estrategia is not None and estrategia != MetodoCapturaAsistenciaEnum.MANUAL) or (
            metodo_captura != MetodoCapturaAsistenciaEnum.MANUAL
        ):
            raise serializers.ValidationError(
                {
                    "metodo_captura": (
                        "La captura biométrica solo puede cargarse mediante el importador de "
                        "archivo del lector."
                    )
                }
            )
        attrs["metodo_captura"] = MetodoCapturaAsistenciaEnum.MANUAL
        cerrar_evento = attrs.get("cerrar_evento", True)
        asistencias = attrs.get("asistencias", [])
        if not cerrar_evento and not asistencias:
            raise serializers.ValidationError(
                {"asistencias": "Debe enviar al menos un registro de asistencia."}
            )
        vistos_ids: set[int] = set()
        for item in asistencias:
            sid = item.get("socio_id")
            if sid is not None:
                if sid in vistos_ids:
                    raise serializers.ValidationError(
                        {
                            "asistencias": (
                                "No se permiten marcaciones duplicadas para un mismo socio."
                            )
                        }
                    )
                vistos_ids.add(sid)
        if cerrar_evento:
            for idx, item in enumerate(asistencias):
                if not (item.get("motivo") or "").strip():
                    raise serializers.ValidationError(
                        {
                            "asistencias": (
                                f"El motivo circunstanciado es obligatorio al cerrar el evento "
                                f"(fila {idx + 1})."
                            )
                        }
                    )
        return attrs


ReportarAsistenciaSerializer = AsistenciaEventoBulkUpdateSerializer


# ---------------------------------------------------------------------------
# Evento Institucional Serializers
# ---------------------------------------------------------------------------


class EventoInstitucionalSerializer(serializers.ModelSerializer):
    """Serializador para listado y detalle exhaustivo de eventos institucionales."""

    categoria_display = serializers.CharField(source="get_categoria_display", read_only=True)
    tipo_display = serializers.SerializerMethodField()
    modalidad_display = serializers.CharField(source="get_modalidad_display", read_only=True)
    estado = serializers.SerializerMethodField()
    estado_display = serializers.SerializerMethodField()
    modo_convocatoria_display = serializers.CharField(
        source="get_modo_convocatoria_display", read_only=True
    )
    convocante_nombre = serializers.SerializerMethodField()
    convocante_numero_socio = serializers.SerializerMethodField()
    convocante_legajo = serializers.SerializerMethodField()
    subcomision_nombre = serializers.CharField(
        source="subcomision.name", default=None, read_only=True
    )
    reportado_por_nombre = serializers.SerializerMethodField()

    total_convocados = serializers.SerializerMethodField()
    total_presentes = serializers.SerializerMethodField()
    total_ausentes = serializers.SerializerMethodField()
    total_tardanzas_retiros = serializers.SerializerMethodField()
    total_justificados = serializers.SerializerMethodField()
    total_sin_registro = serializers.SerializerMethodField()
    puede_tomar_asistencia = serializers.SerializerMethodField()

    class Meta:
        model = EventoInstitucional
        fields = [
            "id",
            "titulo",
            "descripcion",
            "categoria",
            "categoria_display",
            "tipo",
            "tipo_display",
            "modalidad",
            "modalidad_display",
            "ubicacion",
            "lugar",
            "fecha_publicacion",
            "fecha_programada",
            "fecha_fin",
            "fecha_hora_cierre_efectivo",
            "fecha_reporte",
            "tolerancia_tardanza_minutos",
            "tolerancia_grave_minutos",
            "tolerancia_retiro_minutos",
            "estado",
            "estado_display",
            "modo_convocatoria",
            "modo_convocatoria_display",
            "grupo_convocado",
            "subcomision",
            "subcomision_nombre",
            "convocante",
            "convocante_nombre",
            "convocante_numero_socio",
            "convocante_legajo",
            "reportado_por",
            "reportado_por_nombre",
            "es_obligatoria",
            "es_sancionable",
            "motivo_no_sancionable",
            "detalle_tarea",
            "puntos_sancion",
            "motivo_cancelacion",
            "estado_social_convocado",
            "total_convocados",
            "total_presentes",
            "total_ausentes",
            "total_tardanzas_retiros",
            "total_justificados",
            "total_sin_registro",
            "puede_tomar_asistencia",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "categoria_display",
            "tipo_display",
            "modalidad_display",
            "estado_display",
            "modo_convocatoria_display",
            "convocante_nombre",
            "convocante_numero_socio",
            "convocante_legajo",
            "subcomision_nombre",
            "reportado_por_nombre",
            "detalle_tarea",
            "puntos_sancion",
            "motivo_cancelacion",
            "estado_social_convocado",
            "total_convocados",
            "total_presentes",
            "total_ausentes",
            "total_tardanzas_retiros",
            "total_justificados",
            "total_sin_registro",
            "puede_tomar_asistencia",
            "created_at",
            "updated_at",
        ]

    def get_tipo_display(self, obj: EventoInstitucional) -> str:
        return get_subtipo_label(obj.tipo)

    def get_estado(self, obj: EventoInstitucional) -> str:
        return effective_state(
            obj.estado,
            obj.fecha_programada,
            obj.fecha_fin,
            timezone.now(),
        )

    def get_estado_display(self, obj: EventoInstitucional) -> str:
        estado_efectivo = self.get_estado(obj)
        labels = dict(EstadoEventoEnum.choices)
        if estado_efectivo == EstadoEventoEnum.EN_CURSO:
            return "En curso"
        if estado_efectivo == EstadoEventoEnum.ABIERTO:
            return "Falta hora de fin"
        return labels.get(estado_efectivo, obj.get_estado_display())

    def _get_convocante(self, obj: EventoInstitucional) -> Socio | None:
        cached = getattr(obj, "_resolved_convocante", None)
        if cached is not None:
            return cached
        from django.core.exceptions import ObjectDoesNotExist

        convocante: Socio | None = None
        try:
            convocante = obj.convocante
        except ObjectDoesNotExist:
            if obj.convocante_id is not None:
                convocante = Socio.objects.filter(numero_socio=obj.convocante_id).first()
        obj._resolved_convocante = convocante
        return convocante

    def get_convocante_nombre(self, obj: EventoInstitucional) -> str:
        convocante = self._get_convocante(obj)
        if not convocante:
            return ""
        return f"{convocante.first_name} {convocante.last_name}".strip()

    def get_convocante_numero_socio(self, obj: EventoInstitucional) -> int | None:
        convocante = self._get_convocante(obj)
        return convocante.numero_socio if convocante else None

    def get_convocante_legajo(self, obj: EventoInstitucional) -> str:
        convocante = self._get_convocante(obj)
        return str(convocante.legajo) if convocante and convocante.legajo else ""

    def get_reportado_por_nombre(self, obj: EventoInstitucional) -> str | None:
        if not obj.reportado_por:
            return None
        return f"{obj.reportado_por.first_name} {obj.reportado_por.last_name}".strip()

    def get_total_convocados(self, obj: EventoInstitucional) -> int:
        conv_count = getattr(obj, "convocados_count_calc", None)
        if conv_count is not None and conv_count > 0:
            return conv_count
        if hasattr(obj, "total_convocados_calc") and conv_count is not None:
            return obj.total_convocados_calc
        cache = getattr(obj, "_prefetched_objects_cache", {})
        if "convocados" in cache:
            conv_len = len(obj.convocados.all())
            if conv_len > 0:
                return conv_len
        else:
            conv_db = obj.convocados.count()
            if conv_db > 0:
                return conv_db
        if "asistencias" in cache:
            return len(obj.asistencias.all())
        return obj.asistencias.count()

    def get_total_presentes(self, obj: EventoInstitucional) -> int:
        if hasattr(obj, "total_presentes_calc"):
            return obj.total_presentes_calc
        presentes_estados = {
            EstadoAsistenciaEventoEnum.PRESENTE,
            EstadoAsistenciaEventoEnum.JUSTIFICADO,
            EstadoAsistenciaEventoEnum.TARDE_LEVE,
            EstadoAsistenciaEventoEnum.TARDE_GRAVE,
        }
        cache = getattr(obj, "_prefetched_objects_cache", {})
        if "asistencias" in cache:
            return sum(1 for a in obj.asistencias.all() if a.estado_asistencia in presentes_estados)
        return obj.asistencias.filter(estado_asistencia__in=presentes_estados).count()

    def get_total_ausentes(self, obj: EventoInstitucional) -> int:
        if hasattr(obj, "total_ausentes_calc"):
            return obj.total_ausentes_calc
        cache = getattr(obj, "_prefetched_objects_cache", {})
        if "asistencias" in cache:
            return sum(
                1
                for a in obj.asistencias.all()
                if a.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
            )
        return obj.asistencias.filter(estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE).count()

    def get_total_tardanzas_retiros(self, obj: EventoInstitucional) -> int:
        if hasattr(obj, "total_tardanzas_retiros_calc"):
            return obj.total_tardanzas_retiros_calc
        estados = {
            EstadoAsistenciaEventoEnum.TARDE_LEVE,
            EstadoAsistenciaEventoEnum.TARDE_GRAVE,
            EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE,
            EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
        }
        cache = getattr(obj, "_prefetched_objects_cache", {})
        if "asistencias" in cache:
            return sum(1 for a in obj.asistencias.all() if a.estado_asistencia in estados)
        return obj.asistencias.filter(estado_asistencia__in=estados).count()

    def get_total_justificados(self, obj: EventoInstitucional) -> int:
        if hasattr(obj, "total_justificados_calc"):
            return obj.total_justificados_calc
        cache = getattr(obj, "_prefetched_objects_cache", {})
        if "asistencias" in cache:
            return sum(
                1
                for a in obj.asistencias.all()
                if a.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
            )
        return obj.asistencias.filter(
            estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO
        ).count()

    def get_total_sin_registro(self, obj: EventoInstitucional) -> int:
        conv_count = getattr(obj, "convocados_count_calc", None)
        asist_count = getattr(obj, "asistencias_count_calc", None)
        if conv_count is not None and asist_count is not None:
            return max(0, conv_count - asist_count)
        total_conv = obj.convocados.count()
        if total_conv == 0:
            return 0
        registrados = obj.asistencias.filter(
            socio_id__in=obj.convocados.values_list("socio_id", flat=True)
        ).count()
        return max(0, total_conv - registrados)

    def get_puede_tomar_asistencia(self, obj: EventoInstitucional) -> bool:
        request = self.context.get("request")
        if request is None:
            return False
        return can_record_attendance(request.user, obj)


class EventoInstitucionalCreateSerializer(serializers.ModelSerializer):
    """Serializador para dar de alta y publicar eventos institucionales (CA1, CA8, CA9, CA10)."""

    convocante = serializers.PrimaryKeyRelatedField(
        queryset=Socio.objects.all(),
        required=False,
        allow_null=True,
        help_text="Socio organizador convocante (si se omite, se infiere del usuario autenticado).",
    )
    fecha_fin = serializers.DateTimeField(
        required=False,
        allow_null=True,
        default=None,
        help_text="Fecha y hora de finalización estrictamente opcional (CA8).",
    )
    fecha_publicacion = serializers.DateTimeField(
        read_only=True,
        help_text="Timestamp de publicación asignado por el servidor al crear.",
    )
    socios_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
        help_text="Lista ad-hoc de IDs de socios a convocar para modo PERSONALIZADA.",
    )
    notificar = serializers.BooleanField(
        required=False,
        default=False,
        write_only=True,
        help_text="Indica si debe despacharse la notificación formal inmediatamente al crear.",
    )
    detalle_tarea = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Instrucciones concretas y especificación de la tarea para Actividades.",
    )
    puntos_sancion = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        help_text=(
            "Puntaje de penalidad por inasistencia o incumplimiento personalizables "
            "para Actividades."
        ),
    )
    lugar = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Lugar exacto del evento presencial (sin valor precargado, RF-19/22).",
    )
    tolerancia_tardanza_minutos = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=0,
        default=15,
    )
    tolerancia_grave_minutos = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        default=30,
    )
    es_obligatoria = serializers.BooleanField(
        required=True,
        help_text="Elección explícita sobre si la asistencia es obligatoria (RF-19, RF-26).",
    )
    excluidos_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        write_only=True,
        default=list,
        help_text="IDs de socios excluidos manualmente desde la vista previa (RF-36).",
    )
    estado_social_convocado = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        help_text="Campo histórico en desuso (RF-29).",
    )

    class Meta:
        model = EventoInstitucional
        fields = [
            "id",
            "titulo",
            "descripcion",
            "categoria",
            "tipo",
            "modalidad",
            "ubicacion",
            "lugar",
            "fecha_publicacion",
            "fecha_programada",
            "fecha_fin",
            "tolerancia_tardanza_minutos",
            "tolerancia_grave_minutos",
            "tolerancia_retiro_minutos",
            "modo_convocatoria",
            "grupo_convocado",
            "estado_social_convocado",
            "subcomision",
            "convocante",
            "es_obligatoria",
            "es_sancionable",
            "motivo_no_sancionable",
            "detalle_tarea",
            "puntos_sancion",
            "socios_ids",
            "excluidos_ids",
            "notificar",
        ]
        read_only_fields = ["id", "fecha_publicacion", "es_sancionable", "motivo_no_sancionable"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        titulo = attrs.get("titulo") or ""
        categoria = attrs.get("categoria")
        tipo = attrs.get("tipo") or ""
        modalidad = attrs.get("modalidad")
        lugar = attrs.get("lugar") or ""
        ubicacion = attrs.get("ubicacion") or ""
        fecha_programada = attrs.get("fecha_programada")
        fecha_fin = attrs.get("fecha_fin")
        ahora = timezone.now()
        modo_convocatoria = attrs.get("modo_convocatoria", ModoConvocatoriaEnum.PERSONALIZADA)
        grupo_convocado = attrs.get("grupo_convocado")
        subcomision = attrs.get("subcomision")

        errors: dict[str, str] = {}

        # 0. Nombre del evento (>= 3 caracteres, RF-21)
        if len(titulo.strip()) < 3:
            errors["titulo"] = "El nombre del evento debe tener al menos 3 caracteres."

        # 1. Coherencia categoría vs tipo del RI (RF-11, RF-12)
        if not is_valid_subtipo_for_categoria(str(categoria or ""), str(tipo), allow_legacy=False):
            errors["tipo"] = "El tipo seleccionado no corresponde a la categoría del evento."

        # 2. Coherencia cronológica (RF-20, RF-23, M2)
        if fecha_programada is not None and fecha_programada <= ahora:
            errors["fecha_programada"] = (
                "La fecha y hora de inicio debe ser posterior al momento actual."
            )

        if fecha_fin is not None and fecha_programada is not None and fecha_fin <= fecha_programada:
            errors["fecha_fin"] = "La hora de finalización debe ser posterior a la hora de inicio."

        # 3. Modalidad y lugar/enlace sin precarga (RF-19, RF-22)
        if modalidad == ModalidadEventoEnum.PRESENCIAL_SEDE:
            if not lugar.strip():
                errors["lugar"] = "Indicá el lugar exacto en el que se realizará el evento."
        elif modalidad == ModalidadEventoEnum.PRESENCIAL_EXTERNA:
            if not lugar.strip():
                errors["lugar"] = "Indicá el lugar exacto en el que se realizará el evento."
            if not ubicacion.strip():
                errors["ubicacion"] = (
                    "Para la modalidad presencial externa es obligatorio indicar la ubicación o "
                    "dirección."
                )
        elif modalidad == ModalidadEventoEnum.VIRTUAL:
            if not ubicacion.strip() or not ubicacion.strip().startswith("https://"):
                errors["ubicacion"] = (
                    "Para la modalidad virtual es obligatorio un enlace que comience con https://."
                )

        # 4. Validación de convocatoria (RF-29 a RF-38)
        if tipo != SubtipoReunionEnum.INSTITUCIONAL:
            if modo_convocatoria == ModoConvocatoriaEnum.ESTADO_SOCIAL:
                errors["modo_convocatoria"] = (
                    "El criterio de convocatoria por estado social ya no está disponible."
                )
            elif modo_convocatoria == ModoConvocatoriaEnum.GRUPO and not (
                grupo_convocado and grupo_convocado.strip()
            ):
                errors["grupo_convocado"] = "Debe indicar el grupo social convocado (ej. G58)."
            elif modo_convocatoria == ModoConvocatoriaEnum.SUBCOMISION and subcomision is None:
                errors["subcomision"] = "Debe indicar la subcomisión convocada."

        # 5. Validación de detalle de tarea para actividades (>= 5 chars, RF-21)
        if categoria == CategoriaEventoEnum.ACTIVIDAD:
            detalle = attrs.get("detalle_tarea", "") or ""
            if len(detalle.strip()) < 5:
                errors["detalle_tarea"] = (
                    "Para actividades es obligatorio detallar la tarea asignada "
                    "(mínimo 5 caracteres)."
                )

        # 6. Tolerancias leve < grave y copia de tolerancia_retiro_minutos (RF-24, M1, M3)
        tol_leve = attrs.get("tolerancia_tardanza_minutos")
        if tol_leve is None:
            tol_leve = 15
        tol_grave = attrs.get("tolerancia_grave_minutos")
        if tol_grave is None:
            tol_grave = 30
        if tol_leve >= tol_grave:
            errors["tolerancia_tardanza_minutos"] = (
                "La tolerancia leve debe ser menor que la tolerancia grave."
            )
        attrs["tolerancia_tardanza_minutos"] = tol_leve
        attrs["tolerancia_grave_minutos"] = tol_grave
        attrs["tolerancia_retiro_minutos"] = tol_leve

        # 7. Puntaje de sanción (RF-15, RF-16)
        if categoria == CategoriaEventoEnum.ACTIVIDAD and attrs.get("puntos_sancion") is not None:
            try:
                attrs["puntos_sancion"] = validate_activity_penalty_points(attrs["puntos_sancion"])
            except ValueError as exc:
                errors["puntos_sancion"] = str(exc)

        if errors:
            raise serializers.ValidationError(errors)

        return attrs

    def create(self, validated_data: dict[str, Any]) -> EventoInstitucional:
        from expedientes.domain.convocatoria import ConvocatoriaValidationError

        socios_ids: list[int] = validated_data.pop("socios_ids", [])
        excluidos_ids: list[int] = validated_data.pop("excluidos_ids", [])
        notificar: bool = validated_data.pop("notificar", False)
        request = self.context.get("request")

        # Asignar convocante si no viene en el payload
        if "convocante" not in validated_data or validated_data.get("convocante") is None:
            if request and hasattr(request.user, "socio"):
                validated_data["convocante"] = request.user.socio
            else:
                primer_cd = Socio.objects.filter(role__in=[Role.CD, Role.ADMIN]).first()
                if primer_cd:
                    validated_data["convocante"] = primer_cd
                else:
                    raise serializers.ValidationError(
                        {"convocante": "No se pudo inferir el convocante del evento."}
                    )

        # Fecha de publicación controlada por el servidor (M2) y estado inicial
        ahora = timezone.now()
        if validated_data["fecha_programada"] <= ahora:
            raise serializers.ValidationError(
                {
                    "fecha_programada": (
                        "La fecha y hora de inicio debe ser posterior al momento actual."
                    )
                }
            )
        validated_data["fecha_publicacion"] = ahora

        if notificar:
            validated_data["estado"] = EstadoEventoEnum.NOTIFICADO
        else:
            validated_data["estado"] = EstadoEventoEnum.CREADO

        # Congelar puntaje desde parámetros del sistema al crear (D2, RF-13, RF-15)
        param_key = SUBTIPO_TO_PARAMETER_KEY.get(str(validated_data.get("tipo") or ""))
        if validated_data.get("categoria") == CategoriaEventoEnum.REUNION:
            if param_key:
                validated_data["puntos_sancion"] = Decimal(
                    str(SystemParameterService.get(param_key))
                )
        elif validated_data.get("puntos_sancion") is None and param_key:
            validated_data["puntos_sancion"] = Decimal(str(SystemParameterService.get(param_key)))

        # Evaluar preaviso en días hábiles vs obligatoriedad explícita (RF-25, RF-26, RF-65)
        fecha_pub = validated_data["fecha_publicacion"]
        fecha_prog = validated_data["fecha_programada"]
        cumple_preaviso, motivo_no = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=fecha_pub,
            fecha_programada=fecha_prog,
        )
        if not cumple_preaviso and validated_data.get("es_obligatoria"):
            raise serializers.ValidationError(
                {
                    "es_obligatoria": (
                        "No puede marcarse como asistencia obligatoria cuando faltan menos de "
                        "2 días hábiles para el inicio."
                    )
                }
            )
        if validated_data.get("es_obligatoria") and cumple_preaviso:
            validated_data["es_sancionable"] = True
            validated_data["motivo_no_sancionable"] = None
        else:
            validated_data["es_sancionable"] = False
            validated_data["motivo_no_sancionable"] = (
                motivo_no
                if not cumple_preaviso
                else "Evento registrado sin asistencia obligatoria."
            )

        # Prevalidar convocatoria antes de persistir el evento (RF-32, RF-34, RF-36)
        subcomision_obj = validated_data.get("subcomision")
        modo_efectivo = (
            validated_data.get("modo_convocatoria") or ModoConvocatoriaEnum.PERSONALIZADA
        )
        try:
            convocados, _, _ = MeetingNoticeNotificationService.preview_convocados(
                tipo=validated_data.get("tipo"),
                modo_convocatoria=modo_efectivo,
                grupo_convocado=validated_data.get("grupo_convocado"),
                subcomision_id=subcomision_obj.id if subcomision_obj else None,
                socios_ids=socios_ids,
                excluidos_ids=excluidos_ids,
                allow_empty=False,
            )
        except ConvocatoriaValidationError as exc:
            raise serializers.ValidationError({"convocatoria": str(exc)}) from exc

        unique_socio_ids = list(dict.fromkeys(s.id for s in convocados))
        if not unique_socio_ids:
            raise serializers.ValidationError(
                {"convocatoria": "La nómina de convocados no puede quedar vacía."}
            )

        with transaction.atomic():
            evento = EventoInstitucional.objects.create(**validated_data)
            # Persistir nómina deduplicada sin ignore_conflicts para no silenciar errores FK (B1).
            EventoConvocado.objects.bulk_create(
                [EventoConvocado(evento=evento, socio_id=sid) for sid in unique_socio_ids]
            )

        # Despachar notificaciones al Outbox si se solicitó notificar inmediatamente (CA7, B2)
        email_summary: dict[str, Any] | None = None
        if notificar:
            try:
                outbox_items = MeetingNoticeNotificationService.enqueue_meeting_notices(
                    evento=evento,
                    auto_dispatch=True,
                )
                email_summary = MeetingNoticeNotificationService.summarize_dispatch(
                    outbox_items,
                    context="creacion",
                )
            except Exception as exc:
                logger.warning(
                    "Error encolando notificaciones de convocatoria para evento %s: %s",
                    evento.id,
                    exc,
                )
                email_summary = MeetingNoticeNotificationService.summarize_dispatch(
                    [],
                    context="creacion",
                    fallback_error=f"{type(exc).__name__}: {exc}",
                )

        evento._email_dispatch_summary = email_summary
        return evento

    def to_representation(self, instance: EventoInstitucional) -> dict[str, Any]:
        """Devuelve la representación canónica completa del evento institucional."""
        return EventoInstitucionalSerializer(instance, context=self.context).data


class VistaPreviaConvocadosSerializer(serializers.Serializer):
    """Payload de entrada para POST /api/v1/expedientes/eventos/vista-previa-convocados/."""

    tipo = serializers.CharField(required=False, allow_blank=True, allow_null=True, default=None)
    modo_convocatoria = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, default=None
    )
    grupo_convocado = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, default=None
    )
    subcomision = serializers.IntegerField(required=False, allow_null=True, default=None)
    socios_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )
    excluidos_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )


class ActualizarConvocadosSerializer(serializers.Serializer):
    """Payload de entrada para PUT /api/v1/expedientes/eventos/{id}/convocados/ (RF-36)."""

    excluidos_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=True,
        allow_empty=True,
    )


# ---------------------------------------------------------------------------
# Control de Llamados y Felicitaciones (atencionFelicitacion)
# ---------------------------------------------------------------------------


class AtencionFelicitacionSerializer(serializers.ModelSerializer):
    """Serializador para consulta del libro de llamados de atención y felicitaciones por socio."""

    socio_id = serializers.IntegerField(source="socio.id", read_only=True)
    socio_nombre = serializers.SerializerMethodField()
    socio_numero_socio = serializers.IntegerField(
        source="socio.numero_socio", allow_null=True, read_only=True
    )
    socio_legajo = serializers.CharField(source="socio.legajo", read_only=True)
    pendientes = serializers.IntegerField(source="llamadosAtencion", read_only=True)
    estado = serializers.CharField(read_only=True)

    class Meta:
        model = AtencionFelicitacion
        fields = [
            "socio_id",
            "socio_nombre",
            "socio_numero_socio",
            "socio_legajo",
            "llamadosAtencion",
            "felicitaciones",
            "pendientes",
            "estado",
        ]
        read_only_fields = fields

    def get_socio_nombre(self, obj: AtencionFelicitacion) -> str:
        socio = obj.socio
        return f"{socio.first_name} {socio.last_name}".strip()


# Alias retrocompatible
RegistroApercibimientoSerializer = AtencionFelicitacionSerializer
