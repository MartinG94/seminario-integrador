"""Casos de uso transaccionales de resolución oficial."""

import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from core.domain.system_parameters import EMAIL_COMISION_DIRECTIVA, EMAIL_TRIBUNAL
from core.services.system_parameters import SystemParameterService
from expedientes.domain.closed_decision import ClosedDecision, ClosedDecisionProvider
from expedientes.domain.tribunal_composition import social_year_for_group
from expedientes.models import (
    ComposicionTribunal,
    ConceptoExpedienteEnum,
    CondicionIntegranteEnum,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    Resolucion,
)
from expedientes.serializers.visor_serializers import obtener_grupo_socio
from expedientes.services.publication_service import calcular_hash_resolucion
from notifications.models import EmailOutbox
from notifications.services import EmailDispatcherService, render_institutional_email_html
from ranking.domain.threshold_alerts import AlertaSanitizer

logger = logging.getLogger(__name__)


class DictamenNoCerradoError(Exception):
    pass


class UnavailableClosedDecisionProvider:
    """Implementación temporal hasta integrar el contrato persistente de SCRUM-55."""

    def get_closed_decision(self, expediente_id: int) -> ClosedDecision | None:
        return None


class ExpedienteConsolidatedDecisionProvider:
    """Consolida la decisión de un expediente en etapa de resolución sin votación nominal.

    El impacto de cada imputado se calcula con la misma regla que usa el libro mayor
    (`resolver_impacto_socio`): exclusión fundada, puntaje ratificado, decisión causal o
    valoración T03 vigentes y, en su defecto, lo solicitado. Las medidas especiales nunca
    son puntos fraccionarios (regla 3:1 de las Notas del PO).
    """

    def get_closed_decision(self, expediente_id: int) -> ClosedDecision | None:
        from expedientes.services.ledger_service import impactos_dictaminados
        from ranking.domain.ledger import TipoImpacto

        expediente = Expediente.objects.prefetch_related("socios").filter(pk=expediente_id).first()
        if expediente is None:
            return None
        # Si aún no está en etapa de revisión/resolución/firma, no hay dictamen.
        if expediente.estado in (EstadoExpedienteEnum.CREADO, EstadoExpedienteEnum.JUSTIFICANDO):
            return None

        impactos = impactos_dictaminados(expediente)
        puntos_finales = sum(
            (i.puntos for i in impactos.values() if i.tipo == TipoImpacto.PUNTOS),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        medidas: list[str] = []
        if any(i.tipo == TipoImpacto.LLAMADO_ATENCION for i in impactos.values()):
            medidas.append("Llamado de atención")
        if any(i.tipo == TipoImpacto.FELICITACION for i in impactos.values()):
            medidas.append("Felicitación")
        if any(i.tipo == TipoImpacto.EXPULSION for i in impactos.values()):
            medidas.append("EXPULSION")

        if "EXPULSION" in medidas:
            resultado = "EXPULSION"
        elif puntos_finales < Decimal("0.00") or "Llamado de atención" in medidas:
            resultado = "SANCTION"
        elif puntos_finales > Decimal("0.00") or "Felicitación" in medidas:
            resultado = "MERIT"
        else:
            resultado = "NEUTRAL"

        return ClosedDecision(
            id=f"closed-{expediente.id}",
            expediente_id=expediente.id,
            estado="CLOSED",
            resultado=resultado,
            puntos_finales=puntos_finales,
            medidas=medidas,
            considerandos_base=expediente.motivo or "",
            version=1,
            closed_at=timezone.now(),
        )


def obtener_firmantes_resolucion(resolucion: Resolucion) -> list[dict]:
    """Devuelve la lista real de firmantes registrados en la resolución ordenada por año social."""
    firmantes = getattr(resolucion, "firmantes", []) or []
    return sorted(
        firmantes,
        key=lambda f: f.get("social_year") or f.get("anio_social") or 99,
    )


def _format_firmante_etiqueta(firmante: dict | object) -> str:
    """Formatea un firmante usando numero_socio (fallback legajo si es nulo) y marcador (Sup.)."""
    if not isinstance(firmante, dict):
        return str(firmante)

    es_sup = (
        bool(firmante.get("es_suplente"))
        or str(firmante.get("condicion") or "").strip().upper() == "SUPLENTE"
    )
    existing = str(firmante.get("etiqueta") or firmante.get("firma") or "").strip()
    if existing:
        if es_sup and "(Sup.)" not in existing:
            return f"{existing} (Sup.)"
        return existing

    numero_socio = firmante.get("numero_socio")
    legajo = str(firmante.get("legajo") or "").strip()
    identificador = str(numero_socio).strip() if numero_socio not in (None, "") else legajo
    full_name = str(firmante.get("full_name") or firmante.get("nombre") or "").strip()
    grupo = str(firmante.get("grupo") or "").strip()
    partes = [p for p in (identificador, full_name, grupo) if p]
    etiqueta = " - ".join(partes) if partes else str(firmante)
    if es_sup and "(Sup.)" not in etiqueta:
        etiqueta += " (Sup.)"
    return etiqueta


def obtener_firmantes_td_por_anio_social(resolucion: Resolucion | None = None) -> list[str]:
    """Devuelve las firmas reales registradas en la resolución (cero hardcodeos)."""
    if not resolucion:
        return []
    return [_format_firmante_etiqueta(f) for f in obtener_firmantes_resolucion(resolucion)]


@transaction.atomic
def registrar_firma_resolucion(
    resolucion: Resolucion,
    user,
    es_suplente: bool | None = None,
    anio_social: int | None = None,
) -> Resolucion:
    """Registra la firma real del usuario TD autenticado según su año social (EARS-99)."""
    resolucion = (
        Resolucion.objects.select_for_update().select_related("expediente").get(pk=resolucion.pk)
    )
    if resolucion.estado == EstadoResolucionEnum.ISSUED:
        raise ValidationError("Una resolución emitida ya no admite nuevas firmas.")

    socio = getattr(user, "socio", None)
    numero_socio = getattr(socio, "numero_socio", None)
    legajo = str(getattr(socio, "legajo", "") or getattr(user, "username", "")).strip()
    first_name = (getattr(socio, "first_name", "") or getattr(user, "first_name", "")).strip()
    last_name = (getattr(socio, "last_name", "") or getattr(user, "last_name", "")).strip()
    full_name = f"{first_name} {last_name}".strip() or getattr(user, "username", str(user))

    grupo = obtener_grupo_socio(numero_socio, legajo)

    firmantes_existentes = list(resolucion.firmantes or [])
    for f in firmantes_existentes:
        if (
            f.get("user_id") == user.id
            or (f.get("numero_socio") and f.get("numero_socio") == numero_socio)
            or (f.get("legajo") and f.get("legajo") == legajo)
        ):
            raise ValidationError("El usuario ya ha firmado esta resolución.")

    anios_ocupados = {
        int(f.get("social_year") or f.get("anio_social"))
        for f in firmantes_existentes
        if (f.get("social_year") or f.get("anio_social")) is not None
    }

    current_year = timezone.localdate().year

    # 1. Buscar integración estampada en ComposicionTribunal del expediente
    expediente = getattr(resolucion, "expediente", None)
    integrante = None
    if expediente is not None:
        comp = getattr(expediente, "composicion_tribunal", None)
        if comp is None:
            comp = ComposicionTribunal.objects.filter(expediente=expediente).first()
        if comp is not None:
            legajo_int = int(legajo) if legajo.isdigit() else -1
            q_integrante = models.Q(socio__user=user)
            if socio is not None:
                q_integrante |= models.Q(socio=socio)
            if legajo_int >= 0:
                q_integrante |= models.Q(nro_socio=legajo_int)
            if numero_socio not in (None, ""):
                try:
                    q_integrante |= models.Q(nro_socio=int(numero_socio))
                except (ValueError, TypeError):
                    pass
            integrante = comp.integrantes.filter(q_integrante).first()

    # 2. Consultar padrón institucional legacy (socio_lista + socio_estadoHistorial)
    legacy_socio = None
    legacy_grupo_num: int | None = None
    try:
        from padron.models import Socio as LegacySocio
        from padron.models import SocioEstadoHistorial

        legacy_socio = LegacySocio.objects.filter(user_id=user.id).first()
        if legacy_socio is None:
            nro_cand = numero_socio if str(numero_socio or "").isdigit() else legajo
            if str(nro_cand).isdigit():
                legacy_socio = LegacySocio.objects.filter(nroSocio=int(nro_cand)).first()
        if legacy_socio is not None:
            legacy_grupo_num = (
                SocioEstadoHistorial.objects.filter(socio_id=legacy_socio.nroSocio)
                .order_by("-fechaHora", "-idEstadoHistorial")
                .values_list("idGrupo", flat=True)
                .first()
            )
    except Exception:
        legacy_socio = None
        legacy_grupo_num = None

    # 3. Derivar siempre año social y grupo reales del firmante (ignora overrides del cliente)
    social_year: int | None = None
    if integrante is not None and integrante.anio_social in (4, 5, 6):
        social_year = int(integrante.anio_social)
    elif legacy_grupo_num is not None:
        try:
            social_year = int(social_year_for_group(int(legacy_grupo_num), current_year))
        except (ValueError, TypeError):
            social_year = None
    if social_year not in (4, 5, 6) and legacy_socio is not None:
        try:
            raw_ano = getattr(legacy_socio, "anoSocial", None)
            social_year = int(raw_ano) if raw_ano is not None else None
        except (ValueError, TypeError):
            social_year = None
    if social_year not in (4, 5, 6):
        raw_social_year = getattr(socio, "social_year", None)
        try:
            social_year = int(raw_social_year) if raw_social_year is not None else None
        except (ValueError, TypeError):
            social_year = None

    if social_year not in (4, 5, 6):
        raise ValidationError(
            {
                "anio_social": (
                    "El firmante no pertenece a un año social habilitado del Tribunal de "
                    "Disciplina (4.º, 5.º o 6.º año)."
                )
            }
        )

    if social_year in anios_ocupados:
        raise ValidationError(f"El {social_year}.º año social ya se encuentra firmado.")

    expected_grupo = f"G{(current_year - 1962) - int(social_year)}"
    if integrante is not None and integrante.grupo:
        grupo = integrante.grupo
    elif legacy_grupo_num is not None:
        grupo = f"G{legacy_grupo_num}"
    elif not grupo or grupo != expected_grupo:
        grupo = expected_grupo

    # 4. Derivar condición Titular / Suplente exclusivamente desde fuentes autoritativas
    es_suplente_real: bool | None = None
    if integrante is not None:
        es_suplente_real = integrante.condicion == CondicionIntegranteEnum.SUPLENTE
    elif legacy_socio is not None and getattr(legacy_socio, "idTipoSocio", None) in (10, 11):
        es_suplente_real = legacy_socio.idTipoSocio == 11
    else:
        soc_tipo = getattr(socio, "idTipoSocio", None)
        user_tipo = getattr(user, "idTipoSocio", None)
        if soc_tipo == 11 or user_tipo == 11:
            es_suplente_real = True
        elif soc_tipo == 10 or user_tipo == 10:
            es_suplente_real = False

    es_suplente = bool(es_suplente_real)

    identificador = str(numero_socio).strip() if numero_socio not in (None, "") else legajo
    etiqueta = (
        f"{identificador} - {full_name} - {grupo}" if grupo else f"{identificador} - {full_name}"
    )
    if es_suplente:
        etiqueta += " (Sup.)"

    ahora_iso = timezone.now().isoformat()
    registro_firma = {
        "user_id": user.id,
        "numero_socio": numero_socio,
        "legajo": legajo,
        "full_name": full_name,
        "social_year": social_year,
        "anio_social": social_year,
        "grupo": grupo,
        "condicion": "SUPLENTE" if es_suplente else "TITULAR",
        "es_suplente": es_suplente,
        "etiqueta": etiqueta,
        "firma": etiqueta,
        "signed_at": ahora_iso,
        "firmado_at": ahora_iso,
    }

    firmantes_existentes.append(registro_firma)
    resolucion.firmantes = firmantes_existentes
    resolucion.save(update_fields=["firmantes", "updated_at"])

    anios_actualizados = {
        int(f.get("social_year") or f.get("anio_social"))
        for f in resolucion.firmantes
        if (f.get("social_year") or f.get("anio_social")) is not None
    }
    if {4, 5, 6}.issubset(anios_actualizados):
        if resolucion.estado == EstadoResolucionEnum.DRAFT:
            resolucion = emitir_resolucion(
                resolucion=resolucion,
                emisor=user,
                provider=ExpedienteConsolidatedDecisionProvider(),
            )

    return resolucion


@transaction.atomic
def emitir_resolucion(
    resolucion: Resolucion, emisor, provider: ClosedDecisionProvider
) -> Resolucion:
    resolucion = (
        Resolucion.objects.select_for_update().select_related("expediente").get(pk=resolucion.pk)
    )
    expediente = Expediente.objects.select_for_update().get(pk=resolucion.expediente_id)
    if resolucion.estado == EstadoResolucionEnum.ISSUED:
        raise ValidationError("La resolución ya fue emitida.")
    decision = provider.get_closed_decision(resolucion.expediente_id)
    if decision is None or decision.estado != "CLOSED":
        raise DictamenNoCerradoError("No existe un dictamen cerrado para el expediente.")
    if expediente.estado != EstadoExpedienteEnum.PENDIENTE_CORREOS:
        raise ValidationError(
            {
                "estado": (
                    "Solo se puede emitir una resolución cuando el expediente se encuentra "
                    "en estado Pendiente de firma y envío."
                )
            }
        )
    required_fields = (
        ("vistos", "Los Vistos"),
        ("considerandos", "Los Considerandos"),
        ("articulos_resolutivos", "Los artículos resolutivos"),
    )
    for field, label in required_fields:
        if not getattr(resolucion, field).strip():
            raise ValidationError({field: f"{label} son obligatorios."})

    anios_firmados = {
        int(f.get("social_year") or f.get("anio_social"))
        for f in (resolucion.firmantes or [])
        if (f.get("social_year") or f.get("anio_social")) is not None
    }
    if not {4, 5, 6}.issubset(anios_firmados):
        faltantes = [f"{y}.º" for y in (4, 5, 6) if y not in anios_firmados]
        raise ValidationError(
            {
                "firmantes": (
                    "Se requieren las 3 firmas colegiadas (4.º, 5.º y 6.º año social) "
                    f"antes de emitir la resolución. Faltan: {', '.join(faltantes)}."
                )
            }
        )
    from expedientes.models import EnmiendaResolucion

    es_enmienda = EnmiendaResolucion.objects.filter(resolucion_nueva=resolucion).exists()
    resolucion.numero_expediente_snapshot = resolucion.expediente.numero
    if es_enmienda and resolucion.puntos_finales is not None:
        resolucion.puntos_finales = Decimal(str(resolucion.puntos_finales)).quantize(
            Decimal("0.01")
        )
    else:
        resolucion.puntos_finales = Decimal(decision.puntos_finales).quantize(Decimal("0.01"))
    if not es_enmienda:
        resolucion.medidas = list(decision.medidas)
    resolucion.estado = EstadoResolucionEnum.ISSUED
    resolucion.issued_by = emisor
    resolucion.issued_at = timezone.now()
    resolucion.contenido_hash = calcular_hash_resolucion(resolucion)
    resolucion.save()

    # Libro mayor inmutable en la misma transacción de la emisión (Spec 011, RF-01).
    # Una enmienda registra su contra-asiento (reversión íntegra) y el nuevo impacto
    # (Opción B, SCRUM-103) por el mismo camino: nunca se duplican movimientos.
    from expedientes.services.ledger_service import LedgerService

    enmienda = EnmiendaResolucion.objects.filter(resolucion_nueva=resolucion).first()
    if enmienda:
        LedgerService.registrar_enmienda(enmienda, emisor)
    else:
        LedgerService.registrar_resolucion(resolucion, emisor)

    # Despacho atómico e idempotente de notificaciones (EARS-100.2)
    _, hubo_fallo_correos = despachar_notificaciones_resolucion_emitida_con_estado(resolucion)

    if not hubo_fallo_correos and expediente.estado != EstadoExpedienteEnum.EMITIDO:
        from expedientes.services.workflow_service import ExpedienteWorkflowService

        if not expediente.concepto:
            expediente.concepto = ConceptoExpedienteEnum.TD
            expediente.save(update_fields=["concepto", "updated_at"])
        actor_name = getattr(emisor, "username", str(emisor))
        ExpedienteWorkflowService.transition(
            expediente_id=expediente.pk,
            estado_nuevo=EstadoExpedienteEnum.EMITIDO,
            actor=actor_name,
            motivo="Resolución emitida con la totalidad de firmas requeridas.",
        )

    from expedientes.services.disciplinary_notifications import enqueue_resolution_notifications

    enqueue_resolution_notifications(resolucion)

    return resolucion


def despachar_notificaciones_resolucion_emitida(resolucion: Resolucion) -> list[EmailOutbox]:
    """Despacha notificaciones atómicas en EmailOutbox hacia involucrados, CD y TD (EARS-100)."""
    despachados, _ = despachar_notificaciones_resolucion_emitida_con_estado(resolucion)
    return despachados


def despachar_notificaciones_resolucion_emitida_con_estado(
    resolucion: Resolucion,
) -> tuple[list[EmailOutbox], bool]:
    """Despacha notificaciones de resolución emitida y reporta si hubo fallos de envío."""
    expediente = getattr(resolucion, "expediente", None)
    if not expediente:
        return [], False

    numero_exp = resolucion.numero_expediente_snapshot or expediente.numero
    identificador = f"RESOLUCIÓN {numero_exp.replace('EXP-', '').strip()}"
    puntos_str = (
        f"{resolucion.puntos_finales:+.2f} pts"
        if resolucion.puntos_finales is not None
        else "0.00 pts"
    )
    medidas_str = ", ".join(resolucion.medidas) if resolucion.medidas else "Ninguna"

    despachados: list[EmailOutbox] = []
    hubo_fallo = False

    # 1. Notificar a socios involucrados activos (no excluidos)
    excluidos_ids = set(
        DescargoExpediente.objects.filter(expediente=expediente, esta_excluido=True).values_list(
            "socio_id", flat=True
        )
    )
    socios_destinatarios = list(expediente.socios.all())
    if expediente.socio and expediente.socio not in socios_destinatarios:
        socios_destinatarios.append(expediente.socio)

    for socio in socios_destinatarios:
        if socio.id in excluidos_ids:
            continue

        socio_email = (
            getattr(getattr(socio, "user", None), "email", None)
            or getattr(socio, "email", None)
            or f"socio.{socio.legajo}@aveit.test"
        )
        asunto_socio = f"[AVEIT] Expediente {numero_exp}: Emisión de {identificador}"
        cuerpo_socio = (
            f"Estimado/a {socio.first_name} {socio.last_name}:\n\n"
            f"Se notifica que el Tribunal de Disciplina ha emitido la {identificador} "
            f"correspondiente al expediente {numero_exp}.\n\n"
            "Resumen de lo resuelto:\n"
            f"- Puntaje final: {puntos_str}\n"
            f"- Medidas adoptadas: {medidas_str}\n\n"
            "La resolución se encuentra disponible en la plataforma SGD-AVEIT.\n\n"
            "Atentamente,\nTribunal de Disciplina — A.V.E.I.T."
        )

        cuerpo_socio_html = render_institutional_email_html(
            subtitle="Emisión de Resolución Oficial",
            greeting=f"Estimado/a {socio.first_name} {socio.last_name}:",
            intro_paragraphs=[
                f"Se notifica que el Tribunal de Disciplina ha emitido la {identificador} "
                f"correspondiente al expediente {numero_exp}."
            ],
            detail_rows=[
                ("Expediente", str(numero_exp), None),
                ("Resolución", identificador, None),
                ("Puntaje final", puntos_str, None),
                ("Medidas adoptadas", medidas_str, None),
            ],
            closing_paragraphs=[
                "La resolución se encuentra disponible en la plataforma SGD-AVEIT."
            ],
        )

        AlertaSanitizer.assert_no_sensitive_data(asunto_socio)
        AlertaSanitizer.assert_no_sensitive_data(cuerpo_socio)
        AlertaSanitizer.assert_no_sensitive_data(cuerpo_socio_html)

        try:
            outbox, _ = EmailDispatcherService.create_or_get_outbox(
                {
                    "to": [socio_email],
                    "subject": asunto_socio,
                    "body_text": cuerpo_socio,
                    "body_html": cuerpo_socio_html,
                    "idempotency_key": f"resolucion-emision-{resolucion.id}-{socio_email}",
                    "metadata": {
                        "tipo": "EMISION_RESOLUCION",
                        "resolucion_id": resolucion.id,
                        "expediente_id": expediente.id,
                        "socio_id": socio.id,
                    },
                }
            )
            ok = EmailDispatcherService.dispatch(outbox)
            despachados.append(outbox)
            if ok is False or getattr(outbox, "status", None) == "FAILED":
                hubo_fallo = True
        except Exception as exc:
            logger.warning(
                "Fallo al despachar notificación de resolución a socio %s: %s",
                socio_email,
                exc,
            )
            hubo_fallo = True

    # 2. Notificar a Comisión Directiva
    cd_email = SystemParameterService.email(EMAIL_COMISION_DIRECTIVA)
    asunto_cd = f"[AVEIT] Notificación CD: Emisión de {identificador} ({numero_exp})"
    cuerpo_cd = (
        "Estimados Miembros de la Comisión Directiva:\n\n"
        f"Se notifica formalmente la emisión de la {identificador} del expediente {numero_exp}.\n\n"
        f"- Puntos dictaminados: {puntos_str}\n"
        f"- Medidas: {medidas_str}\n\n"
        "Atentamente,\nTribunal de Disciplina — A.V.E.I.T."
    )
    cuerpo_cd_html = render_institutional_email_html(
        subtitle="Notificación a Comisión Directiva — Resolución Emitida",
        greeting="Estimados Miembros de la Comisión Directiva:",
        intro_paragraphs=[
            f"Se notifica formalmente la emisión de la {identificador} del expediente {numero_exp}."
        ],
        detail_rows=[
            ("Expediente", str(numero_exp), None),
            ("Resolución", identificador, None),
            ("Puntos dictaminados", puntos_str, None),
            ("Medidas", medidas_str, None),
        ],
    )
    AlertaSanitizer.assert_no_sensitive_data(asunto_cd)
    AlertaSanitizer.assert_no_sensitive_data(cuerpo_cd)
    AlertaSanitizer.assert_no_sensitive_data(cuerpo_cd_html)

    try:
        outbox_cd, _ = EmailDispatcherService.create_or_get_outbox(
            {
                "to": [cd_email],
                "subject": asunto_cd,
                "body_text": cuerpo_cd,
                "body_html": cuerpo_cd_html,
                "idempotency_key": f"resolucion-emision-{resolucion.id}-cd",
                "metadata": {
                    "tipo": "EMISION_RESOLUCION_CD",
                    "resolucion_id": resolucion.id,
                    "expediente_id": expediente.id,
                },
            }
        )
        ok_cd = EmailDispatcherService.dispatch(outbox_cd)
        despachados.append(outbox_cd)
        if ok_cd is False or getattr(outbox_cd, "status", None) == "FAILED":
            hubo_fallo = True
    except Exception as exc:
        logger.warning("Fallo al despachar notificación de resolución a CD: %s", exc)
        hubo_fallo = True

    # 3. Notificar a Tribunal de Disciplina
    td_email = SystemParameterService.email(EMAIL_TRIBUNAL)
    asunto_td = f"[AVEIT] Notificación TD: Perfeccionamiento de {identificador}"
    cuerpo_td = (
        "Estimados Integrantes del Tribunal de Disciplina:\n\n"
        f"Se ha completado la suscripción colegiada y emisión de la {identificador}.\n\n"
        f"- Sello criptográfico SHA-256: {resolucion.contenido_hash}\n"
        f"- Puntos dictaminados: {puntos_str}\n\n"
        "Atentamente,\nSGD-AVEIT — Tribunal de Disciplina"
    )
    cuerpo_td_html = render_institutional_email_html(
        subtitle="Perfeccionamiento de Resolución Colegiada",
        greeting="Estimados Integrantes del Tribunal de Disciplina:",
        intro_paragraphs=[
            f"Se ha completado la suscripción colegiada y emisión de la {identificador}."
        ],
        detail_rows=[
            ("Expediente", str(numero_exp), None),
            ("Resolución", identificador, None),
            ("Puntos dictaminados", puntos_str, None),
            ("Sello criptográfico SHA-256", str(resolucion.contenido_hash), None),
        ],
    )
    AlertaSanitizer.assert_no_sensitive_data(asunto_td)
    AlertaSanitizer.assert_no_sensitive_data(cuerpo_td)
    AlertaSanitizer.assert_no_sensitive_data(cuerpo_td_html)

    try:
        outbox_td, _ = EmailDispatcherService.create_or_get_outbox(
            {
                "to": [td_email],
                "subject": asunto_td,
                "body_text": cuerpo_td,
                "body_html": cuerpo_td_html,
                "idempotency_key": f"resolucion-emision-{resolucion.id}-td",
                "metadata": {
                    "tipo": "EMISION_RESOLUCION_TD",
                    "resolucion_id": resolucion.id,
                    "expediente_id": expediente.id,
                },
            }
        )
        ok_td = EmailDispatcherService.dispatch(outbox_td)
        despachados.append(outbox_td)
        if ok_td is False or getattr(outbox_td, "status", None) == "FAILED":
            hubo_fallo = True
    except Exception as exc:
        logger.warning("Fallo al despachar notificación de resolución a TD: %s", exc)
        hubo_fallo = True

    return despachados, hubo_fallo
