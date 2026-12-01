import hashlib
import json
from datetime import datetime
from datetime import timezone as datetime_timezone
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.views import reportes_views
from socios.models import Role, Socio

URL = "/api/v1/expedientes/reportes/balance-cuatrimestral/pdf/"


@pytest.fixture
def balance_report_data():
    return {
        "filtros_aplicados": {
            "anio": 2020,
            "cuatrimestre": "1",
            "fecha_desde": "2020-03-01",
            "fecha_hasta": "2020-06-30",
        },
        "generado_en": "2020-07-01T12:00:00+00:00",
        "agrupacion_vigente_al": "2020-07-01",
        "kpis_resumen": {
            "puntos_y_riesgo": {
                "puntos_positivos": 2,
                "puntos_negativos": -1,
                "saldo_neto": 1,
                "socios_alerta_preventiva": 0,
                "socios_riesgo_estatutario": 0,
            }
        },
        "balance_subcomisiones_y_categorias": [],
    }


@pytest.fixture
def authorized_report_client(db, subcomision):
    user_model = get_user_model()

    def make(role):
        user = user_model.objects.create_user(
            username=f"balance-{role.lower()}", password="test-password"
        )
        Socio.objects.create(
            user=user,
            legajo=f"{98000 + len(role)}",
            numero_socio=97000 + len(role),
            first_name="Balance",
            last_name=role,
            email=f"balance-{role.lower()}@aveit.test",
            subcomision=subcomision,
            social_year=5,
            role=role,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    return make


@pytest.mark.django_db
def test_balance_pdf_requires_authentication():
    response = APIClient().get(URL, {"anio": 2020, "cuatrimestre": 1})

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_balance_pdf_restricts_socio_role(authorized_report_client):
    response = authorized_report_client(Role.SOCIO).get(
        URL, {"anio": 2020, "cuatrimestre": 1}
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
@pytest.mark.parametrize("query", [{}, {"anio": 2020}, {"anio": 2020, "cuatrimestre": 3}])
def test_balance_pdf_rejects_missing_or_invalid_period(query, authorized_report_client):
    response = authorized_report_client(Role.TD).get(URL, query)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "detail" in response.data


@pytest.mark.django_db
def test_balance_pdf_returns_pdf_and_hash_for_authorized_role(
    authorized_report_client, balance_report_data, monkeypatch
):
    monkeypatch.setattr(
        reportes_views, "build_balance_report", lambda **kwargs: balance_report_data
    )
    monkeypatch.setattr(
        reportes_views.timezone,
        "now",
        lambda: datetime(2020, 7, 2, tzinfo=datetime_timezone.utc),
    )
    response = authorized_report_client(Role.TD).get(
        URL, {"anio": 2020, "cuatrimestre": 1}
    )

    assert response.status_code == status.HTTP_200_OK
    assert response["Content-Type"] == "application/pdf"
    assert "attachment; filename=\"balance_2020_cuatrimestre_1.pdf\"" == response[
        "Content-Disposition"
    ]
    assert response["X-Report-SHA256"] == hashlib.sha256(response.content).hexdigest()
    canonical_report = json.dumps(
        balance_report_data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    assert response["X-Report-Data-SHA256"] == hashlib.sha256(canonical_report).hexdigest()
    assert response["X-Report-ID"]
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(response.content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Balance Cuatrimestral de Disciplina" in text
    assert "2020" in text


@pytest.mark.django_db
def test_balance_pdf_rejects_unclosed_period_without_calculating(
    authorized_report_client, monkeypatch
):
    monkeypatch.setattr(
        reportes_views,
        "build_balance_report",
        lambda **kwargs: pytest.fail("No debe calcularse un período que aún no cerró"),
    )
    monkeypatch.setattr(
        reportes_views.timezone,
        "now",
        lambda: datetime(2020, 6, 29, tzinfo=datetime_timezone.utc),
    )
    response = authorized_report_client(Role.TD).get(
        URL, {"anio": 2020, "cuatrimestre": 1}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "ya cerrados" in response.data["detail"]


@pytest.mark.django_db
def test_balance_pdf_reports_reconciliation_conflict(
    authorized_report_client, monkeypatch
):
    def fail(**kwargs):
        raise reportes_views.BalanceLedgerNotReconciledError(
            missing=2, duplicated=1, mismatched=3, orphaned=4
        )

    monkeypatch.setattr(reportes_views, "build_balance_report", fail)
    monkeypatch.setattr(
        reportes_views.timezone,
        "now",
        lambda: datetime(2020, 7, 2, tzinfo=datetime_timezone.utc),
    )
    response = authorized_report_client(Role.TD).get(
        URL, {"anio": 2020, "cuatrimestre": 1}
    )

    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data["omitidos"] == 2
    assert response.data["duplicados"] == 1
    assert response.data["discrepantes"] == 3
    assert response.data["referencias_huerfanas"] == 4
