"""
Autenticación personalizada para SGD-AVEIT.

Diferenciación de estados operativos:
- is_enabled=False (cesanteado / baja definitiva): bloquea el acceso mediante
  credenciales a la API, respondiendo 401 Unauthorized.

Pista de auditoría (CA4): todo token rechazado —expirado, adulterado o de una
cuenta deshabilitada— queda registrado en el logger `security` sin volcar el
token ni ninguna de sus partes.
"""

from datetime import datetime, timezone

import jwt
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

from accounts import audit

TOKEN_EXPIRED = "TOKEN_EXPIRED"
TOKEN_INVALID = "TOKEN_INVALID"
ACCOUNT_DISABLED = "ACCOUNT_DISABLED"


def _rejection_reason(raw_token: bytes) -> str:
    """Distingue un token vencido de uno inválido leyendo sólo el claim `exp`.

    La firma ya fue rechazada por SimpleJWT: acá no se confía en el contenido, sólo
    se clasifica el motivo para el auditor.
    """
    try:
        payload = jwt.decode(raw_token, options={"verify_signature": False})
    except jwt.PyJWTError:
        return TOKEN_INVALID
    exp = payload.get("exp")
    if isinstance(exp, int | float) and exp <= datetime.now(timezone.utc).timestamp():
        return TOKEN_EXPIRED
    return TOKEN_INVALID


class SocioJWTAuthentication(JWTAuthentication):
    """
    Extiende JWTAuthentication de SimpleJWT para validar el estado operativo
    del socio en cada petición protegida.

    Si el socio tiene `is_enabled=False`, levanta AuthenticationFailed lo que
    provoca que DRF responda con HTTP 401 Unauthorized.
    """

    def authenticate(self, request: Request):
        header = self.get_header(request)
        raw_token = self.get_raw_token(header) if header is not None else None
        try:
            return super().authenticate(request)
        except InvalidToken:
            audit.log_token_rejected(
                reason_code=_rejection_reason(raw_token or b""), resource=request.path
            )
            raise
        except AuthenticationFailed as exc:
            if getattr(exc, "get_codes", lambda: None)() == "account_disabled":
                audit.log_token_rejected(reason_code=ACCOUNT_DISABLED, resource=request.path)
            raise

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        socio = getattr(user, "socio", None)
        if socio is not None and not socio.is_enabled:
            raise AuthenticationFailed(
                "La cuenta del socio se encuentra deshabilitada o cesanteada.",
                code="account_disabled",
            )
        return user
