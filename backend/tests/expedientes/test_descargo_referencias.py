"""Tests de expedientes referenciados en descargos (PO 4)."""

import pytest

from expedientes.models import (
    DescargoExpediente,
    EstadoExpedienteEnum,
    Expediente,
    TipoDescargoEnum,
)
from expedientes.serializers import (
    DescargoExpedienteSerializer,
    ExpedienteListSerializer,
    PresentarDescargoSerializer,
)
from socios.models import Role


@pytest.mark.django_db
class TestDescargoExpedientesReferenciados:
    """Validación y serialización de expedientes_referenciados en descargos."""

    def test_descargo_model_defaults_to_empty_list(self, make_socio):
        socio = make_socio(legajo="92001", role=Role.SOCIO)
        exp = Expediente.objects.create(
            numero="9201/2026",
            socio=socio,
            motivo="Inasistencia",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        descargo = DescargoExpediente.objects.create(
            expediente=exp,
            socio=socio,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Descargo sin antecedentes.",
        )
        assert descargo.expedientes_referenciados == []

    def test_presentar_descargo_serializer_accepts_emitted_ids_and_numbers(self, make_socio):
        socio = make_socio(legajo="92002", role=Role.SOCIO)
        emitido_1 = Expediente.objects.create(
            numero="101/2026",
            titulo="Antecedente 1",
            socio=socio,
            motivo="Causa previa 1",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        emitido_2 = Expediente.objects.create(
            numero="102/2026",
            titulo="Antecedente 2",
            socio=socio,
            motivo="Causa previa 2",
            estado=EstadoExpedienteEnum.EMITIDO,
        )

        # Por IDs enteros y número canónico
        ser = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Invoco precedentes emitidos.",
                "expedientes_referenciados": [emitido_1.pk, "EXP-0102/2026"],
            }
        )
        assert ser.is_valid(), ser.errors
        assert ser.validated_data["expedientes_referenciados"] == [emitido_1.pk, emitido_2.pk]

        # Opcional -> default []
        ser_empty = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Sin referencias.",
            }
        )
        assert ser_empty.is_valid(), ser_empty.errors
        assert ser_empty.validated_data["expedientes_referenciados"] == []

    def test_presentar_descargo_serializer_rejects_non_emitted_missing_or_duplicate(
        self, make_socio
    ):
        socio = make_socio(legajo="92003", role=Role.SOCIO)
        no_emitido = Expediente.objects.create(
            numero="103/2026",
            socio=socio,
            motivo="En trámite",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        emitido = Expediente.objects.create(
            numero="104/2026",
            socio=socio,
            motivo="Resuelto",
            estado=EstadoExpedienteEnum.EMITIDO,
        )

        # No emitido
        ser_no_emitido = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Referencia inválida",
                "expedientes_referenciados": [no_emitido.pk],
            }
        )
        assert not ser_no_emitido.is_valid()
        assert "expedientes_referenciados" in ser_no_emitido.errors

        # Inexistente
        ser_missing = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Referencia inexistente",
                "expedientes_referenciados": [999999],
            }
        )
        assert not ser_missing.is_valid()
        assert "expedientes_referenciados" in ser_missing.errors

        # Duplicado
        ser_dup = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Referencia duplicada",
                "expedientes_referenciados": [emitido.pk, emitido.pk],
            }
        )
        assert not ser_dup.is_valid()
        assert "expedientes_referenciados" in ser_dup.errors

    def test_serializers_expose_referencias_y_detalle(self, make_socio):
        socio = make_socio(legajo="92004", role=Role.SOCIO)
        antecedente = Expediente.objects.create(
            numero="105/2026",
            titulo="Caso testigo previo",
            socio=socio,
            motivo="Antecedente resuelto",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        exp = Expediente.objects.create(
            numero="106/2026",
            titulo="Causa actual",
            socio=socio,
            motivo="Causa en trámite",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        exp.socios.add(socio)
        descargo = DescargoExpediente.objects.create(
            expediente=exp,
            socio=socio,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Me remito al caso testigo.",
            expedientes_referenciados=[antecedente.pk],
        )

        # DescargoExpedienteSerializer
        d_data = DescargoExpedienteSerializer(descargo).data
        assert d_data["expedientes_referenciados"] == [antecedente.pk]
        assert len(d_data["expedientes_referenciados_detalle"]) == 1
        assert d_data["expedientes_referenciados_detalle"][0]["id"] == antecedente.pk

        # ExpedienteListSerializer (usado en mis-expedientes y detalle)
        class _DummyReq:
            user = socio.user

        exp_data = ExpedienteListSerializer(
            exp, context={"request": _DummyReq(), "es_mis_expedientes": True}
        ).data
        assert exp_data["descargo_expedientes_referenciados"] == [antecedente.pk]
        assert len(exp_data["descargo_expedientes_referenciados_detalle"]) == 1
        assert exp_data["descargos"][0]["expedientes_referenciados"] == [antecedente.pk]
        assert len(exp_data["descargos"][0]["expedientes_referenciados_detalle"]) == 1
