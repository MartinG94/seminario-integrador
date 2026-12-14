"""Regresión SCRUM-70 (PB-02): apelación y adecuación del T01.

Complementa `test_t01_appeal_*.py` recorriendo el circuito completo:
plazo configurado por el ADMIN -> apelación por el canal aprobado -> adecuación en el
debate -> resolución final, verificando que la versión original y el historial se
conservan (incluso frente a operaciones masivas del ORM).
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from rest_framework import status

from expedientes.models import (
    AdecuacionT01,
    ApelacionT01,
    EstadoExpedienteEnum,
    Expediente,
    PeriodoApelacion,
    SolicitudT01,
)
from expedientes.services.t01_appeal_service import T01AppealForbidden, T01AppealService
from expedientes.services.workflow_service import ExpedienteWorkflowService
from notifications.models import EmailOutbox
from socios.models import Role

pytestmark = pytest.mark.django_db

APELACION = "No estuve presente en el laboratorio ese día; hay testigos del hecho."
MOTIVOS = "El debate acreditó que la falta fue compartida con un tercer socio."


@pytest.fixture
def admin_client(make_socio, authenticate):
    return authenticate(make_socio(legajo="70900", role=Role.ADMIN))


@pytest.fixture
def vocal(make_socio):
    return make_socio(legajo="70901", role=Role.TD, social_year=6)


def _abrir_apelacion(expediente: Expediente) -> Expediente:
    return ExpedienteWorkflowService.transition(
        expediente_id=expediente.pk,
        estado_nuevo=EstadoExpedienteEnum.JUSTIFICANDO,
        actor="tribunal",
        motivo="Apertura del período de apelación",
    )


def test_el_plazo_de_apelacion_configurado_por_el_admin_rige_los_periodos(
    admin_client, t01_expediente, t01_involucrados
):
    respuesta = admin_client.put(
        "/api/v1/admin/parametros/plazo_apelacion_dias_habiles/", {"valor": 3}, format="json"
    )
    assert respuesta.status_code == status.HTTP_200_OK

    _abrir_apelacion(t01_expediente)

    periodos = PeriodoApelacion.objects.filter(expediente=t01_expediente)
    assert {p.socio_id for p in periodos} == {s.id for s in t01_involucrados}
    assert {p.dias_habiles for p in periodos} == {3}


def test_la_apelacion_solo_ingresa_por_el_canal_del_socio_involucrado(
    api_client, t01_expediente, t01_involucrados, make_socio
):
    expediente = _abrir_apelacion(t01_expediente)
    url = f"/api/v1/expedientes/{expediente.pk}/apelacion/"

    api_client.force_authenticate(make_socio(legajo="70902").user)
    ajeno = api_client.post(url, {"texto": APELACION}, format="json")
    api_client.force_authenticate(t01_involucrados[0].user)
    propio = api_client.post(url, {"texto": APELACION}, format="json")

    assert ajeno.status_code == status.HTTP_403_FORBIDDEN
    assert propio.status_code == status.HTTP_201_CREATED
    assert ApelacionT01.objects.filter(expediente=expediente).count() == 1
    destinos = {m.to[0] for m in EmailOutbox.objects.all()}
    assert t01_involucrados[0].email in destinos


def test_circuito_completo_conserva_original_y_trazabilidad_hasta_la_resolucion(
    t01_expediente, t01_involucrados, t01_solicitante, vocal, make_socio
):
    expediente = _abrir_apelacion(t01_expediente)
    T01AppealService.present_appeal(
        expediente_id=expediente.pk, user=t01_involucrados[0].user, texto=APELACION
    )
    Expediente.objects.filter(pk=expediente.pk).update(
        estado=EstadoExpedienteEnum.REVISION_RESOLUCION
    )
    tercero = make_socio(legajo="70903")
    EmailOutbox.objects.all().delete()

    T01AppealService.adjust(
        expediente_id=expediente.pk,
        user=vocal.user,
        puntos=Decimal("-1"),
        socio_ids=[t01_involucrados[0].id, tercero.id],
        motivos=MOTIVOS,
        reabrir_plazo=False,
    )

    # El debate adecua puntos e involucrados sin borrar la versión original.
    expediente.refresh_from_db()
    solicitud = SolicitudT01.objects.get(expediente=expediente)
    assert expediente.puntos == Decimal("-1")
    assert set(expediente.socios.values_list("pk", flat=True)) == {
        t01_involucrados[0].id,
        tercero.id,
    }
    assert solicitud.puntos == Decimal("-2")
    assert solicitud.snapshot_emitido["puntos"] == "-2.00"

    # Notifica los motivos al solicitante y a los solicitados (originales y nuevos).
    correos = list(EmailOutbox.objects.all())
    destinos = {m.to[0] for m in correos}
    assert t01_solicitante.email in destinos
    assert {s.email for s in t01_involucrados} <= destinos
    assert all(MOTIVOS in m.body_text for m in correos)

    # La resolución final conserva la trazabilidad completa.
    for estado in (
        EstadoExpedienteEnum.ESPERA_RESOLUCION,
        EstadoExpedienteEnum.PENDIENTE_CORREOS,
    ):
        ExpedienteWorkflowService.transition(
            expediente_id=expediente.pk, estado_nuevo=estado, actor="tribunal", motivo="Avance"
        )
    historial = T01AppealService.history(expediente_id=expediente.pk, user=vocal.user)

    assert historial["original"]["snapshot"]["puntos"] == "-2.00"
    assert [a["texto"] for a in historial["apelaciones"]] == [APELACION]
    assert [a["version"] for a in historial["adecuaciones"]] == [1]
    assert historial["adecuaciones"][0]["puntos_anteriores"] == "-2.00"
    assert historial["adecuaciones"][0]["puntos_nuevos"] == "-1.00"


def test_el_historial_del_t01_no_admite_modificaciones_masivas(
    t01_expediente, t01_involucrados, vocal
):
    expediente = _abrir_apelacion(t01_expediente)
    T01AppealService.present_appeal(
        expediente_id=expediente.pk, user=t01_involucrados[0].user, texto=APELACION
    )
    Expediente.objects.filter(pk=expediente.pk).update(
        estado=EstadoExpedienteEnum.REVISION_RESOLUCION
    )
    T01AppealService.adjust(
        expediente_id=expediente.pk,
        user=vocal.user,
        puntos=Decimal("-1"),
        socio_ids=[s.id for s in t01_involucrados],
        motivos=MOTIVOS,
        reabrir_plazo=False,
    )

    for modelo, cambios in (
        (ApelacionT01, {"texto": "Reescrita"}),
        (AdecuacionT01, {"motivos": "Reescritos"}),
        (PeriodoApelacion, {"dias_habiles": 30}),
    ):
        consulta = modelo.objects.filter(expediente=expediente)
        with pytest.raises(ValidationError):
            consulta.update(**cambios)
        with pytest.raises(ValidationError):
            consulta.delete()

    assert ApelacionT01.objects.get(expediente=expediente).texto == APELACION
    assert AdecuacionT01.objects.get(expediente=expediente).motivos == MOTIVOS


def test_un_tercero_no_consulta_el_historial(t01_expediente, make_socio):
    with pytest.raises(T01AppealForbidden):
        T01AppealService.history(
            expediente_id=t01_expediente.pk, user=make_socio(legajo="70904").user
        )
