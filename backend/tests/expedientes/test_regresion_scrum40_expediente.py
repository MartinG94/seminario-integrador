"""Regresión SCRUM-40 (S2-01): número único y correlativo e historial de los 6 estados.

Complementa `test_expediente_workflow.py` (concurrencia real en MySQL, apertura vía API)
con la matriz completa de transiciones y la protección de unicidad a nivel de base.
"""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from expedientes.models import (
    CambioEstadoExpediente,
    ConceptoExpedienteEnum,
    EstadoExpedienteEnum,
    Expediente,
    ExpedienteNumberSequence,
)
from expedientes.services.workflow_service import ExpedienteWorkflowService

pytestmark = pytest.mark.django_db

ESTADOS = list(EstadoExpedienteEnum.values)
SIGUIENTE = {
    actual.value: siguiente.value
    for actual, siguiente in ExpedienteWorkflowService.NEXT_STATE.items()
}
SALTOS_INVALIDOS = [
    (origen, destino)
    for origen in ESTADOS
    for destino in ESTADOS
    if SIGUIENTE.get(origen) != destino
]


@pytest.fixture
def socio(make_socio):
    return make_socio(legajo="40001")


def _expediente_en(estado: str, socio, numero: str) -> Expediente:
    expediente = Expediente.objects.create(
        numero=numero,
        socio=socio,
        motivo="Regresión SCRUM-40",
        estado=estado,
        concepto=ConceptoExpedienteEnum.TD,
        plazo_limite_at=timezone.now() - timedelta(seconds=1),
    )
    expediente.socios.add(socio)
    return expediente


def test_el_ciclo_tiene_exactamente_seis_estados_y_cinco_avances():
    assert len(ESTADOS) == 6
    assert len(SIGUIENTE) == 5
    assert EstadoExpedienteEnum.EMITIDO not in SIGUIENTE


@pytest.mark.parametrize(("origen", "destino"), SALTOS_INVALIDOS)
def test_toda_transicion_que_no_es_la_siguiente_se_rechaza_sin_dejar_rastro(socio, origen, destino):
    expediente = _expediente_en(origen, socio, numero="901/2026")

    with pytest.raises(ValidationError):
        ExpedienteWorkflowService.transition(
            expediente_id=expediente.pk,
            estado_nuevo=destino,
            actor="40000",
            motivo="Intento de salto",
        )

    expediente.refresh_from_db()
    assert expediente.estado == origen
    assert not CambioEstadoExpediente.objects.filter(expediente=expediente).exists()


def test_recorrido_completo_registra_actor_fecha_y_motivo_en_cada_paso(socio):
    expediente = _expediente_en(EstadoExpedienteEnum.CREADO, socio, numero="902/2026")

    for paso, estado in enumerate(ESTADOS[1:], start=1):
        if estado == EstadoExpedienteEnum.REVISION_RESOLUCION:
            Expediente.objects.filter(pk=expediente.pk).update(
                plazo_limite_at=timezone.now() - timedelta(seconds=1)
            )
        antes = timezone.now()
        ExpedienteWorkflowService.transition(
            expediente_id=expediente.pk,
            estado_nuevo=estado,
            actor=f"actor-{paso}",
            motivo=f"Motivo del paso {paso}",
        )
        cambio = CambioEstadoExpediente.objects.filter(expediente=expediente).latest(
            "fecha_hora", "id"
        )
        assert cambio.estado_nuevo == estado
        assert cambio.actor == f"actor-{paso}"
        assert cambio.motivo == f"Motivo del paso {paso}"
        assert cambio.fecha_hora >= antes - timedelta(seconds=1)

    expediente.refresh_from_db()
    assert expediente.estado == EstadoExpedienteEnum.EMITIDO
    assert CambioEstadoExpediente.objects.filter(expediente=expediente).count() == 5


@pytest.mark.parametrize("motivo", ["", "   "])
def test_transicion_sin_motivo_se_rechaza(socio, motivo):
    expediente = _expediente_en(EstadoExpedienteEnum.CREADO, socio, numero="903/2026")

    with pytest.raises(ValidationError):
        ExpedienteWorkflowService.transition(
            expediente_id=expediente.pk,
            estado_nuevo=EstadoExpedienteEnum.JUSTIFICANDO,
            actor="40000",
            motivo=motivo,
        )
    assert not CambioEstadoExpediente.objects.filter(expediente=expediente).exists()


def test_numeracion_correlativa_en_aperturas_sucesivas(socio):
    numeros = [
        ExpedienteWorkflowService.open_expediente(
            motivo=f"Apertura {i}", socio_ids=[socio.id], actor="40000"
        ).numero
        for i in range(5)
    ]

    secuencias = [int(numero.split("/")[0]) for numero in numeros]
    assert len(set(numeros)) == 5
    assert secuencias == list(range(secuencias[0], secuencias[0] + 5))
    assert all(numero.endswith(f"/{timezone.localdate().year}") for numero in numeros)


def test_reserva_saltea_numeros_ya_ocupados_por_datos_historicos(socio):
    anio = timezone.localdate().year
    ExpedienteNumberSequence.objects.update_or_create(year=anio, defaults={"last_value": 0})
    _expediente_en(EstadoExpedienteEnum.EMITIDO, socio, numero=f"1/{anio}")

    numero = ExpedienteWorkflowService.reserve_numero(anio)

    assert numero == f"2/{anio}"


def test_la_base_rechaza_un_numero_duplicado(socio):
    _expediente_en(EstadoExpedienteEnum.CREADO, socio, numero="904/2026")

    with pytest.raises(IntegrityError), transaction.atomic():
        Expediente.objects.create(numero="904/2026", socio=socio, motivo="Duplicado")
