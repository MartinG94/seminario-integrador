from django.contrib.auth import authenticate, get_user_model
from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from accounts import audit

UserModel = get_user_model()

# CA1: una única respuesta para todos los motivos de rechazo. No debe permitir
# distinguir si el legajo existe, si la contraseña es incorrecta o si la cuenta
# está deshabilitada. El motivo real sólo viaja a la pista de auditoría.
INVALID_CREDENTIALS_DETAIL = "Credenciales inválidas."

# Longitud máxima de un email (RFC 5321): ningún identificador válido la supera.
MAX_IDENTIFIER_LENGTH = 254
# `numero_socio` es una columna INT: más dígitos desbordan la consulta (500 en vez de 401).
MAX_NUMERO_SOCIO_DIGITS = 9


def _numero_socio_or_none(identifier: str) -> int | None:
    """Número de socio si el identificador son sólo dígitos ASCII dentro del rango INT.

    `str.isdigit()` acepta caracteres como "²" que `int()` no convierte, y un número
    demasiado largo desborda la columna: ambos casos deben terminar en 401, no en 500.
    """
    if identifier.isascii() and identifier.isdigit() and len(identifier) <= MAX_NUMERO_SOCIO_DIGITS:
        return int(identifier)
    return None


class LoginSerializer(serializers.Serializer):
    """RF-01-WS / RF-02-WS: autenticación por legajo o email (con o sin contraseña)."""

    identifier = serializers.CharField(
        write_only=True, trim_whitespace=True, max_length=MAX_IDENTIFIER_LENGTH
    )
    password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=False,
        style={"input_type": "password"},
    )

    def _reject(self, identifier: str, reason_code: str):
        audit.log_authentication_failure(identifier=identifier, reason_code=reason_code)
        raise AuthenticationFailed(INVALID_CREDENTIALS_DETAIL)

    def validate(self, attrs: dict) -> dict:
        identifier = attrs["identifier"]
        password = attrs.get("password", "")

        user_query = (
            Q(username=identifier)
            | Q(email__iexact=identifier)
            | Q(socio__legajo=identifier)
            | Q(socio__email__iexact=identifier)
        )
        numero_socio = _numero_socio_or_none(identifier)
        if numero_socio is not None:
            user_query |= Q(socio__numero_socio=numero_socio)

        user = UserModel.objects.filter(user_query).first()

        if user is None:
            from socios.models import Socio

            socio_query = Q(legajo=identifier) | Q(email__iexact=identifier)
            if numero_socio is not None:
                socio_query |= Q(numero_socio=numero_socio)

            socio_obj = Socio.objects.filter(socio_query).first()
            if socio_obj is not None:
                if getattr(socio_obj, "user", None) is None:
                    user, _ = UserModel.objects.get_or_create(
                        username=str(socio_obj.numero_socio or socio_obj.legajo),
                        defaults={"email": socio_obj.email},
                    )
                    socio_obj.user = user
                    socio_obj.save(update_fields=["user"])
                else:
                    user = socio_obj.user

        if user is None:
            # Se ejecuta igual el hasher para que el tiempo de respuesta no
            # delate la existencia o inexistencia del usuario.
            if password:
                UserModel().set_password(password)
            self._reject(identifier, "USER_NOT_FOUND")

        # Si se envía contraseña no vacía, se valida con authenticate.
        # Si NO se envía contraseña, se permite el acceso directo por legajo para pruebas.
        if password and authenticate(username=user.get_username(), password=password) is None:
            self._reject(identifier, "BAD_PASSWORD")

        socio = getattr(user, "socio", None)
        if socio is None:
            self._reject(identifier, "NO_SOCIO_PROFILE")
        if not socio.is_enabled:
            self._reject(identifier, "ACCOUNT_DISABLED")

        refresh = RefreshToken.for_user(user)
        refresh["legajo"] = socio.legajo
        refresh["role"] = socio.role
        refresh["category"] = socio.category

        audit.log_authentication_success(identifier=socio.legajo, role=socio.role)

        return {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "user": SocioProfileSerializer(socio).data,
        }


class SocioProfileSerializer(serializers.Serializer):
    """Perfil devuelto al autenticar. Nunca incluye credenciales ni tokens."""

    id = serializers.IntegerField(read_only=True)
    legajo = serializers.CharField()
    numero_socio = serializers.IntegerField(allow_null=True, read_only=True)
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    email = serializers.EmailField()
    role = serializers.CharField()
    category = serializers.CharField()
    category_display = serializers.CharField(source="get_category_display")
    subcomision = serializers.CharField(source="subcomision.name", default=None)


class SocioTokenRefreshSerializer(TokenRefreshSerializer):
    """Valida que el socio siga habilitado (is_enabled=True) al refrescar el JWT."""

    def validate(self, attrs: dict) -> dict:
        data = super().validate(attrs)
        refresh = self.token_class(attrs["refresh"], verify=False)
        user_id = refresh.get(api_settings.USER_ID_CLAIM)
        if user_id is not None:
            user = (
                UserModel.objects.filter(**{api_settings.USER_ID_FIELD: user_id})
                .select_related("socio")
                .first()
            )
            socio = getattr(user, "socio", None) if user else None
            if socio is not None and not socio.is_enabled:
                raise AuthenticationFailed(
                    "La cuenta del socio se encuentra deshabilitada o cesanteada.",
                    code="account_disabled",
                )
        return data
