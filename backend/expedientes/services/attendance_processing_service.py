"""Servicio orquestador del procesamiento de asistencia y graduación sancionatoria.

Implementa:
- Coordinación transaccional de captura mediante Strategy (Manual / Biométrico).
- Auditoría procesal de plazos con MeetingComplianceService.
- Inhibición de sanciones y apercibimientos cuando el evento es NO_SANCIONABLE (CA2).
- Graduación de escala decimal (-0.5, -1.0, -1.5, -2.0) (CA3).
- Generación de expedientes CREADO sin tocar saldos manualmente (CA5 / Regla 3).
- Derivación de tardanzas leves al motor atómico 3:1 (CA4).
- Registro del motivo circunstanciado por socio (CA10).
"""

import logging
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from expedientes.domain.attendance_policy import (
    build_neutral_caratula,
    can_view_attendance_reason,
)
from expedientes.domain.attendance_strategy import AttendanceStrategyFactory
from expedientes.models import (
    AsistenciaEvento,
    CategoriaEventoEnum,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EstadoExpedienteEnum,
    EventoConvocado,
    EventoInstitucional,
    MetodoCapturaAsistenciaEnum,
)
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from expedientes.services.meeting_notice_notification_service import (
    MeetingNoticeNotificationService,
)
from expedientes.services.opening_notification_service import OpeningNotificationService
from expedientes.services.warning_accumulation_service import WarningAccumulationService
from expedientes.services.workflow_service import ExpedienteWorkflowService
from socios.models import Socio

if TYPE_CHECKING:
    from expedientes.domain.ports import HolidayProviderPort

logger = logging.getLogger(__name__)


class AttendanceProcessingService:
    """Orquestador central para la toma, validación y graduación disciplinaria de asistencias."""

    PUNTOS_TARDANZA_GRAVE: Decimal = Decimal("-0.50")
    PUNTOS_RETIRO_GRAVE: Decimal = Decimal("-0.50")
    PUNTOS_FALTA_ORDINARIA: Decimal = Decimal("-1.00")
    PUNTOS_FALTA_EXTRAORDINARIA: Decimal = Decimal("-1.50")
    PUNTOS_FALTA_ASAMBLEA: Decimal = Decimal("-2.00")
    PUNTOS_FALTA_ACTIVIDAD_OPERATIVA: Decimal = Decimal("-1.00")

    @classmethod
    def get_penalty_points_for_absence(cls, evento: EventoInstitucional) -> Decimal:
        """Determina puntos por inasistencia según puntaje fijado, parámetros o regla histórica."""
        if evento.puntos_sancion is not None:
            return -abs(Decimal(str(evento.puntos_sancion)))

        from core.services.system_parameters import SystemParameterService
        from expedientes.domain.event_types import SUBTIPO_TO_PARAMETER_KEY

        param_key = SUBTIPO_TO_PARAMETER_KEY.get(evento.tipo)
        if param_key is not None:
            return -abs(Decimal(str(SystemParameterService.get(param_key))))

        # Eventos históricos con puntos_sancion nulo (spec 005 CA3; S-4).
        if evento.categoria == CategoriaEventoEnum.REUNION:
            if evento.tipo == "EXTRAORDINARIA":
                return cls.PUNTOS_FALTA_EXTRAORDINARIA
            if evento.tipo == "ASAMBLEA":
                return cls.PUNTOS_FALTA_ASAMBLEA
            return cls.PUNTOS_FALTA_ORDINARIA
        if evento.categoria == CategoriaEventoEnum.ACTIVIDAD:
            return cls.PUNTOS_FALTA_ACTIVIDAD_OPERATIVA
        return cls.PUNTOS_FALTA_ORDINARIA

    @classmethod
    @transaction.atomic
    def process_event_attendance(
        cls,
        *,
        evento_id: int,
        marcaciones: list[dict[str, Any]],
        metodo_captura: str = MetodoCapturaAsistenciaEnum.MANUAL,
        actor: str = "SISTEMA",
        reportado_por_id: int | None = None,
        fecha_reporte: Any = None,
        fecha_hora_cierre_efectivo: Any = None,
        cerrar_evento: bool = True,
        usar_persistidas: bool = False,
        holiday_provider: "HolidayProviderPort | None" = None,
    ) -> dict[str, Any]:
        """
        Procesa el lote completo de asistencia para un evento institucional.

        Flujo:
        1. Bloqueo pesimista del evento.
        2. Fijación de timestamps de reporte y cierre efectivo.
        3. Evaluación de cumplimiento y sancionabilidad (MeetingComplianceService).
        4. Procesamiento de marcas mediante Strategy Pattern.
        5. Persistencia de AsistenciaEvento con motivo circunstanciado.
        6. Si es sancionable, graduación y emisión de sanciones/apercibimientos.
        7. Cero UPDATE manual de saldos en MySQL.
        """
        evento = EventoInstitucional.objects.select_for_update().get(pk=evento_id)
        ahora = timezone.now()

        if evento.estado == EstadoEventoEnum.ANULADO:
            raise ValidationError(
                "No se puede registrar ni cerrar asistencia de un evento anulado."
            )
        if evento.estado == EstadoEventoEnum.FINALIZADO:
            raise ValidationError("La asistencia de un evento finalizado no puede modificarse.")
        if evento.estado == EstadoEventoEnum.CREADO:
            raise ValidationError("El evento todavía no fue notificado.")

        # Solo llamadas internas confiables pasan timestamps explícitos; por HTTP siempre son None.
        if fecha_hora_cierre_efectivo is not None:
            evento.fecha_hora_cierre_efectivo = fecha_hora_cierre_efectivo

        fin_real: Any = None
        if cerrar_evento:
            fin_real = fecha_hora_cierre_efectivo or evento.fecha_fin
            if evento.fecha_programada > ahora or fin_real is None or fin_real > ahora:
                raise ValidationError(
                    "No se puede cerrar la asistencia sin una hora de fin real ya transcurrida."
                )
            evento.fecha_hora_cierre_efectivo = fin_real

        # Configurar timestamp de reporte (servidor por defecto)
        momento_reporte = fecha_reporte or ahora
        evento.fecha_reporte = momento_reporte

        if reportado_por_id:
            evento.reportado_por_id = reportado_por_id

        # 1. Evaluar si el evento es sancionable (obligatorio, preaviso y reporte dentro de plazos)
        es_sancionable, motivo_no_sancionable = (
            MeetingComplianceService.evaluate_event_sanctionability(
                evento=evento,
                fecha_reporte=momento_reporte,
                holiday_provider=holiday_provider,
            )
        )
        if not evento.es_obligatoria:
            es_sancionable = False
            motivo_no_sancionable = (
                motivo_no_sancionable
                or "Evento no obligatorio: el cierre no genera actuaciones disciplinarias."
            )

        evento.es_sancionable = es_sancionable
        evento.motivo_no_sancionable = motivo_no_sancionable

        if cerrar_evento:
            evento.estado = EstadoEventoEnum.FINALIZADO

        evento.save(
            update_fields=[
                "fecha_reporte",
                "fecha_hora_cierre_efectivo",
                "es_sancionable",
                "motivo_no_sancionable",
                "estado",
                "reportado_por",
                "updated_at",
            ]
        )

        # Snapshot previo de procesados antes de actualizar filas en esta llamada (idempotencia)
        previamente_procesados_ids = set(
            AsistenciaEvento.objects.filter(
                evento=evento, procesado_disciplinario=True
            ).values_list("socio_id", flat=True)
        )

        # Cargar asistencias persistidas bajo select_for_update si no vinieron en el payload.
        if usar_persistidas and not marcaciones:
            marcaciones = [
                {
                    "socio_id": a.socio_id,
                    "estado_asistencia": a.estado_asistencia,
                    "motivo": a.motivo or "",
                    "minutos_tardanza": a.minutos_tardanza,
                    "minutos_retiro_anticipado": a.minutos_retiro_anticipado,
                    "hora_registro": a.hora_registro.isoformat() if a.hora_registro else None,
                    "hora_salida": a.hora_salida.isoformat() if a.hora_salida else None,
                    "observaciones": a.observaciones,
                }
                for a in evento.asistencias.all()
            ]

        # 2. Rechazar duplicados y validar nómina contra EventoConvocado (o criterio, M3).
        vistos: set[int] = set()
        for item in marcaciones:
            if "socio_id" not in item:
                continue
            sid = item["socio_id"]
            if sid in vistos:
                raise ValidationError(
                    "No se pueden enviar múltiples marcaciones para el mismo socio en una "
                    "misma presentación."
                )
            vistos.add(sid)

        convocados_persistidos = list(
            EventoConvocado.objects.filter(evento=evento).values_list("socio_id", flat=True)
        )
        convocados_esperados = convocados_persistidos
        if not convocados_esperados:
            convocados_socios = MeetingNoticeNotificationService.resolve_convocados(evento)
            convocados_esperados = [s.id for s in convocados_socios] if convocados_socios else []

        if convocados_esperados:
            convocados_ids = convocados_esperados
            convocados_set = set(convocados_esperados)
            ajenos = [
                m["socio_id"]
                for m in marcaciones
                if "socio_id" in m and m["socio_id"] not in convocados_set
            ]
            if ajenos:
                raise ValidationError(
                    "No se puede registrar asistencia para socios que no fueron convocados "
                    "al evento."
                )
        else:
            # Fallback conservado solo para históricos sin EventoConvocado ni criterio.
            convocados_ids = [m["socio_id"] for m in marcaciones if "socio_id" in m]

        # 3. Procesar mediante el patrón Strategy
        strategy = AttendanceStrategyFactory.get_strategy(metodo_captura)
        try:
            records_dto = (
                strategy.process(
                    evento=evento,
                    marcaciones=marcaciones,
                    convocados_ids=convocados_ids,
                )
                if marcaciones
                else []
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        asistencias_guardadas: list[AsistenciaEvento] = []
        expedientes_creados: list[dict[str, Any]] = []
        apercibimientos_creados: list[dict[str, Any]] = []

        reporter_user = None
        if reportado_por_id is not None:
            reporter_socio = (
                Socio.objects.select_related("user").filter(pk=reportado_por_id).first()
            )
            reporter_user = getattr(reporter_socio, "user", None)

        # 4. Persistir cada registro recibido respetando la marca BIOMETRICO (B1)
        for dto in records_dto:
            prev_asistencia = AsistenciaEvento.objects.filter(
                evento=evento, socio_id=dto.socio_id
            ).first()
            es_biometrico_persistido = bool(
                prev_asistencia
                and prev_asistencia.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
            )

            motivo_entrante = (dto.motivo or "").strip()
            if motivo_entrante.lower() == "reservado":
                motivo_a_guardar = prev_asistencia.motivo if prev_asistencia is not None else ""
            elif (
                prev_asistencia is not None
                and not motivo_entrante
                and reporter_user is not None
                and not can_view_attendance_reason(reporter_user, evento, prev_asistencia)
            ):
                motivo_a_guardar = prev_asistencia.motivo
            else:
                motivo_a_guardar = dto.motivo

            # Ausente por lector: fila del lector sin horario de ingreso. Puede seguir
            # Ausente; si el responsable la cambia, pasa a ser una carga manual.
            es_ausente_por_lector = bool(
                es_biometrico_persistido
                and prev_asistencia is not None
                and prev_asistencia.hora_registro is None
            )
            corrige_ausente_por_lector = (
                es_ausente_por_lector
                and dto.estado_asistencia != EstadoAsistenciaEventoEnum.AUSENTE
            )

            if (
                es_biometrico_persistido
                and prev_asistencia is not None
                and not corrige_ausente_por_lector
            ):
                if (
                    dto.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE
                    and not es_ausente_por_lector
                ):
                    raise ValidationError(
                        "No se puede pasar a Ausente una asistencia registrada "
                        "mediante lector biométrico."
                    )
                defaults = {
                    "estado_asistencia": dto.estado_asistencia,
                    "hora_registro": prev_asistencia.hora_registro,
                    "hora_salida": prev_asistencia.hora_salida,
                    "minutos_tardanza": prev_asistencia.minutos_tardanza,
                    "minutos_retiro_anticipado": prev_asistencia.minutos_retiro_anticipado,
                    "metodo_captura": prev_asistencia.metodo_captura,
                    "dispositivo_id": prev_asistencia.dispositivo_id,
                    "motivo": motivo_a_guardar,
                    "observaciones": dto.observaciones,
                }
            else:
                defaults = {
                    "estado_asistencia": dto.estado_asistencia,
                    "hora_registro": dto.hora_registro,
                    "hora_salida": dto.hora_salida,
                    "minutos_tardanza": dto.minutos_tardanza,
                    "minutos_retiro_anticipado": dto.minutos_retiro_anticipado,
                    "metodo_captura": dto.metodo_captura,
                    "dispositivo_id": dto.dispositivo_id,
                    "motivo": motivo_a_guardar,
                    "observaciones": dto.observaciones,
                }

            asistencia, _ = AsistenciaEvento.objects.update_or_create(
                evento=evento,
                socio_id=dto.socio_id,
                defaults=defaults,
            )
            if not cerrar_evento:
                if not es_sancionable:
                    asistencia.expediente_generado = None
                    asistencia.notificado = False
                    asistencia.save(update_fields=["expediente_generado", "notificado"])
                asistencias_guardadas.append(asistencia)

        # 5. Al cerrar, validar integridad contra EventoConvocado (RF-62, RF-48) y sancionar
        if cerrar_evento:
            nomina_convocados_ids = list(
                EventoConvocado.objects.filter(evento=evento).values_list("socio_id", flat=True)
            )
            faltantes_count = 0
            # Orden fijo por socio: dos cierres concurrentes que comparten socios toman los
            # bloqueos de Socio (WarningAccumulationService) en el mismo orden (H7).
            if nomina_convocados_ids:
                asistencias_para_cierre = list(
                    AsistenciaEvento.objects.filter(
                        evento=evento, socio_id__in=nomina_convocados_ids
                    )
                    .select_related("socio")
                    .order_by("socio_id")
                )
                registrados_ids = {a.socio_id for a in asistencias_para_cierre}
                faltantes_count = len(set(nomina_convocados_ids) - registrados_ids)
            else:
                asistencias_para_cierre = list(
                    AsistenciaEvento.objects.filter(evento=evento)
                    .select_related("socio")
                    .order_by("socio_id")
                )
                if not asistencias_para_cierre:
                    raise ValidationError("No hay asistencias registradas para cerrar el evento.")

            sin_motivo_count = sum(
                1 for asistencia in asistencias_para_cierre if not (asistencia.motivo or "").strip()
            )
            if faltantes_count and sin_motivo_count:
                raise ValidationError(
                    f"Faltan registrar {faltantes_count} convocado(s) en estado Sin registro "
                    f"y completar el motivo de {sin_motivo_count}."
                )
            if faltantes_count:
                raise ValidationError(
                    f"Faltan registrar {faltantes_count} convocado(s) en estado Sin registro "
                    "antes de cerrar el evento."
                )
            if sin_motivo_count:
                raise ValidationError(
                    f"Falta completar el motivo u observación de {sin_motivo_count} "
                    "convocado(s) antes de cerrar el evento."
                )

            debe_sancionar = bool(es_sancionable and evento.es_obligatoria)
            fecha_evento_local = (
                timezone.localdate(evento.fecha_programada)
                if timezone.is_aware(evento.fecha_programada)
                else evento.fecha_programada.date()
            )

            for asistencia in asistencias_para_cierre:
                ya_procesado = asistencia.socio_id in previamente_procesados_ids
                ya_tenia_actuacion = bool(
                    asistencia.expediente_generado_id or asistencia.notificado
                )

                if ya_procesado and (ya_tenia_actuacion or not debe_sancionar):
                    if not asistencia.procesado_disciplinario:
                        asistencia.procesado_disciplinario = True
                        asistencia.save(update_fields=["procesado_disciplinario"])
                    asistencias_guardadas.append(asistencia)
                    continue

                if not debe_sancionar:
                    asistencia.expediente_generado = None
                    asistencia.notificado = False
                    asistencia.procesado_disciplinario = True
                    asistencia.save(
                        update_fields=[
                            "expediente_generado",
                            "notificado",
                            "procesado_disciplinario",
                        ]
                    )
                    asistencias_guardadas.append(asistencia)
                    continue

                if asistencia.estado_asistencia in (
                    EstadoAsistenciaEventoEnum.PRESENTE,
                    EstadoAsistenciaEventoEnum.JUSTIFICADO,
                ):
                    asistencia.expediente_generado = None
                    asistencia.notificado = False
                    asistencia.procesado_disciplinario = True
                    asistencia.save(
                        update_fields=[
                            "expediente_generado",
                            "notificado",
                            "procesado_disciplinario",
                        ]
                    )

                elif asistencia.estado_asistencia in (
                    EstadoAsistenciaEventoEnum.TARDE_LEVE,
                    EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_LEVE,
                ):
                    origen = (
                        "REUNION_TARDANZA_LEVE"
                        if asistencia.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_LEVE
                        else "REUNION_RETIRO_LEVE"
                    )
                    motivo_ap = build_neutral_caratula(asistencia.estado_asistencia, evento)
                    atencion, exp_llamado = WarningAccumulationService.register_warning(
                        socio_id=asistencia.socio_id,
                        origen_tipo=origen,
                        motivo=motivo_ap,
                        fecha_hecho=fecha_evento_local,
                        articulo_reglamento="",
                        asistencia_id=asistencia.id,
                        actor=actor,
                    )
                    notificado_ok = bool(
                        exp_llamado and exp_llamado.estado == EstadoExpedienteEnum.JUSTIFICANDO
                    )
                    asistencia.expediente_generado = exp_llamado
                    asistencia.notificado = notificado_ok
                    asistencia.fechaNotificacion = fecha_evento_local if notificado_ok else None
                    asistencia.procesado_disciplinario = True
                    if exp_llamado:
                        expedientes_creados.append(
                            {
                                "socio_id": asistencia.socio_id,
                                "numero": exp_llamado.numero,
                                "puntos": float(exp_llamado.puntos),
                                "tipo": "LLAMADO_ATENCION",
                            }
                        )
                    asistencia.save(
                        update_fields=[
                            "notificado",
                            "fechaNotificacion",
                            "expediente_generado",
                            "procesado_disciplinario",
                        ]
                    )
                    apercibimientos_creados.append(
                        {
                            "socio_id": asistencia.socio_id,
                            "id": atencion.id,
                            "origen_tipo": origen,
                            "motivo": motivo_ap,
                        }
                    )

                elif asistencia.estado_asistencia in (
                    EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                    EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE,
                ):
                    puntos = (
                        cls.PUNTOS_TARDANZA_GRAVE
                        if asistencia.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_GRAVE
                        else cls.PUNTOS_RETIRO_GRAVE
                    )
                    motivo_exp = build_neutral_caratula(asistencia.estado_asistencia, evento)
                    expediente = ExpedienteWorkflowService.open_expediente(
                        motivo=motivo_exp,
                        socio_ids=[asistencia.socio_id],
                        actor=actor,
                        points=puntos,
                    )
                    notificado_ok = OpeningNotificationService.notify_automatic_expediente(
                        expediente, actor=actor
                    )
                    asistencia.expediente_generado = expediente
                    asistencia.notificado = notificado_ok
                    asistencia.procesado_disciplinario = True
                    asistencia.save(
                        update_fields=[
                            "expediente_generado",
                            "notificado",
                            "procesado_disciplinario",
                        ]
                    )
                    expedientes_creados.append(
                        {
                            "socio_id": asistencia.socio_id,
                            "numero": expediente.numero,
                            "puntos": float(puntos),
                            "tipo": "TARDANZA_GRAVE",
                        }
                    )

                elif asistencia.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE:
                    puntos = cls.get_penalty_points_for_absence(evento)
                    motivo_exp = build_neutral_caratula(asistencia.estado_asistencia, evento)
                    expediente = ExpedienteWorkflowService.open_expediente(
                        motivo=motivo_exp,
                        socio_ids=[asistencia.socio_id],
                        actor=actor,
                        points=puntos,
                    )
                    notificado_ok = OpeningNotificationService.notify_automatic_expediente(
                        expediente, actor=actor
                    )
                    asistencia.expediente_generado = expediente
                    asistencia.notificado = notificado_ok
                    asistencia.procesado_disciplinario = True
                    asistencia.save(
                        update_fields=[
                            "expediente_generado",
                            "notificado",
                            "procesado_disciplinario",
                        ]
                    )
                    expedientes_creados.append(
                        {
                            "socio_id": asistencia.socio_id,
                            "numero": expediente.numero,
                            "puntos": float(puntos),
                            "tipo": "INASISTENCIA_INJUSTIFICADA",
                        }
                    )

                asistencias_guardadas.append(asistencia)

        logger.info(
            "Asistencia evento ID %s. Sancionable: %s. Asist: %d, Exp: %d, Aperc: %d",
            evento.id,
            es_sancionable,
            len(asistencias_guardadas),
            len(expedientes_creados),
            len(apercibimientos_creados),
        )

        return {
            "evento_id": evento.id,
            "estado_evento": evento.estado,
            "es_sancionable": es_sancionable,
            "motivo_no_sancionable": motivo_no_sancionable,
            "total_asistencias": len(asistencias_guardadas),
            "asistencias_procesadas": len(asistencias_guardadas),
            "expedientes_creados": expedientes_creados,
            "apercibimientos_creados": apercibimientos_creados,
            "expedientes_generados": len(expedientes_creados),
            "apercibimientos_generados": len(apercibimientos_creados),
        }
