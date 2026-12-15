"""ViewSets y endpoints REST para Eventos, Asistencias y Apercibimientos (CA1 a CA10).

Implementa:
- EventoInstitucionalViewSet: CRUD con RBAC (CD, TD, Fiscalizadora y Admin).
- Action /asistencias/: Listado y carga masiva de asistencias con motivo circunstanciado.
- Action /reportar-asistencia/: Carga y graduación disciplinaria (CA2, CA3, CA5, CA9, CA10).
- Action /procesar-asistencias/: Orquestación transaccional y consolidación 3:1.
- RegistroApercibimientoViewSet: Consulta del libro mayor con aislamiento RBAC.
- SocioApercibimientosView: Endpoint /api/v1/expedientes/socios/{id}/apercibimientos/.
"""

import json
import logging
from collections import Counter
from types import SimpleNamespace
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import (
    Case,
    CharField,
    Count,
    IntegerField,
    Q,
    QuerySet,
    Subquery,
    Value,
    When,
)
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import role_of
from core.domain.search_query import parse_safe_positive_int, sanitize_search_query
from core.pagination import StandardResultsSetPagination
from expedientes.domain.attendance_policy import can_record_attendance
from expedientes.domain.attendance_strategy import (
    MOTIVO_AUSENTE_POR_LECTOR,
    BiometricAttendanceStrategy,
    calculate_biometric_state,
)
from expedientes.domain.biometric_import import (
    MAX_BIOMETRIC_FILE_BYTES,
    BiometricImportError,
    evaluate_biometric_import,
)
from expedientes.domain.convocatoria import (
    VALID_GROUP_SOCIAL_YEARS,
    ConvocatoriaValidationError,
)
from expedientes.domain.event_lifecycle import effective_state
from expedientes.domain.event_types import get_subtipo_label
from expedientes.domain.tribunal_composition import PROMOTION_BASE_YEAR, social_year_for_group
from expedientes.models import (
    AsistenciaEvento,
    AtencionFelicitacion,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EventoConvocado,
    EventoInstitucional,
    MetodoCapturaAsistenciaEnum,
    ModalidadEventoEnum,
)
from expedientes.permissions import CanManageEventos
from expedientes.serializers.evento_serializers import (
    ActualizarConvocadosSerializer,
    AsistenciaEventoBulkUpdateSerializer,
    AsistenciaEventoSerializer,
    EventoInstitucionalCreateSerializer,
    EventoInstitucionalSerializer,
    RegistroApercibimientoSerializer,
    ReportarAsistenciaSerializer,
    VistaPreviaConvocadosSerializer,
)
from expedientes.services.attendance_processing_service import (
    AttendanceProcessingService,
)
from expedientes.services.group_membership_adapter import DbGroupMembershipAdapter
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from expedientes.services.meeting_notice_notification_service import (
    MeetingNoticeNotificationService,
)
from socios.filters import AccentInsensitiveSearchFilter
from socios.models import Role, Socio, Subcomision

logger = logging.getLogger(__name__)


def _convocados_habilitados(evento: EventoInstitucional) -> list[Socio]:
    """Convocados del evento que pueden registrar asistencia por el lector."""
    convocados_qs = EventoConvocado.objects.filter(evento=evento).select_related("socio")
    if convocados_qs.exists():
        return [c.socio for c in convocados_qs if c.socio.is_enabled]
    return list(MeetingNoticeNotificationService.resolve_convocados(evento))


def _registrar_ausentes_por_lector(
    evento: EventoInstitucional, *, socios_en_archivo: set[int]
) -> list[AsistenciaEvento]:
    """Marca Ausente por lector a los convocados que no aparecen en el archivo.

    Quien aparece en alguna fila, aunque tenga error, no se toca: lo resuelve el
    responsable. Tampoco se pisa una asistencia ya cargada.
    """
    con_asistencia = set(
        AsistenciaEvento.objects.filter(evento=evento).values_list("socio_id", flat=True)
    )
    sin_marca = [
        socio.id
        for socio in _convocados_habilitados(evento)
        if socio.id not in socios_en_archivo and socio.id not in con_asistencia
    ]
    registros = BiometricAttendanceStrategy().process(
        evento=evento,
        marcaciones=[
            {"socio_id": socio_id, "motivo": MOTIVO_AUSENTE_POR_LECTOR} for socio_id in sin_marca
        ],
        convocados_ids=sin_marca,
    )
    return [
        AsistenciaEvento.objects.create(
            evento=evento,
            socio_id=dto.socio_id,
            estado_asistencia=dto.estado_asistencia,
            metodo_captura=dto.metodo_captura,
            dispositivo_id=dto.dispositivo_id,
            motivo=dto.motivo,
        )
        for dto in registros
    ]


class EventoInstitucionalViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """
    ViewSet para gestión integral de eventos institucionales (reuniones y actividades).

    Permisos RBAC:
    - Acceso exclusivo a autoridades de gestión: Comisión Directiva, Administradores,
      Tribunal de Disciplina y Comisión Fiscalizadora (RF-1, RF-2).
    """

    queryset = EventoInstitucional.objects.select_related(
        "convocante", "subcomision", "reportado_por"
    ).order_by("-fecha_programada", "-id")
    pagination_class = StandardResultsSetPagination

    def get_permissions(self) -> list[permissions.BasePermission]:
        return [permissions.IsAuthenticated(), CanManageEventos()]

    def get_serializer_class(
        self,
    ) -> type[EventoInstitucionalSerializer | EventoInstitucionalCreateSerializer]:
        if self.action == "create":
            return EventoInstitucionalCreateSerializer
        return EventoInstitucionalSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        evento = serializer.save()
        output_serializer = EventoInstitucionalSerializer(
            evento, context=self.get_serializer_context()
        )
        response_data = dict(output_serializer.data)
        response_data["notificacion_correo"] = getattr(evento, "_email_dispatch_summary", None)
        headers = self.get_success_headers(response_data)
        return Response(response_data, status=status.HTTP_201_CREATED, headers=headers)

    def _is_admin_user(self) -> bool:
        user = self.request.user
        return bool(getattr(user, "is_superuser", False) or role_of(user) == Role.ADMIN)

    def _scope_by_visibility(
        self, qs: QuerySet[EventoInstitucional]
    ) -> QuerySet[EventoInstitucional]:
        """Restringe eventos al convocante propio para todos los roles excepto ADMIN."""
        if self._is_admin_user():
            return qs
        socio = getattr(self.request.user, "socio", None)
        if socio is None:
            return qs.none()
        return qs.filter(convocante=socio)

    def get_queryset(self) -> QuerySet[EventoInstitucional]:
        qs = self._scope_by_visibility(super().get_queryset())
        params = self.request.query_params

        categoria = params.get("categoria")
        if categoria:
            qs = qs.filter(categoria=categoria)

        tipo = params.get("tipo")
        if tipo:
            qs = qs.filter(tipo=tipo)

        modalidad = params.get("modalidad")
        if modalidad:
            qs = qs.filter(modalidad=modalidad)

        estado = params.get("estado")
        if estado:
            qs = qs.filter(estado=estado)

        es_sancionable = params.get("es_sancionable")
        if es_sancionable is not None:
            if es_sancionable.lower() in ("true", "1", "yes"):
                qs = qs.filter(es_sancionable=True)
            elif es_sancionable.lower() in ("false", "0", "no"):
                qs = qs.filter(es_sancionable=False)

        modo_convocatoria = params.get("modo_convocatoria")
        if modo_convocatoria:
            qs = qs.filter(modo_convocatoria=modo_convocatoria)

        grupo_convocado = params.get("grupo_convocado")
        if grupo_convocado:
            qs = qs.filter(grupo_convocado__iexact=grupo_convocado)

        subcomision_id = params.get("subcomision_id") or params.get("subcomision")
        if subcomision_id:
            qs = qs.filter(subcomision_id=subcomision_id)

        fecha_desde = params.get("fecha_desde")
        if fecha_desde:
            qs = qs.filter(fecha_programada__gte=fecha_desde)

        fecha_hasta = params.get("fecha_hasta")
        if fecha_hasta:
            qs = qs.filter(fecha_programada__lte=fecha_hasta)

        mis_eventos = params.get("mis_eventos")
        if mis_eventos and mis_eventos.lower() in ("true", "1", "yes"):
            socio = getattr(self.request.user, "socio", None)
            if socio is not None:
                qs = qs.filter(convocante=socio)
            else:
                qs = qs.none()

        # Sincronización en tiempo real NOTIFICADO -> ABIERTO / EN_CURSO (B4, RF-6, RF-7, RF-10)
        if self.action in ("list", "retrieve"):
            ahora = timezone.now()
            EventoInstitucional.objects.filter(
                Q(estado=EstadoEventoEnum.NOTIFICADO, fecha_programada__lte=ahora)
                | Q(estado=EstadoEventoEnum.ABIERTO, fecha_fin__isnull=False)
            ).update(
                estado=Case(
                    When(fecha_fin__isnull=True, then=Value(EstadoEventoEnum.ABIERTO)),
                    default=Value(EstadoEventoEnum.EN_CURSO),
                    output_field=CharField(),
                ),
                updated_at=ahora,
            )

        search_clean = sanitize_search_query(params.get("search"))
        if search_clean:
            qs = qs.filter(
                Q(titulo__icontains=search_clean)
                | Q(descripcion__icontains=search_clean)
                | Q(lugar__icontains=search_clean)
                | Q(ubicacion__icontains=search_clean)
            )

        abiertos_subquery = (
            self._scope_by_visibility(
                EventoInstitucional.objects.filter(estado=EstadoEventoEnum.ABIERTO)
            )
            .order_by()
            .values("estado")
            .annotate(total=Count("id"))
            .values("total")[:1]
        )
        qs = qs.annotate(
            convocados_count_calc=Count("convocados", distinct=True),
            total_convocados_calc=Count("asistencias", distinct=True),
            total_presentes_calc=Count(
                "asistencias",
                filter=Q(
                    asistencias__estado_asistencia__in=[
                        EstadoAsistenciaEventoEnum.PRESENTE,
                        EstadoAsistenciaEventoEnum.JUSTIFICADO,
                        EstadoAsistenciaEventoEnum.TARDE_LEVE,
                        EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                    ]
                ),
                distinct=True,
            ),
            total_ausentes_calc=Count(
                "asistencias",
                filter=Q(asistencias__estado_asistencia=EstadoAsistenciaEventoEnum.AUSENTE),
                distinct=True,
            ),
            total_tardanzas_retiros_calc=Count(
                "asistencias",
                filter=Q(
                    asistencias__estado_asistencia__in=[
                        EstadoAsistenciaEventoEnum.TARDE_LEVE,
                        EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                        EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE,
                        EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
                    ]
                ),
                distinct=True,
            ),
            total_justificados_calc=Count(
                "asistencias",
                filter=Q(asistencias__estado_asistencia=EstadoAsistenciaEventoEnum.JUSTIFICADO),
                distinct=True,
            ),
            asistencias_count_calc=Count("asistencias", distinct=True),
            pendientes_hora_fin_calc=Subquery(abiertos_subquery, output_field=IntegerField()),
        )

        return qs

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
            if page:
                pendientes = getattr(page[0], "pendientes_hora_fin_calc", None)
                response.data["pendientes_hora_fin"] = int(pendientes or 0)
            else:
                response.data["pendientes_hora_fin"] = self._scope_by_visibility(
                    EventoInstitucional.objects.filter(estado=EstadoEventoEnum.ABIERTO)
                ).count()
            return response

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=["get", "post", "put", "patch"],
        url_path="asistencias",
    )
    def asistencias(self, request: Request, pk: str | None = None) -> Response:
        """
        GET: Lista todos los convocados y sus asistencias para este evento.
        POST / PUT / PATCH: Carga masiva o actualización de asistencias con motivo circunstanciado.
        """
        evento = self.get_object()

        if request.method == "GET":
            asistencias_qs = evento.asistencias.select_related(
                "socio", "socio__subcomision", "expediente_generado"
            ).order_by("socio__legajo")
            asistencias_por_socio = {a.socio_id: a for a in asistencias_qs}

            convocados_qs = (
                EventoConvocado.objects.filter(evento=evento)
                .select_related("socio", "socio__subcomision")
                .order_by("socio__legajo")
            )
            filas: list[Any] = []
            incluidos_ids: set[int] = set()

            for conv in convocados_qs:
                incluidos_ids.add(conv.socio_id)
                if conv.socio_id in asistencias_por_socio:
                    filas.append(asistencias_por_socio[conv.socio_id])
                else:
                    filas.append(
                        SimpleNamespace(
                            id=None,
                            evento=evento,
                            evento_id=evento.id,
                            socio=conv.socio,
                            socio_id=conv.socio_id,
                            estado_asistencia="SIN_REGISTRO",
                            hora_registro=None,
                            hora_salida=None,
                            minutos_tardanza=0,
                            minutos_retiro_anticipado=0,
                            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                            dispositivo_id=None,
                            motivo="",
                            observaciones="",
                            procesado_disciplinario=False,
                            expediente_generado=None,
                            expediente_generado_id=None,
                            notificado=False,
                            created_at=None,
                        )
                    )

            for asist in asistencias_qs:
                if asist.socio_id not in incluidos_ids:
                    filas.append(asist)

            groups_map = DbGroupMembershipAdapter().group_by_socio_id(
                [fila.socio_id for fila in filas]
            )
            serializer = AsistenciaEventoSerializer(
                filas, many=True, context={"request": request, "groups_map": groups_map}
            )
            return Response(serializer.data, status=status.HTTP_200_OK)

        if not can_record_attendance(request.user, evento):
            raise PermissionDenied(
                "Solo la Comisión Directiva o el responsable del evento "
                "pueden registrar o cerrar la asistencia."
            )

        # Carga masiva con motivo circunstanciado
        serializer = AsistenciaEventoBulkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        socio_actor = getattr(request.user, "socio", None)
        actor_name = (
            f"{socio_actor.first_name} {socio_actor.last_name}"
            if socio_actor
            else request.user.get_username()
        )

        try:
            resultado = AttendanceProcessingService.process_event_attendance(
                evento_id=evento.id,
                marcaciones=data.get("asistencias", []),
                metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                actor=actor_name,
                reportado_por_id=socio_actor.id if socio_actor else None,
                cerrar_evento=data.get("cerrar_evento", True),
            )
        except DjangoValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

        return Response(resultado, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="reportar-asistencia")
    def reportar_asistencia(self, request: Request, pk: str | None = None) -> Response:
        """Reporta asistencia y genera actuaciones según la escala reglamentaria (CA10)."""
        evento = self.get_object()
        if not can_record_attendance(request.user, evento):
            raise PermissionDenied(
                "Solo la Comisión Directiva o el responsable del evento "
                "pueden registrar o cerrar la asistencia."
            )

        serializer = ReportarAsistenciaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        socio_actor = getattr(request.user, "socio", None)
        actor_name = (
            f"{socio_actor.first_name} {socio_actor.last_name}"
            if socio_actor
            else request.user.get_username()
        )

        try:
            resultado = AttendanceProcessingService.process_event_attendance(
                evento_id=evento.id,
                marcaciones=data.get("asistencias", []),
                metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                actor=actor_name,
                reportado_por_id=socio_actor.id if socio_actor else None,
                cerrar_evento=data.get("cerrar_evento", True),
            )
        except DjangoValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

        return Response(resultado, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="procesar-asistencias")
    def procesar_asistencias(self, request: Request, pk: str | None = None) -> Response:
        """Ejecuta el procesamiento disciplinario transaccional y consolida 3:1.

        Si se pasa payload de asistencias lo actualiza; si no, procesa las ya guardadas.
        """
        evento = self.get_object()
        if not can_record_attendance(request.user, evento):
            raise PermissionDenied(
                "Solo la Comisión Directiva o el responsable del evento "
                "pueden registrar o cerrar la asistencia."
            )

        serializer = AsistenciaEventoBulkUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        marcaciones = data.get("asistencias", [])
        cerrar = data.get("cerrar_evento", True)

        socio_actor = getattr(request.user, "socio", None)
        actor_name = (
            f"{socio_actor.first_name} {socio_actor.last_name}"
            if socio_actor
            else request.user.get_username()
        )

        try:
            resultado = AttendanceProcessingService.process_event_attendance(
                evento_id=evento.id,
                marcaciones=marcaciones,
                metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                actor=actor_name,
                reportado_por_id=socio_actor.id if socio_actor else None,
                cerrar_evento=cerrar,
                usar_persistidas=not bool(marcaciones),
            )
        except DjangoValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

        return Response(resultado, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="notificar")
    def notificar(self, request: Request, pk: str | None = None) -> Response:
        """
        Despacha las notificaciones formales por correo a los citados y pasa de CREADO a NOTIFICADO.
        """
        evento_id = self.get_object().pk
        with transaction.atomic():
            evento = EventoInstitucional.objects.select_for_update().get(pk=evento_id)
            if evento.estado not in [EstadoEventoEnum.CREADO]:
                return Response(
                    {
                        "detail": (
                            "El evento no puede notificarse porque se encuentra en estado "
                            f"'{evento.get_estado_display()}'."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            ahora = timezone.now()
            cumple_preaviso, motivo_no = MeetingComplianceService.validate_notice_period(
                fecha_publicacion=ahora,
                fecha_programada=evento.fecha_programada,
            )
            perdio_obligatoriedad = bool(evento.es_obligatoria and not cumple_preaviso)
            evento.fecha_publicacion = ahora
            if perdio_obligatoriedad:
                evento.es_obligatoria = False
                evento.es_sancionable = False
                evento.motivo_no_sancionable = motivo_no
            elif evento.es_obligatoria:
                evento.es_sancionable = True
                evento.motivo_no_sancionable = None
            else:
                evento.es_sancionable = False
                evento.motivo_no_sancionable = "Evento registrado sin asistencia obligatoria."
            evento.estado = EstadoEventoEnum.NOTIFICADO
            evento.save(
                update_fields=[
                    "fecha_publicacion",
                    "es_obligatoria",
                    "es_sancionable",
                    "motivo_no_sancionable",
                    "estado",
                    "updated_at",
                ]
            )

        try:
            outbox_items = MeetingNoticeNotificationService.enqueue_meeting_notices(
                evento=evento, auto_dispatch=True
            )
            notificacion_correo = MeetingNoticeNotificationService.summarize_dispatch(
                outbox_items,
                context="notificacion",
            )
        except Exception as exc:
            logger.warning(
                "Error despachando notificaciones de convocatoria para evento %s: %s",
                evento.id,
                exc,
            )
            outbox_items = []
            notificacion_correo = MeetingNoticeNotificationService.summarize_dispatch(
                [],
                context="notificacion",
                fallback_error=f"{type(exc).__name__}: {exc}",
            )
        advertencia_preaviso = (
            "Faltan menos de 2 días hábiles para el inicio: el evento se notificó sin "
            "asistencia obligatoria."
            if perdio_obligatoriedad
            else None
        )
        return Response(
            {
                "detail": (
                    f"Convocatoria notificada formalmente. Se encolaron {len(outbox_items)} avisos."
                ),
                "enviados": len(outbox_items),
                "perdio_obligatoriedad": perdio_obligatoriedad,
                "advertencia_preaviso": advertencia_preaviso,
                "notificacion_correo": notificacion_correo,
                "evento": EventoInstitucionalSerializer(
                    evento, context=self.get_serializer_context()
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="anular")
    def anular(self, request: Request, pk: str | None = None) -> Response:
        """
        Anula un evento. Si ya estaba NOTIFICADO, despacha avisos de disculpas a los citados.
        """
        motivo = (request.data.get("motivo") or "").strip()
        if len(motivo) < 5:
            return Response(
                {"motivo": ("Indicá un motivo de anulación válido (mínimo 5 caracteres).")},
                status=status.HTTP_400_BAD_REQUEST,
            )

        evento_id = self.get_object().pk
        with transaction.atomic():
            evento = EventoInstitucional.objects.select_for_update().get(pk=evento_id)
            if evento.estado in [EstadoEventoEnum.FINALIZADO, EstadoEventoEnum.ANULADO]:
                return Response(
                    {
                        "detail": (
                            "No se puede anular un evento en estado "
                            f"'{evento.get_estado_display()}'."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            estaba_notificado = evento.estado in [
                EstadoEventoEnum.NOTIFICADO,
                EstadoEventoEnum.EN_CURSO,
                EstadoEventoEnum.ABIERTO,
            ]

            evento.estado = EstadoEventoEnum.ANULADO
            evento.motivo_cancelacion = motivo
            evento.save(update_fields=["estado", "motivo_cancelacion", "updated_at"])

        notificacion_correo: dict[str, Any] | None = None
        if estaba_notificado:
            try:
                outbox_items = MeetingNoticeNotificationService.send_cancellation_notices(
                    evento=evento, motivo=motivo, auto_dispatch=True
                )
                notificacion_correo = MeetingNoticeNotificationService.summarize_dispatch(
                    outbox_items,
                    context="cancelacion",
                )
            except Exception as exc:
                logger.warning(
                    "Error despachando avisos de cancelación para evento %s: %s",
                    evento.id,
                    exc,
                )
                notificacion_correo = MeetingNoticeNotificationService.summarize_dispatch(
                    [],
                    context="cancelacion",
                    fallback_error=f"{type(exc).__name__}: {exc}",
                )

        return Response(
            {
                "detail": "Evento anulado correctamente.",
                "notificacion_correo": notificacion_correo,
                "evento": EventoInstitucionalSerializer(
                    evento, context=self.get_serializer_context()
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="fijar-hora-fin")
    def fijar_hora_fin(self, request: Request, pk: str | None = None) -> Response:
        """Registra o corrige hora real de fin (PR-1/RF-41..44) y recalcula filas del lector."""
        fecha_fin_str = request.data.get("fecha_fin")
        if not fecha_fin_str:
            return Response(
                {"fecha_fin": "La fecha y hora de finalización es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        fecha_fin = parse_datetime(fecha_fin_str)
        if not fecha_fin:
            return Response(
                {"fecha_fin": "Formato de fecha y hora inválido. Use formato ISO 8601."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if timezone.is_naive(fecha_fin):
            fecha_fin = timezone.make_aware(fecha_fin)

        evento_id = self.get_object().pk
        with transaction.atomic():
            evento = EventoInstitucional.objects.select_for_update().get(pk=evento_id)
            if evento.estado in [
                EstadoEventoEnum.CREADO,
                EstadoEventoEnum.FINALIZADO,
                EstadoEventoEnum.ANULADO,
            ]:
                return Response(
                    {
                        "detail": (
                            "No se puede modificar la hora de fin de un evento "
                            f"en estado '{evento.get_estado_display()}'."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            ahora = timezone.now()
            if evento.fecha_programada > ahora:
                return Response(
                    {
                        "detail": (
                            "No se puede cargar hora de fin en un evento que todavía no comenzó."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if fecha_fin <= evento.fecha_programada:
                return Response(
                    {
                        "fecha_fin": (
                            "La hora de finalización debe ser posterior a la hora de inicio."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if fecha_fin > ahora:
                return Response(
                    {
                        "fecha_fin": (
                            "La hora real de finalización no puede ser posterior al momento actual."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            fecha_fin_anterior = evento.fecha_fin
            evento.fecha_fin = fecha_fin
            evento.tieneHoraFin = True
            evento.fecha_hora_cierre_efectivo = fecha_fin
            if evento.estado in (EstadoEventoEnum.ABIERTO, EstadoEventoEnum.NOTIFICADO):
                evento.estado = EstadoEventoEnum.EN_CURSO
            evento.save(
                update_fields=[
                    "fecha_fin",
                    "tieneHoraFin",
                    "fecha_hora_cierre_efectivo",
                    "estado",
                    "updated_at",
                ]
            )

            # Recálculo selectivo de retiros en filas BIOMETRICO no editadas manualmente (I5, RF-44)
            tol_leve = evento.tolerancia_tardanza_minutos
            tol_grave = evento.tolerancia_grave_minutos or 30
            recalculos_aplicados = 0
            for asistencia in AsistenciaEvento.objects.select_for_update().filter(
                evento=evento,
                metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
                hora_registro__isnull=False,
            ):
                estado_prev, _, _ = calculate_biometric_state(
                    inicio_evento=evento.fecha_programada,
                    fin_evento=fecha_fin_anterior,
                    hora_registro=asistencia.hora_registro,
                    hora_salida=asistencia.hora_salida,
                    tolerancia_leve=tol_leve,
                    tolerancia_grave=tol_grave,
                )
                estado_nuevo, min_tarde, min_retiro = calculate_biometric_state(
                    inicio_evento=evento.fecha_programada,
                    fin_evento=fecha_fin,
                    hora_registro=asistencia.hora_registro,
                    hora_salida=asistencia.hora_salida,
                    tolerancia_leve=tol_leve,
                    tolerancia_grave=tol_grave,
                )
                update_fields = ["minutos_tardanza", "minutos_retiro_anticipado"]
                asistencia.minutos_tardanza = min_tarde
                asistencia.minutos_retiro_anticipado = min_retiro
                if asistencia.estado_asistencia == estado_prev and estado_nuevo != estado_prev:
                    asistencia.estado_asistencia = estado_nuevo
                    update_fields.append("estado_asistencia")
                    recalculos_aplicados += 1
                asistencia.save(update_fields=update_fields)

        return Response(
            {
                "detail": "Hora real de finalización registrada.",
                "recalculos_aplicados": recalculos_aplicados,
                "evento": EventoInstitucionalSerializer(
                    evento, context=self.get_serializer_context()
                ).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        url_path="vista-previa-convocados",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def vista_previa_convocados(self, request: Request) -> Response:
        """POST /api/v1/expedientes/eventos/vista-previa-convocados/ (RF-30 a RF-38)."""
        serializer = VistaPreviaConvocadosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        current_year = timezone.localdate().year
        try:
            socios, omitidos_sin_grupo, groups_map = (
                MeetingNoticeNotificationService.preview_convocados(
                    tipo=data.get("tipo"),
                    modo_convocatoria=data.get("modo_convocatoria"),
                    grupo_convocado=data.get("grupo_convocado"),
                    subcomision_id=data.get("subcomision"),
                    socios_ids=data.get("socios_ids") or None,
                    excluidos_ids=data.get("excluidos_ids") or None,
                    current_year=current_year,
                    allow_empty=True,
                )
            )
        except ConvocatoriaValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        convocados_payload = []
        for socio in socios:
            group_num = groups_map.get(socio.id)
            convocados_payload.append(
                {
                    "socio_id": socio.id,
                    "numero_socio": socio.numero_socio,
                    "apellido": socio.last_name,
                    "nombre": socio.first_name,
                    "grupo": f"G{group_num}" if group_num is not None else None,
                    "anio_social": (
                        social_year_for_group(group_num, current_year)
                        if group_num is not None
                        else None
                    ),
                    "subcomision": socio.subcomision.name if socio.subcomision else None,
                }
            )

        return Response(
            {
                "total": len(convocados_payload),
                "omitidos_sin_grupo": omitidos_sin_grupo,
                "convocados": convocados_payload,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["put"],
        url_path="convocados",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def actualizar_convocados(self, request: Request, pk: Any = None) -> Response:
        """PUT /api/v1/expedientes/eventos/{id}/convocados/ — quitar en CREADO (RF-36).

        El evento se bloquea antes de validar el estado y la nómina restante, igual que
        `notificar`: así no se quita a alguien ya citado ni dos PUT concurrentes vacían la
        nómina (H4).
        """
        serializer = ActualizarConvocadosSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        excluidos_ids = set(serializer.validated_data["excluidos_ids"])

        evento_id = self.get_object().pk
        with transaction.atomic():
            evento = EventoInstitucional.objects.select_for_update().get(pk=evento_id)
            if evento.estado != EstadoEventoEnum.CREADO:
                return Response(
                    {
                        "detail": (
                            "Solo se puede modificar la nómina de convocados mientras el evento "
                            "no haya sido notificado."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            actuales = list(
                EventoConvocado.objects.filter(evento=evento).values_list("socio_id", flat=True)
            )
            restantes = [sid for sid in actuales if sid not in excluidos_ids]
            if not restantes:
                return Response(
                    {"detail": "La nómina de convocados no puede quedar vacía."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            EventoConvocado.objects.filter(evento=evento, socio_id__in=excluidos_ids).delete()
        return Response(
            {
                "total": len(restantes),
                "convocados_ids": restantes,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="buscar-socios",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def buscar_socios(self, request: Request) -> Response:
        """GET /api/v1/expedientes/eventos/buscar-socios/?q=... (RF-1, RF-33, RF-38, B3)."""
        qs = (
            Socio.objects.select_related("subcomision")
            .filter(is_enabled=True)
            .order_by("last_name", "first_name", "id")
        )
        qs = AccentInsensitiveSearchFilter().filter_queryset(request, qs, self)

        page = self.paginate_queryset(qs)
        items = list(page) if page is not None else list(qs)
        current_year = timezone.localdate().year
        groups_map = DbGroupMembershipAdapter().group_by_socio_id([s.id for s in items])

        payload = []
        for socio in items:
            group_num = groups_map.get(socio.id)
            payload.append(
                {
                    "id": socio.id,
                    "numero_socio": socio.numero_socio,
                    "first_name": socio.first_name,
                    "last_name": socio.last_name,
                    "grupo": f"G{group_num}" if group_num is not None else None,
                    "social_year": (
                        social_year_for_group(group_num, current_year)
                        if group_num is not None
                        else None
                    ),
                    "subcomision": socio.subcomision.name if socio.subcomision else None,
                }
            )

        if page is not None:
            return self.get_paginated_response(payload)
        return Response(payload, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        url_path="grupos-convocables",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def grupos_convocables(self, request: Request) -> Response:
        """GET /api/v1/expedientes/eventos/grupos-convocables/ (R9 de la revisión visual).

        Grupos con año social convocable (el mismo rango que valida la vista previa), con la
        cantidad de socios habilitados de cada uno, para elegirlos en lugar de tipearlos.
        """
        current_year = timezone.localdate().year
        grupos = sorted(
            (current_year - PROMOTION_BASE_YEAR) - anio_social
            for anio_social in VALID_GROUP_SOCIAL_YEARS
        )
        habilitados = Socio.objects.filter(is_enabled=True).values_list("id", flat=True)
        por_socio = DbGroupMembershipAdapter().group_by_socio_id(habilitados)
        cantidades = Counter(grupo for grupo in por_socio.values() if grupo is not None)
        payload = [
            {
                "grupo": grupo,
                "anio_social": social_year_for_group(grupo, current_year),
                "cantidad_socios": cantidades.get(grupo, 0),
            }
            for grupo in grupos
        ]
        return Response(payload, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        url_path="subcomisiones-convocables",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def subcomisiones_convocables(self, request: Request) -> Response:
        """GET /api/v1/expedientes/eventos/subcomisiones-convocables/ (R1/R21, revisión visual).

        Catálogo para el criterio «Por subcomisión» del asistente: mismo permiso que el resto
        del alta y la misma fuente que resuelve la nómina (socios habilitados por subcomisión).
        """
        subcomisiones = Subcomision.objects.annotate(
            cantidad_socios=Count("socios", filter=Q(socios__is_enabled=True))
        ).order_by("name")
        payload = [
            {"id": sub.id, "nombre": sub.name, "cantidad_socios": sub.cantidad_socios}
            for sub in subcomisiones
        ]
        return Response(payload, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["get"],
        url_path="verificar-preaviso",
        permission_classes=[permissions.IsAuthenticated, CanManageEventos],
    )
    def verificar_preaviso(self, request: Request) -> Response:
        """GET /api/v1/expedientes/eventos/verificar-preaviso/?fecha_programada=... (RF-25/26)."""
        fecha_str = request.query_params.get("fecha_programada")
        if not fecha_str:
            return Response(
                {"fecha_programada": "La fecha programada es obligatoria."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        fecha_prog = parse_datetime(fecha_str)
        if not fecha_prog:
            return Response(
                {"fecha_programada": "Formato de fecha inválido. Usá formato ISO 8601."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if timezone.is_naive(fecha_prog):
            fecha_prog = timezone.make_aware(fecha_prog)

        resultado = MeetingComplianceService.check_notice_advance(
            ahora=timezone.now(),
            fecha_programada=fecha_prog,
        )
        return Response(resultado, status=status.HTTP_200_OK)

    def _run_biometric_import(
        self,
        request: Request,
        evento: EventoInstitucional,
        *,
        require_complete_mapping: bool,
    ) -> dict[str, Any]:
        """Valida permisos, estado y parsea el archivo del lector en servidor (RF-55..60, I7)."""
        if not can_record_attendance(request.user, evento):
            raise PermissionDenied(
                "Solo la Comisión Directiva o el responsable del evento "
                "pueden importar asistencia del lector."
            )

        if evento.estado in (
            EstadoEventoEnum.CREADO,
            EstadoEventoEnum.FINALIZADO,
            EstadoEventoEnum.ANULADO,
        ):
            raise DjangoValidationError(
                "No se puede importar asistencia cuando el evento está en estado "
                f"'{evento.get_estado_display()}'."
            )

        uploaded_file = request.FILES.get("archivo") or request.FILES.get("file")
        if uploaded_file is None:
            raise DjangoValidationError("Adjuntá el archivo exportado por el lector biométrico.")

        file_size = getattr(uploaded_file, "size", None)
        if file_size is not None and file_size > MAX_BIOMETRIC_FILE_BYTES:
            raise DjangoValidationError("El archivo supera el tamaño máximo permitido de 2 MB.")

        raw_mapping = request.data.get("mapa_columnas")
        mapa_columnas: dict[str, Any] | None = None
        if raw_mapping not in (None, "", "null"):
            if isinstance(raw_mapping, str):
                try:
                    mapa_columnas = json.loads(raw_mapping)
                except json.JSONDecodeError as exc:
                    raise DjangoValidationError(
                        "El mapa de columnas tiene un formato JSON inválido."
                    ) from exc
            elif isinstance(raw_mapping, dict):
                mapa_columnas = raw_mapping
            else:
                raise DjangoValidationError("El mapa de columnas debe ser un objeto JSON.")

        convocados_by_numero = {
            s.numero_socio: s for s in _convocados_habilitados(evento) if s.numero_socio is not None
        }

        raw_bytes = uploaded_file.read(MAX_BIOMETRIC_FILE_BYTES + 1)
        if len(raw_bytes) > MAX_BIOMETRIC_FILE_BYTES:
            raise DjangoValidationError("El archivo supera el tamaño máximo permitido de 2 MB.")

        return evaluate_biometric_import(
            filename=uploaded_file.name,
            raw_bytes=raw_bytes,
            evento=evento,
            convocados_by_numero=convocados_by_numero,
            mapa_columnas=mapa_columnas,
            require_complete_mapping=require_complete_mapping,
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="importar-lector/vista-previa",
        parser_classes=[MultiPartParser, FormParser],
    )
    def importar_lector_vista_previa(self, request: Request, pk: str | None = None) -> Response:
        """POST /api/v1/expedientes/eventos/{id}/importar-lector/vista-previa/ (RF-55..58)."""
        evento = self.get_object()
        try:
            preview = self._run_biometric_import(request, evento, require_complete_mapping=False)
        except (DjangoValidationError, BiometricImportError) as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)
        return Response(preview, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        url_path="importar-lector/aplicar",
        parser_classes=[MultiPartParser, FormParser],
    )
    def importar_lector_aplicar(self, request: Request, pk: str | None = None) -> Response:
        """POST /api/v1/expedientes/eventos/{id}/importar-lector/aplicar/ (RF-59, I7)."""
        evento = self.get_object()
        try:
            preview = self._run_biometric_import(request, evento, require_complete_mapping=True)
        except (DjangoValidationError, BiometricImportError) as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

        valid_rows = [row for row in preview["resultados"] if row["error"] is None]
        if not valid_rows:
            return Response(
                {"detail": "No hay filas válidas para aplicar en la planilla."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        guardadas: list[AsistenciaEvento] = []
        try:
            with transaction.atomic():
                evento_locked = EventoInstitucional.objects.select_for_update().get(pk=evento.pk)
                if evento_locked.estado == EstadoEventoEnum.ANULADO:
                    raise DjangoValidationError(
                        "No se puede registrar ni cerrar asistencia de un evento anulado."
                    )
                if evento_locked.estado == EstadoEventoEnum.FINALIZADO:
                    raise DjangoValidationError(
                        "La asistencia de un evento finalizado no puede modificarse."
                    )
                if evento_locked.estado == EstadoEventoEnum.CREADO:
                    raise DjangoValidationError("El evento todavía no fue notificado.")

                tol_leve = evento_locked.tolerancia_tardanza_minutos
                tol_grave = evento_locked.tolerancia_grave_minutos or 30
                for row in valid_rows:
                    llegada = parse_datetime(row["llegada"]) if row["llegada"] else None
                    salida = parse_datetime(row["salida"]) if row["salida"] else None
                    # H6: se recalcula con el evento bloqueado; un fijar-hora-fin concurrente
                    # ya no deja estados calculados con la hora de fin anterior.
                    if llegada is not None:
                        estado_calculado, min_tardanza, min_retiro = calculate_biometric_state(
                            inicio_evento=evento_locked.fecha_programada,
                            fin_evento=evento_locked.fecha_fin,
                            hora_registro=llegada,
                            hora_salida=salida,
                            tolerancia_leve=tol_leve,
                            tolerancia_grave=tol_grave,
                        )
                    else:
                        estado_calculado = row["estado_calculado"]
                        min_tardanza = row["minutos_tardanza"]
                        min_retiro = row["minutos_retiro"]
                    prev = AsistenciaEvento.objects.filter(
                        evento=evento_locked, socio_id=row["socio_id"]
                    ).first()
                    preserve_state = False
                    if prev is not None:
                        if prev.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO:
                            preserve_state = True
                        elif (
                            prev.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
                            and prev.hora_registro is not None
                        ):
                            prev_calc, _, _ = calculate_biometric_state(
                                inicio_evento=evento_locked.fecha_programada,
                                fin_evento=evento_locked.fecha_fin,
                                hora_registro=prev.hora_registro,
                                hora_salida=prev.hora_salida,
                                tolerancia_leve=tol_leve,
                                tolerancia_grave=tol_grave,
                            )
                            if prev.estado_asistencia != prev_calc:
                                preserve_state = True

                    estado_final = (
                        prev.estado_asistencia
                        if (preserve_state and prev is not None)
                        else estado_calculado
                    )
                    asist, _ = AsistenciaEvento.objects.update_or_create(
                        evento=evento_locked,
                        socio_id=row["socio_id"],
                        defaults={
                            "estado_asistencia": estado_final,
                            "hora_registro": llegada,
                            "hora_salida": salida,
                            "minutos_tardanza": min_tardanza,
                            "minutos_retiro_anticipado": min_retiro,
                            "metodo_captura": MetodoCapturaAsistenciaEnum.BIOMETRICO,
                            "dispositivo_id": row["dispositivo"],
                        },
                    )
                    guardadas.append(asist)

                ausentes = _registrar_ausentes_por_lector(
                    evento_locked,
                    socios_en_archivo={
                        row["socio_id"]
                        for row in preview["resultados"]
                        if row["socio_id"] is not None
                    },
                )
        except DjangoValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AsistenciaEventoSerializer(
            guardadas + ausentes, many=True, context={"request": request}
        )
        return Response(
            {
                "aplicadas": len(guardadas),
                "ausentes_por_lector": len(ausentes),
                "ignoradas": preview["filas_con_error"],
                "asistencias": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class RegistroApercibimientoViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet de sólo lectura para consultar el libro de llamados de atención y felicitaciones (CA4).

    Aislamiento RBAC:
    - Socios ordinarios sólo pueden ver sus propios llamados y felicitaciones.
    - Directiva, Tribunal y Admin pueden ver todos y filtrar por socio.
    """

    queryset = AtencionFelicitacion.objects.select_related("socio").all()
    serializer_class = RegistroApercibimientoSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        socio = getattr(user, "socio", None)
        role = socio.role if socio else ""

        # Aislamiento RBAC: TD, CD y REVISORES (sin ADMIN); socios solo propios
        is_management = user.is_staff or (socio and role in (Role.CD, Role.TD, Role.REVISORES))

        if not is_management:
            if not socio:
                return qs.none()
            return qs.filter(socio=socio)

        # Filtros para autoridades
        params = self.request.query_params
        socio_id = params.get("socio_id") or params.get("socio")
        if socio_id:
            qs = qs.filter(socio_id=socio_id)

        search_clean = sanitize_search_query(params.get("search"))
        if search_clean:
            numero_socio_query = Q()
            numero_socio = parse_safe_positive_int(search_clean)
            if numero_socio is not None:
                numero_socio_query = Q(socio__numero_socio=numero_socio)
            qs = qs.filter(
                numero_socio_query
                | Q(socio__legajo__icontains=search_clean)
                | Q(socio__first_name__icontains=search_clean)
                | Q(socio__last_name__icontains=search_clean)
            )

        return qs


class SocioApercibimientosView(APIView):
    """
    Endpoint dedicado /api/v1/expedientes/socios/{id}/apercibimientos/.
    Retorna el estado de llamados de atención y felicitaciones de un socio.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request, socio_id: int) -> Response:
        socio_solicitado = get_object_or_404(Socio, pk=socio_id)
        user = request.user
        socio_auth = getattr(user, "socio", None)
        if socio_auth is not None and not socio_auth.is_enabled:
            raise PermissionDenied("Tu cuenta de socio está deshabilitada.")
        role = socio_auth.role if socio_auth else ""
        if role == Role.ADMIN:
            raise PermissionDenied(
                "El rol ADMIN (Cómputos) no posee autorización para consultar apercibimientos."
            )

        is_management = (user.is_staff and role != Role.ADMIN) or (
            socio_auth is not None
            and socio_auth.is_enabled
            and role in (Role.CD, Role.TD, Role.REVISORES)
        )

        if not is_management:
            if not socio_auth or socio_auth.id != socio_id:
                raise PermissionDenied(
                    "No posee autorización para consultar los apercibimientos de otro socio."
                )

        atencion, _ = AtencionFelicitacion.objects.get_or_create(socio=socio_solicitado)
        serializer = RegistroApercibimientoSerializer(atencion)
        return Response([serializer.data], status=status.HTTP_200_OK)


class MisConvocatoriasView(APIView):
    """GET /api/v1/expedientes/mis-convocatorias/ — Convocatorias del socio autenticado."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request) -> Response:
        socio = getattr(request.user, "socio", None)
        if socio is None or not socio.is_enabled:
            return Response([], status=status.HTTP_200_OK)

        convocatorias = list(
            EventoConvocado.objects.filter(socio=socio)
            .exclude(evento__estado=EstadoEventoEnum.CREADO)
            .select_related("evento", "evento__subcomision", "evento__convocante")
            .order_by("-evento__fecha_programada", "-id")
        )
        # DA-7: ocultar eventos ANULADO que nunca llegaron a notificarse al socio
        anulados_ids = [
            c.evento_id for c in convocatorias if c.evento.estado == EstadoEventoEnum.ANULADO
        ]
        notified_cancelled_keys: set[str] = set()
        if anulados_ids:
            from notifications.models import EmailOutbox

            expected_keys = [f"meeting_notice_{eid}_socio_{socio.id}" for eid in anulados_ids]
            notified_cancelled_keys = set(
                EmailOutbox.objects.filter(idempotency_key__in=expected_keys).values_list(
                    "idempotency_key", flat=True
                )
            )
            convocatorias = [
                c
                for c in convocatorias
                if c.evento.estado != EstadoEventoEnum.ANULADO
                or f"meeting_notice_{c.evento_id}_socio_{socio.id}" in notified_cancelled_keys
            ]
        evento_ids = [c.evento_id for c in convocatorias]
        asistencias_map = {
            a.evento_id: a
            for a in AsistenciaEvento.objects.filter(
                socio=socio, evento_id__in=evento_ids
            ).select_related("expediente_generado")
        }

        ahora = timezone.now()
        estado_labels = dict(EstadoEventoEnum.choices)
        resultados = []
        for conv in convocatorias:
            ev = conv.evento
            asist = asistencias_map.get(ev.id)
            estado_ef = effective_state(ev.estado, ev.fecha_programada, ev.fecha_fin, ahora)
            if estado_ef == EstadoEventoEnum.EN_CURSO:
                estado_display = "En curso"
            elif estado_ef == EstadoEventoEnum.ABIERTO:
                estado_display = "Falta hora de fin"
            else:
                estado_display = estado_labels.get(estado_ef, ev.get_estado_display())
            mi_asistencia = asist.estado_asistencia if asist else "SIN_REGISTRO"
            mi_asistencia_display = (
                asist.get_estado_asistencia_display() if asist else "Sin registro"
            )
            exp = asist.expediente_generado if asist else None

            resultados.append(
                {
                    "id": ev.id,
                    "evento_id": ev.id,
                    "titulo": ev.titulo,
                    "categoria": ev.categoria,
                    "categoria_display": ev.get_categoria_display(),
                    "tipo": ev.tipo,
                    "tipo_display": get_subtipo_label(ev.tipo),
                    "modalidad": ev.modalidad,
                    "modalidad_display": ev.get_modalidad_display(),
                    "lugar": ev.lugar or "",
                    "ubicacion": ev.ubicacion or "",
                    "enlace_virtual": (
                        ev.ubicacion if ev.modalidad == ModalidadEventoEnum.VIRTUAL else None
                    ),
                    "descripcion": ev.descripcion or "",
                    "detalle_tarea": ev.detalle_tarea or "",
                    "fecha_programada": ev.fecha_programada,
                    "fecha_fin": ev.fecha_fin,
                    "es_obligatoria": ev.es_obligatoria,
                    "estado": estado_ef,
                    "estado_display": estado_display,
                    "motivo_cancelacion": ev.motivo_cancelacion or "",
                    "mi_asistencia": mi_asistencia,
                    "mi_asistencia_display": mi_asistencia_display,
                    "mi_motivo": (asist.motivo or "") if asist else "",
                    "expediente_generado_id": exp.id if exp else None,
                    "expediente_generado_numero": exp.numero if exp else None,
                }
            )

        return Response(resultados, status=status.HTTP_200_OK)
