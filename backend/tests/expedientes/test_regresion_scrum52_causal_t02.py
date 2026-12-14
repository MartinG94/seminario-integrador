"""Regresión SCRUM-52 (S4-02): resolver la causal T02 con fundamento trazable.

Complementa `test_causal_resolution_*.py` con:
- la exigencia de fundamento al rechazar o apartarse de la regla (flujo sin puntaje final);
- la conservación de autor, fecha y versión frente a operaciones masivas del ORM;
- la verificación de que el descargo presentado no cambia al decidir.
"""

import pytest
from django.core.exceptions import ValidationError

from expedientes.domain.causal_resolution import MIN_GROUNDS_LENGTH, CausalDecision
from expedientes.models import DecisionCausalDescargo, DescargoExpediente
from expedientes.services.causal_resolution_service import (
    CausalResolutionService,
    CausalResolutionValidationError,
)
from socios.models import Role

pytestmark = pytest.mark.django_db

FUNDAMENTO = "El certificado no acredita la fecha de la inasistencia denunciada."


def _decidir(descargo, user, decision, fundamento=""):
    return CausalResolutionService.decide(
        expediente_id=descargo.expediente_id,
        descargo_id=descargo.id,
        decision=decision,
        fundamento=fundamento,
        evidencia_ids=None,
        user=user,
    )


@pytest.mark.parametrize("fundamento", ["", "   ", "x" * (MIN_GROUNDS_LENGTH - 1)])
def test_rechazar_sin_fundamento_suficiente_se_impide(causal_descargo, causal_vocal, fundamento):
    with pytest.raises(CausalResolutionValidationError):
        _decidir(causal_descargo, causal_vocal.user, CausalDecision.REJECTED, fundamento)
    assert not DecisionCausalDescargo.objects.exists()


def test_apartarse_de_la_regla_sin_fundamento_se_impide(causal_descargo, causal_vocal):
    """Sin comprobante vigente la regla sugiere rechazar: aceptar exige fundamento."""
    with pytest.raises(CausalResolutionValidationError):
        _decidir(causal_descargo, causal_vocal.user, CausalDecision.ACCEPTED, "")


def test_decision_conforme_a_la_regla_con_evidencia_no_exige_fundamento(
    causal_descargo, causal_evidencia, causal_vocal
):
    decision = _decidir(causal_descargo, causal_vocal.user, CausalDecision.ACCEPTED, "")

    assert decision.se_aparta_de_regla is False
    assert decision.evidencias_valoradas[0]["id"] == str(causal_evidencia.id)


def test_cada_decision_conserva_autor_fecha_y_version(causal_descargo, causal_vocal, make_socio):
    otro_vocal = make_socio(legajo="76003", role=Role.TD, social_year=6)

    primera = _decidir(causal_descargo, causal_vocal.user, CausalDecision.REJECTED, FUNDAMENTO)
    segunda = _decidir(causal_descargo, otro_vocal.user, CausalDecision.REJECTED, FUNDAMENTO)

    primera.refresh_from_db()
    assert (primera.version, segunda.version) == (1, 2)
    assert primera.autor_legajo == causal_vocal.legajo
    assert segunda.autor_legajo == otro_vocal.legajo
    assert primera.created_at <= segunda.created_at
    assert primera.fundamento == FUNDAMENTO


def test_decision_registrada_no_se_altera_ni_por_instancia_ni_en_forma_masiva(
    causal_descargo, causal_vocal
):
    decision = _decidir(causal_descargo, causal_vocal.user, CausalDecision.REJECTED, FUNDAMENTO)
    consulta = DecisionCausalDescargo.objects.filter(pk=decision.pk)

    decision.fundamento = "Reescritura"
    with pytest.raises(ValidationError):
        decision.save()
    with pytest.raises(ValidationError):
        decision.delete()
    with pytest.raises(ValidationError):
        consulta.update(autor_legajo="99999", version=7)
    with pytest.raises(ValidationError):
        consulta.delete()
    with pytest.raises(ValidationError):
        DecisionCausalDescargo.objects.bulk_update([decision], ["fundamento"])

    original = consulta.get()
    assert (original.autor_legajo, original.version, original.fundamento) == (
        causal_vocal.legajo,
        1,
        FUNDAMENTO,
    )


def test_decidir_no_modifica_el_descargo_presentado(causal_descargo, causal_vocal):
    campos = ("tipo", "causal", "texto", "archivo", "presentado_at", "socio_id")
    antes = {campo: getattr(causal_descargo, campo) for campo in campos}

    decision = _decidir(causal_descargo, causal_vocal.user, CausalDecision.REJECTED, FUNDAMENTO)

    despues = DescargoExpediente.objects.get(pk=causal_descargo.pk)
    assert {campo: getattr(despues, campo) for campo in campos} == antes
    assert decision.descargo_snapshot["texto"] == antes["texto"]
    assert decision.descargo_snapshot["causal"] == antes["causal"]
