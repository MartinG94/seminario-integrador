"""Regresión SCRUM-59 (MACRO-02) y SCRUM-91 (MACRO-03), más el límite de búsqueda.

MACRO-02 ya está cubierto en `test_ledger_*`, `test_mis_expedientes_publicacion_api.py` y
`test_medical_redaction.py`; acá se agrega una guarda estática de "cero UPDATE/DELETE" sobre
el libro mayor en el código de ejecución.

MACRO-03 ya está cubierto en `test_parametros_*` y `test_usuarios_td_admin.py`; acá se
agregan los umbrales -10/-7 de punta a punta y el límite de 100 caracteres en las barras de
búsqueda del panel de administración y de eventos.
"""

import re
from pathlib import Path

import pytest

from core.domain.search_query import (
    MAX_SEARCH_QUERY_LENGTH,
    parse_safe_positive_int,
    sanitize_search_query,
)
from socios.models import Role

BACKEND = Path(__file__).resolve().parent.parent
CANDIDATES_URL = "/api/v1/admin/usuarios-td/candidatos/"
PARAMS_URL = "/api/v1/admin/parametros/"
THRESHOLDS_URL = "/api/v1/parametros/umbrales/"
EVENTOS_URL = "/api/v1/eventos/"
APERCIBIMIENTOS_URL = "/api/v1/expedientes/apercibimientos/"

# --- MACRO-02 / S5-02.1: libro mayor sin UPDATE/DELETE en el código de ejecución ---

LEDGER_MODELS = ("AsientoLibroMayor", "PuntajeAplicado")
LEDGER_TABLES = ("expedientes_asiento_libro_mayor", "tribunal_puntajeaplicado")
# Comandos de carga inicial/importación del padrón legado y migraciones quedan fuera:
# no se ejecutan durante la operación del sistema.
EXCLUDED_PARTS = {"tests", "migrations", "management", ".venv", "__pycache__"}


def _runtime_sources() -> list[Path]:
    return [
        path
        for path in BACKEND.rglob("*.py")
        if not EXCLUDED_PARTS.intersection(path.relative_to(BACKEND).parts)
    ]


def test_ningun_codigo_de_ejecucion_modifica_o_borra_el_libro_mayor():
    orm_pattern = re.compile(
        rf"({'|'.join(LEDGER_MODELS)})\.objects\b[^\n]*\.(update|delete|bulk_update)\("
    )
    sql_pattern = re.compile(
        rf"(UPDATE\s+`?({'|'.join(LEDGER_TABLES)})|DELETE\s+FROM\s+`?({'|'.join(LEDGER_TABLES)}))",
        re.IGNORECASE,
    )
    hallazgos = []
    for path in _runtime_sources():
        texto = path.read_text(encoding="utf-8")
        for patron in (orm_pattern, sql_pattern):
            relativo = path.relative_to(BACKEND)
            hallazgos += [f"{relativo}: {m.group(0)}" for m in patron.finditer(texto)]

    assert hallazgos == []


# --- MACRO-03 / S5-03.1: umbrales -10 (fijo) y -7 (configurable) -------------------


@pytest.fixture
def admin_client(make_socio, authenticate):
    return authenticate(make_socio(legajo="91000", role=Role.ADMIN))


@pytest.mark.django_db
def test_umbral_critico_es_fijo_y_el_preventivo_se_publica_actualizado(
    admin_client, make_socio, api_client
):
    critico = admin_client.put(f"{PARAMS_URL}umbral_critico/", {"valor": "-5"}, format="json")
    preventivo = admin_client.put(
        f"{PARAMS_URL}umbral_preventivo/", {"valor": "-8.5"}, format="json"
    )
    fuera_de_rango = admin_client.put(
        f"{PARAMS_URL}umbral_preventivo/", {"valor": "-10"}, format="json"
    )

    assert critico.status_code == 400
    assert preventivo.status_code == 200
    assert fuera_de_rango.status_code == 400

    socio = make_socio(legajo="91001")
    api_client.force_authenticate(socio.user)
    publico = api_client.get(THRESHOLDS_URL)
    assert publico.status_code == 200
    assert publico.data["umbral_critico"].startswith("-10")
    assert publico.data["umbral_preventivo"].startswith("-8.5")


# --- Límite de 100 caracteres en barras de búsqueda ------------------------------


def test_el_termino_de_busqueda_se_acota_a_100_caracteres():
    assert MAX_SEARCH_QUERY_LENGTH == 100
    assert sanitize_search_query("  " + "a" * 500 + "  ") == "a" * 100
    assert sanitize_search_query("   ") == ""
    assert sanitize_search_query(None) == ""


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("4321", 4321), (" 12 ", 12), ("²", None), ("٣", None), ("9" * 10, None), ("12a", None)],
)
def test_numero_de_socio_solo_se_interpreta_con_digitos_ascii_en_rango(valor, esperado):
    assert parse_safe_positive_int(valor) == esperado


@pytest.mark.django_db
@pytest.mark.parametrize("termino", ["x" * 5000, "9" * 40])
def test_busqueda_de_candidatos_td_no_falla_con_terminos_excesivos(admin_client, termino):
    response = admin_client.get(CANDIDATES_URL, {"search": termino})

    assert response.status_code == 200
    assert response.data == []


@pytest.mark.django_db
@pytest.mark.parametrize("url", [EVENTOS_URL, APERCIBIMIENTOS_URL])
@pytest.mark.parametrize("termino", ["x" * 5000, "9" * 40, "²"])
def test_busquedas_de_eventos_y_apercibimientos_no_fallan_con_terminos_excesivos(
    make_socio, authenticate, url, termino
):
    client = authenticate(make_socio(legajo="91002", role=Role.CD))

    response = client.get(url, {"search": termino})

    assert response.status_code == 200
