"""Regresión SCRUM-54 (S4-04): apartamiento y suplencia conforme al Estatuto.

Complementa `test_tribunal_composition_*.py` con:
- la nómina de tres titulares y tres suplentes (4.º, 5.º y 6.º año) sin observaciones;
- la ausencia de cualquier ruta de recusación (Art. 93);
- la inmutabilidad de la composición estampada también frente a operaciones masivas.
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import Resolver404, resolve

from expedientes.domain.tribunal_composition import (
    ACTIVE_SOCIAL_YEARS,
    Condition,
    Member,
    compose,
    roster_issues,
)
from expedientes.models import ComposicionTribunal, IntegranteComposicion
from expedientes.services.tribunal_composition_service import TribunalCompositionService

NOMINA = tuple(
    Member(socio_id=anio * 10 + indice, social_year=anio, condition=condicion, label=f"{anio}{c}")
    for anio in ACTIVE_SOCIAL_YEARS
    for indice, (condicion, c) in enumerate(
        ((Condition.TITULAR, "T"), (Condition.SUPLENTE, "S")), start=1
    )
)


def _asientos(composicion) -> dict[int, int | None]:
    return {
        asiento.social_year: asiento.member.socio_id if asiento.member else None
        for asiento in composicion.seats
    }


def test_nomina_estatutaria_tiene_tres_titulares_y_tres_suplentes_uno_por_anio():
    titulares = [m for m in NOMINA if m.condition == Condition.TITULAR]
    suplentes = [m for m in NOMINA if m.condition == Condition.SUPLENTE]

    assert sorted(m.social_year for m in titulares) == [4, 5, 6]
    assert sorted(m.social_year for m in suplentes) == [4, 5, 6]
    assert roster_issues(NOMINA) == []


def test_cuerpo_sin_involucrados_lo_integran_los_tres_titulares():
    composicion = compose(NOMINA, involved_ids=set())

    assert _asientos(composicion) == {4: 41, 5: 51, 6: 61}
    assert not composicion.requires_ad_hoc


@pytest.mark.parametrize("anio", ACTIVE_SOCIAL_YEARS)
def test_titular_involucrado_se_aparta_y_asume_su_suplente(anio):
    composicion = compose(NOMINA, involved_ids={anio * 10 + 1})

    assert _asientos(composicion)[anio] == anio * 10 + 2
    assert [m.socio_id for m in composicion.separated] == [anio * 10 + 1]
    assert not composicion.requires_ad_hoc


def test_titular_y_suplente_del_mismo_anio_involucrados_requieren_ad_hoc():
    composicion = compose(NOMINA, involved_ids={41, 42})

    assert composicion.requires_ad_hoc
    assert _asientos(composicion)[4] is None
    assert any("Art. 95" in motivo for motivo in composicion.ad_hoc_reasons)


def test_tres_integrantes_involucrados_requieren_ad_hoc():
    composicion = compose(NOMINA, involved_ids={41, 51, 61})

    assert composicion.requires_ad_hoc


def test_integrante_con_otro_cargo_es_observado_por_incompatibilidad():
    con_cargo = Member(
        socio_id=99,
        social_year=5,
        condition=Condition.TITULAR,
        label="Vocal con cargo",
        other_position="Comisión Directiva",
    )
    nomina = tuple(m for m in NOMINA if m.socio_id != 51) + (con_cargo,)

    assert any("incompatible" in obs for obs in roster_issues(nomina))


@pytest.mark.parametrize(
    "ruta",
    [
        "/api/v1/expedientes/1/recusacion/",
        "/api/v1/expedientes/1/recusaciones/",
        "/api/v1/expedientes/1/composicion/recusar/",
    ],
)
def test_no_existe_ninguna_ruta_de_recusacion(ruta):
    """Art. 93: la recusación está prohibida; el apartamiento es de pleno derecho."""
    with pytest.raises(Resolver404):
        resolve(ruta)


@pytest.mark.django_db
def test_composicion_estampada_es_inmutable_incluso_en_forma_masiva(
    causal_expediente, tribunal_nomina
):
    causal_expediente.socios.add(tribunal_nomina["t4"])
    composicion = TribunalCompositionService.stamp_for_resolution(causal_expediente)
    integrantes = IntegranteComposicion.objects.filter(composicion=composicion)
    firmas = list(integrantes.values_list("socio_id", flat=True))

    with pytest.raises(ValidationError):
        ComposicionTribunal.objects.filter(pk=composicion.pk).update(apartados=[])
    with pytest.raises(ValidationError):
        ComposicionTribunal.objects.filter(pk=composicion.pk).delete()
    with pytest.raises(ValidationError):
        integrantes.update(socio=tribunal_nomina["t4"])
    with pytest.raises(ValidationError):
        integrantes.delete()

    composicion.refresh_from_db()
    assert composicion.apartados[0]["socio_id"] == tribunal_nomina["t4"].id
    assert list(integrantes.values_list("socio_id", flat=True)) == firmas
    assert tribunal_nomina["t4"].id not in firmas


@pytest.mark.django_db
def test_estampar_dos_veces_devuelve_la_misma_composicion(causal_expediente, tribunal_nomina):
    primera = TribunalCompositionService.stamp_for_resolution(causal_expediente)
    causal_expediente.socios.add(tribunal_nomina["t5"])

    segunda = TribunalCompositionService.stamp_for_resolution(causal_expediente)

    assert segunda.pk == primera.pk
    assert tribunal_nomina["t5"].id in segunda.integrantes.values_list("socio_id", flat=True)
