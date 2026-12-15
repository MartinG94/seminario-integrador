"""Serializadores para el módulo de expedientes y descargos."""

import logging
from datetime import date
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from core.services.system_parameters import SystemParameterService
from expedientes.domain.causal_resolution import (
    MIN_GROUNDS_LENGTH,
    CausalDecision,
    suggested_decision,
)
from expedientes.domain.descargo_rules import (
    MAX_DESCARGO_TEXT_LENGTH,
    descargo_text_too_long_message,
)
from expedientes.domain.medical_redaction import censurar_datos_salud
from expedientes.domain.puntaje_especial import PuntajeEspecial
from expedientes.models import (
    AdjuntoSolicitudT01,
    ConceptoExpedienteEnum,
    DecisionCausalDescargo,
    DecisionCausalEnum,
    DescargoExpediente,
    DescargoVersion,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    EvidenciaDescargo,
    Expediente,
    Holiday,
    Resolucion,
    SolicitudT01,
    TipoDescargoEnum,
    UrgenciaExpedienteEnum,
    ValoracionT03,
    ValoracionT03Antecedente,
    detectar_medida_expediente,
)
from expedientes.serializers.evento_serializers import (
    AsistenciaEventoBulkUpdateSerializer,
    AsistenciaEventoSerializer,
    AsistenciaItemInputSerializer,
    EventoInstitucionalCreateSerializer,
    EventoInstitucionalSerializer,
    RegistroApercibimientoSerializer,
    ReportarAsistenciaSerializer,
)
from expedientes.serializers.reglamento_serializers import ArticuloReglamentoSerializer
from expedientes.serializers.visor_serializers import ExpedienteVisorSerializer
from expedientes.services.causal_resolution_service import current_evidence_for
from expedientes.services.ledger_service import ImpactoAplicado
from expedientes.services.publication_service import firmantes_publicos
from expedientes.services.t03_valuation_service import imputado_socio_ids
from padron.factory import get_padron_repository
from socios.models import Role, Socio, Subcomision

logger = logging.getLogger(__name__)


class AdjuntoSolicitudT01Serializer(serializers.ModelSerializer):
    """Metadatos de un archivo adjunto opcional de Solicitud T01."""

    class Meta:
        model = AdjuntoSolicitudT01
        fields = [
            "id",
            "solicitud",
            "nombre_original",
            "content_type",
            "size_bytes",
            "sha256_hash",
            "uploaded_by",
            "created_at",
        ]
        read_only_fields = fields


def _normalize_expedientes_referenciados(
    value: Any,
    *,
    solo_publicados: bool = False,
    exclude_expediente_id: int | None = None,
) -> list[int]:
    """Valida y normaliza una lista de IDs o números de expedientes emitidos."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise serializers.ValidationError("Debe ser una lista de identificadores de expedientes.")

    resolved_ids: list[int] = []
    vistos: set[int] = set()
    pending_ids: list[int] = []

    for raw in value:
        if isinstance(raw, bool):
            raise serializers.ValidationError(
                "Cada expediente referenciado debe ser un identificador o número válido."
            )
        if isinstance(raw, int):
            if raw <= 0:
                raise serializers.ValidationError(
                    "Cada expediente referenciado debe ser un entero positivo."
                )
            exp_id = raw
            pending_ids.append(exp_id)
        elif isinstance(raw, str):
            texto = raw.strip()
            if not texto:
                raise serializers.ValidationError(
                    "Cada expediente referenciado debe ser un identificador o número válido."
                )
            if texto.isdigit():
                exp_id = int(texto)
                if exp_id <= 0:
                    raise serializers.ValidationError(
                        "Cada expediente referenciado debe ser un entero positivo."
                    )
                pending_ids.append(exp_id)
            else:
                candidatos = {texto}
                upper = texto.upper()
                if upper.startswith("EXP-"):
                    sin_prefijo = upper[4:]
                    candidatos.add(sin_prefijo)
                    if "/" in sin_prefijo:
                        num_part, year_part = sin_prefijo.split("/", 1)
                        if num_part.isdigit():
                            candidatos.add(f"{int(num_part)}/{year_part}")
                qs_match = Expediente.objects.filter(
                    numero__in=candidatos,
                    estado=EstadoExpedienteEnum.EMITIDO,
                )
                if solo_publicados:
                    qs_match = qs_match.filter(resoluciones__estado=EstadoResolucionEnum.ISSUED)
                match = qs_match.values_list("id", flat=True).first()
                if match is None:
                    msg = (
                        f"El expediente '{texto}' no existe o no cuenta con una resolución "
                        "oficial publicada."
                        if solo_publicados
                        else f"El expediente '{texto}' no existe o no está en estado emitido."
                    )
                    raise serializers.ValidationError(msg)
                exp_id = match
        else:
            raise serializers.ValidationError(
                "Cada expediente referenciado debe ser un identificador o número válido."
            )

        if exclude_expediente_id is not None and exp_id == exclude_expediente_id:
            raise serializers.ValidationError(
                "No podés vincular el mismo expediente como antecedente."
            )
        if exp_id in vistos:
            raise serializers.ValidationError(f"El expediente {exp_id} está duplicado en la lista.")
        vistos.add(exp_id)
        resolved_ids.append(exp_id)

    if pending_ids:
        qs_emitidos = Expediente.objects.filter(
            pk__in=pending_ids, estado=EstadoExpedienteEnum.EMITIDO
        )
        if solo_publicados:
            qs_emitidos = qs_emitidos.filter(resoluciones__estado=EstadoResolucionEnum.ISSUED)
        emitidos_ids = set(qs_emitidos.values_list("id", flat=True))
        faltantes = set(pending_ids) - emitidos_ids
        if faltantes:
            msg = (
                "Los siguientes expedientes no existen o no cuentan con una resolución oficial "
                f"publicada: {sorted(faltantes)}."
                if solo_publicados
                else "Los siguientes expedientes no existen o no están en estado emitido: "
                f"{sorted(faltantes)}."
            )
            raise serializers.ValidationError(msg)

    return resolved_ids


def _build_antecedentes_detalle_para_lector(
    refs: list[int] | None,
    *,
    is_authority: bool,
    context: dict[str, Any],
) -> list[dict]:
    """Devuelve ficha completa para autoridades y ficha sanitizada (CONF-02) para socios."""
    if not refs:
        return []
    if is_authority:
        from expedientes.services.t03_valuation_service import (
            build_expedientes_referenciados_detalle,
        )

        return build_expedientes_referenciados_detalle(
            refs,
            preloaded_map=context.get("_preloaded_refs_map"),
        )
    from expedientes.services.publication_service import build_antecedentes_publicos_detalle

    return build_antecedentes_publicos_detalle(
        refs,
        preloaded_map=context.get("_preloaded_public_refs_map"),
    )


class EvidenciaMetadataSerializer(serializers.ModelSerializer):
    """Metadatos de un comprobante probatorio (sin contenido binario)."""

    socio_id = serializers.IntegerField(read_only=True)
    socio_nombre = serializers.SerializerMethodField()

    class Meta:
        model = EvidenciaDescargo
        fields = [
            "id",
            "socio_id",
            "socio_nombre",
            "nombre_original",
            "extension",
            "mime_type",
            "tamanio_bytes",
            "sha256_hash",
            "es_vigente",
            "created_at",
        ]
        read_only_fields = fields

    def get_socio_nombre(self, obj: EvidenciaDescargo) -> str:
        if obj.socio:
            return f"{obj.socio.first_name} {obj.socio.last_name}".strip()
        return ""


def _formatear_socio_creador(socio: Socio | None) -> str:
    if not socio:
        return ""
    last = (socio.last_name or "").strip()
    first = (socio.first_name or "").strip()
    legajo = (str(socio.legajo) if socio.legajo else "").strip()
    nombre_completo = f"{last}, {first}".strip().strip(",")
    if not nombre_completo:
        nombre_completo = str(socio)
    return f"{nombre_completo} ({legajo})" if legajo else nombre_completo


def _obtener_creador_expediente(obj: Expediente, context: dict | None = None) -> str:
    # 1. Si existe una solicitud T01, utilizar solicitud_t01.solicitante
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and solicitud.solicitante:
            return _formatear_socio_creador(solicitud.solicitante)
    except Exception:
        pass

    # 2. Si la causa se origina en inasistencia/evento/reunión (fallback con atributos dinámicos)
    reunion_autoridad = (
        getattr(obj, "creador_reunion", None)
        or getattr(obj, "autoridad_evento", None)
        or getattr(obj, "creador_evento", None)
    )
    if isinstance(reunion_autoridad, Socio):
        return _formatear_socio_creador(reunion_autoridad)

    # 3. En los demás casos, utilizar el actor del registro inicial de cambios_estado
    cambios = list(obj.cambios_estado.all()) if hasattr(obj, "cambios_estado") else []
    if cambios:
        primer_cambio = sorted(cambios, key=lambda c: (c.fecha_hora, c.id))[0]
        actor = (primer_cambio.actor or "").strip()
        if actor:
            actor_limpio = actor
            for prefix in ("SOLICITANTE_", "TD_", "CD_"):
                if actor_limpio.startswith(prefix):
                    actor_limpio = actor_limpio[len(prefix) :]
            # Optimización N+1: si el socio del expediente coincide con el actor
            if obj.socio and str(obj.socio.legajo) == actor_limpio:
                return _formatear_socio_creador(obj.socio)
            # Chequear en los socios precargados de la causa
            if hasattr(obj, "socios"):
                for s in obj.socios.all():
                    if str(s.legajo) == actor_limpio:
                        return _formatear_socio_creador(s)
            # Chequear o guardar en cache de context
            cache = None
            if context is not None:
                cache = context.setdefault("_socio_actor_cache", {})
                if actor_limpio in cache:
                    socio_cached = cache[actor_limpio]
                    return _formatear_socio_creador(socio_cached) if socio_cached else actor

            try:
                socio_actor = Socio.objects.filter(legajo=actor_limpio).first()
                if cache is not None:
                    cache[actor_limpio] = socio_actor
                if socio_actor:
                    return _formatear_socio_creador(socio_actor)
            except Exception:
                pass
            return actor

    return ""


def _obtener_razon_expediente(obj: Expediente) -> str:
    razon_directa = getattr(obj, "razon", None)
    if razon_directa and str(razon_directa).strip():
        return str(razon_directa).strip()
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud:
            for attr in ("razon", "anexo_relato", "motivo"):
                val = getattr(solicitud, attr, None)
                if val and str(val).strip():
                    return str(val).strip()
    except Exception:
        pass
    return (obj.motivo or "").strip()


def _obtener_anexo_campo(obj: Expediente, campo: str) -> str | None:
    """Devuelve el valor de un campo de la Hoja de Anexo desde la Solicitud T01 vinculada."""
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
    except Exception:
        solicitud = None
    if not solicitud:
        return None if campo == "anexo_fecha" else ""
    if campo == "anexo_fecha":
        fecha = getattr(solicitud, "anexo_fecha", None)
        return fecha.isoformat() if fecha else None
    return getattr(solicitud, campo, "") or ""


class AnexoExpedienteFieldsMixin(serializers.Serializer):
    """Campos de la Hoja de Anexo (T01) compartidos por listado y tablero."""

    anexo_fecha = serializers.SerializerMethodField()
    anexo_lugar = serializers.SerializerMethodField()
    anexo_relato = serializers.SerializerMethodField()
    anexo_testigos = serializers.SerializerMethodField()

    def get_anexo_fecha(self, obj: Expediente) -> str | None:
        return _obtener_anexo_campo(obj, "anexo_fecha")

    def get_anexo_lugar(self, obj: Expediente) -> str:
        return _obtener_anexo_campo(obj, "anexo_lugar") or ""

    def get_anexo_relato(self, obj: Expediente) -> str:
        return _obtener_anexo_campo(obj, "anexo_relato") or ""

    def get_anexo_testigos(self, obj: Expediente) -> str:
        return _obtener_anexo_campo(obj, "anexo_testigos") or ""


def _cargar_mapa_grupos_legado() -> dict[str, str]:
    """Obtiene en una única consulta el número de grupo (idGrupo) desde socio_estadoHistorial."""
    from django.db import connection

    mapa: dict[str, str] = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT eh.nroSocio, se.nroLegajo, eh.idGrupo
                FROM socio_estadoHistorial eh
                LEFT JOIN socio_estudio se ON se.nroSocio = eh.nroSocio
                ORDER BY eh.fechaHora ASC, eh.idEstadoHistorial ASC
                """
            )
            for nro_socio, nro_legajo, id_grupo in cursor.fetchall():
                if id_grupo is not None:
                    grupo_str = str(id_grupo)
                    if nro_socio is not None:
                        mapa[str(nro_socio)] = grupo_str
                    if nro_legajo is not None:
                        mapa[str(nro_legajo)] = grupo_str
    except Exception:
        pass
    return mapa


def _serializar_socio_involucrado(
    socio: Socio, context: dict | None = None
) -> dict[str, int | str]:
    legajo = str(socio.legajo or "").strip()
    grupo = ""
    if context is not None:
        if "_socio_grupo_cache" not in context:
            context["_socio_grupo_cache"] = _cargar_mapa_grupos_legado()
        grupo = context["_socio_grupo_cache"].get(legajo, "")
    if not grupo and getattr(socio, "social_year", 0) and int(socio.social_year) > 0:
        # Cálculo dinámico anual: en el año Y, el 1° año social corresponde al grupo (Y - 1963)
        current_year = timezone.localdate().year
        grupo = str((current_year - 1962) - int(socio.social_year))

    if not getattr(socio, "is_enabled", True):
        estado = "Inactivo"
    else:
        estado = (
            socio.get_category_display() if hasattr(socio, "get_category_display") else "Activo"
        )

    return {
        "id": socio.id,
        "numero_socio": socio.numero_socio,
        "legajo": legajo,
        "nombre": f"{socio.first_name} {socio.last_name}".strip(),
        "first_name": socio.first_name,
        "last_name": socio.last_name,
        "grupo": grupo,
        "estado": estado,
    }


def _obtener_titulo_expediente(obj: Expediente) -> str:
    titulo_directo = getattr(obj, "titulo", None)
    if titulo_directo and str(titulo_directo).strip():
        return str(titulo_directo).strip()

    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and getattr(solicitud, "titulo", None) and solicitud.titulo.strip():
            return solicitud.titulo.strip()
    except Exception:
        pass

    titulo_evento = getattr(obj, "titulo_evento", None) or getattr(obj, "titulo_hecho", None)
    if titulo_evento and str(titulo_evento).strip():
        return str(titulo_evento).strip()

    return obj.motivo or ""


def _obtener_reglamento_asociado(obj: Expediente) -> str:
    try:
        res = _obtener_resolucion_reciente(obj)
        if res and getattr(res, "reglamentos_respaldantes", None):
            regs = res.reglamentos_respaldantes
            if isinstance(regs, list) and len(regs) > 0:
                return str(regs[0])
    except Exception:
        pass
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and solicitud.causal:
            return solicitud.causal
        if solicitud and solicitud.reglamentos_respaldantes:
            return solicitud.reglamentos_respaldantes[0]
    except Exception:
        pass
    return "Reglamento Procesal Disciplinario 2026"


def _obtener_reglamentos_respaldantes(obj: Expediente) -> list[str]:
    try:
        res = _obtener_resolucion_reciente(obj)
        if res and getattr(res, "reglamentos_respaldantes", None):
            regs = res.reglamentos_respaldantes
            if isinstance(regs, list) and len(regs) > 0:
                return [str(r) for r in regs if str(r).strip()]
    except Exception:
        pass
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud:
            if (
                solicitud.reglamentos_respaldantes
                and isinstance(solicitud.reglamentos_respaldantes, list)
                and len(solicitud.reglamentos_respaldantes) > 0
            ):
                return [str(r) for r in solicitud.reglamentos_respaldantes if str(r).strip()]
            if solicitud.causal and str(solicitud.causal).strip():
                return [str(solicitud.causal).strip()]
    except Exception:
        pass
    return [_obtener_reglamento_asociado(obj)]


class ExpedienteResumenSerializer(serializers.ModelSerializer):
    """Serializador acotado para consulta pública/autenticada de expedientes por socio."""

    titulo = serializers.SerializerMethodField()
    socio_numero_socio = serializers.IntegerField(
        source="socio.numero_socio", allow_null=True, read_only=True
    )
    urgencia_display = serializers.CharField(source="get_urgencia_display", read_only=True)

    class Meta:
        model = Expediente
        fields = [
            "id",
            "numero",
            "titulo",
            "socio_numero_socio",
            "motivo",
            "puntos",
            "estado",
            "urgencia",
            "urgencia_display",
            "created_at",
        ]

    def get_titulo(self, obj: Expediente) -> str:
        return _obtener_titulo_expediente(obj)


def _obtener_resolucion_reciente(obj: Expediente):
    if not hasattr(obj, "_resolucion_cache"):
        if hasattr(obj, "resoluciones"):
            resoluciones = list(obj.resoluciones.all())
            obj._resolucion_cache = (
                sorted(resoluciones, key=lambda r: (r.version, r.id), reverse=True)[0]
                if resoluciones
                else None
            )
        else:
            obj._resolucion_cache = None
    return obj._resolucion_cache


def _obtener_puntaje_solicitado(obj: Expediente) -> str | None:
    """Devuelve el código de puntaje especial vigente sin disparar consultas adicionales."""
    medida = detectar_medida_expediente(obj)
    if medida:
        return medida
    try:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and solicitud.puntaje_especial:
            return solicitud.puntaje_especial
    except ObjectDoesNotExist:
        return None
    except Exception:
        pass
    return None


def _es_felicitacion(obj: Expediente) -> bool:
    """Indica si el expediente corresponde a Felicitación (0.25, T01, 0.00 o histórico 0.33)."""
    return detectar_medida_expediente(obj) == PuntajeEspecial.FELICITACION.value


def _es_llamado(obj: Expediente) -> bool:
    """Indica si el expediente corresponde a Llamado (-0.25, T01, 0.00 o histórico -0.33)."""
    return detectar_medida_expediente(obj) == PuntajeEspecial.LLAMADO_ATENCION.value


class ExpedienteListListSerializer(serializers.ListSerializer):
    """Precarga en un único batch los expedientes referenciados de toda la página."""

    def to_representation(self, data):
        iterable = data.all() if hasattr(data, "all") else data
        items = list(iterable)
        all_ref_ids: list[int] = []
        for obj in items:
            solicitud = getattr(obj, "solicitud_t01", None)
            if solicitud and getattr(solicitud, "expedientes_referenciados", None):
                all_ref_ids.extend(solicitud.expedientes_referenciados)
            for d in obj.descargos.all():
                if getattr(d, "expedientes_referenciados", None):
                    all_ref_ids.extend(d.expedientes_referenciados)
        extra_ctx: dict[str, Any] = {
            "_preloaded_clasificaciones_map": SystemParameterService.get_clasificaciones_map(
                only_active=False
            ),
        }
        if all_ref_ids:
            if self.child._ve_como_autoridad():
                from expedientes.services.t03_valuation_service import (
                    preload_expedientes_referenciados_map,
                )

                extra_ctx["_preloaded_refs_map"] = preload_expedientes_referenciados_map(
                    all_ref_ids
                )
            else:
                from expedientes.services.publication_service import (
                    preload_antecedentes_publicos_map,
                )

                extra_ctx["_preloaded_public_refs_map"] = preload_antecedentes_publicos_map(
                    all_ref_ids
                )
        merged_ctx = {
            **self.context,
            **extra_ctx,
        }
        self._context = merged_ctx
        self.child._context = merged_ctx
        return super().to_representation(items)


class ExpedienteListSerializer(AnexoExpedienteFieldsMixin, serializers.ModelSerializer):
    """Serializador para listado y detalle de expedientes."""

    socio_nombre = serializers.SerializerMethodField()
    socio_numero_socio = serializers.IntegerField(
        source="socio.numero_socio", allow_null=True, read_only=True
    )
    socio_legajo = serializers.CharField(source="socio.legajo", read_only=True)
    subcomision = serializers.CharField(source="socio.subcomision.name", default="", read_only=True)
    urgencia_display = serializers.CharField(source="get_urgencia_display", read_only=True)
    clasificacion_display = serializers.SerializerMethodField()
    concepto_display = serializers.CharField(source="get_concepto_display", read_only=True)
    reglamento_asociado = serializers.SerializerMethodField()
    reglamentos_respaldantes = serializers.SerializerMethodField()
    puntaje_solicitado = serializers.SerializerMethodField()
    descargo_presentado = serializers.SerializerMethodField()
    descargo_tipo = serializers.SerializerMethodField()
    descargo_causal = serializers.SerializerMethodField()
    descargo_archivo = serializers.SerializerMethodField()
    descargo_texto = serializers.SerializerMethodField()
    descargo_presentado_at = serializers.SerializerMethodField()
    descargo_expedientes_referenciados = serializers.SerializerMethodField()
    descargo_expedientes_referenciados_detalle = serializers.SerializerMethodField()
    esta_en_plazo = serializers.SerializerMethodField()
    horas_restantes = serializers.SerializerMethodField()
    socios = serializers.SerializerMethodField()
    cantidad_socios = serializers.SerializerMethodField()
    creador = serializers.SerializerMethodField()
    solicitante = serializers.SerializerMethodField()
    razon = serializers.SerializerMethodField()
    titulo = serializers.SerializerMethodField()
    historial = serializers.SerializerMethodField()
    evidencias = serializers.SerializerMethodField()
    descargos = serializers.SerializerMethodField()
    es_t01 = serializers.SerializerMethodField()
    es_felicitacion = serializers.SerializerMethodField()
    es_llamado = serializers.SerializerMethodField()
    justificacion_aprobada = serializers.SerializerMethodField()
    resolucion_estado = serializers.SerializerMethodField()
    firmantes_td = serializers.SerializerMethodField()
    vistos = serializers.SerializerMethodField()
    considerandos = serializers.SerializerMethodField()
    articulos_resolutivos = serializers.SerializerMethodField()
    contenido_hash = serializers.SerializerMethodField()
    issued_at = serializers.SerializerMethodField()
    expedientes_referenciados = serializers.SerializerMethodField()
    expedientes_referenciados_detalle = serializers.SerializerMethodField()
    puntos_aplicados = serializers.SerializerMethodField()
    medida_aplicada = serializers.SerializerMethodField()

    class Meta:
        model = Expediente
        list_serializer_class = ExpedienteListListSerializer
        fields = [
            "id",
            "numero",
            "titulo",
            "motivo",
            "razon",
            "anexo_fecha",
            "anexo_lugar",
            "anexo_relato",
            "anexo_testigos",
            "reglamento_asociado",
            "reglamentos_respaldantes",
            "expedientes_referenciados",
            "expedientes_referenciados_detalle",
            "puntos",
            "es_felicitacion",
            "es_llamado",
            "justificacion_aprobada",
            "estado",
            "urgencia",
            "urgencia_display",
            "clasificacion",
            "clasificacion_display",
            "concepto",
            "concepto_display",
            "socio_nombre",
            "socio_numero_socio",
            "socio_legajo",
            "creador",
            "solicitante",
            "socios",
            "cantidad_socios",
            "puntaje_solicitado",
            "subcomision",
            "plazo_inicio_at",
            "plazo_limite_at",
            "descargo_presentado",
            "descargo_tipo",
            "descargo_causal",
            "descargo_archivo",
            "descargo_texto",
            "descargo_presentado_at",
            "descargo_expedientes_referenciados",
            "descargo_expedientes_referenciados_detalle",
            "esta_en_plazo",
            "horas_restantes",
            "created_at",
            "historial",
            "evidencias",
            "descargos",
            "es_t01",
            "resolucion_estado",
            "firmantes_td",
            "vistos",
            "considerandos",
            "articulos_resolutivos",
            "contenido_hash",
            "issued_at",
            "puntos_aplicados",
            "medida_aplicada",
        ]

    def _lector(self) -> Socio | None:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return None
        return getattr(user, "socio", None)

    def _ve_como_autoridad(self, obj: Expediente | None = None) -> bool:
        """TD/CD/Admin o staff sobre causas ajenas (RF-10).

        En Mis Expedientes, y en cualquier causa donde el lector esté imputado, rige la vista
        del imputado: el rol institucional no habilita ver lo de los coimputados ni lo reservado,
        con o sin el parámetro `?origen=mis_expedientes`.
        """
        if self.context.get("es_mis_expedientes"):
            return False
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        socio = getattr(user, "socio", None)
        if obj is not None and socio is not None and socio.pk in imputado_socio_ids(obj):
            return False
        role = getattr(socio, "role", "")
        return bool(
            (socio and socio.is_enabled and role in (Role.TD, Role.CD, Role.ADMIN)) or user.is_staff
        )

    def _resolucion_visible(self, obj: Expediente) -> Resolucion | None:
        """Resolución que puede ver el lector: los imputados solo la emitida (RF-11)."""
        res = _obtener_resolucion_reciente(obj)
        if res is None or self._ve_como_autoridad(obj):
            return res
        return res if res.estado == EstadoResolucionEnum.ISSUED else None

    def _resolucion_emitida_visible(self, obj: Expediente) -> bool:
        res = self._resolucion_visible(obj)
        return res is not None and res.estado == EstadoResolucionEnum.ISSUED

    def _impacto_propio(self, obj: Expediente) -> ImpactoAplicado | None:
        impactos = self.context.get("impactos_socio")
        return impactos.get(obj.pk) if impactos else None

    def get_puntos_aplicados(self, obj: Expediente) -> str | None:
        impacto = self._impacto_propio(obj)
        return f"{impacto.puntos:.2f}" if impacto else None

    def get_medida_aplicada(self, obj: Expediente) -> str | None:
        impacto = self._impacto_propio(obj)
        return impacto.medida if impacto else None

    def get_es_felicitacion(self, obj: Expediente) -> bool:
        return _es_felicitacion(obj)

    def get_es_llamado(self, obj: Expediente) -> bool:
        return _es_llamado(obj)

    def get_justificacion_aprobada(self, obj: Expediente) -> bool:
        descargos = [d for d in obj.descargos.all() if d.es_vigente]
        if not self._ve_como_autoridad(obj):
            # El imputado sólo conoce el resultado de SU descargo y recién con la emisión.
            lector = self._lector()
            if lector is None or not self._resolucion_emitida_visible(obj):
                return False
            descargos = [d for d in descargos if d.socio_id == lector.pk]
            for d in descargos:
                ultima = max(d.decisiones_causal.all(), key=lambda x: x.version, default=None)
                if ultima is not None and ultima.decision == DecisionCausalEnum.ACCEPTED:
                    return True
            return False
        for d in descargos:
            for dec in d.decisiones_causal.all():
                if dec.decision == DecisionCausalEnum.ACCEPTED:
                    return True
        if (
            obj.descargo_presentado
            and obj.estado == EstadoExpedienteEnum.EMITIDO
            and obj.puntos < 0
        ):
            return True
        return False

    def get_socio_nombre(self, obj: Expediente) -> str:
        return f"{obj.socio.first_name} {obj.socio.last_name}"

    def get_clasificacion_display(self, obj: Expediente) -> str:
        clasif_map = self.context.get("_preloaded_clasificaciones_map")
        if clasif_map is None:
            clasif_map = SystemParameterService.get_clasificaciones_map(only_active=False)
        codigo = obj.clasificacion or "GENERAL"
        return clasif_map.get(codigo, obj.clasificacion or "General")

    def get_cantidad_socios(self, obj: Expediente) -> int:
        socios = list(obj.socios.all())
        count = len(socios)
        return count if count > 0 else 1

    def get_creador(self, obj: Expediente) -> str:
        return _obtener_creador_expediente(obj, context=self.context)

    def get_solicitante(self, obj: Expediente) -> str:
        return _obtener_creador_expediente(obj, context=self.context)

    def get_razon(self, obj: Expediente) -> str:
        return _obtener_razon_expediente(obj)

    def get_titulo(self, obj: Expediente) -> str:
        titulo = _obtener_titulo_expediente(obj)
        return titulo if self._ve_como_autoridad(obj) else censurar_datos_salud(titulo)

    def get_reglamento_asociado(self, obj: Expediente) -> str:
        return _obtener_reglamento_asociado(obj)

    def get_reglamentos_respaldantes(self, obj: Expediente) -> list[str]:
        return _obtener_reglamentos_respaldantes(obj)

    def get_puntaje_solicitado(self, obj: Expediente) -> str | None:
        return _obtener_puntaje_solicitado(obj)

    def _descargo_for_requester(self, obj: Expediente) -> DescargoExpediente | None:
        descargos = [d for d in obj.descargos.all() if d.es_vigente]
        if not descargos:
            return None
        request = self.context.get("request")
        if not request:
            return descargos[0]
        user = getattr(request, "user", None)
        socio = getattr(user, "socio", None) if user else None

        # En la vista de Mis Expedientes, o si el socio es uno de los imputados en la causa:
        if self.context.get("es_mis_expedientes") or (
            socio and (obj.socio_id == socio.pk or any(s.pk == socio.pk for s in obj.socios.all()))
        ):
            if socio is None:
                return None
            return next((d for d in descargos if d.socio_id == socio.pk), None)

        role = getattr(socio, "role", "")
        # Si es TD/CD/Admin o staff y no es imputado personal en la causa,
        # puede consultar los descargos.
        if (socio and socio.is_enabled and role in (Role.TD, Role.CD, Role.ADMIN)) or (
            user and user.is_staff
        ):
            return next(
                (d for d in descargos if d.socio_id == obj.socio_id),
                descargos[0],
            )
        if socio is None:
            return None
        return next((d for d in descargos if d.socio_id == socio.pk), None)

    def get_descargo_presentado(self, obj: Expediente) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        socio = getattr(user, "socio", None) if user else None

        # En la vista de Mis Expedientes, o si el socio es uno de los imputados en la causa:
        if self.context.get("es_mis_expedientes") or (
            socio and (obj.socio_id == socio.pk or any(s.pk == socio.pk for s in obj.socios.all()))
        ):
            if socio is None:
                return False
            vigente = next(
                (d for d in obj.descargos.all() if d.es_vigente and d.socio_id == socio.pk),
                None,
            )
            if vigente:
                return True
            return bool(obj.descargo_presentado and obj.socio_id == socio.pk)

        role = getattr(socio, "role", "")
        if (socio and socio.is_enabled and role in (Role.TD, Role.CD, Role.ADMIN)) or (
            user and user.is_staff
        ):
            vigentes = [d for d in obj.descargos.all() if d.es_vigente]
            return bool(vigentes or obj.descargo_presentado)
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return True
        return bool(obj.descargo_presentado and obj.socio_id == getattr(socio, "id", None))

    def get_descargo_tipo(self, obj: Expediente) -> str | None:
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return descargo.tipo
        return obj.descargo_tipo if self._is_primary_socio(obj) else None

    def get_descargo_causal(self, obj: Expediente) -> str | None:
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return descargo.causal
        return obj.descargo_causal if self._is_primary_socio(obj) else None

    def get_descargo_archivo(self, obj: Expediente) -> str | None:
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return descargo.archivo
        return obj.descargo_archivo if self._is_primary_socio(obj) else None

    def get_descargo_texto(self, obj: Expediente) -> str | None:
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return descargo.texto
        return obj.descargo_texto if self._is_primary_socio(obj) else None

    def get_descargo_presentado_at(self, obj: Expediente):
        descargo = self._descargo_for_requester(obj)
        if descargo:
            return descargo.presentado_at
        return obj.descargo_presentado_at if self._is_primary_socio(obj) else None

    def get_descargo_expedientes_referenciados(self, obj: Expediente) -> list[int]:
        descargo = self._descargo_for_requester(obj)
        if descargo and getattr(descargo, "expedientes_referenciados", None):
            return list(descargo.expedientes_referenciados)
        return []

    def get_descargo_expedientes_referenciados_detalle(self, obj: Expediente) -> list[dict]:
        descargo = self._descargo_for_requester(obj)
        if not descargo or not getattr(descargo, "expedientes_referenciados", None):
            return []
        return _build_antecedentes_detalle_para_lector(
            descargo.expedientes_referenciados,
            is_authority=self._ve_como_autoridad(obj),
            context=self.context,
        )

    def _is_primary_socio(self, obj: Expediente) -> bool:
        request = self.context.get("request")
        socio = getattr(request.user, "socio", None) if request else None
        return bool(socio and obj.socio_id == socio.pk)

    def get_esta_en_plazo(self, obj: Expediente) -> bool:
        return obj.esta_en_plazo()

    def get_horas_restantes(self, obj: Expediente) -> int:
        if not obj.plazo_limite_at or obj.estado != "justificando":
            return 0
        from django.utils import timezone

        diff = obj.plazo_limite_at - timezone.now()
        horas = int(diff.total_seconds() // 3600)
        return max(0, horas)

    def get_socios(self, obj: Expediente) -> list[dict[str, Any]]:
        socios = list(obj.socios.all())
        if not socios and obj.socio:
            socios = [obj.socio]
        excluidos_map = {
            d.socio_id: d for d in obj.descargos.all() if getattr(d, "esta_excluido", False)
        }
        res = []
        for socio in socios:
            s_data = _serializar_socio_involucrado(socio, self.context)
            d_excl = excluidos_map.get(socio.id)
            s_data["esta_excluido"] = bool(d_excl)
            s_data["motivo_exclusion"] = d_excl.motivo_exclusion if d_excl else ""
            s_data["excluido_at"] = (
                d_excl.excluido_at.isoformat() if d_excl and d_excl.excluido_at else None
            )
            res.append(s_data)
        return res

    def get_evidencias(self, obj: Expediente) -> list[dict]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return []
        socio = getattr(user, "socio", None)
        # Usar .all() precargado por prefetch_related para no disparar
        # queries adicionales por cada expediente
        todas = obj.evidencias.all()
        if self._ve_como_autoridad(obj):
            vigentes = [ev for ev in todas if ev.es_vigente]
        elif socio and socio.is_enabled:
            vigentes = [ev for ev in todas if ev.es_vigente and ev.socio_id == socio.pk]
        else:
            return []
        return EvidenciaMetadataSerializer(vigentes, many=True).data

    def get_historial(self, obj: Expediente) -> list[dict[str, str]]:
        changes = sorted(obj.cambios_estado.all(), key=lambda c: (c.fecha_hora, c.id))
        return [
            {
                "estado_anterior": change.estado_anterior,
                "estado_nuevo": change.estado_nuevo,
                "actor": change.actor,
                "fecha_hora": change.fecha_hora.isoformat(),
                "motivo": change.motivo,
            }
            for change in changes
        ]

    def get_es_t01(self, obj: Expediente) -> bool:
        """En los expedientes de T01 se apela en lugar de presentar T02/T03 (PB-02)."""
        try:
            return obj.solicitud_t01 is not None
        except SolicitudT01.DoesNotExist:
            return False

    def get_descargos(self, obj: Expediente) -> list[dict]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return []
        socio = getattr(user, "socio", None)
        is_authority = self._ve_como_autoridad(obj)
        # Antes de la emisión, la valoración del TD es reservada también para el imputado.
        valoracion_visible = is_authority or self._resolucion_emitida_visible(obj)

        descargos_list = [
            d for d in obj.descargos.all() if d.es_vigente or getattr(d, "esta_excluido", False)
        ]
        if not is_authority and socio:
            descargos_list = [d for d in descargos_list if d.socio_id == socio.pk]
        elif not is_authority:
            return []

        # Mismo criterio que el servicio de decisión, sobre las evidencias ya prefetcheadas.
        evidencias = list(obj.evidencias.all())
        es_imputado = bool(socio) and socio.pk in imputado_socio_ids(obj)

        all_refs = [
            ref
            for d_item in descargos_list
            for ref in (getattr(d_item, "expedientes_referenciados", None) or [])
        ]
        if is_authority:
            preloaded_map = self.context.get("_preloaded_refs_map")
            if preloaded_map is None:
                from expedientes.services.t03_valuation_service import (
                    preload_expedientes_referenciados_map,
                )

                preloaded_map = preload_expedientes_referenciados_map(all_refs)
            descargos_ctx = {**self.context, "_preloaded_refs_map": preloaded_map}
        else:
            preloaded_public_map = self.context.get("_preloaded_public_refs_map")
            if preloaded_public_map is None:
                from expedientes.services.publication_service import (
                    preload_antecedentes_publicos_map,
                )

                preloaded_public_map = preload_antecedentes_publicos_map(all_refs)
            descargos_ctx = {**self.context, "_preloaded_public_refs_map": preloaded_public_map}

        result = []
        for d in descargos_list:
            evs = current_evidence_for(d, evidencias)
            decisiones_qs = sorted(d.decisiones_causal.all(), key=lambda x: x.version, reverse=True)
            valoraciones_qs = (
                list(d.valoraciones_t03.all()) if hasattr(d, "valoraciones_t03") else []
            )
            leido = bool(decisiones_qs) or bool(valoraciones_qs)
            puntaje_ratificado = None
            raw_ratificado = getattr(d, "puntaje_ratificado", None)
            if getattr(d, "esta_excluido", False):
                puntaje_ratificado = 0.0
            elif raw_ratificado is not None and str(raw_ratificado).strip() != "":
                val_str = str(raw_ratificado).strip()
                if val_str in ("LLAMADO_ATENCION", "FELICITACION"):
                    puntaje_ratificado = val_str
                else:
                    try:
                        puntaje_ratificado = float(val_str)
                    except (ValueError, TypeError):
                        puntaje_ratificado = val_str
            elif decisiones_qs:
                primera = decisiones_qs[0]
                snapshot = primera.descargo_snapshot or {}
                if "puntaje_final" in snapshot and snapshot["puntaje_final"] is not None:
                    puntaje_ratificado = snapshot["puntaje_final"]
                elif primera.decision == DecisionCausalEnum.ACCEPTED:
                    puntaje_ratificado = 0
                elif primera.decision == DecisionCausalEnum.REJECTED:
                    puntaje_ratificado = float(obj.puntos) if obj.puntos is not None else 0.0
            elif valoraciones_qs:
                primera_v = valoraciones_qs[0]
                if primera_v.puntaje_final is not None:
                    try:
                        puntaje_ratificado = float(primera_v.puntaje_final)
                    except (ValueError, TypeError):
                        puntaje_ratificado = primera_v.puntaje_final
                elif primera_v.resultado == "ACCEPTED":
                    puntaje_ratificado = 0
                elif primera_v.resultado == "REJECTED":
                    puntaje_ratificado = float(obj.puntos) if obj.puntos is not None else 0.0

            refs = list(getattr(d, "expedientes_referenciados", None) or [])
            item = {
                "id": d.id,
                "socio_id": d.socio_id,
                "socio_legajo": d.socio.legajo if d.socio else "",
                "socio_nombre": f"{d.socio.first_name} {d.socio.last_name}".strip()
                if d.socio
                else "",
                "socio_first_name": d.socio.first_name if d.socio else "",
                "socio_last_name": d.socio.last_name if d.socio else "",
                "tipo": d.tipo,
                "causal": d.causal,
                "archivo": d.archivo,
                "texto": d.texto,
                "expedientes_referenciados": refs,
                "expedientes_referenciados_detalle": _build_antecedentes_detalle_para_lector(
                    refs, is_authority=is_authority, context=descargos_ctx
                ),
                "presentado_at": d.presentado_at.isoformat() if d.presentado_at else None,
                "evidencias": EvidenciaMetadataSerializer(evs, many=True).data,
                "leido": leido if valoracion_visible else False,
                "puntaje_ratificado": puntaje_ratificado if valoracion_visible else None,
                "esta_excluido": getattr(d, "esta_excluido", False),
                "motivo_exclusion": getattr(d, "motivo_exclusion", ""),
                "excluido_at": (
                    d.excluido_at.isoformat() if getattr(d, "excluido_at", None) else None
                ),
            }
            # La valoración del TD es reservada hasta la emisión (confidencialidad).
            if is_authority:
                item["decisiones_causal"] = DecisionCausalSerializer(decisiones_qs, many=True).data
                if d.tipo == TipoDescargoEnum.T02_CERTIFICADO:
                    item["regla_sugerida"] = suggested_decision(
                        has_current_evidence=bool(evs)
                    ).value
            # La valoración del T03 también es deliberación reservada (S4-03, RF-21 a RF-24):
            # ni siquiera una autoridad la ve si es imputada en la causa.
            if is_authority and not es_imputado and d.tipo == TipoDescargoEnum.T03_EXTRAORDINARIO:
                item["valoraciones_t03"] = ValoracionT03Serializer(
                    d.valoraciones_t03.all(), many=True
                ).data
            result.append(item)
        return result

    def get_resolucion_estado(self, obj: Expediente) -> str | None:
        res = self._resolucion_visible(obj)
        return res.estado if res else None

    def _texto_resolucion(self, obj: Expediente, campo: str) -> str:
        res = self._resolucion_visible(obj)
        if not res:
            return ""
        texto = getattr(res, campo) or ""
        return texto if self._ve_como_autoridad(obj) else censurar_datos_salud(texto)

    def get_firmantes_td(self, obj: Expediente) -> list:
        res = self._resolucion_visible(obj)
        if not res:
            return []
        if self._ve_como_autoridad(obj):
            return res.firmantes or []
        return firmantes_publicos(res.firmantes)

    def get_vistos(self, obj: Expediente) -> str:
        return self._texto_resolucion(obj, "vistos")

    def get_considerandos(self, obj: Expediente) -> str:
        return self._texto_resolucion(obj, "considerandos")

    def get_articulos_resolutivos(self, obj: Expediente) -> str:
        return self._texto_resolucion(obj, "articulos_resolutivos")

    def get_contenido_hash(self, obj: Expediente) -> str:
        res = self._resolucion_visible(obj)
        return res.contenido_hash if res else ""

    def get_issued_at(self, obj: Expediente) -> str | None:
        res = self._resolucion_visible(obj)
        return res.issued_at.isoformat() if res and res.issued_at else None

    def get_expedientes_referenciados(self, obj: Expediente) -> list[int]:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and hasattr(solicitud, "expedientes_referenciados"):
            return solicitud.expedientes_referenciados or []
        return []

    def get_expedientes_referenciados_detalle(self, obj: Expediente) -> list[dict]:
        solicitud = getattr(obj, "solicitud_t01", None)
        if solicitud and hasattr(solicitud, "expedientes_referenciados"):
            return _build_antecedentes_detalle_para_lector(
                solicitud.expedientes_referenciados,
                is_authority=self._ve_como_autoridad(obj),
                context=self.context,
            )
        return []


class AperturaExpedienteSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=5000)
    socios = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)
    urgencia = serializers.ChoiceField(
        choices=UrgenciaExpedienteEnum.choices,
        required=False,
        default=UrgenciaExpedienteEnum.NORMAL,
    )

    def validate_socios(self, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise serializers.ValidationError("No se puede repetir un socio.")
        if set(value) != set(Socio.objects.filter(id__in=value).values_list("id", flat=True)):
            raise serializers.ValidationError("Uno o más socios no existen.")
        return value


class TransicionExpedienteSerializer(serializers.Serializer):
    estado = serializers.ChoiceField(choices=Expediente._meta.get_field("estado").choices)
    motivo = serializers.CharField(max_length=5000)


class EvidenciaVersionSerializer(EvidenciaMetadataSerializer):
    """Metadatos de una evidencia dentro de una versión (sin la vigencia actual)."""

    class Meta(EvidenciaMetadataSerializer.Meta):
        fields = [f for f in EvidenciaMetadataSerializer.Meta.fields if f != "es_vigente"]
        read_only_fields = fields


class DescargoVersionSerializer(serializers.ModelSerializer):
    """Versión inmutable de un descargo para el historial por API (SCRUM-49)."""

    operacion_display = serializers.CharField(source="get_operacion_display", read_only=True)
    socio_id = serializers.IntegerField(source="descargo.socio_id", read_only=True)
    socio_legajo = serializers.CharField(source="descargo.socio.legajo", read_only=True)
    # SCRUM-138 A-10: el historial muestra el N.º de socio, no el legajo (notasPO).
    socio_numero = serializers.IntegerField(
        source="descargo.socio.numero_socio", read_only=True, allow_null=True
    )
    socio_nombre = serializers.SerializerMethodField()
    evidencias = EvidenciaVersionSerializer(many=True, read_only=True)

    class Meta:
        model = DescargoVersion
        fields = [
            "id",
            "numero",
            "operacion",
            "operacion_display",
            "tipo",
            "causal",
            "texto",
            "archivo",
            "evidencias",
            "actor",
            "socio_id",
            "socio_legajo",
            "socio_numero",
            "socio_nombre",
            "created_at",
        ]
        read_only_fields = fields

    def get_socio_nombre(self, obj: DescargoVersion) -> str:
        socio = obj.descargo.socio
        return f"{socio.first_name} {socio.last_name}".strip()


class DescargoExpedienteSerializer(serializers.ModelSerializer):
    expedientes_referenciados_detalle = serializers.SerializerMethodField()

    class Meta:
        model = DescargoExpediente
        fields = [
            "id",
            "socio",
            "tipo",
            "causal",
            "archivo",
            "texto",
            "expedientes_referenciados",
            "expedientes_referenciados_detalle",
            "presentado_at",
            "puntaje_ratificado",
        ]

    def get_expedientes_referenciados_detalle(self, obj: DescargoExpediente) -> list[dict]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        socio = getattr(user, "socio", None) if user and user.is_authenticated else None
        role = getattr(socio, "role", "") if socio else ""
        es_imputado = bool(socio) and socio.pk in imputado_socio_ids(obj.expediente)
        is_authority = bool(
            user
            and user.is_authenticated
            and not es_imputado
            and (
                (
                    socio
                    and socio.is_enabled
                    and role in (Role.TD, Role.CD, Role.REVISORES, Role.AUTORIDAD_SC)
                )
                or (user.is_staff and role != Role.ADMIN)
            )
        )
        return _build_antecedentes_detalle_para_lector(
            getattr(obj, "expedientes_referenciados", None),
            is_authority=is_authority,
            context=self.context,
        )


class DecisionCausalSerializer(serializers.ModelSerializer):
    """Decisión versionada sobre una causal T02 (S4-02, CA1 y CA3)."""

    decision_display = serializers.CharField(source="get_decision_display", read_only=True)
    regla_sugerida_display = serializers.CharField(
        source="get_regla_sugerida_display", read_only=True
    )
    autor = serializers.CharField(source="autor.get_username", read_only=True)
    autor_numero_socio = serializers.SerializerMethodField()

    class Meta:
        model = DecisionCausalDescargo
        fields = [
            "id",
            "descargo",
            "version",
            "decision",
            "decision_display",
            "regla_sugerida",
            "regla_sugerida_display",
            "se_aparta_de_regla",
            "fundamento",
            "evidencias_valoradas",
            "descargo_snapshot",
            "autor",
            "autor_legajo",
            "autor_numero_socio",
            "autor_rol",
            "created_at",
        ]
        read_only_fields = fields

    def get_autor_numero_socio(self, obj: DecisionCausalDescargo) -> int | None:
        socio = getattr(obj.autor, "socio", None) if obj.autor_id else None
        return getattr(socio, "numero_socio", None)


class RegistrarDecisionCausalSerializer(serializers.Serializer):
    """Payload de la decisión del miembro del TD sobre una causal T02."""

    decision = serializers.ChoiceField(choices=[(d.value, d.value) for d in CausalDecision])
    puntaje_final = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    fundamento = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=5000,
        help_text=f"Obligatorio (mín. {MIN_GROUNDS_LENGTH} caracteres) al rechazar o apartarse.",
    )
    evidencia_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=True
    )
    # SCRUM-138 R53-1: antecedentes emitidos citados al valorar un T03 (SCRUM-53 CA2).
    antecedente_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=True
    )


class ValoracionT03AntecedenteSerializer(serializers.ModelSerializer):
    """Referencia a un expediente emitido citado como antecedente: id y número (RF-20)."""

    expediente_id = serializers.IntegerField(source="expediente_antecedente_id", read_only=True)
    numero = serializers.CharField(source="numero_antecedente", read_only=True)

    class Meta:
        model = ValoracionT03Antecedente
        fields = ["expediente_id", "numero"]
        read_only_fields = fields


class ValoracionT03Serializer(serializers.ModelSerializer):
    """Valoración versionada de un descargo T03 (S4-03, RF-28)."""

    resultado_display = serializers.CharField(source="get_resultado_display", read_only=True)
    autor = serializers.CharField(source="autor.get_username", read_only=True)
    autor_numero_socio = serializers.SerializerMethodField()
    autor_condicion_display = serializers.CharField(
        source="get_autor_condicion_display", read_only=True
    )
    antecedentes = ValoracionT03AntecedenteSerializer(many=True, read_only=True)

    class Meta:
        model = ValoracionT03
        fields = [
            "id",
            "descargo",
            "version",
            "resultado",
            "resultado_display",
            "fundamento",
            "puntaje_final",
            "antecedentes",
            "autor",
            "autor_legajo",
            "autor_numero_socio",
            "autor_rol",
            "autor_condicion",
            "autor_condicion_display",
            "created_at",
        ]
        read_only_fields = fields

    def get_autor_numero_socio(self, obj: ValoracionT03) -> int | None:
        socio = getattr(obj.autor, "socio", None) if obj.autor_id else None
        return getattr(socio, "numero_socio", None)


class AntecedenteT03Serializer(serializers.Serializer):
    """Ficha mínima de un antecedente (RF-16) con lista blanca de campos (RF-20).

    Recibe el `AntecedentLookup` del servicio; nunca expone descargos, causales ni evidencias.
    """

    id = serializers.IntegerField(source="expediente.id", read_only=True)
    numero = serializers.CharField(source="expediente.numero", read_only=True)
    titulo = serializers.CharField(source="expediente.titulo", default="", read_only=True)
    fecha_emision = serializers.DateTimeField(read_only=True)
    motivo = serializers.CharField(source="expediente.motivo", read_only=True)
    puntos = serializers.SerializerMethodField()
    tipo_accion = serializers.SerializerMethodField()
    reglamento_invocado = serializers.SerializerMethodField()

    def get_puntos(self, obj) -> float | None:
        exp = getattr(obj, "expediente", obj)
        puntos = getattr(exp, "puntos", None)
        return float(puntos) if puntos is not None else None

    def get_tipo_accion(self, obj) -> str:
        exp = getattr(obj, "expediente", obj)
        puntos = getattr(exp, "puntos", None)
        if puntos is not None and puntos < 0:
            return "SANCTION"
        solicitud = getattr(exp, "solicitud_t01", None)
        if solicitud and getattr(solicitud, "tipo_accion", "") == "SANCTION":
            return "SANCTION"
        return "MERIT"

    def get_reglamento_invocado(self, obj) -> str:
        exp = getattr(obj, "expediente", obj)
        return _obtener_reglamento_asociado(exp)


class RegistrarValoracionT03Serializer(serializers.Serializer):
    """Payload de la valoración de un miembro del Tribunal sobre un descargo T03.

    El resultado y el fundamento se validan en el dominio para responder un único `detail`.
    """

    resultado = serializers.CharField(required=False, allow_blank=True, default="")
    fundamento = serializers.CharField(
        required=False, allow_blank=True, default="", trim_whitespace=False
    )
    puntaje_final = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, default=None
    )
    antecedente_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=True, default=list
    )


class PlazoApelacionSerializer(serializers.Serializer):
    """Plazo de apelación del T01 en días hábiles (PB-02)."""

    dias_habiles = serializers.IntegerField()


class ApelarT01Serializer(serializers.Serializer):
    """Apelación del socio involucrado en un T01 (PB-02)."""

    texto = serializers.CharField(allow_blank=True, max_length=10000)


class AdecuarT01Serializer(serializers.Serializer):
    """Adecuación de puntos e involucrados decidida en el debate del TD (PB-02)."""

    puntos = serializers.DecimalField(max_digits=10, decimal_places=2)
    socios = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=True)
    motivos = serializers.CharField(allow_blank=True, max_length=5000)
    reabrir_plazo = serializers.BooleanField(default=False)


class PresentarDescargoSerializer(serializers.Serializer):
    """Payload para presentación de descargo T02/T03."""

    tipo = serializers.ChoiceField(choices=TipoDescargoEnum.choices)
    causal = serializers.CharField(max_length=255, required=False, allow_blank=True)
    archivo = serializers.CharField(max_length=255, required=False, allow_blank=True)
    texto = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=MAX_DESCARGO_TEXT_LENGTH,
        error_messages={"max_length": descargo_text_too_long_message()},
    )
    evidencia_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=True,
        default=list,
    )
    expedientes_referenciados = serializers.ListField(
        required=False,
        allow_empty=True,
        default=list,
    )

    def validate_expedientes_referenciados(self, value: Any) -> list[int]:
        expediente = self.context.get("expediente")
        exclude_id = getattr(expediente, "id", None) if expediente is not None else None
        return _normalize_expedientes_referenciados(
            value,
            solo_publicados=True,
            exclude_expediente_id=exclude_id,
        )

    def validate(self, attrs: dict) -> dict:
        tipo = attrs.get("tipo")
        evidencia_ids = list(dict.fromkeys(attrs.get("evidencia_ids") or []))
        attrs["evidencia_ids"] = evidencia_ids
        from core.services.system_parameters import SystemParameterService

        cantidad_maxima = SystemParameterService.attachment_limits().cantidad_maxima
        if len(evidencia_ids) > cantidad_maxima:
            raise serializers.ValidationError(
                {"evidencia_ids": f"Se admite un máximo de {cantidad_maxima} comprobantes."}
            )

        if tipo == TipoDescargoEnum.T02_CERTIFICADO:
            if not evidencia_ids:
                raise serializers.ValidationError(
                    {
                        "evidencia_ids": (
                            "Es obligatorio adjuntar al menos un comprobante para esta "
                            "justificación."
                        )
                    }
                )
        elif tipo == TipoDescargoEnum.T03_EXTRAORDINARIO:
            texto = attrs.get("texto", "").strip()
            if not texto:
                raise serializers.ValidationError(
                    {
                        "texto": (
                            "Es obligatorio incluir la exposición fáctica para "
                            "justificaciones de tipo Otros."
                        )
                    }
                )
            if len(texto) > MAX_DESCARGO_TEXT_LENGTH:
                raise serializers.ValidationError({"texto": descargo_text_too_long_message()})
        return attrs


class DispatchNotificationResponseSerializer(serializers.Serializer):
    """Payload de respuesta tras el despacho formal de la notificación de apertura."""

    expediente_id = serializers.IntegerField()
    numero = serializers.CharField()
    estado = serializers.CharField()
    plazo_inicio_at = serializers.DateTimeField()
    plazo_limite_at = serializers.DateTimeField()
    outbox_id = serializers.UUIDField()
    outbox_status = serializers.CharField()
    idempotency_key = serializers.CharField()
    mensaje = serializers.CharField(
        required=False, default="Notificación de apertura despachada correctamente."
    )


# Backward-compatible alias for existing imports
DespachoNotificacionResponseSerializer = DispatchNotificationResponseSerializer


class CaseNotificationAuditSerializer(serializers.ModelSerializer):
    """Serializador de auditoría y bitácora de entrega para operadores del TD."""

    destinatario = serializers.JSONField(source="to")
    asunto = serializers.CharField(source="subject")
    estado = serializers.CharField(source="status")
    reintentos = serializers.IntegerField(source="retry_count")
    max_reintentos = serializers.IntegerField(source="max_retries")
    proximo_reintento_at = serializers.DateTimeField(source="next_retry_at")
    ultimo_error = serializers.CharField(source="last_error", allow_null=True)
    despachado_at = serializers.DateTimeField(source="sent_at", allow_null=True)

    class Meta:
        from notifications.models import EmailOutbox

        model = EmailOutbox
        fields = [
            "id",
            "destinatario",
            "asunto",
            "estado",
            "reintentos",
            "max_reintentos",
            "proximo_reintento_at",
            "ultimo_error",
            "despachado_at",
            "created_at",
        ]


# Backward-compatible alias for existing imports
ExpedienteNotificationAuditSerializer = CaseNotificationAuditSerializer


class SolicitudT01Serializer(serializers.ModelSerializer):
    urgencia = serializers.ChoiceField(
        choices=UrgenciaExpedienteEnum.choices,
        required=False,
        default=UrgenciaExpedienteEnum.NORMAL,
    )
    tipo_accion = serializers.ChoiceField(
        choices=SolicitudT01.TipoAccion.choices,
        required=False,
    )
    expedientes_referenciados_detalle = serializers.SerializerMethodField()
    adjuntos = AdjuntoSolicitudT01Serializer(many=True, read_only=True)

    class Meta:
        model = SolicitudT01
        fields = "__all__"
        read_only_fields = (
            "id",
            "estado",
            "solicitante",
            "snapshot_destinatario",
            "snapshots_destinatarios",
            "snapshot_emitido",
            "numero_expediente",
            "expediente",
            "created_at",
            "updated_at",
            "issued_at",
        )

    def validate_tipo_accion(self, value):
        if value not in SolicitudT01.TipoAccion.values:
            raise serializers.ValidationError("Tipo de acción inválido.")
        return value

    def validate_destinatarios_socios_ids(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Debe ser una lista de identificadores de socios.")
        vistos = set()
        for sid in value:
            if not isinstance(sid, int) or sid <= 0:
                raise serializers.ValidationError(
                    "Cada identificador de socio debe ser un entero positivo."
                )
            if sid in vistos:
                raise serializers.ValidationError(f"El socio {sid} está duplicado en la lista.")
            vistos.add(sid)
        return value

    def validate_expedientes_referenciados(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError(
                "Debe ser una lista de identificadores de expedientes."
            )
        vistos = set()
        for exp_id in value:
            if not isinstance(exp_id, int) or exp_id <= 0:
                raise serializers.ValidationError(
                    "Cada expediente referenciado debe ser un entero positivo."
                )
            if exp_id in vistos:
                raise serializers.ValidationError(
                    f"El expediente {exp_id} está duplicado en la lista."
                )
            vistos.add(exp_id)
        if vistos:
            emitidos_ids = set(
                Expediente.objects.filter(
                    pk__in=vistos, estado=EstadoExpedienteEnum.EMITIDO
                ).values_list("id", flat=True)
            )
            faltantes = vistos - emitidos_ids
            if faltantes:
                raise serializers.ValidationError(
                    "Los siguientes expedientes no existen o no están en estado emitido: "
                    f"{sorted(faltantes)}."
                )
        return value

    def get_expedientes_referenciados_detalle(self, obj: SolicitudT01) -> list[dict]:
        from expedientes.services.t03_valuation_service import (
            build_expedientes_referenciados_detalle,
        )

        return build_expedientes_referenciados_detalle(
            getattr(obj, "expedientes_referenciados", None)
        )

    def validate(self, attrs):
        if self.instance and self.instance.estado == SolicitudT01.Estado.ISSUED:
            raise serializers.ValidationError("Una solicitud emitida es inmutable.")
        puntaje_esp = attrs.get("puntaje_especial", getattr(self.instance, "puntaje_especial", ""))
        puntos = attrs.get("puntos", getattr(self.instance, "puntos", None))
        accion = attrs.get("tipo_accion", getattr(self.instance, "tipo_accion", None))

        if puntaje_esp:
            if puntaje_esp == SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION:
                attrs["puntos"] = Decimal("-0.25")
                attrs["tipo_accion"] = SolicitudT01.TipoAccion.SANCTION
            elif puntaje_esp == SolicitudT01.PuntajeEspecial.FELICITACION:
                attrs["puntos"] = Decimal("0.25")
                attrs["tipo_accion"] = SolicitudT01.TipoAccion.MERIT
            elif puntaje_esp == SolicitudT01.PuntajeEspecial.EXPULSION:
                attrs["puntos"] = Decimal("0.00")
                attrs["tipo_accion"] = SolicitudT01.TipoAccion.SANCTION
            puntos = attrs["puntos"]
            accion = attrs["tipo_accion"]
        elif puntos == Decimal("-0.25"):
            attrs["puntaje_especial"] = SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION
            attrs["tipo_accion"] = SolicitudT01.TipoAccion.SANCTION
            accion = attrs["tipo_accion"]
        elif puntos == Decimal("0.25"):
            attrs["puntaje_especial"] = SolicitudT01.PuntajeEspecial.FELICITACION
            attrs["tipo_accion"] = SolicitudT01.TipoAccion.MERIT
            accion = attrs["tipo_accion"]

        if puntos is not None and accion:
            if (
                accion == SolicitudT01.TipoAccion.SANCTION
                and puntaje_esp != SolicitudT01.PuntajeEspecial.EXPULSION
                and puntos >= Decimal("0")
            ):
                raise serializers.ValidationError({"puntos": "La sanción debe ser negativa."})
            if accion == SolicitudT01.TipoAccion.MERIT and puntos <= Decimal("0"):
                raise serializers.ValidationError({"puntos": "El mérito debe ser positivo."})
        return attrs


def _snapshot(socio):
    sub = socio.subcomision
    category = getattr(socio.category, "value", socio.category)
    status = getattr(socio.membership_status, "value", socio.membership_status)
    return {
        "socio_id": socio.socio_id,
        "legajo": socio.legajo,
        "dni": socio.dni,
        "first_name": socio.first_name,
        "last_name": socio.last_name,
        "email": socio.email,
        "subcomision": {"id": sub.id, "name": sub.name} if sub else None,
        "grupo": getattr(socio, "grupo", None),
        "social_year": socio.social_year,
        "category": category,
        "is_active": socio.is_active,
        "membership_status": status,
    }


class EmitirT01Serializer(serializers.Serializer):
    def validate(self, attrs):
        solicitud = self.context["solicitud"]
        if solicitud.estado == SolicitudT01.Estado.ISSUED:
            return attrs
        socios_ids = solicitud.destinatarios_socios_ids or (
            [solicitud.destinatario_socio_id] if solicitud.destinatario_socio_id else []
        )
        if not socios_ids:
            raise serializers.ValidationError(
                {"destinatarios_socios_ids": "Es requerido al menos un socio al emitir."}
            )
        if solicitud.puntos is None:
            raise serializers.ValidationError({"puntos": "Los puntos son requeridos al emitir."})
        if not (solicitud.motivo and solicitud.motivo.strip()):
            raise serializers.ValidationError({"motivo": "Es requerido al emitir."})

        padron_repo = get_padron_repository()
        for sid in socios_ids:
            socio = padron_repo.get_by_id(sid)
            if socio is None:
                raise serializers.ValidationError(
                    {"destinatarios_socios_ids": f"El socio ID {sid} no existe en el padrón."}
                )
            if not socio.is_active:
                raise serializers.ValidationError(
                    {"destinatarios_socios_ids": f"El socio ID {sid} no está activo."}
                )
        return attrs

    def save(self):
        solicitud = self.context["solicitud"]
        if solicitud.estado == SolicitudT01.Estado.ISSUED:
            return solicitud
        padron_repo = get_padron_repository()
        socios_ids = solicitud.destinatarios_socios_ids or (
            [solicitud.destinatario_socio_id] if solicitud.destinatario_socio_id else []
        )
        snapshots = []
        for sid in socios_ids:
            s = padron_repo.get_by_id(sid)
            if s:
                snapshots.append(_snapshot(s))
        solicitud.snapshots_destinatarios = snapshots
        solicitud.snapshot_destinatario = snapshots[0] if snapshots else None
        solicitud.destinatarios_socios_ids = socios_ids
        solicitud.destinatario_socio_id = socios_ids[0] if socios_ids else None

        solicitud.snapshot_emitido = {
            "id": str(solicitud.id),
            "tipo_accion": solicitud.tipo_accion,
            "urgencia": solicitud.urgencia,
            "causal": solicitud.causal,
            "puntos": str(solicitud.puntos),
            "puntaje_especial": solicitud.puntaje_especial,
            "motivo": solicitud.motivo,
            "titulo": solicitud.titulo,
            "razon": solicitud.razon,
            "reglamentos_respaldantes": solicitud.reglamentos_respaldantes,
            "destinatario": solicitud.snapshot_destinatario,
            "destinatarios": solicitud.snapshots_destinatarios,
            "anexo_fecha": solicitud.anexo_fecha.isoformat() if solicitud.anexo_fecha else None,
            "anexo_lugar": solicitud.anexo_lugar,
            "anexo_relato": solicitud.anexo_relato,
            "anexo_testigos": solicitud.anexo_testigos,
        }
        solicitud.estado = SolicitudT01.Estado.ISSUED
        solicitud.issued_at = timezone.now()
        if not solicitud.numero_expediente:
            from expedientes.services.workflow_service import ExpedienteWorkflowService

            solicitud.numero_expediente = ExpedienteWorkflowService.reserve_numero(
                solicitud.issued_at.year
            )

        # Apertura atómica y vinculación formal con Expediente
        # Resolver socios (ya sea por PK local de Socio o por padrón institucional)
        resolved_socio_ids = []
        for sid in socios_ids:
            local_socio = Socio.objects.filter(pk=sid).first()
            if not local_socio:
                s_dto = padron_repo.get_by_id(sid)
                if s_dto:
                    if s_dto.legajo:
                        local_socio = Socio.objects.filter(legajo=s_dto.legajo).first()
                    if not local_socio and s_dto.email:
                        local_socio = Socio.objects.filter(email__iexact=s_dto.email).first()
                    if not local_socio and s_dto.legajo:
                        from django.contrib.auth import get_user_model

                        UserModel = get_user_model()
                        username = str(s_dto.legajo)
                        email = s_dto.email or f"{username}@aveit.utn.edu.ar"
                        user, _ = UserModel.objects.get_or_create(
                            username=username,
                            defaults={"email": email},
                        )
                        subcom = None
                        if s_dto.subcomision:
                            subcom, _ = Subcomision.objects.get_or_create(
                                name=s_dto.subcomision.name
                            )
                        local_socio = Socio.objects.create(
                            user=user,
                            legajo=s_dto.legajo,
                            first_name=s_dto.first_name,
                            last_name=s_dto.last_name,
                            email=email,
                            subcomision=subcom,
                            social_year=s_dto.social_year or 1,
                            role=Role.SOCIO,
                            is_enabled=s_dto.is_active,
                        )
            if local_socio:
                resolved_socio_ids.append(local_socio.pk)

        if resolved_socio_ids and not solicitud.expediente:
            from expedientes.services.tribunal_composition_service import (
                TribunalCompositionService,
            )
            from expedientes.services.workflow_service import (
                ExpedienteWorkflowService,
                resolve_clasificacion_for_subcomision,
            )

            actor_name = getattr(solicitud.solicitante, "legajo", str(solicitud.solicitante_id))
            motivo_apertura = (
                solicitud.motivo or solicitud.titulo or "Apertura formal por Formulario T01"
            )
            titulo_apertura = (solicitud.titulo or motivo_apertura).strip()
            creador_subcom = getattr(
                getattr(solicitud.solicitante, "subcomision", None), "name", None
            )
            clasificacion_inicial = resolve_clasificacion_for_subcomision(creador_subcom)
            with TribunalCompositionService.defer_notifications():
                expediente = ExpedienteWorkflowService.open_expediente(
                    motivo=motivo_apertura,
                    titulo=titulo_apertura,
                    socio_ids=resolved_socio_ids,
                    actor=f"SOLICITANTE_{actor_name}",
                    urgencia=solicitud.urgencia,
                    points=solicitud.puntos,
                    numero=solicitud.numero_expediente,
                    clasificacion=clasificacion_inicial,
                )
            solicitud.expediente = expediente
            solicitud.numero_expediente = expediente.numero
            solicitud.clasificacion = expediente.clasificacion

        solicitud.save()
        if solicitud.expediente_id:
            from expedientes.services.disciplinary_notifications import (
                enqueue_solicitud_t01_applicant_ack,
            )
            from expedientes.services.tribunal_composition_service import (
                TribunalCompositionService,
            )

            # El solicitante también es parte interesada (Art. 24 RPD): notificar una única vez
            # luego de asociar solicitud.expediente e imputados.
            TribunalCompositionService.notify_if_ad_hoc(solicitud.expediente)
            enqueue_solicitud_t01_applicant_ack(solicitud, solicitud.expediente)
        return solicitud


# ── Transiciones autorizadas (Art. 12 Reglamento Procesal 2026) ──────────

ALLOWED_TRANSITIONS: dict[str, list[str]] = {
    EstadoExpedienteEnum.CREADO: [EstadoExpedienteEnum.JUSTIFICANDO],
    EstadoExpedienteEnum.JUSTIFICANDO: [EstadoExpedienteEnum.REVISION_RESOLUCION],
    EstadoExpedienteEnum.REVISION_RESOLUCION: [EstadoExpedienteEnum.ESPERA_RESOLUCION],
    EstadoExpedienteEnum.ESPERA_RESOLUCION: [EstadoExpedienteEnum.PENDIENTE_CORREOS],
    EstadoExpedienteEnum.PENDIENTE_CORREOS: [EstadoExpedienteEnum.EMITIDO],
    EstadoExpedienteEnum.EMITIDO: [],
}


class BoardExpedienteSerializer(AnexoExpedienteFieldsMixin, serializers.ModelSerializer):
    """Tarjeta compacta de expediente para el tablero Kanban del TD (S2-05 CA1 / S3-07)."""

    puntaje_solicitado = serializers.SerializerMethodField()
    es_felicitacion = serializers.SerializerMethodField()
    es_llamado = serializers.SerializerMethodField()

    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    urgencia_display = serializers.CharField(source="get_urgencia_display", read_only=True)
    clasificacion_display = serializers.SerializerMethodField()
    concepto_display = serializers.CharField(source="get_concepto_display", read_only=True)
    socio_nombre = serializers.SerializerMethodField()
    socio_legajo = serializers.CharField(source="socio.legajo", read_only=True)
    subcomision = serializers.CharField(source="socio.subcomision.name", default="", read_only=True)
    transiciones_permitidas = serializers.SerializerMethodField()
    cantidad_socios = serializers.SerializerMethodField()
    socios = serializers.SerializerMethodField()
    creador = serializers.SerializerMethodField()
    solicitante = serializers.SerializerMethodField()
    razon = serializers.SerializerMethodField()
    titulo = serializers.SerializerMethodField()
    reglamento_asociado = serializers.SerializerMethodField()
    reglamentos_respaldantes = serializers.SerializerMethodField()
    resolucion_estado = serializers.SerializerMethodField()
    firmantes_td = serializers.SerializerMethodField()
    vistos = serializers.SerializerMethodField()
    considerandos = serializers.SerializerMethodField()
    articulos_resolutivos = serializers.SerializerMethodField()
    contenido_hash = serializers.SerializerMethodField()
    issued_at = serializers.SerializerMethodField()

    class Meta:
        model = Expediente
        list_serializer_class = ExpedienteListListSerializer
        fields = [
            "id",
            "numero",
            "titulo",
            "motivo",
            "razon",
            "anexo_fecha",
            "anexo_lugar",
            "anexo_relato",
            "anexo_testigos",
            "reglamento_asociado",
            "reglamentos_respaldantes",
            "socio",
            "socio_nombre",
            "socio_legajo",
            "creador",
            "solicitante",
            "socios",
            "subcomision",
            "estado",
            "estado_display",
            "urgencia",
            "urgencia_display",
            "clasificacion",
            "clasificacion_display",
            "concepto",
            "concepto_display",
            "puntos",
            "es_felicitacion",
            "es_llamado",
            "created_at",
            "plazo_limite_at",
            "transiciones_permitidas",
            "cantidad_socios",
            "puntaje_solicitado",
            "resolucion_estado",
            "firmantes_td",
            "vistos",
            "considerandos",
            "articulos_resolutivos",
            "contenido_hash",
            "issued_at",
        ]

    def get_socio_nombre(self, obj: Expediente) -> str:
        return f"{obj.socio.first_name} {obj.socio.last_name}"

    def get_clasificacion_display(self, obj: Expediente) -> str:
        clasif_map = self.context.get("_preloaded_clasificaciones_map")
        if clasif_map is None:
            clasif_map = SystemParameterService.get_clasificaciones_map(only_active=False)
        codigo = obj.clasificacion or "GENERAL"
        return clasif_map.get(codigo, obj.clasificacion or "General")

    def get_cantidad_socios(self, obj: Expediente) -> int:
        socios = list(obj.socios.all())
        count = len(socios)
        return count if count > 0 else 1

    def get_socios(self, obj: Expediente) -> list[dict[str, Any]]:
        socios = list(obj.socios.all())
        if not socios and obj.socio:
            socios = [obj.socio]
        excluidos_map = {
            d.socio_id: d for d in obj.descargos.all() if getattr(d, "esta_excluido", False)
        }
        res = []
        for socio in socios:
            s_data = _serializar_socio_involucrado(socio, self.context)
            d_excl = excluidos_map.get(socio.id)
            s_data["esta_excluido"] = bool(d_excl)
            s_data["motivo_exclusion"] = d_excl.motivo_exclusion if d_excl else ""
            s_data["excluido_at"] = (
                d_excl.excluido_at.isoformat() if d_excl and d_excl.excluido_at else None
            )
            res.append(s_data)
        return res

    def get_creador(self, obj: Expediente) -> str:
        return _obtener_creador_expediente(obj, context=self.context)

    def get_solicitante(self, obj: Expediente) -> str:
        return _obtener_creador_expediente(obj, context=self.context)

    def get_razon(self, obj: Expediente) -> str:
        return _obtener_razon_expediente(obj)

    def get_titulo(self, obj: Expediente) -> str:
        return _obtener_titulo_expediente(obj)

    def get_reglamento_asociado(self, obj: Expediente) -> str:
        return _obtener_reglamento_asociado(obj)

    def get_reglamentos_respaldantes(self, obj: Expediente) -> list[str]:
        return _obtener_reglamentos_respaldantes(obj)

    def get_puntaje_solicitado(self, obj: Expediente) -> str | None:
        return _obtener_puntaje_solicitado(obj)

    def get_es_felicitacion(self, obj: Expediente) -> bool:
        return _es_felicitacion(obj)

    def get_es_llamado(self, obj: Expediente) -> bool:
        return _es_llamado(obj)

    def get_transiciones_permitidas(self, obj: Expediente) -> list[str]:
        return ALLOWED_TRANSITIONS.get(obj.estado, [])

    def get_resolucion_estado(self, obj: Expediente) -> str | None:
        res = _obtener_resolucion_reciente(obj)
        return res.estado if res else None

    def get_firmantes_td(self, obj: Expediente) -> list:
        res = _obtener_resolucion_reciente(obj)
        return res.firmantes or [] if res else []

    def get_vistos(self, obj: Expediente) -> str:
        res = _obtener_resolucion_reciente(obj)
        return res.vistos if res else ""

    def get_considerandos(self, obj: Expediente) -> str:
        res = _obtener_resolucion_reciente(obj)
        return res.considerandos if res else ""

    def get_articulos_resolutivos(self, obj: Expediente) -> str:
        res = _obtener_resolucion_reciente(obj)
        return res.articulos_resolutivos if res else ""

    def get_contenido_hash(self, obj: Expediente) -> str:
        res = _obtener_resolucion_reciente(obj)
        return res.contenido_hash if res else ""

    def get_issued_at(self, obj: Expediente) -> str | None:
        res = _obtener_resolucion_reciente(obj)
        return res.issued_at.isoformat() if res and res.issued_at else None


class UpdateUrgenciaExpedienteSerializer(serializers.Serializer):
    """Payload para actualizar el nivel de urgencia o concepto de un expediente."""

    urgencia = serializers.ChoiceField(choices=UrgenciaExpedienteEnum.choices, required=False)
    concepto = serializers.ChoiceField(
        choices=ConceptoExpedienteEnum.choices, required=False, allow_null=True
    )

    def validate(self, attrs):
        if "urgencia" not in attrs and "concepto" not in attrs:
            raise serializers.ValidationError("Debe proporcionar al menos 'urgencia' o 'concepto'.")
        return attrs


class TransicionarExpedienteSerializer(serializers.Serializer):
    """Valida y ejecuta una transición de estado autorizada (S2-05 CA3)."""

    to_status = serializers.ChoiceField(choices=EstadoExpedienteEnum.choices)
    justificacion = serializers.CharField(required=False, default="", allow_blank=True)

    def validate_to_status(self, value: str) -> str:
        expediente: Expediente = self.context["expediente"]
        allowed = ALLOWED_TRANSITIONS.get(expediente.estado, [])
        if value not in allowed:
            raise serializers.ValidationError(
                f"Transición no permitida de '{expediente.get_estado_display()}' "
                f"a '{EstadoExpedienteEnum(value).label}'."
            )
        return value


class MisSolicitudesT01Serializer(serializers.ModelSerializer):
    """Serializador sanitizado para monitoreo de solicitudes T01 (CA2 y CA3)."""

    numero = serializers.SerializerMethodField()
    fecha = serializers.SerializerMethodField()
    estado_procesal = serializers.SerializerMethodField()
    estado_procesal_display = serializers.SerializerMethodField()
    involucrados = serializers.SerializerMethodField()
    resolucion_final = serializers.SerializerMethodField()
    urgencia = serializers.SerializerMethodField()
    urgencia_display = serializers.SerializerMethodField()
    expedientes_referenciados_detalle = serializers.SerializerMethodField()
    adjuntos = AdjuntoSolicitudT01Serializer(many=True, read_only=True)

    class Meta:
        model = SolicitudT01
        fields = [
            "id",
            "numero",
            "numero_expediente",
            "fecha",
            "estado",
            "tipo_accion",
            "puntos",
            "puntaje_especial",
            "titulo",
            "motivo",
            "causal",
            "razon",
            "reglamentos_respaldantes",
            "expedientes_referenciados",
            "expedientes_referenciados_detalle",
            "adjuntos",
            "anexo_fecha",
            "anexo_lugar",
            "anexo_relato",
            "anexo_testigos",
            "destinatarios_socios_ids",
            "estado_procesal",
            "estado_procesal_display",
            "urgencia",
            "urgencia_display",
            "involucrados",
            "resolucion_final",
            "created_at",
            "issued_at",
        ]

    def get_urgencia(self, obj: SolicitudT01) -> str:
        if obj.expediente:
            return obj.expediente.urgencia
        return obj.urgencia or UrgenciaExpedienteEnum.NORMAL

    def get_urgencia_display(self, obj: SolicitudT01) -> str:
        if obj.expediente:
            return obj.expediente.get_urgencia_display()
        return UrgenciaExpedienteEnum(obj.urgencia).label if obj.urgencia else "Normal"

    def get_numero(self, obj: SolicitudT01) -> str:
        if obj.expediente:
            return obj.expediente.numero
        return obj.numero_expediente or "Borrador sin número"

    def get_fecha(self, obj: SolicitudT01):
        return obj.issued_at or obj.created_at

    def get_estado_procesal(self, obj: SolicitudT01) -> str:
        if obj.estado == SolicitudT01.Estado.DRAFT:
            return "borrador"
        if obj.expediente:
            return obj.expediente.estado
        return "creado"

    def get_estado_procesal_display(self, obj: SolicitudT01) -> str:
        if obj.estado == SolicitudT01.Estado.DRAFT:
            return "Borrador"
        if obj.expediente:
            return obj.expediente.get_estado_display()
        return "Expediente Creado"

    def get_involucrados(self, obj: SolicitudT01) -> list[dict]:
        if obj.snapshots_destinatarios:
            return [
                {
                    "socio_id": s.get("socio_id"),
                    "numero_socio": s.get("numero_socio"),
                    "legajo": s.get("legajo", "S/D"),
                    "first_name": s.get("first_name", ""),
                    "last_name": s.get("last_name", ""),
                    "subcomision": (
                        s.get("subcomision", {}).get("name")
                        if isinstance(s.get("subcomision"), dict)
                        else (s.get("subcomision") or "Sin subcomisión")
                    ),
                    "grupo": s.get("grupo"),
                }
                for s in obj.snapshots_destinatarios
            ]
        if obj.snapshot_destinatario:
            s = obj.snapshot_destinatario
            return [
                {
                    "socio_id": s.get("socio_id"),
                    "numero_socio": s.get("numero_socio"),
                    "legajo": s.get("legajo", "S/D"),
                    "first_name": s.get("first_name", ""),
                    "last_name": s.get("last_name", ""),
                    "subcomision": (
                        s.get("subcomision", {}).get("name")
                        if isinstance(s.get("subcomision"), dict)
                        else (s.get("subcomision") or "Sin subcomisión")
                    ),
                    "grupo": s.get("grupo"),
                }
            ]
        socios_ids = obj.destinatarios_socios_ids or (
            [obj.destinatario_socio_id] if obj.destinatario_socio_id else []
        )
        if not socios_ids:
            return []
        socios = Socio.objects.filter(pk__in=socios_ids).select_related("subcomision")
        return [
            {
                "socio_id": s.id,
                "numero_socio": s.numero_socio,
                "legajo": s.legajo,
                "first_name": s.first_name,
                "last_name": s.last_name,
                "subcomision": s.subcomision.name if s.subcomision else "Sin subcomisión",
                "grupo": getattr(s, "grupo", None),
            }
            for s in socios
        ]

    def get_resolucion_final(self, obj: SolicitudT01):
        if obj.expediente and obj.expediente.estado == EstadoExpedienteEnum.EMITIDO:
            return {
                "emitido": True,
                "fecha": obj.expediente.updated_at,
                "dictamen": f"Resolución firme emitida para expediente {obj.expediente.numero}.",
            }
        return None

    def get_expedientes_referenciados_detalle(self, obj: SolicitudT01) -> list[dict]:
        from expedientes.services.t03_valuation_service import (
            build_expedientes_referenciados_detalle,
        )

        return build_expedientes_referenciados_detalle(
            getattr(obj, "expedientes_referenciados", None)
        )


class HolidaySerializer(serializers.ModelSerializer):
    """Feriados con fecha única y auditoría asignada por el servidor."""

    fecha = serializers.DateField(
        source="date",
        validators=[
            UniqueValidator(
                queryset=Holiday.objects.all(), message="Ya existe un feriado para esa fecha."
            )
        ],
    )
    descripcion = serializers.CharField(source="description", max_length=200)
    creado_por = serializers.PrimaryKeyRelatedField(source="created_by", read_only=True)
    creado_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Holiday
        fields = ["id", "fecha", "descripcion", "creado_por", "creado_por_nombre", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_fecha(self, value: date) -> date:
        today = timezone.localdate(timezone=ZoneInfo("America/Argentina/Buenos_Aires"))
        if value < today:
            raise serializers.ValidationError("La fecha debe ser hoy o posterior.")
        return value

    def get_creado_por_nombre(self, obj: Holiday) -> str:
        if obj.created_by_id is None:
            return (
                "Sistema (carga inicial)"
                if obj.origin == Holiday.Origin.SYSTEM
                else "Autor no registrado (registro previo)"
            )
        user = obj.created_by
        socio = getattr(user, "socio", None)
        name = (
            f"{socio.first_name} {socio.last_name}".strip()
            if socio is not None
            else user.get_full_name().strip()
        )
        username = user.get_username()
        return f"{name} ({username})" if name else username


class CalendarQuerySerializer(serializers.Serializer):
    """Valida los únicos filtros y el orden de la consulta institucional."""

    year = serializers.IntegerField(min_value=1, max_value=9999, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)
    ordering = serializers.ChoiceField(choices=["fecha", "-fecha"], default="fecha")


class CalcularPlazoSerializer(serializers.Serializer):
    """Entrada del simulador del calendario institucional."""

    start_at = serializers.DateTimeField(
        default_timezone=ZoneInfo("America/Argentina/Buenos_Aires")
    )
    business_days = serializers.IntegerField(min_value=1, default=5)


__all__ = [
    "ArticuloReglamentoSerializer",
    "AsistenciaEventoBulkUpdateSerializer",
    "AsistenciaEventoSerializer",
    "AsistenciaItemInputSerializer",
    "EventoInstitucionalCreateSerializer",
    "EventoInstitucionalSerializer",
    "ExpedienteResumenSerializer",
    "RegistroApercibimientoSerializer",
    "ReportarAsistenciaSerializer",
    "ExpedienteVisorSerializer",
]
