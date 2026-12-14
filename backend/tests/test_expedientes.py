import re
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APIClient

from expedientes.models import Expediente, ExpedienteNumberSequence, SolicitudT01
from padron.models import Socio as PadronSocio
from padron.models import SocioEstudio
from socios.models import Role
from tests.legacy_schema import create_legacy_record


@pytest.fixture
def padron_socio():
    return SimpleNamespace(
        socio_id=9001,
        legajo="9001",
        dni="20123456",
        first_name="Ana",
        last_name="Prueba",
        email="ana@example.test",
        subcomision=SimpleNamespace(id=1, name="Cómputos"),
        grupo="G57",
        social_year=4,
        category=SimpleNamespace(value="ACTIVE"),
        is_active=True,
        membership_status=SimpleNamespace(value="ENABLED"),
    )


@pytest.fixture
def padron_socio_2():
    return SimpleNamespace(
        socio_id=9002,
        legajo="9002",
        dni="20987654",
        first_name="Carlos",
        last_name="Docente",
        email="carlos@example.test",
        subcomision=None,
        grupo="G58",
        social_year=5,
        category=SimpleNamespace(value="ACTIVE"),
        is_active=True,
        membership_status=SimpleNamespace(value="ENABLED"),
    )


@pytest.fixture
def padron_repo(monkeypatch, padron_socio, padron_socio_2):
    socios = {9001: padron_socio, 9002: padron_socio_2}
    repo = SimpleNamespace(get_by_id=lambda socio_id: socios.get(socio_id))
    monkeypatch.setattr("expedientes.serializers.get_padron_repository", lambda: repo)
    return repo


@pytest.fixture
def expediente_client(make_socio, authenticate):
    socio = make_socio(legajo="41001", role=Role.CD)
    return authenticate(socio)


def create_draft(client, **extra):
    payload = {"tipo_accion": "SANCTION", "puntos": "-2.00", "motivo": "Motivo"}
    payload.update(extra)
    response = client.post("/api/v1/expedientes/", payload, format="json")
    assert response.status_code == 201, response.data
    return response


@pytest.mark.django_db
def test_crear_borrador_sin_anexo_no_emite(expediente_client):
    data = create_draft(expediente_client).data
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    assert solicitud.estado == "DRAFT"
    assert solicitud.numero_expediente is None
    assert solicitud.anexo_relato == ""


@pytest.mark.django_db
def test_actualizar_borrador(expediente_client):
    data = create_draft(expediente_client).data
    response = expediente_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"motivo": "Actualizado"}, format="json"
    )
    assert response.status_code == 200
    assert response.data["motivo"] == "Actualizado"


@pytest.mark.django_db
def test_borradores_no_consumen_numero_y_patch_no_lo_cambia(expediente_client):
    first = create_draft(expediente_client).data
    second = create_draft(expediente_client).data
    assert first["numero_expediente"] is None
    assert second["numero_expediente"] is None
    response = expediente_client.patch(
        f"/api/v1/expedientes/{first['id']}/",
        {"numero_expediente": "EXP-9999/2099", "motivo": "Cambio permitido"},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["numero_expediente"] is None


@pytest.mark.django_db
def test_eliminar_borrador_no_reutiliza_numero(expediente_client):
    first = create_draft(expediente_client).data
    expediente_client.delete(f"/api/v1/expedientes/{first['id']}/")
    second = create_draft(expediente_client).data
    assert first["numero_expediente"] is None
    assert second["numero_expediente"] is None


@pytest.mark.django_db
def test_emitir_sin_anexo_congela_version(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9001).data
    year = timezone.localdate().year
    sequence_before = (
        ExpedienteNumberSequence.objects.filter(year=year)
        .values_list("last_value", flat=True)
        .first()
        or 0
    )
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 200, response.data
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    sequence_after = ExpedienteNumberSequence.objects.get(year=year).last_value
    assert solicitud.estado == "ISSUED"
    assert solicitud.numero_expediente
    assert re.fullmatch(r"\d+/\d{4}", solicitud.numero_expediente)
    assert solicitud.expediente.numero == solicitud.numero_expediente
    assert sequence_after == sequence_before + 1
    assert solicitud.issued_at is not None
    assert solicitud.snapshot_destinatario["socio_id"] == 9001
    assert solicitud.snapshot_emitido["puntos"] == "-2.00"
    second = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert second.status_code == 200
    assert second.data["numero_expediente"] == solicitud.numero_expediente
    assert second.data["issued_at"] == response.data["issued_at"]


@pytest.mark.django_db
def test_snapshot_emitido_conserva_todos_los_campos(padron_repo, expediente_client):
    data = create_draft(
        expediente_client,
        destinatario_socio_id=9001,
        causal="Art. 21",
        anexo_fecha="2026-09-30",
        anexo_lugar="Sede central",
        anexo_relato="Relato completo",
        anexo_testigos="Testigo 1",
    ).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 200, response.data
    snapshot = response.data["snapshot_emitido"]
    assert snapshot == {
        "id": data["id"],
        "tipo_accion": "SANCTION",
        "urgencia": "normal",
        "titulo": "",
        "causal": "Art. 21",
        "puntos": "-2.00",
        "puntaje_especial": "",
        "motivo": "Motivo",
        "razon": "",
        "reglamentos_respaldantes": [],
        "destinatario": response.data["snapshot_destinatario"],
        "destinatarios": [response.data["snapshot_destinatario"]],
        "anexo_fecha": "2026-09-30",
        "anexo_lugar": "Sede central",
        "anexo_relato": "Relato completo",
        "anexo_testigos": "Testigo 1",
    }


@pytest.mark.django_db
def test_emitir_sin_destinatario_falla(padron_repo, expediente_client):
    data = create_draft(expediente_client).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_emitir_sin_puntos_falla_y_conserva_borrador(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9001, puntos=None).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    assert solicitud.estado == SolicitudT01.Estado.DRAFT
    assert solicitud.numero_expediente is None


@pytest.mark.django_db
def test_emitir_con_destinatario_inexistente_falla(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9999).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_issued_no_se_puede_modificar(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9001).data
    expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    response = expediente_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"motivo": "Cambio"}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_segunda_emision_conserva_snapshot_exacto(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9001).data
    first = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    second = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert second.data["numero_expediente"] == first.data["numero_expediente"]
    assert second.data["issued_at"] == first.data["issued_at"]
    assert second.data["snapshot_emitido"] == first.data["snapshot_emitido"]


@pytest.mark.django_db
def test_emitir_con_socio_inactivo_falla(monkeypatch, padron_socio, expediente_client):
    inactive = SimpleNamespace(**{**vars(padron_socio), "is_active": False})
    monkeypatch.setattr(
        "expedientes.serializers.get_padron_repository",
        lambda: SimpleNamespace(get_by_id=lambda _socio_id: inactive),
    )
    data = create_draft(expediente_client, destinatario_socio_id=9001).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_usuario_socio_no_puede_crear_t01(make_socio, authenticate):
    client = authenticate(make_socio(legajo="41003", role=Role.SOCIO))
    response = client.post(
        "/api/v1/expedientes/",
        {"tipo_accion": "SANCTION", "puntos": "-1.00", "motivo": "Motivo"},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_usuario_admin_no_puede_crear_t01(make_socio, authenticate):
    client = authenticate(make_socio(legajo="41004", role=Role.ADMIN))
    response = client.post(
        "/api/v1/expedientes/",
        {"tipo_accion": "SANCTION", "puntos": "-1.00", "motivo": "Motivo"},
        format="json",
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_usuario_anonimo_no_puede_crear_t01():
    response = APIClient().post(
        "/api/v1/expedientes/",
        {"tipo_accion": "SANCTION", "puntos": "-1.00", "motivo": "Motivo"},
        format="json",
    )
    assert response.status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("tipo_accion", "puntos"),
    [("SANCTION", "0"), ("SANCTION", "1.00"), ("MERIT", "0"), ("MERIT", "-1.00")],
)
def test_puntos_deben_respetar_signo_de_la_accion(expediente_client, tipo_accion, puntos):
    response = expediente_client.post(
        "/api/v1/expedientes/",
        {"tipo_accion": tipo_accion, "puntos": puntos, "motivo": "Motivo"},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_solicitante_no_puede_acceder_a_borrador_ajeno(expediente_client, make_socio):
    data = create_draft(expediente_client).data
    otro = make_socio(legajo="41002", role=Role.CD)
    otro_client = APIClient()
    login = otro_client.post(
        "/api/v1/auth/login/",
        {"identifier": otro.legajo, "password": "Aveit-Test-2026!"},
        format="json",
    )
    otro_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    response = otro_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"motivo": "Cambio"}, format="json"
    )
    assert response.status_code == 404
    response = otro_client.get(f"/api/v1/expedientes/{data['id']}/")
    assert response.status_code == 404
    response = otro_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert response.status_code == 404


@pytest.mark.django_db
def test_uuid_inexistente_devuelve_404(expediente_client):
    missing = "00000000-0000-0000-0000-000000000000"
    assert expediente_client.get(f"/api/v1/expedientes/{missing}/").status_code == 404
    assert expediente_client.post(f"/api/v1/expedientes/{missing}/emitir/").status_code == 404


@pytest.mark.django_db
def test_borrador_se_puede_borrar(expediente_client):
    data = create_draft(expediente_client).data
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    solicitud.delete()
    assert not SolicitudT01.objects.filter(pk=data["id"]).exists()


@pytest.mark.django_db
def test_borrador_persiste_titulo_razon_y_reglamentos(expediente_client):
    response = expediente_client.post(
        "/api/v1/expedientes/",
        {
            "tipo_accion": "SANCTION",
            "puntos": "-1.00",
            "titulo": "Título de prueba",
            "razon": "Razón de prueba",
            "reglamentos_respaldantes": ["Estatuto AVEIT Reforma 2026"],
        },
        format="json",
    )
    assert response.status_code == 201
    solicitud = SolicitudT01.objects.get(pk=response.data["id"])
    assert solicitud.titulo == "Título de prueba"
    assert solicitud.razon == "Razón de prueba"
    assert solicitud.reglamentos_respaldantes == ["Estatuto AVEIT Reforma 2026"]


@pytest.mark.django_db
def test_endpoint_reglamentos_vigentes(expediente_client):
    response = expediente_client.get("/api/v1/expedientes/reglamentos/")
    assert response.status_code == 200
    assert response.data["reglamentos"] == [
        "Estatuto AVEIT Reforma 2026",
        "Reglamento Procesal Disciplinario 2026",
        "Reglamento Interno de Disciplina",
    ]


@pytest.mark.django_db
def test_emitida_no_se_puede_borrar(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatario_socio_id=9001).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 200
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    with pytest.raises(ValidationError, match="inmutable"):
        solicitud.delete()


@pytest.mark.django_db
def test_crear_borrador_con_multiples_socios(expediente_client):
    response = expediente_client.post(
        "/api/v1/expedientes/",
        {
            "tipo_accion": "SANCTION",
            "puntos": "-1.50",
            "motivo": "Falta colectiva",
            "destinatarios_socios_ids": [9001, 9002],
        },
        format="json",
    )
    assert response.status_code == 201
    assert response.data["destinatarios_socios_ids"] == [9001, 9002]
    solicitud = SolicitudT01.objects.get(pk=response.data["id"])
    assert solicitud.destinatarios_socios_ids == [9001, 9002]


@pytest.mark.django_db
def test_emitir_con_multiples_socios_congela_snapshots(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatarios_socios_ids=[9001, 9002]).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 200, response.data
    assert len(response.data["snapshots_destinatarios"]) == 2
    assert response.data["snapshots_destinatarios"][0]["socio_id"] == 9001
    assert response.data["snapshots_destinatarios"][0]["grupo"] == "G57"
    assert response.data["snapshots_destinatarios"][1]["socio_id"] == 9002
    assert response.data["snapshots_destinatarios"][1]["grupo"] == "G58"
    assert response.data["snapshots_destinatarios"][1]["subcomision"] is None
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    assert solicitud.estado == SolicitudT01.Estado.ISSUED
    assert len(solicitud.snapshot_emitido["destinatarios"]) == 2
    assert solicitud.snapshot_emitido["destinatarios"][0]["grupo"] == "G57"
    assert solicitud.snapshot_emitido["destinatarios"][1]["grupo"] == "G58"


@pytest.mark.django_db
def test_emitir_con_algun_socio_inexistente_en_lista_falla(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatarios_socios_ids=[9001, 9999]).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_emitir_con_algun_socio_inactivo_en_lista_falla(
    monkeypatch, padron_socio, expediente_client
):
    inactive = SimpleNamespace(**{**vars(padron_socio), "socio_id": 9002, "is_active": False})
    repo = SimpleNamespace(
        get_by_id=lambda s_id: padron_socio if s_id == 9001 else inactive if s_id == 9002 else None
    )
    monkeypatch.setattr("expedientes.serializers.get_padron_repository", lambda: repo)
    data = create_draft(expediente_client, destinatarios_socios_ids=[9001, 9002]).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_crear_borrador_con_socios_duplicados_falla(expediente_client):
    response = expediente_client.post(
        "/api/v1/expedientes/",
        {
            "tipo_accion": "SANCTION",
            "puntos": "-1.00",
            "motivo": "Motivo",
            "destinatarios_socios_ids": [9001, 9001],
        },
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_emitir_con_motivo_vacio_falla(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatarios_socios_ids=[9001], motivo="   ").data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_solicitud_emitida_inmutable_a_nivel_orm(padron_repo, expediente_client):
    data = create_draft(expediente_client, destinatarios_socios_ids=[9001]).data
    response = expediente_client.post(
        f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json"
    )
    assert response.status_code == 200
    solicitud = SolicitudT01.objects.get(pk=data["id"])
    solicitud.motivo = "Intento de alteración directa"
    with pytest.raises(ValidationError, match="inmutable"):
        solicitud.save()


@pytest.mark.django_db
@pytest.mark.parametrize("rol_autorizado", [Role.AUTORIDAD_SC, Role.REVISORES, Role.TD])
def test_roles_autorizados_pueden_crear_t01(rol_autorizado, make_socio, authenticate):
    socio = make_socio(legajo=f"50{rol_autorizado}", role=rol_autorizado)
    client = authenticate(socio)
    response = client.post(
        "/api/v1/expedientes/",
        {"tipo_accion": "MERIT", "puntos": "1.00", "motivo": "Reconocimiento institucional"},
        format="json",
    )
    assert response.status_code == 201


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("urgency", "points"),
    [("baja", "2.00"), ("normal", "99999999.99"), ("urgente", "1000.00"), ("urgente", "-1000.00")],
)
def test_t01_issues_with_original_urgency_and_requested_points(
    padron_repo, expediente_client: APIClient, urgency: str, points: str
) -> None:
    data = create_draft(
        expediente_client,
        destinatario_socio_id=9001,
        tipo_accion="SANCTION" if points.startswith("-") else "MERIT",
        puntos=points,
        urgencia=urgency,
    ).data
    assert data["urgencia"] == urgency
    assert expediente_client.get(f"/api/v1/expedientes/{data['id']}/").data["urgencia"] == urgency

    first = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert first.status_code == 200, first.data
    solicitud = SolicitudT01.objects.select_related("expediente").get(pk=data["id"])
    assert solicitud.expediente is not None
    assert solicitud.urgencia == urgency
    assert solicitud.expediente.urgencia == urgency
    assert solicitud.expediente.puntos == solicitud.puntos
    assert first.data["snapshot_emitido"]["urgencia"] == urgency

    second = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert second.status_code == 200
    assert second.data["snapshot_emitido"] == first.data["snapshot_emitido"]
    assert Expediente.objects.count() == 1


@pytest.mark.django_db
def test_t01_draft_updates_urgency_before_issuing(
    padron_repo, expediente_client: APIClient
) -> None:
    data = create_draft(expediente_client, destinatario_socio_id=9001, urgencia="urgente").data
    updated = expediente_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"urgencia": "baja"}, format="json"
    )
    assert updated.status_code == 200
    assert updated.data["urgencia"] == "baja"
    issued = expediente_client.post(f"/api/v1/expedientes/{data['id']}/emitir/", {}, format="json")
    assert issued.status_code == 200
    solicitud = SolicitudT01.objects.select_related("expediente").get(pk=data["id"])
    assert solicitud.expediente.urgencia == "baja"
    assert solicitud.snapshot_emitido["urgencia"] == "baja"
    assert solicitud.expediente.puntos == solicitud.puntos
    rejected = expediente_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"urgencia": "normal"}, format="json"
    )
    assert rejected.status_code == 400
    solicitud.refresh_from_db()
    assert solicitud.urgencia == "baja"


@pytest.mark.django_db
def test_t01_omitted_urgency_defaults_to_normal(expediente_client: APIClient) -> None:
    data = create_draft(expediente_client).data
    assert data["urgencia"] == "normal"
    assert SolicitudT01.objects.get(pk=data["id"]).urgencia == "normal"


@pytest.mark.django_db
@pytest.mark.parametrize("urgency", ["", None, "critica"])
def test_t01_rejects_invalid_urgency_on_create_and_update(
    expediente_client: APIClient, urgency: str | None
) -> None:
    response = expediente_client.post(
        "/api/v1/expedientes/", {"tipo_accion": "SANCTION", "urgencia": urgency}, format="json"
    )
    assert response.status_code == 400
    assert "urgencia" in response.data
    assert not SolicitudT01.objects.exists()

    data = create_draft(expediente_client, urgencia="urgente").data
    response = expediente_client.patch(
        f"/api/v1/expedientes/{data['id']}/", {"urgencia": urgency}, format="json"
    )
    assert response.status_code == 400
    assert "urgencia" in response.data
    assert SolicitudT01.objects.get(pk=data["id"]).urgencia == "urgente"


@pytest.mark.django_db
def test_gestion_expedientes_filtra_por_legajo_principal_y_adicional(make_socio, authenticate):
    operador = make_socio(legajo="82000", role=Role.CD)
    client = authenticate(operador)

    socio_buscado = make_socio(legajo="82001", role=Role.SOCIO)
    socio_otro = make_socio(legajo="82002", role=Role.SOCIO)

    principal = Expediente.objects.create(
        numero="EXP-8201/2026",
        socio=socio_buscado,
        motivo="Causa principal del socio buscado",
        puntos=-2,
    )
    principal.socios.add(socio_buscado)

    adicional = Expediente.objects.create(
        numero="EXP-8202/2026",
        socio=socio_otro,
        motivo="Causa compartida",
        puntos=-1,
    )
    adicional.socios.add(socio_otro, socio_buscado)

    ajeno = Expediente.objects.create(
        numero="EXP-8203/2026",
        socio=socio_otro,
        motivo="Causa ajena",
        puntos=-3,
    )
    ajeno.socios.add(socio_otro)

    response = client.get(
        "/api/v1/expedientes/gestion/",
        {"legajo": socio_buscado.legajo},
    )

    assert response.status_code == 200

    numeros = {item["numero"] for item in response.data}

    assert numeros == {
        principal.numero,
        adicional.numero,
    }
    assert ajeno.numero not in numeros


@pytest.mark.django_db
def test_gestion_expedientes_resuelve_legajo_institucional_por_usuario(make_socio, authenticate):
    operador = make_socio(legajo="82010", role=Role.CD)
    client = authenticate(operador)
    socio_local = make_socio(legajo="local-82011", role=Role.SOCIO)

    padron_socio = create_legacy_record(
        PadronSocio,
        nroSocio=98211,
        user_id=socio_local.user_id,
    )
    create_legacy_record(
        SocioEstudio,
        compositeKey=9821101,
        socio=padron_socio,
        nroLegajo=88211,
        codEspecialidad=1,
    )
    expediente = Expediente.objects.create(
        numero="EXP-8211/2026",
        socio=socio_local,
        motivo="Legajo institucional",
        puntos=-1,
    )
    expediente.socios.add(socio_local)

    response = client.get("/api/v1/expedientes/gestion/", {"legajo": "88211"})

    assert response.status_code == 200
    assert [item["numero"] for item in response.data] == [expediente.numero]


@pytest.mark.django_db
def test_gestion_y_board_exponen_anexo_de_solicitud_t01(
    padron_repo, expediente_client, make_socio, authenticate
):
    draft = create_draft(
        expediente_client,
        destinatario_socio_id=9001,
        anexo_fecha="2026-10-15",
        anexo_lugar="Sede Central AVEIT, Sala de Reuniones",
        anexo_relato="Relato circunstanciado del anexo de prueba.",
        anexo_testigos="María López (11201) - Testigo presencial",
    ).data
    emit_resp = expediente_client.post(
        f"/api/v1/expedientes/{draft['id']}/emitir/", {}, format="json"
    )
    assert emit_resp.status_code == 200, emit_resp.data
    numero = emit_resp.data["numero_expediente"]

    operador_td = make_socio(legajo="99101", role=Role.TD)
    td_client = authenticate(operador_td)

    gestion_resp = td_client.get("/api/v1/expedientes/gestion/")
    assert gestion_resp.status_code == 200
    items = (
        gestion_resp.data["results"]
        if isinstance(gestion_resp.data, dict)
        else gestion_resp.data
    )
    item = next(x for x in items if x["numero"] == numero)
    assert item["anexo_fecha"] == "2026-10-15"
    assert item["anexo_lugar"] == "Sede Central AVEIT, Sala de Reuniones"
    assert item["anexo_relato"] == "Relato circunstanciado del anexo de prueba."
    assert item["anexo_testigos"] == "María López (11201) - Testigo presencial"

    board_resp = td_client.get("/api/v1/expedientes/board/")
    assert board_resp.status_code == 200
    cases = [c for col in board_resp.data["columns"] for c in col["cases"]]
    board_item = next(x for x in cases if x["numero"] == numero)
    assert board_item["anexo_fecha"] == "2026-10-15"
    assert board_item["anexo_lugar"] == "Sede Central AVEIT, Sala de Reuniones"
    assert board_item["anexo_relato"] == "Relato circunstanciado del anexo de prueba."
    assert board_item["anexo_testigos"] == "María López (11201) - Testigo presencial"


@pytest.mark.django_db
def test_gestion_y_board_sin_solicitud_t01_devuelven_anexo_vacio(make_socio, authenticate):
    operador_td = make_socio(legajo="99102", role=Role.TD)
    td_client = authenticate(operador_td)
    socio = make_socio(legajo="99103", role=Role.SOCIO)
    expediente = Expediente.objects.create(
        numero="EXP-9910/2026",
        socio=socio,
        motivo="Inasistencia sin T01",
        puntos=-1,
    )
    expediente.socios.add(socio)

    gestion_resp = td_client.get("/api/v1/expedientes/gestion/")
    assert gestion_resp.status_code == 200
    items = (
        gestion_resp.data["results"]
        if isinstance(gestion_resp.data, dict)
        else gestion_resp.data
    )
    item = next(x for x in items if x["numero"] == expediente.numero)
    assert item["anexo_fecha"] is None
    assert item["anexo_lugar"] == ""
    assert item["anexo_relato"] == ""
    assert item["anexo_testigos"] == ""

    board_resp = td_client.get("/api/v1/expedientes/board/")
    assert board_resp.status_code == 200
    cases = [c for col in board_resp.data["columns"] for c in col["cases"]]
    board_item = next(x for x in cases if x["numero"] == expediente.numero)
    assert board_item["anexo_fecha"] is None
    assert board_item["anexo_lugar"] == ""
    assert board_item["anexo_relato"] == ""
    assert board_item["anexo_testigos"] == ""
