"""Servicio de aplicación para resolver causales T02 con fundamento trazable (S4-02)."""

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Max, Q

from expedientes.domain.causal_resolution import (
    CausalDecision,
    CausalDecisionError,
    suggested_decision,
    validate_decision,
)
from expedientes.domain.puntaje_especial import (
    RANK as PUNTAJE_ESPECIAL_RANK,
)
from expedientes.domain.puntaje_especial import (
    PuntajeEspecial,
    parse_puntaje_especial,
)
from expedientes.domain.t03_valuation import MIN_GROUNDS_LENGTH as T03_MIN_GROUNDS_LENGTH
from expedientes.models import (
    DecisionCausalDescargo,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EvidenciaDescargo,
    Expediente,
    TipoDescargoEnum,
)

DECIDABLE_STATES = (
    EstadoExpedienteEnum.REVISION_RESOLUCION,
    EstadoExpedienteEnum.ESPERA_RESOLUCION,
)


class CausalResolutionError(Exception):
    """Error base del servicio de decisión por causal."""


class CausalResolutionNotFound(CausalResolutionError):
    pass


class CausalResolutionStateError(CausalResolutionError):
    pass


class CausalResolutionValidationError(CausalResolutionError):
    pass


class CausalResolutionForbidden(CausalResolutionError):
    pass


class CausalResolutionUnavailable(CausalResolutionError):
    pass


def evidence_belongs_to(evidencia: EvidenciaDescargo, descargo: DescargoExpediente) -> bool:
    """Criterio único de comprobante vigente de un descargo.

    Cuenta el vinculado al descargo y el aún no vinculado (huérfano) del mismo socio
    dentro del expediente; nunca el de otro imputado.
    """
    if not evidencia.es_vigente or evidencia.expediente_id != descargo.expediente_id:
        return False
    if evidencia.descargo_id is not None:
        return evidencia.descargo_id == descargo.id
    return evidencia.socio_id == descargo.socio_id


def current_evidence_for(
    descargo: DescargoExpediente,
    evidencias: Iterable[EvidenciaDescargo] | None = None,
) -> list[EvidenciaDescargo]:
    """Comprobantes vigentes del descargo.

    Con `evidencias` (p. ej. las prefetcheadas del expediente) filtra en memoria sin
    consultar la base; sin ellas, consulta. Ambos caminos aplican `evidence_belongs_to`.
    """
    if evidencias is None:
        evidencias = EvidenciaDescargo.objects.filter(
            expediente_id=descargo.expediente_id, es_vigente=True
        ).filter(Q(descargo=descargo) | Q(descargo__isnull=True, socio_id=descargo.socio_id))
    return [ev for ev in evidencias if evidence_belongs_to(ev, descargo)]


def suggested_for(
    descargo: DescargoExpediente,
    evidencias: Iterable[EvidenciaDescargo] | None = None,
) -> CausalDecision:
    return suggested_decision(has_current_evidence=bool(current_evidence_for(descargo, evidencias)))


def _descargo_snapshot(descargo: DescargoExpediente) -> dict:
    return {
        "socio_id": descargo.socio_id,
        "socio_legajo": descargo.socio.legajo,
        "tipo": descargo.tipo,
        "causal": descargo.causal,
        "texto": descargo.texto,
        "archivo": descargo.archivo,
        "presentado_at": descargo.presentado_at.isoformat() if descargo.presentado_at else None,
    }


class CausalResolutionService:
    @staticmethod
    def get_descargo(expediente_id: int, descargo_id: int) -> DescargoExpediente:
        descargo = (
            DescargoExpediente.objects.select_related("socio")
            .filter(pk=descargo_id, expediente_id=expediente_id)
            .first()
        )
        if descargo is None:
            raise CausalResolutionNotFound("Descargo no encontrado en este expediente.")
        return descargo

    @staticmethod
    @transaction.atomic
    def decide(
        *,
        expediente_id: int,
        descargo_id: int,
        decision: CausalDecision,
        fundamento: str,
        evidencia_ids: Sequence[UUID] | None,
        user,
        puntaje_final: Any = None,
        antecedente_ids: Sequence[int] | None = None,
    ) -> DecisionCausalDescargo:
        expediente = Expediente.objects.select_for_update().filter(pk=expediente_id).first()
        if expediente is None:
            raise CausalResolutionNotFound("Expediente no encontrado.")
        if expediente.estado not in DECIDABLE_STATES:
            raise CausalResolutionStateError(
                f"El expediente está en '{expediente.get_estado_display()}' "
                "y no admite decisiones sobre causales."
            )

        descargo = CausalResolutionService.get_descargo(expediente_id, descargo_id)
        current = current_evidence_for(descargo)
        if evidencia_ids is None:
            valued = current
        else:
            by_id = {ev.id: ev for ev in current}
            unknown = [str(ev_id) for ev_id in evidencia_ids if ev_id not in by_id]
            if unknown:
                raise CausalResolutionValidationError(
                    "Uno o más comprobantes no pertenecen al descargo o no están vigentes."
                )
            valued = [by_id[ev_id] for ev_id in dict.fromkeys(evidencia_ids)]

        suggested = suggested_decision(has_current_evidence=bool(current))
        fundamento = (fundamento or "").strip()

        # SCRUM-53 CA1: la valoración T03 exige fundamento explícito en todos los casos.
        # La fundamentación condicional de abajo rige solo para T02 (spec 006).
        if descargo.tipo == TipoDescargoEnum.T03_EXTRAORDINARIO and (
            len(fundamento) < T03_MIN_GROUNDS_LENGTH
        ):
            raise CausalResolutionValidationError(
                "La fundamentación escrita es obligatoria (al menos "
                f"{T03_MIN_GROUNDS_LENGTH} caracteres) para valorar un descargo T03."
            )

        # Regla de negocio y cálculo de puntaje final / llamado de atención / felicitación
        puntos_pedido = expediente.puntos if expediente.puntos is not None else Decimal("0")
        pedido_dec = Decimal(str(puntos_pedido))
        final_snapshot_val = None
        final_rank = None

        especial_nuevo = parse_puntaje_especial(puntaje_final)

        has_numeric_final = puntaje_final is not None and str(puntaje_final).strip() != ""
        if has_numeric_final:
            if especial_nuevo == PuntajeEspecial.LLAMADO_ATENCION:
                final_rank = PUNTAJE_ESPECIAL_RANK[PuntajeEspecial.LLAMADO_ATENCION]
                final_snapshot_val = "LLAMADO_ATENCION"
            elif especial_nuevo == PuntajeEspecial.FELICITACION:
                final_rank = PUNTAJE_ESPECIAL_RANK[PuntajeEspecial.FELICITACION]
                final_snapshot_val = "FELICITACION"
            elif especial_nuevo == PuntajeEspecial.EXPULSION:
                final_rank = Decimal("0.00")
                final_snapshot_val = "EXPULSION"
            else:
                final_rank = Decimal(str(puntaje_final).strip())
                final_snapshot_val = float(final_rank)

            if final_rank < pedido_dec:
                if not fundamento or len(fundamento) < 10:
                    raise CausalResolutionValidationError(
                        "La fundamentación escrita es obligatoria (al menos 10 caracteres) cuando "
                        "el puntaje final desfavorece al socio respecto al pedido original."
                    )

        if not has_numeric_final:
            try:
                validate_decision(decision, suggested, fundamento)
            except CausalDecisionError as exc:
                raise CausalResolutionValidationError(str(exc)) from exc

        last_version = (
            DecisionCausalDescargo.objects.filter(descargo=descargo).aggregate(last=Max("version"))[
                "last"
            ]
            or 0
        )
        socio = getattr(user, "socio", None)
        se_aparta = (final_rank != pedido_dec) if has_numeric_final else (decision != suggested)

        if final_snapshot_val is not None:
            ratificado_val = str(final_snapshot_val)
        elif decision == CausalDecision.ACCEPTED:
            ratificado_val = "0.0"
        else:
            ratificado_val = str(expediente.puntos) if expediente.puntos is not None else "0.0"

        descargo.puntaje_ratificado = ratificado_val
        descargo.save(update_fields=["puntaje_ratificado"])

        registro = DecisionCausalDescargo.objects.create(
            expediente=expediente,
            descargo=descargo,
            version=last_version + 1,
            decision=decision,
            regla_sugerida=suggested,
            se_aparta_de_regla=se_aparta,
            fundamento=fundamento,
            evidencias_valoradas=[
                {
                    "id": str(ev.id),
                    "nombre_original": ev.nombre_original,
                    "sha256_hash": ev.sha256_hash,
                }
                for ev in valued
            ],
            descargo_snapshot={
                **_descargo_snapshot(descargo),
                "puntaje_final": final_snapshot_val,
                "fundamento_cambio_puntaje": fundamento,
            },
            autor=user,
            autor_legajo=socio.legajo if socio else user.get_username(),
            autor_rol=socio.role if socio else "",
        )
        if descargo.tipo == TipoDescargoEnum.T03_EXTRAORDINARIO:
            _register_t03_valuation(
                expediente_id=expediente.id,
                descargo_id=descargo.id,
                decision=decision,
                fundamento=fundamento,
                antecedente_ids=antecedente_ids,
                puntaje_final=puntaje_final,
                user=user,
            )
        return registro


def _register_t03_valuation(
    *,
    expediente_id: int,
    descargo_id: int,
    decision: CausalDecision,
    fundamento: str,
    antecedente_ids: Sequence[int] | None,
    puntaje_final: Any,
    user,
) -> None:
    """SCRUM-53 CA2: la evaluación de un T03 guarda su valoración y los antecedentes citados.

    Corre dentro de la transacción de `decide`: si la valoración se rechaza, no queda la decisión.
    """
    from expedientes.services.t03_valuation_service import (
        T03ValuationForbidden,
        T03ValuationService,
        T03ValuationServiceError,
        T03ValuationUnavailable,
    )

    try:
        T03ValuationService.register(
            expediente_id=expediente_id,
            descargo_id=descargo_id,
            resultado=decision.value,
            fundamento=fundamento,
            antecedente_ids=antecedente_ids,
            puntaje_final=puntaje_final,
            user=user,
        )
    except T03ValuationForbidden as exc:
        raise CausalResolutionForbidden(str(exc)) from exc
    except T03ValuationUnavailable as exc:
        raise CausalResolutionUnavailable(str(exc)) from exc
    except T03ValuationServiceError as exc:
        raise CausalResolutionValidationError(str(exc)) from exc
