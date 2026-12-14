"""Pruebas de regresión para la unificación de plantillas HTML institucionales.

Verifica que todos los correos del sistema —incluidos los previamente en texto plano y
los de dominio puro— generen `body_html` mediante `render_institutional_email_html`,
con escape seguro contra XSS y sin alterar `body_text` ni `idempotency_key`.
"""

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

import pytest

from expedientes.domain.opening_policy import OpeningNotificationTemplate
from expedientes.domain.tribunal_composition import Condition, Member
from expedientes.models import (
    AdecuacionT01,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
    SolicitudT01,
)
from expedientes.services.exclusion_service import ExclusionInvolucradoService
from expedientes.services.resolution_service import (
    despachar_notificaciones_resolucion_emitida_con_estado,
)
from expedientes.services.t01_appeal_service import T01AppealService
from expedientes.services.tribunal_composition_service import TribunalCompositionService
from expedientes.services.tribunal_roster import Roster, RosterEntry
from notifications.html_renderer import render_institutional_email_html
from notifications.models import EmailOutbox
from ranking.domain.threshold_alerts import (
    AlertaSanitizer,
    ThresholdAlertEngine,
    ThresholdAlertNotificationService,
)
from socios.models import Role


def _assert_unified_html(body_html: str | None, *, expected_subtitle: str) -> None:
    assert body_html is not None
    assert body_html.startswith("<!DOCTYPE html>")
    assert "A.V.E.I.T. — Tribunal de Disciplina" in body_html
    assert expected_subtitle in body_html
    assert "Asociación Vocacional de Estudiantes e Ingenieros Tecnológicos — UTN FRC" in body_html


def test_pure_html_renderer_escapes_html_and_preserves_structure() -> None:
    rendered = render_institutional_email_html(
        subtitle="Prueba <script>x</script>",
        greeting="Estimado/a <b>Socio</b>:",
        intro_paragraphs=["Introducción institucional."],
        detail_rows=[("Expediente", "EXP-0001/2026", None)],
        cta_label="Ir",
        cta_url='https://aveit.test/" onclick="bad()',
    )

    _assert_unified_html(rendered, expected_subtitle="Prueba &lt;script&gt;x&lt;/script&gt;")
    assert "<script>" not in rendered
    assert "<b>Socio</b>" not in rendered
    assert '" onclick="bad()' not in rendered


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "/ruta/relativa",
    ],
)
def test_pure_html_renderer_omits_unsafe_cta_url(unsafe_url: str) -> None:
    rendered = render_institutional_email_html(
        subtitle="Validación CTA",
        greeting="Estimado/a Socio:",
        intro_paragraphs=["Cuerpo de prueba."],
        cta_label="Abrir",
        cta_url=unsafe_url,
    )

    _assert_unified_html(rendered, expected_subtitle="Validación CTA")
    assert "Abrir" not in rendered
    assert "<a href=" not in rendered


def test_pure_html_renderer_sanitizes_invalid_colors() -> None:
    rendered = render_institutional_email_html(
        subtitle="Validación Colores",
        greeting="Estimado/a Socio:",
        intro_paragraphs=["Cuerpo de prueba."],
        detail_rows=[
            ("Válido", "OK", "#1a2b3c"),
            ("Inyección", "Ignorado", "#000; background: url(https://evil.test)"),
            ("Nombre CSS", "Ignorado", "red"),
        ],
        accent_color="red; position: fixed",
    )

    _assert_unified_html(rendered, expected_subtitle="Validación Colores")
    assert "#0b3c5d" in rendered
    assert "position: fixed" not in rendered
    assert "color: #1a2b3c;" in rendered
    assert "evil.test" not in rendered
    assert "color: red;" not in rendered


def test_opening_template_uses_unified_institutional_html() -> None:
    now = datetime(2026, 12, 8, 12, 0, tzinfo=dt_timezone.utc)
    payload = OpeningNotificationTemplate.render(
        expediente_numero="EXP-0042/2026",
        socio_nombre="Ana Pérez",
        motivo_caratula="Incumplimiento reglamentario",
        plazo_inicio_at=now,
        plazo_limite_at=now + timedelta(days=5),
        frontend_url="https://tribunal.aveit.utn.edu.ar",
        expediente_id=42,
        socio_id=10,
    )

    _assert_unified_html(
        payload.body_html,
        expected_subtitle="Cédula de Notificación de Apertura de Expediente",
    )
    assert "EXP-0042/2026" in payload.body_html
    assert "https://tribunal.aveit.utn.edu.ar/mis-expedientes/42" in payload.body_html
    assert "Incumplimiento reglamentario" not in payload.body_html


def test_threshold_alert_payload_uses_unified_html_without_django() -> None:
    resultado = ThresholdAlertEngine.evaluar_cruce(
        socio_id=10,
        numero_socio=11779,
        saldo_anterior=Decimal("-8.00"),
        saldo_nuevo=Decimal("-10.00"),
        socio_email="socio@aveit.test",
    )
    assert resultado.alerta_generada is not None
    alerta = resultado.alerta_generada

    payload = ThresholdAlertNotificationService.construir_payload_outbox(
        alerta, socio_nombre="Diego Sánchez"
    )

    _assert_unified_html(
        payload["body_html"],
        expected_subtitle="Alerta Crítica de Saldo Reglamentario",
    )
    assert "11779" in payload["body_html"]
    assert "#b71c1c" in payload["body_html"]


@pytest.mark.django_db
def test_exclusion_emails_include_unified_html_for_socio_and_solicitante(make_socio) -> None:
    solicitante = make_socio(legajo="81001", numero_socio=81001, role=Role.CD)
    imputado = make_socio(legajo="81002", numero_socio=81002, role=Role.SOCIO)
    solicitud = SolicitudT01.objects.create(
        solicitante=solicitante,
        destinatario_socio_id=imputado.pk,
        destinatarios_socios_ids=[imputado.pk],
        tipo_accion="SANCTION",
        puntos=Decimal("-1.00"),
        titulo="Falta de prueba",
        motivo="Detalle de prueba",
    )
    expediente = Expediente.objects.create(
        numero="EXP-9101/2026",
        socio=imputado,
        solicitud_t01=solicitud,
        puntos=Decimal("-1.00"),
        estado=EstadoExpedienteEnum.JUSTIFICANDO,
    )

    with patch("expedientes.services.exclusion_service.EmailDispatcherService.dispatch"):
        ExclusionInvolucradoService._despachar_notificaciones_exclusion(
            expediente=expediente,
            socio=imputado,
            motivo="Error de identificación <script>x</script>",
        )

    outbox_socio = EmailOutbox.objects.get(
        idempotency_key=f"exclusion-expediente-{expediente.id}-socio-{imputado.id}-notif"
    )
    outbox_sol = EmailOutbox.objects.get(
        idempotency_key=f"exclusion-expediente-{expediente.id}-solicitante-socio-{imputado.id}"
    )

    _assert_unified_html(
        outbox_socio.body_html,
        expected_subtitle="Exclusión Fundada de Expediente Disciplinario",
    )
    assert "<script>" not in outbox_socio.body_html
    assert "&lt;script&gt;" in outbox_socio.body_html

    _assert_unified_html(
        outbox_sol.body_html,
        expected_subtitle="Notificación de Exclusión de Socio Imputado",
    )
    assert "81002" in outbox_sol.body_html


@pytest.mark.django_db
def test_resolution_emission_emails_include_unified_html_for_socio_cd_and_td(make_socio) -> None:
    imputado = make_socio(legajo="82001", numero_socio=82001, role=Role.SOCIO)
    td_user = make_socio(legajo="82002", numero_socio=82002, role=Role.TD, social_year=5)
    expediente = Expediente.objects.create(
        numero="EXP-9201/2026",
        socio=imputado,
        puntos=Decimal("-2.00"),
        estado=EstadoExpedienteEnum.EMITIDO,
    )
    expediente.socios.add(imputado)
    resolucion = Resolucion.objects.create(
        expediente=expediente,
        estado=EstadoResolucionEnum.ISSUED,
        vistos="Visto el Reglamento Interno.",
        considerandos="Considerando las actuaciones.",
        articulos_resolutivos="Art. 1: Aplicar sanción.",
        puntos_finales=Decimal("-2.00"),
        medidas=["Sanción disciplinaria"],
        contenido_hash="a" * 64,
        created_by=td_user.user,
    )

    with patch(
        "expedientes.services.resolution_service.EmailDispatcherService.dispatch",
        return_value=True,
    ):
        despachados, hubo_fallo = despachar_notificaciones_resolucion_emitida_con_estado(resolucion)

    assert not hubo_fallo
    assert len(despachados) == 3

    by_tipo = {item.metadata["tipo"]: item for item in despachados}
    _assert_unified_html(
        by_tipo["EMISION_RESOLUCION"].body_html,
        expected_subtitle="Emisión de Resolución Oficial",
    )
    _assert_unified_html(
        by_tipo["EMISION_RESOLUCION_CD"].body_html,
        expected_subtitle="Notificación a Comisión Directiva — Resolución Emitida",
    )
    _assert_unified_html(
        by_tipo["EMISION_RESOLUCION_TD"].body_html,
        expected_subtitle="Perfeccionamiento de Resolución Colegiada",
    )
    for item in despachados:
        AlertaSanitizer.assert_no_sensitive_data(item.body_html or "")


@pytest.mark.django_db
def test_t01_adjustment_emails_include_unified_html(make_socio) -> None:
    solicitante = make_socio(legajo="83001", numero_socio=83001, role=Role.CD)
    imputado = make_socio(legajo="83002", numero_socio=83002, role=Role.SOCIO)
    td_user = make_socio(legajo="83003", numero_socio=83003, role=Role.TD, social_year=5)
    solicitud = SolicitudT01.objects.create(
        solicitante=solicitante,
        destinatario_socio_id=imputado.pk,
        destinatarios_socios_ids=[imputado.pk],
        tipo_accion="SANCTION",
        puntos=Decimal("-3.00"),
        titulo="Causa apelada",
        motivo="Relato inicial",
    )
    expediente = Expediente.objects.create(
        numero="EXP-9301/2026",
        socio=imputado,
        solicitud_t01=solicitud,
        puntos=Decimal("-1.00"),
        estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
    )
    adecuacion = AdecuacionT01.objects.create(
        expediente=expediente,
        version=1,
        puntos_anteriores=Decimal("-3.00"),
        puntos_nuevos=Decimal("-1.00"),
        socios_anteriores=[{"id": imputado.pk, "nombre": "Socio Uno"}],
        socios_nuevos=[{"id": imputado.pk, "nombre": "Socio Uno"}],
        motivos="Se ajusta el puntaje tras apelación.",
        reabre_plazo=True,
        socios_con_nuevo_plazo=[imputado.pk],
        autor=td_user.user,
        autor_legajo=td_user.legajo,
    )
    limite = datetime(2026, 12, 15, 18, 0, tzinfo=dt_timezone.utc)

    T01AppealService._notify_adjustment(
        expediente=expediente,
        solicitud=solicitud,
        adecuacion=adecuacion,
        destinatarios={imputado.pk: imputado},
        limite=limite,
    )

    outbox_sol = EmailOutbox.objects.get(
        idempotency_key=f"t01-adecuacion-{adecuacion.pk}-solicitante"
    )
    outbox_socio = EmailOutbox.objects.get(
        idempotency_key=f"t01-adecuacion-{adecuacion.pk}-socio-{imputado.id}"
    )

    _assert_unified_html(outbox_sol.body_html, expected_subtitle="Adecuación de Solicitud T01")
    _assert_unified_html(outbox_socio.body_html, expected_subtitle="Adecuación de Solicitud T01")
    assert "nuevo período de apelación" in (outbox_socio.body_html or "")


@pytest.mark.django_db
def test_ad_hoc_notice_email_includes_unified_html(make_socio) -> None:
    t4 = make_socio(legajo="84001", numero_socio=84001, role=Role.TD, social_year=4)
    s4 = make_socio(legajo="84002", numero_socio=84002, role=Role.TD, social_year=4)
    t5 = make_socio(legajo="84003", numero_socio=84003, role=Role.TD, social_year=5)
    t6 = make_socio(legajo="84004", numero_socio=84004, role=Role.TD, social_year=6)
    expediente = Expediente.objects.create(
        numero="EXP-9401/2026",
        socio=t4,
        puntos=Decimal("-1.00"),
        estado=EstadoExpedienteEnum.CREADO,
    )
    expediente.socios.add(t4, s4)

    roster = Roster(
        entries=[
            RosterEntry(
                member=Member(
                    socio_id=t4.id,
                    social_year=4,
                    condition=Condition.TITULAR,
                    label="Titular 4 (N° 84001)",
                ),
                socio=t4,
                nro_socio=84001,
                nombre="Titular 4",
                grupo="G60",
            ),
            RosterEntry(
                member=Member(
                    socio_id=s4.id,
                    social_year=4,
                    condition=Condition.SUPLENTE,
                    label="Suplente 4 (N° 84002)",
                ),
                socio=s4,
                nro_socio=84002,
                nombre="Suplente 4",
                grupo="G60",
            ),
            RosterEntry(
                member=Member(
                    socio_id=t5.id,
                    social_year=5,
                    condition=Condition.TITULAR,
                    label="Titular 5 (N° 84003)",
                ),
                socio=t5,
                nro_socio=84003,
                nombre="Titular 5",
                grupo="G59",
            ),
            RosterEntry(
                member=Member(
                    socio_id=t6.id,
                    social_year=6,
                    condition=Condition.TITULAR,
                    label="Titular 6 (N° 84004)",
                ),
                socio=t6,
                nro_socio=84004,
                nombre="Titular 6",
                grupo="G58",
            ),
        ]
    )

    with patch(
        "expedientes.services.tribunal_composition_service.LegacyTribunalRosterAdapter.load",
        return_value=roster,
    ):
        outbox = TribunalCompositionService.notify_if_ad_hoc(expediente)

    assert outbox is not None
    _assert_unified_html(
        outbox.body_html,
        expected_subtitle="Aviso de Tribunal Ad-Hoc / Convocatoria a Asamblea (Art. 95)",
    )
    assert "EXP-9401/2026" in (outbox.body_html or "")
    assert "#b71c1c" in (outbox.body_html or "")
