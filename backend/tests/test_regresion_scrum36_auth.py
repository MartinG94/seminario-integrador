"""Regresión SCRUM-36 (S1-03): autenticación y autorización compatibles con roles AVEIT.

Complementa `test_auth.py` y `test_rbac.py` con los casos detectados en la regresión:
- identificadores que hacían fallar el login con 500 en lugar de 401;
- auditoría de tokens rechazados (expirados, adulterados o de cuentas deshabilitadas);
- el rol se decide en el servidor aunque el token traiga otro claim.
"""

import io
import logging
from datetime import datetime, timedelta, timezone

import pytest
from rest_framework_simplejwt.tokens import AccessToken

from accounts.serializers import INVALID_CREDENTIALS_DETAIL
from socios.models import Role
from tests.conftest import VALID_PASSWORD

LOGIN_URL = "/api/v1/auth/login/"
ME_URL = "/api/v1/auth/me/"
ADMIN_PARAMS_URL = "/api/v1/admin/parametros/"


@pytest.fixture
def security_log() -> io.StringIO:
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger = logging.getLogger("security")
    logger.addHandler(handler)
    try:
        yield buffer
    finally:
        logger.removeHandler(handler)


# --- CA1: credenciales inválidas devuelven 401 sin filtrar datos ---------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "identifier",
    [
        "²",  # str.isdigit() lo acepta, int() no.
        "9" * 40,  # Desborda la columna INT de numero_socio.
        "1234567890",  # Diez dígitos: fuera del rango seguro.
    ],
)
def test_identificadores_numericos_anomalos_devuelven_401_y_no_500(
    api_client, make_socio, identifier
):
    make_socio(legajo="74907")

    response = api_client.post(
        LOGIN_URL, {"identifier": identifier, "password": "cualquiera"}, format="json"
    )

    assert response.status_code == 401
    assert response.data["detail"] == INVALID_CREDENTIALS_DETAIL


@pytest.mark.django_db
def test_identificador_excesivo_se_rechaza_sin_consultar_el_padron(api_client):
    response = api_client.post(
        LOGIN_URL, {"identifier": "x" * 5000, "password": "y"}, format="json"
    )

    assert response.status_code == 400
    assert "identifier" in response.data


@pytest.mark.django_db
def test_respuesta_401_no_expone_rol_legajo_ni_motivo(api_client, make_socio):
    make_socio(legajo="74907", role=Role.TD)

    response = api_client.post(
        LOGIN_URL, {"identifier": "74907", "password": "incorrecta"}, format="json"
    )

    assert response.status_code == 401
    cuerpo = str(response.data)
    for dato_sensible in ("74907", Role.TD, "BAD_PASSWORD", "access", "refresh"):
        assert dato_sensible not in cuerpo


# --- CA2/CA3: autorización decidida en el servidor -----------------------------


@pytest.mark.django_db
def test_claim_de_rol_adulterado_en_el_token_no_otorga_permisos(api_client, make_socio):
    """El rol se relee del padrón: un claim `role=ADMIN` firmado no alcanza."""
    socio = make_socio(legajo="74908", role=Role.SOCIO)
    token = AccessToken.for_user(socio.user)
    token["role"] = Role.ADMIN
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    assert api_client.get(ADMIN_PARAMS_URL).status_code == 403


# --- CA4: la sesión expira y se audita sin registrar secretos ------------------


@pytest.mark.django_db
def test_token_expirado_se_audita_sin_registrar_el_token(api_client, make_socio, security_log):
    socio = make_socio(legajo="74909")
    token = AccessToken.for_user(socio.user)
    token.set_exp(
        from_time=datetime.now(timezone.utc) - timedelta(hours=2),
        lifetime=timedelta(minutes=60),
    )
    raw = str(token)
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")

    assert api_client.get(ME_URL).status_code == 401

    logged = security_log.getvalue()
    assert "event=TOKEN_REJECTED" in logged
    assert "reason=TOKEN_EXPIRED" in logged
    assert f"resource={ME_URL}" in logged
    for segmento in raw.split("."):
        assert segmento not in logged


@pytest.mark.django_db
def test_token_adulterado_se_audita_como_invalido(api_client, make_socio, security_log):
    socio = make_socio(legajo="74910")
    raw = str(AccessToken.for_user(socio.user))
    adulterado = raw[:-4] + ("AAAA" if not raw.endswith("AAAA") else "BBBB")
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {adulterado}")

    assert api_client.get(ME_URL).status_code == 401

    logged = security_log.getvalue()
    assert "reason=TOKEN_INVALID" in logged
    assert adulterado.split(".")[-1] not in logged


@pytest.mark.django_db
def test_token_de_cuenta_deshabilitada_se_audita(authenticate, make_socio, security_log):
    socio = make_socio(legajo="74911")
    client = authenticate(socio)
    socio.is_enabled = False
    socio.save(update_fields=["is_enabled"])

    assert client.get(ME_URL).status_code == 401
    assert "reason=ACCOUNT_DISABLED" in security_log.getvalue()


@pytest.mark.django_db
def test_peticion_sin_token_no_genera_ruido_de_auditoria(api_client, security_log):
    assert api_client.get(ME_URL).status_code == 401
    assert "TOKEN_REJECTED" not in security_log.getvalue()


@pytest.mark.django_db
def test_login_valido_sigue_funcionando_tras_los_cambios(api_client, make_socio):
    make_socio(legajo="74912", numero_socio=5120)

    por_legajo = api_client.post(
        LOGIN_URL, {"identifier": "74912", "password": VALID_PASSWORD}, format="json"
    )
    por_numero = api_client.post(
        LOGIN_URL, {"identifier": "5120", "password": VALID_PASSWORD}, format="json"
    )

    assert por_legajo.status_code == 200
    assert por_numero.status_code == 200
    assert por_numero.data["user"]["legajo"] == "74912"
