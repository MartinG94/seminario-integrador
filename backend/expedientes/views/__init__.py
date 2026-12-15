"""Vistas API REST para expedientes y descargos reglamentarios."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsTribunalDirectivaOAdmin
from core.domain.search_query import sanitize_search_query
from core.pagination import PaginatedAPIViewMixin, StandardResultsSetPagination
from core.services.system_parameters import SystemParameterService
from expedientes.domain.calendar import compute_business_deadline
from expedientes.domain.causal_resolution import CausalDecision
from expedientes.domain.evidence_validator import EvidenceValidationError, EvidenceValidator
from expedientes.domain.holiday_provider import DbHolidayProvider
from expedientes.filters import ExpedienteFilter
from expedientes.models import (
    CambioEstadoExpediente,
    DescargoExpediente,
    DescargoVersion,
    EstadoExpedienteEnum,
    EvidenciaDescargo,
    Expediente,
    Holiday,
    OperacionDescargoEnum,
    ParametroPlazoApelacion,
    SolicitudT01,
    TipoDescargoEnum,
    UrgenciaExpedienteEnum,
    ValoracionT03,
)
from expedientes.permissions import (
    CanAdjustT01,
    CanCreateT01,
    CanManageAppealDeadline,
    CanManageCalendar,
    CanOpenExpedientes,
    CanResolveCausal,
    CanTransitionExpedientes,
    CanValueT03,
    IsImputadoOrTribunal,
    IsNotInvolvedInExpediente,
    IsTribunalOrDirectiva,
)
from expedientes.serializers import (
    AdecuarT01Serializer,
    AntecedenteT03Serializer,
    ApelarT01Serializer,
    AperturaExpedienteSerializer,
    CalcularPlazoSerializer,
    CalendarQuerySerializer,
    CaseNotificationAuditSerializer,
    DecisionCausalSerializer,
    DescargoVersionSerializer,
    DispatchNotificationResponseSerializer,
    EmitirT01Serializer,
    EvidenciaMetadataSerializer,
    ExpedienteListSerializer,
    ExpedienteResumenSerializer,
    HolidaySerializer,
    MisSolicitudesT01Serializer,
    PlazoApelacionSerializer,
    PresentarDescargoSerializer,
    RegistrarDecisionCausalSerializer,
    RegistrarValoracionT03Serializer,
    SolicitudT01Serializer,
    TransicionExpedienteSerializer,
    UpdateUrgenciaExpedienteSerializer,
    ValoracionT03Serializer,
)
from expedientes.services.board_service import build_board_payload
from expedientes.services.causal_resolution_service import (
    CausalResolutionForbidden,
    CausalResolutionNotFound,
    CausalResolutionService,
    CausalResolutionStateError,
    CausalResolutionUnavailable,
    CausalResolutionValidationError,
)
from expedientes.services.deadline_service import DeadlineEnforcementService
from expedientes.services.descargo_version_service import DescargoVersionService
from expedientes.services.evidence_service import EvidenceService
from expedientes.services.ledger_service import LedgerService
from expedientes.services.opening_notification_service import (
    CaseNotificationQueryService,
    InvalidCaseStatusError,
    MissingSocioEmailError,
    OpeningNotificationService,
)
from expedientes.services.t01_appeal_service import (
    T01AppealError,
    T01AppealForbidden,
    T01AppealNotFound,
    T01AppealService,
    T01AppealStateError,
)
from expedientes.services.t03_valuation_service import (
    IMPUTADO_RESERVE_MESSAGE,
    T03ValuationForbidden,
    T03ValuationNotFound,
    T03ValuationService,
    T03ValuationStateError,
    T03ValuationUnavailable,
    T03ValuationValidationError,
    imputado_socio_ids,
    is_imputado,
)
from expedientes.services.tribunal_composition_service import (
    TribunalCompositionError,
    TribunalCompositionNotFound,
    TribunalCompositionService,
)
from expedientes.services.workflow_service import (
    ExpedienteWorkflowService,
    resolve_clasificacion_for_subcomision,
)
from expedientes.views.evento_views import (
    EventoInstitucionalViewSet,
    MisConvocatoriasView,
    RegistroApercibimientoViewSet,
    SocioApercibimientosView,
)
from expedientes.views.exclusion_views import ExcluirInvolucradoView
from expedientes.views.reglamento_views import (
    ArticuloReglamentoDetailView,
    ArticuloReglamentoListCreateView,
    ReglamentosVigentesView,
)
from expedientes.views.reportes_views import (
    ReportesExportCSVView,
    ReportesResumenView,
)
from expedientes.views.visor_views import ExpedienteVisorView
from notifications.models import EmailOutboxStatus
from padron.models import Socio as PadronSocio
from padron.models import SocioEstudio
from socios.models import Role, Socio


def _es_socio_excluido(expediente: Expediente, socio: Socio) -> bool:
    return DescargoExpediente.objects.filter(
        expediente=expediente,
        socio=socio,
        esta_excluido=True,
    ).exists()


def _actor_for_user(user) -> str:
    return user.get_username()


# Relaciones que lee ExpedienteListSerializer; compartidas para evitar N+1 (S4-02 / SCRUM-120).
EXPEDIENTE_LIST_PREFETCH = (
    Prefetch("socios", queryset=Socio.objects.select_related("subcomision")),
    "cambios_estado",
    Prefetch(
        "descargos",
        queryset=DescargoExpediente.objects.select_related("socio").prefetch_related(
            "decisiones_causal__autor",
            "valoraciones_t03__autor",
            "valoraciones_t03__antecedentes",
        ),
    ),
    Prefetch(
        "evidencias",
        queryset=EvidenciaDescargo.objects.defer("contenido_blob").select_related("socio"),
    ),
    "solicitud_t01",
    "resoluciones",
)


def filter_expedientes_by_legajo(queryset, legajo: str):
    """Filtra por número institucional, con compatibilidad académica transitoria."""
    try:
        institutional_number = int(legajo)
    except (TypeError, ValueError):
        institutional_number = None

    academic_user_ids = SocioEstudio.objects.filter(
        nroLegajo=legajo,
        socio__user_id__isnull=False,
    ).values("socio__user_id")
    institutional_user_ids = PadronSocio.objects.none()
    institutional_number_filter = Q()
    if institutional_number is not None:
        institutional_user_ids = PadronSocio.objects.filter(nroSocio=institutional_number).values(
            "user_id"
        )
        institutional_number_filter = Q(numero_socio=institutional_number) | Q(
            user_id__in=institutional_user_ids
        )
    local_socio_ids = Socio.objects.filter(
        institutional_number_filter | Q(legajo=legajo) | Q(user_id__in=academic_user_ids),
    ).values("pk")
    return queryset.filter(
        Q(socio__legajo=legajo)
        | Q(socios__legajo=legajo)
        | Q(socio_id__in=local_socio_ids)
        | Q(socios__id__in=local_socio_ids)
    ).distinct()


PLAZO_EXPIRADO_DETAIL = "El plazo perentorio para presentar el descargo ha expirado."

ALLOWED_EXPEDIENTE_ORDERING_FIELDS = {
    "id",
    "-id",
    "numero",
    "-numero",
    "estado",
    "-estado",
    "urgencia",
    "-urgencia",
    "created_at",
    "-created_at",
    "plazo_limite_at",
    "-plazo_limite_at",
    "puntos",
    "-puntos",
    "socio__legajo",
    "-socio__legajo",
    "socio__last_name",
    "-socio__last_name",
}


def _apply_expediente_collection_filters_and_ordering(queryset, query_params):
    """Aplica filtros canónicos (estado, estado_ne, urgencia, search, fechas) y orden."""
    filterset = ExpedienteFilter(query_params, queryset=queryset)
    qs = filterset.qs

    ordering_raw = (query_params.get("ordering") or "").strip()
    order_fields: list[str] = []
    if ordering_raw:
        for tok in ordering_raw.split(","):
            tok_clean = tok.strip().lstrip("+")
            if tok_clean in ALLOWED_EXPEDIENTE_ORDERING_FIELDS and tok_clean not in order_fields:
                order_fields.append(tok_clean)

    if not order_fields:
        order_fields = ["-id"]
    elif "id" not in order_fields and "-id" not in order_fields:
        order_fields.append("-id")

    return qs.order_by(*order_fields)


class ExpedienteCollectionView(PaginatedAPIViewMixin, APIView):
    pagination_class = StandardResultsSetPagination

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.IsAuthenticated(), IsTribunalOrDirectiva()]
        return [permissions.IsAuthenticated(), CanOpenExpedientes()]

    def get(self, request: Request) -> Response:
        DeadlineEnforcementService().close_expired_deadlines()
        queryset = Expediente.objects.select_related(
            "socio",
            "socio__subcomision",
            "solicitud_t01",
            "solicitud_t01__solicitante",
        ).prefetch_related(*EXPEDIENTE_LIST_PREFETCH)

        # SCRUM-82: el legajo puede corresponder al socio principal o a cualquiera
        # de los socios involucrados/adicionales.
        identificador = request.query_params.get("numero_socio") or request.query_params.get(
            "legajo"
        )
        if identificador is not None and identificador.strip():
            queryset = filter_expedientes_by_legajo(queryset, identificador.strip())

        queryset = _apply_expediente_collection_filters_and_ordering(queryset, request.query_params)

        # SCRUM-118 / T-87.12: Paginación server-side estándar con envolvente de 7 campos
        is_paginated_requested = bool(
            "page" in request.query_params or "page_size" in request.query_params
        )
        is_all_requested = request.query_params.get("all", "").lower() in ("true", "1", "yes")

        if is_paginated_requested and not is_all_requested:
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = ExpedienteListSerializer(page, many=True, context={"request": request})
                return self.get_paginated_response(serializer.data)
        return Response(
            ExpedienteListSerializer(queryset, many=True, context={"request": request}).data
        )

    def post(self, request: Request) -> Response:
        serializer = AperturaExpedienteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        creador_socio = getattr(request.user, "socio", None)
        creador_subcom = getattr(getattr(creador_socio, "subcomision", None), "name", None)
        clasificacion_inicial = resolve_clasificacion_for_subcomision(creador_subcom)
        try:
            expediente = ExpedienteWorkflowService.open_expediente(
                motivo=serializer.validated_data["motivo"],
                socio_ids=serializer.validated_data["socios"],
                actor=_actor_for_user(request.user),
                urgencia=serializer.validated_data.get("urgencia", UrgenciaExpedienteEnum.NORMAL),
                clasificacion=clasificacion_inicial,
            )
        except IntegrityError as exc:
            raise DRFValidationError("No se pudo asignar el número de expediente.") from exc
        expediente = (
            Expediente.objects.select_related(
                "socio",
                "socio__subcomision",
                "solicitud_t01",
                "solicitud_t01__solicitante",
            )
            .prefetch_related(*EXPEDIENTE_LIST_PREFETCH)
            .get(pk=expediente.pk)
        )
        return Response(
            ExpedienteListSerializer(expediente, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class TransicionExpedienteView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        CanTransitionExpedientes,
        IsNotInvolvedInExpediente,
    ]

    def post(self, request: Request, pk: int) -> Response:
        serializer = TransicionExpedienteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            expediente = ExpedienteWorkflowService.transition(
                expediente_id=pk,
                estado_nuevo=serializer.validated_data["estado"],
                actor=_actor_for_user(request.user),
                motivo=serializer.validated_data["motivo"],
                recalcular_plazo_vencido=True,
            )
        except Expediente.DoesNotExist as exc:
            raise NotFound("Expediente no encontrado.") from exc
        except ValidationError as exc:
            raise DRFValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            )
        expediente = (
            Expediente.objects.select_related(
                "socio",
                "socio__subcomision",
                "solicitud_t01",
                "solicitud_t01__solicitante",
            )
            .prefetch_related(*EXPEDIENTE_LIST_PREFETCH)
            .get(pk=expediente.pk)
        )
        return Response(ExpedienteListSerializer(expediente, context={"request": request}).data)


class MisExpedientesView(PaginatedAPIViewMixin, APIView):
    """Retorna la lista de expedientes asignados al socio autenticado."""

    permission_classes = [permissions.IsAuthenticated]
    pagination_class = StandardResultsSetPagination

    def get(self, request: Request) -> Response:
        DeadlineEnforcementService().close_expired_deadlines()
        socio = getattr(request.user, "socio", None)
        if not socio:
            is_paginated_requested = bool(
                "page" in request.query_params or "page_size" in request.query_params
            )
            is_all_requested = request.query_params.get("all", "").lower() in ("true", "1", "yes")
            if is_paginated_requested and not is_all_requested:
                page = self.paginate_queryset([])
                return self.get_paginated_response([])
            return Response([], status=status.HTTP_200_OK)

        queryset = (
            Expediente.objects.filter(Q(socio=socio) | Q(socios=socio))
            .distinct()
            .select_related(
                "socio",
                "socio__subcomision",
                "solicitud_t01",
                "solicitud_t01__solicitante",
            )
            .prefetch_related(*EXPEDIENTE_LIST_PREFETCH)
        )
        queryset = _apply_expediente_collection_filters_and_ordering(queryset, request.query_params)

        is_paginated_requested = bool(
            "page" in request.query_params or "page_size" in request.query_params
        )
        is_all_requested = request.query_params.get("all", "").lower() in ("true", "1", "yes")
        # Aislamiento y puntos aplicados del socio en ambas variantes (Spec 011, RF-10 y RF-13).
        context = {
            "request": request,
            "es_mis_expedientes": True,
            "impactos_socio": LedgerService.impactos_por_expediente(socio),
        }

        if is_paginated_requested and not is_all_requested:
            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = ExpedienteListSerializer(page, many=True, context=context)
                return self.get_paginated_response(serializer.data)

        serializer = ExpedienteListSerializer(queryset, many=True, context=context)
        return Response(serializer.data, status=status.HTTP_200_OK)


class ExpedientesPorSocioView(APIView):
    """
    Endpoint GET /api/v1/expedientes/por-socio/?numero_socio=<numero_socio>
    Consulta de solo lectura de expedientes de un socio para cualquier usuario autenticado.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request) -> Response:
        socio_auth = getattr(request.user, "socio", None)
        if socio_auth is not None and socio_auth.role == Role.ADMIN:
            raise PermissionDenied(
                "El rol ADMIN (Cómputos) no tiene autorización para consultar "
                "expedientes por socio."
            )
        DeadlineEnforcementService().close_expired_deadlines()
        identificador = request.query_params.get("numero_socio") or request.query_params.get(
            "legajo"
        )
        if not identificador or not identificador.strip():
            return Response(
                {"error": "El parámetro 'numero_socio' es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        identificador = identificador.strip()
        queryset = Expediente.objects.select_related("solicitud_t01").order_by("-created_at", "-id")
        queryset = filter_expedientes_by_legajo(queryset, identificador)

        socio_auth = getattr(request.user, "socio", None)
        es_propio = False
        if socio_auth is not None:
            identificadores_propios = {
                str(val).strip()
                for val in (socio_auth.numero_socio, socio_auth.legajo)
                if val is not None and str(val).strip()
            }
            if identificador in identificadores_propios:
                es_propio = True
            else:
                es_propio = SocioEstudio.objects.filter(
                    socio__user_id=request.user.id, nroLegajo=identificador
                ).exists() or (
                    identificador.isdigit()
                    and PadronSocio.objects.filter(
                        user_id=request.user.id, nroSocio=int(identificador)
                    ).exists()
                )
        if not es_propio:
            queryset = queryset.filter(estado=EstadoExpedienteEnum.EMITIDO)

        serializer = ExpedienteResumenSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


class PresentarDescargoView(APIView):
    """Endpoint para presentación de descargo reglamentario (CA2 y buzzer-beater CA5).

    Regla:
    - Evaluación de plazo en el servidor con select_for_update().
    - Acepta si now <= plazo_limite_at (inclusivo).
    - Rechaza con 409 Conflict si now > plazo_limite_at.
    - Mientras el plazo siga abierto, un nuevo envío corrige el descargo ya presentado
      (Notas del PO, ítem 31) y responde 200 OK en lugar de 201 Created.
    - Valida titularidad del socio sobre el expediente.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request, pk: int) -> Response:
        socio = getattr(request.user, "socio", None)
        if not socio:
            raise PermissionDenied("El usuario autenticado no posee un perfil de socio vinculado.")

        expediente = Expediente.objects.filter(id=pk).first()
        if not expediente:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Verificar titularidad (salvo staff o TD)
        if not expediente.socios.filter(pk=socio.pk).exists() and expediente.socio_id != socio.id:
            raise PermissionDenied(
                "No tiene autorización para presentar descargo en este expediente."
            )

        serializer = PresentarDescargoSerializer(
            data=request.data,
            context={"expediente": expediente},
        )
        serializer.is_valid(raise_exception=True)

        now = timezone.now()

        with transaction.atomic():
            expediente = Expediente.objects.select_for_update().filter(id=pk).first()
            if not expediente:
                return Response(
                    {"detail": "Expediente no encontrado."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if _es_socio_excluido(expediente, socio):
                return Response(
                    {
                        "detail": (
                            "Fuiste excluido fundadamente de este expediente y no podés "
                            "presentar descargos."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Si no está en estado 'justificando'
            if expediente.estado != EstadoExpedienteEnum.JUSTIFICANDO:
                msg = (
                    f"El expediente está en '{expediente.get_estado_display()}', "
                    "no admitiendo descargos."
                )
                return Response({"detail": msg}, status=status.HTTP_409_CONFLICT)

            # Verificación del plazo perentorio en servidor
            if not expediente.esta_en_plazo(ahora=now):
                return Response(
                    {
                        "detail": PLAZO_EXPIRADO_DETAIL,
                        "plazo_limite_at": expediente.plazo_limite_at,
                        "server_time": now,
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            # Registro o corrección del descargo dentro del plazo
            validated_data = serializer.validated_data
            evidencia_ids = validated_data.get("evidencia_ids") or []
            evidencias_validas: list[EvidenciaDescargo] = []
            if evidencia_ids:
                evidencias_validas = list(
                    EvidenciaDescargo.objects.filter(
                        expediente=expediente,
                        socio=socio,
                        id__in=evidencia_ids,
                    )
                )
                if len(evidencias_validas) != len(evidencia_ids):
                    return Response(
                        {
                            "evidencia_ids": [
                                "Uno o más comprobantes no existen o no pertenecen a este "
                                "expediente."
                            ]
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                ev_by_id = {ev.id: ev for ev in evidencias_validas}
                archivo_resuelto = ev_by_id[evidencia_ids[0]].nombre_original
            else:
                archivo_resuelto = ""

            previo = DescargoExpediente.objects.filter(expediente=expediente, socio=socio).first()
            if previo is not None:
                es_correccion = previo.es_vigente
            else:
                es_correccion = bool(
                    expediente.descargo_presentado and expediente.socio_id == socio.id
                )
            descargo_defaults = {
                "tipo": validated_data["tipo"],
                "causal": validated_data.get("causal", ""),
                "archivo": archivo_resuelto,
                "texto": validated_data.get("texto", ""),
                "presentado_at": now,
                "es_vigente": True,
            }
            if "expedientes_referenciados" in validated_data:
                descargo_defaults["expedientes_referenciados"] = (
                    validated_data.get("expedientes_referenciados") or []
                )
            descargo, _ = DescargoExpediente.objects.update_or_create(
                expediente=expediente,
                socio=socio,
                defaults=descargo_defaults,
            )
            if "evidencia_ids" in validated_data:
                EvidenciaDescargo.objects.filter(expediente=expediente, socio=socio).exclude(
                    id__in=evidencia_ids
                ).update(es_vigente=False)
                if evidencia_ids:
                    EvidenciaDescargo.objects.filter(
                        expediente=expediente, socio=socio, id__in=evidencia_ids
                    ).update(descargo=descargo, es_vigente=True)
            es_version_posterior = es_correccion and descargo.versiones.exists()
            version_obj = DescargoVersionService.registrar_version(
                descargo,
                (
                    OperacionDescargoEnum.CORREGIDO
                    if es_version_posterior
                    else OperacionDescargoEnum.PRESENTADO
                ),
                socio,
            )
            expediente.descargo_presentado = self._todos_presentaron(expediente)
            fields_to_update = ["descargo_presentado"]
            if expediente.socio_id == socio.id:
                expediente.descargo_tipo = validated_data["tipo"]
                expediente.descargo_causal = validated_data.get("causal", "")
                expediente.descargo_archivo = archivo_resuelto
                expediente.descargo_texto = validated_data.get("texto", "")
                expediente.descargo_presentado_at = now
                fields_to_update.extend(
                    [
                        "descargo_tipo",
                        "descargo_causal",
                        "descargo_archivo",
                        "descargo_texto",
                        "descargo_presentado_at",
                    ]
                )
            expediente.save(update_fields=fields_to_update)

            CambioEstadoExpediente.objects.create(
                expediente=expediente,
                estado_anterior=expediente.estado,
                estado_nuevo=expediente.estado,
                actor=f"SOCIO_{socio.legajo}",
                motivo=(
                    f"Corrección de descargo {validated_data['tipo']} dentro del plazo."
                    if es_correccion
                    else f"Presentación formal de descargo {validated_data['tipo']}."
                ),
            )

            from expedientes.services.disciplinary_notifications import (
                enqueue_descargo_received_notice,
            )

            enqueue_descargo_received_notice(
                expediente=expediente,
                descargo=descargo,
                socio=socio,
                version_num=version_obj.numero,
                es_correccion=es_correccion,
            )

            return Response(
                {
                    "detail": (
                        "Descargo actualizado dentro de los términos reglamentarios."
                        if es_correccion
                        else "Descargo registrado dentro de los términos reglamentarios."
                    ),
                    "expediente_id": expediente.id,
                    "descargo_presentado_at": now,
                },
                status=status.HTTP_200_OK if es_correccion else status.HTTP_201_CREATED,
            )

    @staticmethod
    def _todos_presentaron(expediente: Expediente) -> bool:
        """True si cada involucrado no excluido tiene su descargo vigente."""
        return expediente.todos_presentaron_descargo()

    def delete(self, request: Request, pk: int) -> Response:
        """Retiro lógico del descargo: registra la baja y conserva todo el historial."""
        socio = getattr(request.user, "socio", None)
        if not socio:
            raise PermissionDenied("El usuario autenticado no posee un perfil de socio vinculado.")

        with transaction.atomic():
            return self._retirar(pk, socio)

    def _retirar(self, pk: int, socio) -> Response:
        expediente = Expediente.objects.select_for_update().filter(id=pk).first()
        if not expediente:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not expediente.socios.filter(pk=socio.pk).exists() and expediente.socio_id != socio.id:
            raise PermissionDenied(
                "No tiene autorización para gestionar el descargo de este expediente."
            )

        if _es_socio_excluido(expediente, socio):
            return Response(
                {
                    "detail": (
                        "Fuiste excluido fundadamente de este expediente y no podés "
                        "retirar descargos."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if expediente.estado != EstadoExpedienteEnum.JUSTIFICANDO:
            msg = (
                f"El expediente está en '{expediente.get_estado_display()}', "
                "no admitiendo el retiro del descargo."
            )
            return Response({"detail": msg}, status=status.HTTP_409_CONFLICT)

        now = timezone.now()
        if not expediente.esta_en_plazo(ahora=now):
            return Response(
                {
                    "detail": PLAZO_EXPIRADO_DETAIL,
                    "plazo_limite_at": expediente.plazo_limite_at,
                    "server_time": now,
                },
                status=status.HTTP_409_CONFLICT,
            )

        descargo = DescargoExpediente.objects.filter(
            expediente=expediente, socio=socio, es_vigente=True
        ).first()
        if descargo:
            DescargoVersionService.retirar(descargo, socio)

        # Dar de baja evidencias del socio aún sin vincular a un descargo (es_vigente=False)
        EvidenciaDescargo.objects.filter(expediente=expediente, socio=socio).update(
            es_vigente=False
        )

        expediente.descargo_presentado = self._todos_presentaron(expediente)
        fields_to_update = ["descargo_presentado"]
        if expediente.socio_id == socio.id:
            expediente.descargo_tipo = ""
            expediente.descargo_causal = ""
            expediente.descargo_archivo = ""
            expediente.descargo_texto = ""
            expediente.descargo_presentado_at = None
            fields_to_update.extend(
                [
                    "descargo_tipo",
                    "descargo_causal",
                    "descargo_archivo",
                    "descargo_texto",
                    "descargo_presentado_at",
                ]
            )
        expediente.save(update_fields=fields_to_update)

        CambioEstadoExpediente.objects.create(
            expediente=expediente,
            estado_anterior=expediente.estado,
            estado_nuevo=expediente.estado,
            actor=f"SOCIO_{socio.legajo}",
            motivo="Eliminación de descargo dentro del plazo reglamentario.",
        )

        return Response(
            {"detail": "Justificativo eliminado correctamente."},
            status=status.HTTP_200_OK,
        )


class DescargoVersionesView(APIView):
    """Historial inmutable de versiones del descargo (SCRUM-49 / S3-05).

    - GET /api/v1/expedientes/<pk>/descargo/versiones/
    - IsAuthenticated e IsImputadoOrTribunal (RBAC por objeto, mismos controles que la
      lectura de descargos).
    - El socio imputado ve sólo sus versiones; TD, CD, ADMIN y staff ven las de todos.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsImputadoOrTribunal,
        IsNotInvolvedInExpediente,
    ]

    def get(self, request: Request, pk: int) -> Response:
        expediente = get_object_or_404(Expediente, pk=pk)
        self.check_object_permissions(request, expediente)

        versiones = DescargoVersion.objects.filter(descargo__expediente=expediente).select_related(
            "descargo__socio"
        )
        socio = getattr(request.user, "socio", None)
        es_imputado = socio is not None and socio.pk in imputado_socio_ids(expediente)
        es_autoridad = not es_imputado and (
            request.user.is_staff
            or bool(socio and socio.is_enabled and socio.role in (Role.TD, Role.CD, Role.ADMIN))
        )
        if not es_autoridad:
            versiones = versiones.filter(descargo__socio=socio)

        versiones = versiones.prefetch_related("evidencias__socio").order_by(
            "descargo__socio__legajo", "numero"
        )
        return Response(DescargoVersionSerializer(versiones, many=True).data)


class EvidenciaUploadView(APIView):
    """Endpoint para carga multipart protegida de comprobantes probatorios (CA1, CA2, CA3).

    - POST /api/v1/expedientes/<pk>/evidencia/
    - Requiere autenticación.
    - Valida titularidad del socio (imputado en la causa).
    - Valida que el expediente esté en estado 'justificando' y dentro del plazo de descargo vigente.
    - Valida la cantidad y el tamaño máximos vigentes (parámetros del sistema) y el formato.
    - Persiste en BD LONGBLOB (Directiva PO).
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request, pk: int) -> Response:
        socio = getattr(request.user, "socio", None)
        if not socio:
            raise PermissionDenied("El usuario autenticado no posee un perfil de socio vinculado.")

        expediente = Expediente.objects.filter(id=pk).first()
        if not expediente:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not expediente.socios.filter(pk=socio.pk).exists() and expediente.socio_id != socio.id:
            raise PermissionDenied(
                "No tiene autorización para presentar evidencias en este expediente."
            )

        if _es_socio_excluido(expediente, socio):
            return Response(
                {
                    "detail": (
                        "Fuiste excluido fundadamente de este expediente y no podés "
                        "adjuntar comprobantes."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if expediente.estado != EstadoExpedienteEnum.JUSTIFICANDO:
            msg = (
                f"El expediente está en '{expediente.get_estado_display()}', "
                "no admitiendo evidencias."
            )
            return Response({"detail": msg}, status=status.HTTP_409_CONFLICT)

        now = timezone.now()
        if not expediente.esta_en_plazo(ahora=now):
            return Response(
                {
                    "detail": PLAZO_EXPIRADO_DETAIL,
                    "plazo_limite_at": expediente.plazo_limite_at,
                    "server_time": now,
                },
                status=status.HTTP_409_CONFLICT,
            )

        files = request.FILES.getlist("archivos")
        if not files and "archivo" in request.FILES:
            files = [request.FILES["archivo"]]
        if not files:
            return Response(
                {"detail": "Debe enviar al menos un archivo."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        tipo_descargo = request.data.get("tipo_descargo")
        if not tipo_descargo:
            descargo_existente = DescargoExpediente.objects.filter(
                expediente=expediente, socio=socio, es_vigente=True
            ).first()
            if descargo_existente:
                tipo_descargo = descargo_existente.tipo
            elif expediente.descargo_tipo:
                tipo_descargo = expediente.descargo_tipo

        created = []
        try:
            with transaction.atomic():
                # Se serializan las cargas concurrentes del mismo socio bloqueando su fila,
                # de modo que el conteo de vigentes no quede desactualizado.
                Socio.objects.select_for_update().filter(pk=socio.pk).first()
                vigentes_count = EvidenciaDescargo.objects.filter(
                    expediente=expediente, socio=socio, es_vigente=True
                ).count()
                # La cuota rige siempre, aun sin modalidad de descargo informada.
                EvidenceValidator.validate_quota(
                    tipo_descargo or "",
                    vigentes_count + len(files),
                    max_count=SystemParameterService.attachment_limits().cantidad_maxima,
                )
                for file_obj in files:
                    evidencia = EvidenceService.save_evidence(
                        expediente=expediente,
                        socio=socio,
                        file_obj=file_obj,
                    )
                    created.append(evidencia)
        except EvidenceValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            EvidenciaMetadataSerializer(created, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class EvidenciaDownloadView(APIView):
    """Endpoint para descarga segura y deserialización en streaming de evidencias (CA3, CA4).

    - GET /api/v1/expedientes/<pk>/evidencia/<uuid:evidencia_id>/
    - Protegido por IsAuthenticated e IsImputadoOrTribunal (RBAC por objeto).
    - Deserializa bytes de la base de datos (BinaryField).
    - Asienta fila inmutable en AuditoriaDescargaEvidencia y log de seguridad.
    - Emite respuesta con cabeceras nosniff y Content-Disposition inline.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsImputadoOrTribunal,
        IsNotInvolvedInExpediente,
    ]

    def get(self, request: Request, pk: int, evidencia_id: str) -> HttpResponse:
        evidencia = EvidenciaDescargo.objects.filter(id=evidencia_id, expediente_id=pk).first()
        if not evidencia:
            raise NotFound("Comprobante probatorio no encontrado.")

        self.check_object_permissions(request, evidencia)

        ip_address = request.META.get("HTTP_X_FORWARDED_FOR")
        if ip_address:
            ip_address = ip_address.split(",")[0].strip()
        else:
            ip_address = request.META.get("REMOTE_ADDR")
        user_agent = request.META.get("HTTP_USER_AGENT", "")
        accion = request.query_params.get("accion", "descarga")

        EvidenceService.record_download_audit(
            evidencia=evidencia,
            user=request.user,
            ip_address=ip_address,
            user_agent=user_agent,
            accion=accion,
        )

        response = HttpResponse(evidencia.contenido_blob, content_type=evidencia.mime_type)
        response["Content-Disposition"] = f'inline; filename="{evidencia.nombre_original}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


def _opening_dispatch_message(numero: str, outbox_status: str) -> str:
    """Reports the real delivery state of the opening email (SCRUM-138 A-08)."""
    if outbox_status == EmailOutboxStatus.SENT:
        return f"Expediente {numero} en Justificando: se notificó la apertura al socio por correo."
    if outbox_status == EmailOutboxStatus.FAILED:
        return (
            f"Expediente {numero} en Justificando, pero no se pudo enviar el correo de "
            "apertura. Revisá la dirección de correo del socio y reenviá la notificación."
        )
    return (
        f"Expediente {numero} en Justificando, pero el correo de apertura quedó "
        "pendiente de envío. El sistema lo reintentará automáticamente."
    )


class DispatchCaseOpeningView(APIView):
    """Endpoint para que el Tribunal de Disciplina despache la notificación formal (CA1, CA3).

    - Protegido con IsAuthenticated e IsTribunalOrDirectiva.
    - Transiciona atómicamente a Estado 2 ('justificando').
    - Congela plazo_inicio_at y plazo_limite_at.
    - Encola en EmailOutbox con idempotency_key e intenta envío SMTP no bloqueante.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsTribunalOrDirectiva,
        IsNotInvolvedInExpediente,
    ]

    def post(self, request: Request, pk: int) -> Response:
        if not Expediente.objects.filter(pk=pk).exists():
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        actor = getattr(getattr(request.user, "socio", None), "legajo", request.user.username)

        try:
            expediente, outbox = OpeningNotificationService.dispatch_opening(
                expediente_id=pk,
                actor=f"TD_{actor}",
            )
        except InvalidCaseStatusError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        except MissingSocioEmailError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        response_data = {
            "expediente_id": expediente.id,
            "numero": expediente.numero,
            "estado": expediente.estado,
            "plazo_inicio_at": expediente.plazo_inicio_at,
            "plazo_limite_at": expediente.plazo_limite_at,
            "outbox_id": outbox.id,
            "outbox_status": outbox.status,
            "idempotency_key": outbox.idempotency_key,
            "mensaje": _opening_dispatch_message(expediente.numero, outbox.status),
        }
        serializer = DispatchNotificationResponseSerializer(response_data)
        return Response(serializer.data, status=status.HTTP_200_OK)


class DecisionCausalView(APIView):
    """Decisiones versionadas de un miembro del TD sobre la causal T02 de un descargo (S4-02).

    - GET: historial de versiones (TD, CD y Administrador).
    - POST: registra una nueva versión (sólo TD) sin modificar el descargo (CA4).
    """

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "POST":
            return [
                permissions.IsAuthenticated(),
                CanResolveCausal(),
                IsNotInvolvedInExpediente(),
            ]
        return [permissions.IsAuthenticated(), IsTribunalOrDirectiva()]

    def get(self, request: Request, pk: int, descargo_id: int) -> Response:
        try:
            descargo = CausalResolutionService.get_descargo(pk, descargo_id)
        except CausalResolutionNotFound as exc:
            raise NotFound(str(exc)) from exc
        decisiones = descargo.decisiones_causal.select_related("autor")
        return Response(DecisionCausalSerializer(decisiones, many=True).data)

    def post(self, request: Request, pk: int, descargo_id: int) -> Response:
        serializer = RegistrarDecisionCausalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            decision = CausalResolutionService.decide(
                expediente_id=pk,
                descargo_id=descargo_id,
                decision=CausalDecision(data["decision"]),
                fundamento=data["fundamento"],
                evidencia_ids=data.get("evidencia_ids"),
                user=request.user,
                puntaje_final=data.get("puntaje_final"),
                antecedente_ids=data.get("antecedente_ids"),
            )
        except CausalResolutionNotFound as exc:
            raise NotFound(str(exc)) from exc
        except CausalResolutionStateError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except CausalResolutionValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except CausalResolutionForbidden as exc:
            raise PermissionDenied(str(exc)) from exc
        except CausalResolutionUnavailable as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        valoracion = (
            ValoracionT03.objects.filter(descargo_id=decision.descargo_id)
            .prefetch_related("antecedentes")
            .order_by("-version")
            .first()
            if decision.descargo.tipo == TipoDescargoEnum.T03_EXTRAORDINARIO
            else None
        )
        payload = {
            **DecisionCausalSerializer(decision).data,
            "valoracion_t03": ValoracionT03Serializer(valoracion).data if valoracion else None,
        }
        return Response(payload, status=status.HTTP_201_CREATED)


class CanAccessAntecedentes(permissions.BasePermission):
    """Permite acceso a autoridades habilitadas para consultar antecedentes o crear solicitudes."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return (
            CanValueT03().has_permission(request, view)
            or IsTribunalOrDirectiva().has_permission(request, view)
            or CanCreateT01().has_permission(request, view)
        )


class ValoracionT03View(APIView):
    """Valoraciones extraordinarias versionadas de un descargo T03 (S4-03).

    - GET: historial de la más nueva a la más vieja (TD, CD y Administrador).
    - POST: registra una nueva versión (sólo miembros del Tribunal que no sean parte interesada).
    """

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), CanValueT03()]
        return [permissions.IsAuthenticated(), IsTribunalOrDirectiva()]

    def get(self, request: Request, pk: int, descargo_id: int) -> Response:
        try:
            descargo = T03ValuationService.get_descargo(pk, descargo_id)
        except T03ValuationNotFound as exc:
            raise NotFound(str(exc)) from exc
        if is_imputado(descargo.expediente, request.user):
            return Response({"detail": IMPUTADO_RESERVE_MESSAGE}, status=status.HTTP_403_FORBIDDEN)
        valoraciones = (
            descargo.valoraciones_t03.select_related("autor")
            .prefetch_related("antecedentes")
            .order_by("-version")
        )
        return Response(ValoracionT03Serializer(valoraciones, many=True).data)

    def post(self, request: Request, pk: int, descargo_id: int) -> Response:
        serializer = RegistrarValoracionT03Serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            valoracion = T03ValuationService.register(
                expediente_id=pk,
                descargo_id=descargo_id,
                resultado=data["resultado"],
                fundamento=data["fundamento"],
                antecedente_ids=data["antecedente_ids"],
                puntaje_final=data.get("puntaje_final"),
                user=request.user,
            )
        except T03ValuationNotFound as exc:
            raise NotFound(str(exc)) from exc
        except T03ValuationForbidden as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except T03ValuationStateError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except T03ValuationValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except T03ValuationUnavailable as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(ValoracionT03Serializer(valoracion).data, status=status.HTTP_201_CREATED)


class AntecedenteT03View(APIView):
    """Ficha mínima o catálogo de expedientes emitidos (S4-03, RF-16 y RF-20).

    Acepta búsqueda puntual por número (?numero=7/2026) o modo catálogo (?catalogo=1).
    """

    permission_classes = [permissions.IsAuthenticated, CanAccessAntecedentes]

    def get(self, request: Request) -> Response:
        es_catalogo = request.query_params.get("catalogo") in ("1", "true", "True")
        if es_catalogo and not request.query_params.get("numero"):
            search = sanitize_search_query(request.query_params.get("search", ""))
            tipo = request.query_params.get("tipo", "TODOS")
            exclude_raw = request.query_params.get("exclude_id")
            exclude_id = int(exclude_raw) if exclude_raw and exclude_raw.isdigit() else None
            items = T03ValuationService.list_emitted_antecedents(
                search=search,
                tipo=tipo,
                exclude_id=exclude_id,
            )
            return Response(AntecedenteT03Serializer(items, many=True).data)

        try:
            numero_query = sanitize_search_query(request.query_params.get("numero", ""))
            found = T03ValuationService.lookup_antecedent(numero_query)
        except T03ValuationValidationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except T03ValuationNotFound as exc:
            raise NotFound(str(exc)) from exc
        return Response(AntecedenteT03Serializer(found).data)


def _composition_error_response(exc: TribunalCompositionError) -> Response:
    if isinstance(exc, TribunalCompositionNotFound):
        raise NotFound(str(exc)) from exc
    return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ComposicionTribunalView(APIView):
    """Responsables del Tribunal que interviene en la causa (S4-04): TD, CD y Administrador."""

    permission_classes = [permissions.IsAuthenticated, IsTribunalOrDirectiva]

    def get(self, request: Request, pk: int) -> Response:
        try:
            return Response(TribunalCompositionService.describe(pk, request.user))
        except TribunalCompositionError as exc:
            return _composition_error_response(exc)


def _t01_error_response(exc: T01AppealError) -> Response:
    if isinstance(exc, T01AppealNotFound):
        raise NotFound(str(exc)) from exc
    if isinstance(exc, T01AppealForbidden):
        raise PermissionDenied(str(exc)) from exc
    code = (
        status.HTTP_409_CONFLICT
        if isinstance(exc, T01AppealStateError)
        else status.HTTP_400_BAD_REQUEST
    )
    return Response({"detail": str(exc)}, status=code)


class PlazoApelacionView(APIView):
    """Plazo de apelación del T01 en días hábiles (PB-02, CA1).

    - GET: TD, CD y Administración.
    - PUT: TD y Administración; registra un nuevo valor sin alterar períodos abiertos.
    """

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "PUT":
            return [permissions.IsAuthenticated(), CanManageAppealDeadline()]
        return [permissions.IsAuthenticated(), IsTribunalDirectivaOAdmin()]

    @staticmethod
    def _payload() -> dict:
        ultimo = ParametroPlazoApelacion.objects.select_related("autor").first()
        return {
            "dias_habiles": ParametroPlazoApelacion.vigente(),
            "actualizado_at": ultimo.created_at if ultimo else None,
            "actualizado_por": ultimo.autor.get_username() if ultimo and ultimo.autor else "",
        }

    def get(self, request: Request) -> Response:
        return Response(self._payload())

    def put(self, request: Request) -> Response:
        serializer = PlazoApelacionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            T01AppealService.set_business_days(
                dias_habiles=serializer.validated_data["dias_habiles"], user=request.user
            )
        except T01AppealError as exc:
            return _t01_error_response(exc)
        return Response(self._payload())


class ApelacionT01View(APIView):
    """El socio involucrado apela el T01 dentro de su plazo (PB-02, OP 20)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request, pk: int) -> Response:
        serializer = ApelarT01Serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            T01AppealService.present_appeal(
                expediente_id=pk, user=request.user, texto=serializer.validated_data["texto"]
            )
        except T01AppealError as exc:
            return _t01_error_response(exc)
        return Response(
            T01AppealService.history(expediente_id=pk, user=request.user),
            status=status.HTTP_201_CREATED,
        )


class AdecuacionT01View(APIView):
    """El TD adecúa puntos e involucrados con motivos (PB-02, OP 30)."""

    permission_classes = [
        permissions.IsAuthenticated,
        CanAdjustT01,
        IsNotInvolvedInExpediente,
    ]

    def post(self, request: Request, pk: int) -> Response:
        serializer = AdecuarT01Serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            T01AppealService.adjust(
                expediente_id=pk,
                user=request.user,
                puntos=data["puntos"],
                socio_ids=data["socios"],
                motivos=data["motivos"],
                reabrir_plazo=data["reabrir_plazo"],
            )
        except T01AppealError as exc:
            return _t01_error_response(exc)
        return Response(
            T01AppealService.history(expediente_id=pk, user=request.user),
            status=status.HTTP_201_CREATED,
        )


class HistorialT01View(APIView):
    """Trazabilidad del T01: original, períodos, apelaciones y adecuaciones (PB-02, CA4)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request, pk: int) -> Response:
        try:
            return Response(T01AppealService.history(expediente_id=pk, user=request.user))
        except T01AppealError as exc:
            return _t01_error_response(exc)


# Backward-compatible alias for existing imports
DespacharNotificacionAperturaView = DispatchCaseOpeningView


class CaseNotificationAuditView(APIView):
    """Endpoint para que operadores del Tribunal consulten la bitácora outbox (CA3).

    - Protegido con IsAuthenticated e IsTribunalOrDirectiva.
    """

    permission_classes = [permissions.IsAuthenticated, IsTribunalOrDirectiva]

    def get(self, request: Request, pk: int) -> Response:
        if not Expediente.objects.filter(pk=pk).exists():
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        notifications = CaseNotificationQueryService.get_case_notifications(expediente_id=pk)
        serializer = CaseNotificationAuditSerializer(notifications, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)


# Backward-compatible alias for existing imports
ExpedienteNotificacionesView = CaseNotificationAuditView


class ExpedienteDetailView(APIView):
    """Endpoint seguro de detalle de causa para el enlace provisto en la notificación (CA4).

    - Protegido con IsAuthenticated e IsImputadoOrTribunal (RBAC por objeto).
    - 401 si es anónimo.
    - 403 si es un socio ajeno a la causa.
    - 200 si es el socio imputado o integra TD/CD/Admin.
    """

    permission_classes = [
        permissions.IsAuthenticated,
        IsImputadoOrTribunal,
        IsNotInvolvedInExpediente,
    ]

    def get(self, request: Request, pk: int) -> Response:
        DeadlineEnforcementService().close_expired_deadlines()
        expediente = (
            Expediente.objects.filter(pk=pk)
            .select_related(
                "socio",
                "socio__subcomision",
                "solicitud_t01",
                "solicitud_t01__solicitante",
            )
            .prefetch_related(*EXPEDIENTE_LIST_PREFETCH)
            .first()
        )
        if not expediente:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        self.check_object_permissions(request, expediente)
        socio = getattr(request.user, "socio", None)
        es_imputado = socio is not None and socio.pk in imputado_socio_ids(expediente)
        # El aislamiento del imputado no depende del parámetro `origen`: el serializer lo
        # aplica siempre que el lector esté imputado en la causa (Spec 011, RF-10).
        es_mis = request.query_params.get("origen") == "mis_expedientes" or es_imputado
        context = {"request": request, "es_mis_expedientes": es_mis}
        if es_mis and socio is not None:
            context["impactos_socio"] = LedgerService.impactos_por_expediente(socio)
        serializer = ExpedienteListSerializer(expediente, context=context)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request: Request, pk: int) -> Response:
        expediente = (
            Expediente.objects.filter(pk=pk)
            .select_related(
                "socio",
                "socio__subcomision",
                "solicitud_t01",
                "solicitud_t01__solicitante",
            )
            .prefetch_related(*EXPEDIENTE_LIST_PREFETCH)
            .first()
        )
        if not expediente:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not IsTribunalOrDirectiva().has_permission(request, self):
            raise PermissionDenied(
                "Solo integrantes del Tribunal o Comisión Directiva "
                "pueden actualizar la urgencia o concepto."
            )

        serializer = UpdateUrgenciaExpedienteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update_fields = ["updated_at"]
        if "urgencia" in serializer.validated_data:
            expediente.urgencia = serializer.validated_data["urgencia"]
            update_fields.append("urgencia")
        if "concepto" in serializer.validated_data:
            expediente.concepto = serializer.validated_data["concepto"]
            update_fields.append("concepto")
        expediente.save(update_fields=update_fields)

        return Response(
            ExpedienteListSerializer(expediente, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


REGLAMENTOS_VIGENTES = (
    "Estatuto AVEIT Reforma 2026",
    "Reglamento Procesal Disciplinario 2026",
    "Reglamento Interno de Disciplina",
)


class SolicitudT01CreateView(APIView):
    permission_classes = (CanCreateT01,)

    def post(self, request):
        serializer = SolicitudT01Serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        socio = getattr(request.user, "socio", None)
        if socio is None:
            raise DRFValidationError(
                {"solicitante": "El usuario autenticado no posee un perfil de socio vinculado."}
            )
        try:
            solicitud = serializer.save(solicitante=socio)
        except ValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise DRFValidationError(msg) from exc
        return Response(SolicitudT01Serializer(solicitud).data, status=status.HTTP_201_CREATED)


class SolicitudT01DetailView(APIView):
    permission_classes = (CanCreateT01,)

    def get_object(self, request, pk):
        solicitud = get_object_or_404(SolicitudT01, pk=pk)
        if solicitud.solicitante_id != request.user.socio.pk:
            raise Http404
        return solicitud

    def get(self, request, pk):
        return Response(SolicitudT01Serializer(self.get_object(request, pk)).data)

    def patch(self, request, pk):
        solicitud = self.get_object(request, pk)
        serializer = SolicitudT01Serializer(solicitud, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            solicitud_guardada = serializer.save()
        except ValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise DRFValidationError(msg) from exc
        return Response(SolicitudT01Serializer(solicitud_guardada).data)

    def delete(self, request, pk):
        solicitud = self.get_object(request, pk)
        if solicitud.estado == SolicitudT01.Estado.ISSUED:
            return Response(
                {"detail": "Una solicitud emitida no puede eliminarse."},
                status=status.HTTP_409_CONFLICT,
            )
        solicitud.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SolicitudT01EmitView(APIView):
    permission_classes = (CanCreateT01,)

    @transaction.atomic
    def post(self, request, pk):
        solicitud = get_object_or_404(SolicitudT01.objects.select_for_update(), pk=pk)
        if solicitud.solicitante_id != request.user.socio.pk:
            raise Http404
        serializer = EmitirT01Serializer(data=request.data, context={"solicitud": solicitud})
        serializer.is_valid(raise_exception=True)
        solicitud = serializer.save()
        return Response(SolicitudT01Serializer(solicitud).data)


MAX_BOARD_PREVIEW_LIMIT = 50


def _parse_board_preview_limit(raw_value: str | None) -> int | None:
    """Valida el parámetro opcional ``preview_limit`` (entero positivo hasta 50)."""
    if raw_value is None or raw_value.strip() == "":
        return None
    try:
        parsed = int(raw_value.strip())
    except (TypeError, ValueError) as exc:
        raise DRFValidationError(
            {"preview_limit": "El parámetro preview_limit debe ser un entero positivo."}
        ) from exc
    if parsed <= 0 or parsed > MAX_BOARD_PREVIEW_LIMIT:
        raise DRFValidationError(
            {
                "preview_limit": (
                    f"El parámetro preview_limit debe estar entre 1 y {MAX_BOARD_PREVIEW_LIMIT}."
                )
            }
        )
    return parsed


def _with_board_relations(queryset):
    """Adjunta las relaciones requeridas para serializar tarjetas del tablero Kanban."""
    return queryset.select_related(
        "socio",
        "socio__subcomision",
        "solicitud_t01",
        "solicitud_t01__solicitante",
    ).prefetch_related(
        Prefetch("socios", queryset=Socio.objects.select_related("subcomision")),
        "cambios_estado",
        "resoluciones",
    )


class BoardExpedientesView(APIView):
    """GET /api/v1/expedientes/board/

    Tablero de 6 columnas del TD con expedientes agrupados por estado (S2-05 CA1).
    Soporta filtros por estado, socio (legajo/nombre), rango de fechas y
    límite de previsualización por columna ``preview_limit`` (CA2).
    """

    permission_classes = [permissions.IsAuthenticated, IsTribunalOrDirectiva]

    def get(self, request: Request) -> Response:
        preview_limit = _parse_board_preview_limit(request.query_params.get("preview_limit"))
        DeadlineEnforcementService().close_expired_deadlines()

        if preview_limit is None:
            qs = _with_board_relations(Expediente.objects.all())
            filterset = ExpedienteFilter(request.query_params, queryset=qs)
            payload = build_board_payload(filterset.qs)
            return Response(payload, status=status.HTTP_200_OK)

        base_filterset = ExpedienteFilter(request.query_params, queryset=Expediente.objects.all())
        filtered_qs = base_filterset.qs

        column_totals = {state.value: 0 for state in EstadoExpedienteEnum}
        grouped_counts = (
            filtered_qs.order_by().values("estado").annotate(total=Count("id", distinct=True))
        )
        for row in grouped_counts:
            estado_key = row["estado"]
            if estado_key in column_totals:
                column_totals[estado_key] = int(row["total"])

        selected_ids: list[int] = []
        for state in EstadoExpedienteEnum:
            if column_totals[state.value] <= 0:
                continue
            top_rows = list(
                filtered_qs.filter(estado=state.value)
                .order_by("-created_at", "-id")
                .values_list("id", "created_at")[:preview_limit]
            )
            selected_ids.extend(row[0] for row in top_rows)

        if selected_ids:
            preview_qs = _with_board_relations(
                Expediente.objects.filter(pk__in=selected_ids)
            ).order_by("-created_at", "-id")
        else:
            preview_qs = Expediente.objects.none()

        payload = build_board_payload(
            preview_qs,
            preview_limit=preview_limit,
            column_totals=column_totals,
        )
        return Response(payload, status=status.HTTP_200_OK)


class TransicionarExpedienteView(APIView):
    """POST /api/v1/expedientes/<pk>/transicionar/

    Ejecuta una transición de estado autorizada (S2-05 CA3).
    Delega estrictamente en ExpedienteWorkflowService.transition().
    """

    permission_classes = [
        permissions.IsAuthenticated,
        CanTransitionExpedientes,
        IsNotInvolvedInExpediente,
    ]

    def post(self, request: Request, pk: int) -> Response:
        # Aceptar tanto to_status/justificacion como estado/motivo
        target_status = request.data.get("to_status") or request.data.get("estado")
        reason = request.data.get("justificacion") or request.data.get("motivo")

        if not target_status:
            return Response(
                {"detail": "El estado destino es obligatorio."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        actor = _actor_for_user(request.user)
        motivo = reason or f"Transición a {target_status}"

        try:
            expediente = ExpedienteWorkflowService.transition(
                expediente_id=pk,
                estado_nuevo=target_status,
                actor=actor,
                motivo=motivo,
                recalcular_plazo_vencido=True,
            )
        except Expediente.DoesNotExist:
            return Response(
                {"detail": "Expediente no encontrado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValidationError as exc:
            return Response(
                exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "detail": f"Expediente transicionado a '{expediente.get_estado_display()}'.",
                "expediente_id": expediente.id,
                "estado_nuevo": expediente.estado,
            },
            status=status.HTTP_200_OK,
        )


class MisSolicitudesT01View(APIView):
    """Consulta de expedientes y solicitudes iniciadas por la autoridad autenticada (CA1, CA4)."""

    permission_classes = (permissions.IsAuthenticated, CanCreateT01)

    def get(self, request: Request) -> Response:
        socio = getattr(request.user, "socio", None)
        if not socio:
            return Response([], status=status.HTTP_200_OK)

        queryset = (
            SolicitudT01.objects.filter(solicitante=socio)
            .select_related("expediente", "solicitante")
            .prefetch_related("adjuntos")
            .order_by("-created_at")
        )

        # Filtro por estado
        estado = request.query_params.get("estado", "").strip()
        if estado:
            if estado.upper() == "DRAFT":
                queryset = queryset.filter(estado=SolicitudT01.Estado.DRAFT)
            elif estado.upper() == "ISSUED":
                queryset = queryset.filter(estado=SolicitudT01.Estado.ISSUED)
            else:
                queryset = queryset.filter(expediente__estado=estado)

        # Búsqueda por texto (título, motivo, causal, número o socios involucrados)
        search = sanitize_search_query(request.query_params.get("search", ""))
        if search:
            queryset = queryset.filter(
                Q(titulo__icontains=search)
                | Q(motivo__icontains=search)
                | Q(causal__icontains=search)
                | Q(numero_expediente__icontains=search)
                | Q(expediente__numero__icontains=search)
                | Q(snapshots_destinatarios__icontains=search)
            )

        serializer = MisSolicitudesT01Serializer(queryset, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class CalendarioFeriadosView(APIView):
    """Lectura autenticada y alta auditada en el único calendario institucional."""

    def get_permissions(self) -> list[permissions.BasePermission]:
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), CanManageCalendar()]
        return [permissions.IsAuthenticated()]

    def get(self, request: Request) -> Response:
        query = CalendarQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        holidays = Holiday.objects.select_related("created_by__socio")
        if "year" in filters:
            holidays = holidays.filter(date__year=filters["year"])
        if "month" in filters:
            holidays = holidays.filter(date__month=filters["month"])
        order = "-date" if filters["ordering"] == "-fecha" else "date"
        return Response(HolidaySerializer(holidays.order_by(order), many=True).data)

    def post(self, request: Request) -> Response:
        serializer = HolidaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                holiday = serializer.save(created_by=request.user, created_at=timezone.now())
        except IntegrityError:
            if Holiday.objects.filter(date=serializer.validated_data["date"]).exists():
                raise DRFValidationError({"fecha": ["Ya existe un feriado para esa fecha."]})
            raise
        return Response(HolidaySerializer(holiday).data, status=status.HTTP_201_CREATED)


class CalcularPlazoView(APIView):
    """Simulación con el mismo calendario que los plazos de expedientes."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = CalcularPlazoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        start_at = serializer.validated_data["start_at"]
        business_days = serializer.validated_data["business_days"]
        holidays = dict(Holiday.objects.values_list("date", "description"))
        provider = DbHolidayProvider(holidays=set(holidays))
        deadline = compute_business_deadline(
            start_at=start_at, business_days=business_days, holiday_provider=provider
        )
        current_date = start_at.date()
        counted_days = []
        excluded_days = []
        weekday_names = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        while current_date < deadline.date():
            current_date += timedelta(days=1)
            weekday = current_date.weekday()
            if weekday >= 5:
                excluded_days.append(
                    {
                        "date": current_date.isoformat(),
                        "reason": f"{weekday_names[weekday]} (Fin de semana)",
                    }
                )
            elif provider.is_holiday(current_date):
                excluded_days.append(
                    {
                        "date": current_date.isoformat(),
                        "reason": f"Feriado: {holidays[current_date]}",
                    }
                )
            else:
                counted_days.append(
                    {
                        "day_number": len(counted_days) + 1,
                        "date": current_date.isoformat(),
                        "weekday": weekday_names[weekday],
                    }
                )
        return Response(
            {
                "start_at": start_at.isoformat(),
                "business_days": business_days,
                "deadline": deadline.isoformat(),
                "dias_habiles_computados": counted_days,
                "dias_excluidos": excluded_days,
            }
        )


__all__ = [
    "ArticuloReglamentoDetailView",
    "ArticuloReglamentoListCreateView",
    "EventoInstitucionalViewSet",
    "ExcluirInvolucradoView",
    "ExpedientesPorSocioView",
    "RegistroApercibimientoViewSet",
    "ReglamentosVigentesView",
    "ReportesExportCSVView",
    "ReportesResumenView",
    "MisConvocatoriasView",
    "SocioApercibimientosView",
    "ExpedienteVisorView",
    "filter_expedientes_by_legajo",
]
