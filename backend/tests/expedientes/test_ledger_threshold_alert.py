"""Tests de integración entre LedgerService y alertas de umbral configurable (S5-06 / Spec 012)."""

from decimal import Decimal

import pytest
from django.core.cache import cache

from core.domain.system_parameters import UMBRAL_PREVENTIVO, UMBRAL_PREVENTIVO_ACTIVO
from core.services.system_parameters import SystemParameterService
from expedientes.models import (
    EstadoExpedienteEnum,
    Expediente,
    Resolucion,
    UrgenciaExpedienteEnum,
)
from expedientes.services.ledger_service import LedgerService
from notifications.models import EmailOutbox
from socios.models import Role


@pytest.mark.django_db
def test_registrar_resolucion_dispara_alerta_preventiva_por_umbral_configurable(make_socio):
    cache.clear()
    td_socio = make_socio(legajo="990100", role=Role.TD, social_year=6, numero_socio=990100)
    SystemParameterService.set(UMBRAL_PREVENTIVO, Decimal("-2.0"), user=td_socio.user)
    SystemParameterService.set(UMBRAL_PREVENTIVO_ACTIVO, True, user=td_socio.user)

    socio = make_socio(
        legajo="990101",
        numero_socio=990101,
        email="socio.umbral@aveit.test",
    )
    expediente = Expediente.objects.create(
        numero="9901/2026",
        titulo="Sanción de prueba umbral",
        socio=socio,
        motivo="Prueba de cruce de umbral preventivo configurable",
        puntos=Decimal("-2.00"),
        estado=EstadoExpedienteEnum.PENDIENTE_CORREOS,
        urgencia=UrgenciaExpedienteEnum.NORMAL,
    )
    expediente.socios.add(socio)

    resolucion = Resolucion.objects.create(
        expediente=expediente,
        version=1,
        plantilla_version="v1",
        numero_expediente_snapshot=expediente.numero,
        vistos="VISTO: Prueba de umbral.",
        considerandos="CONSIDERANDO: Prueba de umbral.",
        articulos_resolutivos="ARTÍCULO 1°.- Aplicar -2.00 pts.",
        puntos_finales=Decimal("-2.00"),
        created_by=td_socio.user,
    )

    LedgerService.registrar_resolucion(resolucion, td_socio.user)

    alertas = EmailOutbox.objects.filter(
        idempotency_key__startswith=f"threshold-alert-preventiva-{socio.pk}-"
    )
    assert alertas.count() == 1
    outbox = alertas.first()
    assert "ALERTA PREVENTIVA" in outbox.subject
    assert "990101" in outbox.subject
    assert "socio.umbral@aveit.test" in outbox.to
    assert outbox.metadata.get("saldo_anterior") == "0.00"
    assert outbox.metadata.get("saldo_nuevo") == "-2.00"
    assert outbox.metadata.get("tipo_alerta") == "PREVENTIVA"


@pytest.mark.django_db
def test_registrar_resolucion_no_duplica_alerta_si_ya_estaba_en_zona_preventiva(make_socio):
    cache.clear()
    td_socio = make_socio(legajo="990103", role=Role.TD, social_year=6, numero_socio=990103)
    SystemParameterService.set(UMBRAL_PREVENTIVO, Decimal("-2.0"), user=td_socio.user)
    SystemParameterService.set(UMBRAL_PREVENTIVO_ACTIVO, True, user=td_socio.user)

    socio = make_socio(
        legajo="990102",
        numero_socio=990102,
        email="socio.umbral2@aveit.test",
    )

    exp1 = Expediente.objects.create(
        numero="9902/2026",
        titulo="Primer cruce",
        socio=socio,
        motivo="Primer movimiento hacia -2",
        puntos=Decimal("-2.00"),
        estado=EstadoExpedienteEnum.PENDIENTE_CORREOS,
    )
    exp1.socios.add(socio)
    res1 = Resolucion.objects.create(
        expediente=exp1,
        version=1,
        plantilla_version="v1",
        numero_expediente_snapshot=exp1.numero,
        vistos="VISTO 1",
        considerandos="CONS 1",
        articulos_resolutivos="ART 1",
        puntos_finales=Decimal("-2.00"),
        created_by=td_socio.user,
    )
    LedgerService.registrar_resolucion(res1, td_socio.user)

    exp2 = Expediente.objects.create(
        numero="9903/2026",
        titulo="Segundo movimiento dentro de zona preventiva",
        socio=socio,
        motivo="Segundo movimiento hacia -3",
        puntos=Decimal("-1.00"),
        estado=EstadoExpedienteEnum.PENDIENTE_CORREOS,
    )
    exp2.socios.add(socio)
    res2 = Resolucion.objects.create(
        expediente=exp2,
        version=1,
        plantilla_version="v1",
        numero_expediente_snapshot=exp2.numero,
        vistos="VISTO 2",
        considerandos="CONS 2",
        articulos_resolutivos="ART 2",
        puntos_finales=Decimal("-1.00"),
        created_by=td_socio.user,
    )
    LedgerService.registrar_resolucion(res2, td_socio.user)

    alertas = EmailOutbox.objects.filter(
        idempotency_key__startswith=f"threshold-alert-preventiva-{socio.pk}-"
    )
    assert alertas.count() == 1
