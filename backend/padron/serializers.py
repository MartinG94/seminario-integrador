"""Serializadores de DRF para la validación y transformación del padrón institucional.

Incluye:
  - SocioFilterParamsSerializer: Validación de query params con HTTP 400
    ante opciones inválidas (MED-001).
  - SubcomisionSerializer: Representación canónica de subcomisiones (excluye centinela 99).
  - SocioInstitucionalSerializer: Ficha institucional canónica de socio (CA1–CA4).
  - PaginatedSociosSerializer: Estructura canónica con count y results (LOW-IT2-001).
  - HealthStatusSerializer: Observabilidad con 6 atributos estandarizados (CA5 / MED-003).

Referencia: plan.md §5, spec.md §RF-PADRON-01.
"""

from rest_framework import serializers

from padron.domain import MembershipStatusEnum, SocioCategoryEnum
from socios.models import Role

# Roles that individualize the accused and may read personal contact data (SCRUM-138 A-17).
PERSONAL_DATA_ROLES = (Role.TD, Role.CD, Role.ADMIN)
PERSONAL_DATA_FIELDS = ("dni", "email")


def can_view_personal_data(user, legajo: str | None) -> bool:
    """Only the member themselves or the case authorities see DNI and email."""
    socio = getattr(user, "socio", None)
    if socio is None or not getattr(socio, "is_enabled", False):
        return False
    if socio.role in PERSONAL_DATA_ROLES:
        return True
    own_legajo = str(getattr(socio, "legajo", "") or "")
    return bool(legajo) and own_legajo == str(legajo)


class SocioFilterParamsSerializer(serializers.Serializer):
    """Validador estricto de parámetros de consulta para el listado de socios (MED-001)."""

    search = serializers.CharField(required=False, allow_blank=True, max_length=100)
    subcomision_id = serializers.IntegerField(required=False, min_value=1)
    category = serializers.ChoiceField(
        choices=[c.value for c in SocioCategoryEnum],
        required=False,
    )
    # default=None keeps an omitted flag as «no filter» (SCRUM-138 A-04).
    is_active = serializers.BooleanField(required=False, allow_null=True, default=None)
    membership_status = serializers.ChoiceField(
        choices=[m.value for m in MembershipStatusEnum],
        required=False,
    )
    page = serializers.IntegerField(required=False, min_value=1, default=1)
    page_size = serializers.IntegerField(required=False, min_value=1, max_value=100, default=20)


class SubcomisionSerializer(serializers.Serializer):
    """Serializador para subcomisiones institucionales."""

    id = serializers.IntegerField()
    name = serializers.CharField()


class SocioInstitucionalSerializer(serializers.Serializer):
    """Serializador para la ficha canónica de un socio del padrón."""

    socio_id = serializers.IntegerField()
    numero_socio = serializers.SerializerMethodField()
    legajo = serializers.CharField(allow_null=True)
    dni = serializers.CharField(allow_null=True)
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.CharField(allow_null=True)
    subcomision = SubcomisionSerializer(allow_null=True)
    grupo = serializers.CharField(allow_null=True)
    social_year = serializers.IntegerField()
    category = serializers.ChoiceField(choices=[c.value for c in SocioCategoryEnum])
    is_active = serializers.BooleanField()
    membership_status = serializers.ChoiceField(choices=[m.value for m in MembershipStatusEnum])

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not can_view_personal_data(user, getattr(instance, "legajo", None)):
            for field in PERSONAL_DATA_FIELDS:
                data.pop(field, None)
        return data

    def get_numero_socio(self, obj):
        """Expone el número institucional; socio_id es la misma PK del padrón legado."""
        return obj.numero_socio if obj.numero_socio is not None else obj.socio_id


class PaginatedSociosSerializer(serializers.Serializer):
    """Serializador canónico de respuesta paginada con count y results (LOW-IT2-001)."""

    count = serializers.IntegerField(help_text="Total de socios coincidentes con los filtros")
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = SocioInstitucionalSerializer(many=True)


class HealthStatusSerializer(serializers.Serializer):
    """Serializador para el estado de salud y observabilidad (CA5 / MED-003)."""

    status = serializers.CharField()
    latency_ms = serializers.FloatField()
    source = serializers.CharField()
    record_count = serializers.IntegerField()
    last_checked_at = serializers.CharField()
    message = serializers.CharField()
