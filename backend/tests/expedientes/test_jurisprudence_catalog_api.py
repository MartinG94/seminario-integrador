from datetime import UTC, datetime

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
)
from socios.models import Role

pytestmark = pytest.mark.django_db

URL = "/api/v1/expedientes/jurisprudencia/"
CATALOG_FIELDS = {
    "expediente_id",
    "numero",
    "titulo",
    "fecha_emision",
    "resolucion_version",
    "tipo_accion",
    "puntos_finales",
    "medidas",
}


def _client(user=None) -> APIClient:
    client = APIClient()
    if user:
        client.force_authenticate(user=user)
    return client


def _published_case(
    socio,
    user,
    *,
    number: str,
    title: str,
    motive: str,
    points: str,
    resolution_points: str | None = None,
    issued_at: datetime,
    case_state: str = EstadoExpedienteEnum.EMITIDO,
    resolution_state: str = EstadoResolucionEnum.ISSUED,
    version: int = 1,
    measures: list[str] | None = None,
) -> tuple[Expediente, Resolucion]:
    expediente = Expediente.objects.create(
        numero=number,
        titulo=title,
        socio=socio,
        motivo=motive,
        puntos=points,
        estado=case_state,
    )
    resolucion = Resolucion.objects.create(
        expediente=expediente,
        version=version,
        estado=resolution_state,
        numero_expediente_snapshot=number,
        vistos="Vistos publicados.",
        considerandos="Considerandos publicados.",
        articulos_resolutivos="Artículo resolutivo público.",
        puntos_finales=resolution_points if resolution_points is not None else points,
        medidas=measures or [],
        created_by=user,
        issued_by=user if resolution_state == EstadoResolucionEnum.ISSUED else None,
        issued_at=issued_at if resolution_state == EstadoResolucionEnum.ISSUED else None,
    )
    return expediente, resolucion


def test_catalog_requires_authentication_and_authorized_role(make_socio) -> None:
    assert _client().get(URL).status_code == status.HTTP_401_UNAUTHORIZED

    member = make_socio(legajo="78301", role=Role.SOCIO)
    assert _client(member.user).get(URL).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.parametrize("role", [Role.TD, Role.CD, Role.ADMIN])
def test_catalog_is_available_to_authorized_roles(make_socio, role) -> None:
    authority = make_socio(legajo=f"78302{role}", role=role)
    response = _client(authority.user).get(URL)

    assert response.status_code == status.HTTP_200_OK
    assert set(response.data) == {
        "count",
        "total_pages",
        "current_page",
        "page_size",
        "next",
        "previous",
        "results",
    }


def test_catalog_only_lists_emitted_cases_with_issued_resolution(make_socio) -> None:
    authority = make_socio(legajo="78303", role=Role.TD)
    socio = make_socio(legajo="78304")
    emitted, resolution = _published_case(
        socio,
        authority.user,
        number="7/2026",
        title="Resolución publicada",
        motive="Relato histórico emitido",
        points="-1.00",
        issued_at=datetime(2026, 9, 2, 12, tzinfo=UTC),
    )
    Resolucion.objects.create(
        expediente=emitted,
        version=2,
        estado=EstadoResolucionEnum.ISSUED,
        numero_expediente_snapshot=emitted.numero,
        puntos_finales="-2.00",
        created_by=resolution.created_by,
        issued_by=resolution.issued_by,
        issued_at=datetime(2026, 9, 3, 12, tzinfo=UTC),
    )
    Resolucion.objects.create(
        expediente=emitted,
        version=3,
        estado=EstadoResolucionEnum.DRAFT,
        numero_expediente_snapshot=emitted.numero,
        puntos_finales="-99.00",
        created_by=resolution.created_by,
    )
    draft_resolution_case, _ = _published_case(
        socio,
        authority.user,
        number="8/2026",
        title="Resolución en borrador",
        motive="No debe aparecer",
        points="-1.00",
        issued_at=datetime(2026, 9, 3, 12, tzinfo=UTC),
        resolution_state=EstadoResolucionEnum.DRAFT,
    )
    non_emitted, _ = _published_case(
        socio,
        authority.user,
        number="10/2026",
        title="Expediente todavía en trámite",
        motive="No debe aparecer",
        points="-1.00",
        issued_at=datetime(2026, 9, 4, 12, tzinfo=UTC),
        case_state=EstadoExpedienteEnum.JUSTIFICANDO,
    )

    response = _client(authority.user).get(URL)

    assert response.status_code == status.HTTP_200_OK
    ids = {item["expediente_id"] for item in response.data["results"]}
    assert emitted.id in ids
    listed = next(item for item in response.data["results"] if item["expediente_id"] == emitted.id)
    assert listed["resolucion_version"] == 2
    assert listed["puntos_finales"] == "-2.00"
    assert draft_resolution_case.id not in ids
    assert non_emitted.id not in ids


def test_catalog_search_type_and_date_filters_use_issued_resolution(make_socio) -> None:
    authority = make_socio(legajo="78305", role=Role.TD)
    socio = make_socio(legajo="78306")
    merit, _ = _published_case(
        socio,
        authority.user,
        number="11/2026",
        title="Reconocimiento académico",
        motive="Búsqueda por relato confidencial no lo expone",
        # The requested value differs from the final issued decision.
        points="-1.00",
        resolution_points="2.00",
        issued_at=datetime(2026, 10, 10, 12, tzinfo=UTC),
    )

    client = _client(authority.user)
    response = client.get(
        URL,
        {
            "search": "relato confidencial",
            "tipo": "MERIT",
            "desde": "2026-10-01",
            "hasta": "2026-10-31",
        },
    )

    assert response.status_code == status.HTTP_200_OK
    assert [item["expediente_id"] for item in response.data["results"]] == [merit.id]
    item = response.data["results"][0]
    assert item["tipo_accion"] == "MERIT"
    assert item["puntos_finales"] == "2.00"
    assert set(item) == CATALOG_FIELDS
    assert "relato confidencial" not in repr(item).lower()


def test_catalog_paginates_results(make_socio) -> None:
    authority = make_socio(legajo="78307", role=Role.TD)
    socio = make_socio(legajo="78308")
    for index in range(3):
        _published_case(
            socio,
            authority.user,
            number=f"{20 + index}/2026",
            title=f"Resolución {index}",
            motive="Caso emitido",
            points="1.00",
            issued_at=datetime(2026, 11, index + 1, 12, tzinfo=UTC),
        )

    response = _client(authority.user).get(URL, {"page": 2, "page_size": 2})

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 3
    assert response.data["total_pages"] == 2
    assert response.data["current_page"] == 2
    assert len(response.data["results"]) == 1
