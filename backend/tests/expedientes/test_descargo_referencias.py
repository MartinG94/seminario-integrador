"""Tests de expedientes referenciados en descargos (PO 4)."""

import pytest

from expedientes.models import (
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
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
        Resolucion.objects.create(
            expediente=emitido_1,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=emitido_1.numero,
            created_by=socio.user,
        )
        emitido_2 = Expediente.objects.create(
            numero="102/2026",
            titulo="Antecedente 2",
            socio=socio,
            motivo="Causa previa 2",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=emitido_2,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=emitido_2.numero,
            created_by=socio.user,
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
        Resolucion.objects.create(
            expediente=emitido,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=emitido.numero,
            created_by=socio.user,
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
        Resolucion.objects.create(
            expediente=antecedente,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot=antecedente.numero,
            created_by=socio.user,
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
        assert exp_data["descargos"][0]["expedientes_referenciados_detalle"][0]["motivo"] == ""

    def test_conf02_rechaza_emitido_sin_resolucion_publicada_y_oculta_motivo_al_socio(
        self, make_socio
    ):
        socio = make_socio(legajo="92005", role=Role.SOCIO)
        td = make_socio(legajo="92006", role=Role.TD, social_year=5)

        emitido_sin_resolucion = Expediente.objects.create(
            numero="107/2026",
            titulo="Sin resolución publicada",
            socio=socio,
            motivo="Motivo interno reservado sin resolución",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        antecedente_publicado = Expediente.objects.create(
            numero="108/2026",
            titulo="Inasistencia con certificado médico de internación",
            socio=socio,
            motivo="Motivo completo secreto que no debe filtrarse al socio",
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        Resolucion.objects.create(
            expediente=antecedente_publicado,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="108/2026",
            reglamentos_respaldantes=["Art. 83 R.I."],
            created_by=td.user,
        )
        exp = Expediente.objects.create(
            numero="109/2026",
            socio=socio,
            motivo="Causa actual",
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        exp.socios.add(socio)

        ser_sin_res = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Referencia sin resolución.",
                "expedientes_referenciados": [emitido_sin_resolucion.pk],
            },
            context={"expediente": exp},
        )
        assert not ser_sin_res.is_valid()
        assert "expedientes_referenciados" in ser_sin_res.errors

        ser_self = PresentarDescargoSerializer(
            data={
                "tipo": TipoDescargoEnum.T03_EXTRAORDINARIO,
                "texto": "Autorreferencia.",
                "expedientes_referenciados": [exp.pk],
            },
            context={"expediente": exp},
        )
        assert not ser_self.is_valid()
        assert "expedientes_referenciados" in ser_self.errors

        DescargoExpediente.objects.create(
            expediente=exp,
            socio=socio,
            tipo=TipoDescargoEnum.T03_EXTRAORDINARIO,
            texto="Invoco antecedente publicado.",
            expedientes_referenciados=[antecedente_publicado.pk],
        )

        class _Req:
            def __init__(self, user):
                self.user = user

        # Socio recibe tarjeta sanitizada (sin motivo crudo ni datos médicos)
        data_socio = ExpedienteListSerializer(
            exp, context={"request": _Req(socio.user), "es_mis_expedientes": True}
        ).data
        card_socio = data_socio["descargo_expedientes_referenciados_detalle"][0]
        assert card_socio["motivo"] == ""
        assert "Motivo completo secreto" not in str(card_socio)
        assert "internación" not in card_socio["titulo"].lower()
        assert card_socio["reglamento_invocado"] == "Art. 83 R.I."

        # TD en gestión conserva ficha interna completa
        data_td = ExpedienteListSerializer(exp, context={"request": _Req(td.user)}).data
        card_td = data_td["descargos"][0]["expedientes_referenciados_detalle"][0]
        assert card_td["motivo"] == "Motivo completo secreto que no debe filtrarse al socio"
