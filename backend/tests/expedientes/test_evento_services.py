"""Tests unitarios TDD para servicios de Eventos, Cumplimiento, Asistencia y Notificaciones.

Cubre:
- MeetingComplianceService: preaviso de 2 días hábiles y reporte en 72 hs hábiles.
- AttendanceStrategy: Manual, Biométrico y Factory.
- AttendanceProcessingService: graduación de escala decimal (-0.5, -1.0, -1.5, -2.0),
  inhibición ante eventos no sancionables e inmutabilidad de saldos.
- MeetingNoticeNotificationService: encolado en EmailOutbox con clave de idempotencia.
"""

import zoneinfo
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from expedientes.domain.attendance_strategy import (
    AttendanceStrategyFactory,
    BiometricAttendanceStrategy,
    ManualAttendanceStrategy,
)
from expedientes.domain.holiday_provider import InMemoryHolidayProvider
from expedientes.models import (
    AsistenciaEvento,
    CategoriaEventoEnum,
    EstadoAsistenciaEventoEnum,
    EstadoEventoEnum,
    EventoConvocado,
    EventoInstitucional,
    MetodoCapturaAsistenciaEnum,
    ModalidadEventoEnum,
    ModoConvocatoriaEnum,
    SubtipoReunionEnum,
)
from expedientes.services.attendance_processing_service import AttendanceProcessingService
from expedientes.services.meeting_compliance_service import MeetingComplianceService
from expedientes.services.meeting_notice_notification_service import (
    MeetingNoticeNotificationService,
)
from notifications.models import EmailOutbox
from socios.models import Role


@pytest.fixture
def mock_holiday_provider():
    """Feriados en memoria para pruebas deterministas."""
    feriados = {
        date(2026, 5, 25),  # Lunes 25 de mayo de 2026
        date(2026, 7, 9),  # Jueves 9 de julio de 2026
    }
    return InMemoryHolidayProvider(feriados)


@pytest.fixture
def socio_convocante(make_socio):
    return make_socio(legajo="10001", role=Role.CD)


@pytest.fixture
def socio_uno(make_socio):
    return make_socio(legajo="10002", role=Role.SOCIO)


@pytest.fixture
def socio_dos(make_socio):
    return make_socio(legajo="10003", role=Role.SOCIO)


@pytest.fixture
def socio_tres(make_socio):
    return make_socio(legajo="10004", role=Role.SOCIO)


# ==============================================================================
# 1. Tests de MeetingComplianceService (CA1 / CA2 / CA8)
# ==============================================================================


class TestMeetingComplianceService:
    """Pruebas del cálculo de plazos de preaviso y reporte."""

    def test_preaviso_valido_dos_dias_habiles_intermedios(self, mock_holiday_provider):
        """Publicado un martes a las 10:00 -> vence jueves a las 10:00."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        # Martes 5 de mayo de 2026
        publicacion = datetime(2026, 5, 5, 10, 0, tzinfo=tz)
        # Inicio el jueves 7 de mayo de 2026 a las 18:00 (más de 2 días hábiles)
        inicio_valido = datetime(2026, 5, 7, 18, 0, tzinfo=tz)

        es_valido, motivo = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=publicacion,
            fecha_programada=inicio_valido,
            holiday_provider=mock_holiday_provider,
        )
        assert es_valido is True
        assert motivo is None

    def test_preaviso_invalido_menos_de_dos_dias_habiles(self, mock_holiday_provider):
        """Publicado un martes para el miércoles -> preaviso insuficiente."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        publicacion = datetime(2026, 5, 5, 10, 0, tzinfo=tz)
        inicio_invalido = datetime(2026, 5, 6, 18, 0, tzinfo=tz)

        es_valido, motivo = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=publicacion,
            fecha_programada=inicio_invalido,
            holiday_provider=mock_holiday_provider,
        )
        assert es_valido is False
        assert "menos de 2 días hábiles" in motivo

    def test_preaviso_con_fin_de_semana_y_feriado(self, mock_holiday_provider):
        """Preaviso con feriado: se salta sáb, dom y lunes feriado."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        # Viernes 22 de mayo de 2026 a las 10:00
        publicacion = datetime(2026, 5, 22, 10, 0, tzinfo=tz)
        # Martes 26 (día 1 hábil), Miércoles 27 (día 2 hábil) -> vence miércoles a las 10:00
        inicio_martes = datetime(2026, 5, 26, 18, 0, tzinfo=tz)
        inicio_miercoles = datetime(2026, 5, 27, 11, 0, tzinfo=tz)

        valido_martes, _ = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=publicacion,
            fecha_programada=inicio_martes,
            holiday_provider=mock_holiday_provider,
        )
        assert valido_martes is False  # Solo transcurrió 1 día hábil (el martes)

        valido_miercoles, _ = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=publicacion,
            fecha_programada=inicio_miercoles,
            holiday_provider=mock_holiday_provider,
        )
        assert valido_miercoles is True

    def test_reporte_valido_dentro_de_72_horas_habiles_desde_cierre(self, mock_holiday_provider):
        """Reporte elevado a las 48 hs hábiles del cierre efectivo."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        cierre = datetime(2026, 5, 5, 20, 0, tzinfo=tz)
        reporte = datetime(2026, 5, 7, 19, 0, tzinfo=tz)  # Jueves (2 días después)

        es_valido, motivo = MeetingComplianceService.validate_reporting_deadline(
            fecha_reporte=reporte,
            fecha_hora_cierre_efectivo=cierre,
            holiday_provider=mock_holiday_provider,
        )
        assert es_valido is True
        assert motivo is None

    def test_reporte_extemporaneo_mas_de_72_horas_habiles(self, mock_holiday_provider):
        """Reporte elevado después de las 72 hs hábiles (3 días hábiles)."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        cierre = datetime(2026, 5, 5, 20, 0, tzinfo=tz)  # Martes 20:00
        # 3 días hábiles: Mié (1), Jue (2), Vie (3) -> Viernes 20:00
        reporte_tarde = datetime(2026, 5, 8, 21, 0, tzinfo=tz)  # Viernes 21:00

        es_valido, motivo = MeetingComplianceService.validate_reporting_deadline(
            fecha_reporte=reporte_tarde,
            fecha_hora_cierre_efectivo=cierre,
            holiday_provider=mock_holiday_provider,
        )
        assert es_valido is False
        assert "72 horas hábiles" in motivo

    def test_fallback_reporting_deadline_a_fecha_programada(self, mock_holiday_provider):
        """Si fecha_fin y fecha_hora_cierre_efectivo son None, usa fecha_programada."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        inicio = datetime(2026, 5, 5, 18, 0, tzinfo=tz)
        reporte = datetime(2026, 5, 7, 12, 0, tzinfo=tz)

        es_valido, motivo = MeetingComplianceService.validate_reporting_deadline(
            fecha_reporte=reporte,
            fecha_programada=inicio,
            fecha_fin=None,
            fecha_hora_cierre_efectivo=None,
            holiday_provider=mock_holiday_provider,
        )
        assert es_valido is True

    def test_preaviso_cuenta_dias_habiles_en_hora_argentina_con_entrada_utc(self):
        """H1: publicado el viernes 04/12/2026 22:00 ART (sábado 01:00 UTC).

        Los días hábiles se cuentan desde el viernes local: lunes (1) y martes (2).
        El límite es el martes 08/12 a las 22:00 ART, no el lunes 07/12 a las 22:00.
        """
        sin_feriados = InMemoryHolidayProvider(set())
        art = zoneinfo.ZoneInfo("America/Argentina/Buenos_Aires")
        publicacion_utc = datetime(2026, 12, 5, 1, 0, tzinfo=zoneinfo.ZoneInfo("UTC"))

        limite = MeetingComplianceService.calculate_notice_deadline(
            publicacion_utc, holiday_provider=sin_feriados
        )
        assert limite == datetime(2026, 12, 8, 22, 0, tzinfo=art)

        martes_10_art = datetime(2026, 12, 8, 10, 0, tzinfo=art)
        es_valido, motivo = MeetingComplianceService.validate_notice_period(
            fecha_publicacion=publicacion_utc,
            fecha_programada=martes_10_art,
            holiday_provider=sin_feriados,
        )
        assert es_valido is False
        assert motivo == MeetingComplianceService.MOTIVO_PREAVISO_INSUFICIENTE

    def test_reporte_72h_cuenta_dias_habiles_en_hora_argentina_con_entrada_utc(self):
        """H1: cierre el viernes 04/12/2026 22:00 ART (sábado 01:00 UTC).

        Tres días hábiles locales: lunes, martes y miércoles -> miércoles 09/12 22:00 ART.
        Un reporte del miércoles a las 10:00 ART está en plazo.
        """
        sin_feriados = InMemoryHolidayProvider(set())
        art = zoneinfo.ZoneInfo("America/Argentina/Buenos_Aires")
        cierre_utc = datetime(2026, 12, 5, 1, 0, tzinfo=zoneinfo.ZoneInfo("UTC"))

        limite = MeetingComplianceService.calculate_reporting_deadline(
            fecha_hora_cierre_efectivo=cierre_utc, holiday_provider=sin_feriados
        )
        assert limite == datetime(2026, 12, 9, 22, 0, tzinfo=art)

        es_valido, motivo = MeetingComplianceService.validate_reporting_deadline(
            fecha_reporte=datetime(2026, 12, 9, 10, 0, tzinfo=art),
            fecha_hora_cierre_efectivo=cierre_utc,
            holiday_provider=sin_feriados,
        )
        assert es_valido is True
        assert motivo is None


# ==============================================================================
# 2. Tests de Patrón Strategy para Asistencia
# ==============================================================================


class TestAttendanceStrategies:
    """Pruebas para ManualAttendanceStrategy y BiometricAttendanceStrategy."""

    def test_manual_strategy_processes_only_reported_items_without_auto_absent(self):
        """ManualStrategy procesa los ítems enviados sin convertir no reportados en AUSENTE."""
        evento = EventoInstitucional(
            titulo="Reunión Prueba",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            fecha_programada=timezone.now(),
        )
        strategy = ManualAttendanceStrategy()
        marcaciones = [
            {
                "socio_id": 1,
                "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                "motivo": "A tiempo",
            },
            {
                "socio_id": 2,
                "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_LEVE,
                "minutos_tardanza": 25,
                "motivo": "Demora bondi",
            },
        ]
        convocados = [1, 2, 3]

        records = strategy.process(
            evento=evento, marcaciones=marcaciones, convocados_ids=convocados
        )
        assert len(records) == 2

        dto_s1 = next(r for r in records if r.socio_id == 1)
        assert dto_s1.estado_asistencia == EstadoAsistenciaEventoEnum.PRESENTE
        assert dto_s1.motivo == "A tiempo"

        dto_s2 = next(r for r in records if r.socio_id == 2)
        assert dto_s2.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_LEVE
        assert dto_s2.minutos_tardanza == 25
        assert all(r.socio_id != 3 for r in records)

    def test_biometric_strategy_uses_tolerancia_grave_and_rf64_precedence(self):
        """TS5-86.11: usa evento.tolerancia_grave_minutos y TARDE_GRAVE prevalece (R3-002)."""
        ahora = timezone.now()
        fin = ahora + timedelta(hours=2)
        evento = EventoInstitucional(
            titulo="Reunión Tolerancia Grave",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            fecha_programada=ahora,
            fecha_fin=fin,
            tolerancia_tardanza_minutos=10,
            tolerancia_grave_minutos=20,
        )
        strategy = BiometricAttendanceStrategy()
        marcaciones = [
            # Socio 1: +22 min > tolerancia_grave=20 -> TARDE_GRAVE (aunque < 30)
            {"socio_id": 1, "hora_registro": ahora + timedelta(minutes=22)},
            # Socio 2: a horario pero sale 25 min antes (> 20) -> RETIRO_ANTICIPADO_GRAVE
            {
                "socio_id": 2,
                "hora_registro": ahora + timedelta(minutes=5),
                "hora_salida": fin - timedelta(minutes=25),
            },
            # Socio 3: llega tarde grave (+25) Y se retira grave (-25) -> conserva TARDE_GRAVE
            {
                "socio_id": 3,
                "hora_registro": ahora + timedelta(minutes=25),
                "hora_salida": fin - timedelta(minutes=25),
            },
            # Socio 4: llega tarde leve (+15) y retiro leve (-15) -> mantiene TARDE_LEVE (RF-64)
            {
                "socio_id": 4,
                "hora_registro": ahora + timedelta(minutes=15),
                "hora_salida": fin - timedelta(minutes=15),
            },
        ]

        records = strategy.process(evento=evento, marcaciones=marcaciones)
        by_id = {r.socio_id: r for r in records}
        assert by_id[1].estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_GRAVE
        assert by_id[2].estado_asistencia == EstadoAsistenciaEventoEnum.RETIRO_ANTICIPADO_GRAVE
        assert by_id[3].estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_GRAVE
        assert by_id[4].estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_LEVE

    def test_biometric_strategy_calculates_punctuality_and_tolerances(self):
        """BiometricStrategy clasifica según minutos transcurridos desde fecha_programada."""
        ahora = timezone.now()
        evento = EventoInstitucional(
            titulo="Reunión Biometría",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            fecha_programada=ahora,
            tolerancia_tardanza_minutos=15,
        )
        strategy = BiometricAttendanceStrategy()

        marcaciones = [
            # Socio 1: Fichó a los 10 min -> PRESENTE (dentro de tolerancia de 15)
            {
                "socio_id": 1,
                "hora_registro": ahora + timedelta(minutes=10),
                "dispositivo_id": "RELOJ_01",
            },
            # Socio 2: Fichó a los 22 min -> TARDE_LEVE (15 < 22 <= 30)
            {
                "socio_id": 2,
                "hora_registro": ahora + timedelta(minutes=22),
                "dispositivo_id": "RELOJ_01",
            },
            # Socio 3: Fichó a los 40 min -> TARDE_GRAVE (> 30)
            {
                "socio_id": 3,
                "hora_registro": ahora + timedelta(minutes=40),
                "dispositivo_id": "RELOJ_01",
            },
            # Socio 4: No fichó -> AUSENTE
            {"socio_id": 4, "hora_registro": None},
        ]

        records = strategy.process(
            evento=evento, marcaciones=marcaciones, convocados_ids=[1, 2, 3, 4]
        )
        assert len(records) == 4

        s1 = next(r for r in records if r.socio_id == 1)
        assert s1.estado_asistencia == EstadoAsistenciaEventoEnum.PRESENTE
        assert s1.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO

        s2 = next(r for r in records if r.socio_id == 2)
        assert s2.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_LEVE
        assert s2.minutos_tardanza == 22

        s3 = next(r for r in records if r.socio_id == 3)
        assert s3.estado_asistencia == EstadoAsistenciaEventoEnum.TARDE_GRAVE
        assert s3.minutos_tardanza == 40

        s4 = next(r for r in records if r.socio_id == 4)
        assert s4.estado_asistencia == EstadoAsistenciaEventoEnum.AUSENTE

    def test_factory_resolves_strategy_or_raises(self):
        s_manual = AttendanceStrategyFactory.get_strategy("MANUAL")
        assert isinstance(s_manual, ManualAttendanceStrategy)

        s_bio = AttendanceStrategyFactory.get_strategy(MetodoCapturaAsistenciaEnum.BIOMETRICO)
        assert isinstance(s_bio, BiometricAttendanceStrategy)

        with pytest.raises(ValueError):
            AttendanceStrategyFactory.get_strategy("INVALID_METODO")


# ==============================================================================
# 3. Tests de AttendanceProcessingService (CA2 / CA3 / CA5 / CA9 / CA10)
# ==============================================================================


@pytest.mark.django_db
class TestAttendanceProcessingService:
    """Pruebas del orquestador transaccional de asistencias y graduación."""

    def test_reunion_sancionable_graduaciones_escala_decimal(
        self, socio_convocante, socio_uno, socio_dos, socio_tres, mock_holiday_provider
    ):
        """Verifica la escala de 0.0 (presente), -0.5 (tardanza grave) y -1.0 (falta ordinaria)."""
        tz = zoneinfo.ZoneInfo("America/Argentina/Cordoba")
        # Publicado con 3 días hábiles de preaviso
        pub = datetime(2026, 5, 5, 10, 0, tzinfo=tz)
        prog = datetime(2026, 5, 8, 18, 0, tzinfo=tz)
        cierre = datetime(2026, 5, 8, 20, 0, tzinfo=tz)
        rep = datetime(2026, 5, 9, 10, 0, tzinfo=tz)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión Ordinaria Mayo",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            fecha_publicacion=pub,
            fecha_programada=prog,
            fecha_fin=prog + timedelta(hours=2),
            convocante=socio_convocante,
            estado=EstadoEventoEnum.EN_CURSO,
            modo_convocatoria=ModoConvocatoriaEnum.PERSONALIZADA,
            es_obligatoria=True,
        )

        marcaciones = [
            {
                "socio_id": socio_uno.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                "motivo": "Presente",
            },
            {
                "socio_id": socio_dos.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_GRAVE,
                "minutos_tardanza": 35,
                "motivo": "Llegó 35 min tarde",
            },
            {
                "socio_id": socio_tres.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                "motivo": "Faltó sin aviso",
            },
        ]

        result = AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=marcaciones,
            fecha_reporte=rep,
            fecha_hora_cierre_efectivo=cierre,
            holiday_provider=mock_holiday_provider,
        )

        assert result["es_sancionable"] is True
        assert len(result["expedientes_creados"]) == 2  # socio_dos (-0.5) y socio_tres (-1.0)

        # Verificar socio_uno: sin expediente ni apercibimiento
        asist_1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        assert asist_1.expediente_generado is None
        assert asist_1.apercibimiento_generado is None

        # Verificar socio_dos: expediente de tardanza grave por -0.50
        asist_2 = AsistenciaEvento.objects.get(evento=evento, socio=socio_dos)
        assert asist_2.expediente_generado is not None
        assert asist_2.expediente_generado.puntos == Decimal("-0.50")
        assert asist_2.expediente_generado.estado == "justificando"
        assert asist_2.notificado is True
        assert "Llegó 35 min tarde" in asist_2.motivo

        # Verificar socio_tres: expediente por inasistencia ordinaria por -1.00
        asist_3 = AsistenciaEvento.objects.get(evento=evento, socio=socio_tres)
        assert asist_3.expediente_generado is not None
        assert asist_3.expediente_generado.puntos == Decimal("-1.00")
        assert asist_3.expediente_generado.estado == "justificando"
        assert asist_3.notificado is True
        assert "Faltó sin aviso" in asist_3.motivo

    def test_reunion_extraordinaria_aplica_escala_1_5_puntos(
        self, socio_convocante, socio_uno, mock_holiday_provider
    ):
        """Inasistencia a Extraordinaria genera expediente de -1.50 puntos (Art. 85.b)."""
        ahora = timezone.now()
        pub = ahora - timedelta(days=10)
        prog = ahora - timedelta(hours=5)
        fin = ahora - timedelta(hours=3)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión Extraordinaria de CD",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ESPECIAL,
            fecha_publicacion=pub,
            fecha_programada=prog,
            fecha_fin=fin,
            convocante=socio_convocante,
            estado=EstadoEventoEnum.EN_CURSO,
            es_obligatoria=True,
        )

        marcaciones = [
            {
                "socio_id": socio_uno.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                "motivo": "Ausente a Extraordinaria",
            },
        ]

        result = AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=marcaciones,
            fecha_reporte=ahora,
            holiday_provider=mock_holiday_provider,
        )

        assert result["es_sancionable"] is True
        asist = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        assert asist.expediente_generado.puntos == Decimal("-1.50")

    def test_asamblea_aplica_escala_2_0_puntos(
        self, socio_convocante, socio_uno, mock_holiday_provider
    ):
        """Inasistencia a Asamblea genera expediente de -2.00 puntos (Art. 85.c)."""
        ahora = timezone.now()
        pub = ahora - timedelta(days=10)
        prog = ahora - timedelta(hours=5)
        fin = ahora - timedelta(hours=3)

        evento = EventoInstitucional.objects.create(
            titulo="Asamblea General Ordinaria",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.ASAMBLEA_ORDINARIA,
            fecha_publicacion=pub,
            fecha_programada=prog,
            fecha_fin=fin,
            convocante=socio_convocante,
            estado=EstadoEventoEnum.EN_CURSO,
            es_obligatoria=True,
        )

        marcaciones = [
            {
                "socio_id": socio_uno.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                "motivo": "Ausente Asamblea",
            },
        ]

        AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=marcaciones,
            fecha_reporte=ahora,
            holiday_provider=mock_holiday_provider,
        )

        asist = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        assert asist.expediente_generado.puntos == Decimal("-2.00")

    def test_evento_no_sancionable_inhibe_apertura_de_expedientes_y_apercibimientos(
        self, socio_convocante, socio_uno, socio_dos, mock_holiday_provider
    ):
        """Evento extemporáneo (CA2): guarda asistencias pero 0 sanciones."""
        ahora = timezone.now()
        # Publicado con pocas horas de anticipación (menos de 2 días hábiles)
        pub = ahora - timedelta(hours=6)
        prog = ahora - timedelta(hours=4)
        fin = ahora - timedelta(hours=2)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión Imprevista Extemporánea",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            fecha_publicacion=pub,
            fecha_programada=prog,
            fecha_fin=fin,
            convocante=socio_convocante,
            estado=EstadoEventoEnum.EN_CURSO,
            es_obligatoria=True,
        )

        marcaciones = [
            {
                "socio_id": socio_uno.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_LEVE,
                "motivo": "Llegó tarde",
            },
            {
                "socio_id": socio_dos.id,
                "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                "motivo": "No fue",
            },
        ]

        result = AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=marcaciones,
            fecha_reporte=prog + timedelta(hours=2),
            holiday_provider=mock_holiday_provider,
        )

        assert result["es_sancionable"] is False
        assert "menos de 2 días hábiles" in result["motivo_no_sancionable"]
        assert len(result["expedientes_creados"]) == 0
        assert len(result["apercibimientos_creados"]) == 0

        # Asistencias estadísticas sin sanciones vinculadas
        asist_1 = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        asist_2 = AsistenciaEvento.objects.get(evento=evento, socio=socio_dos)
        assert asist_1.expediente_generado is None
        assert asist_1.apercibimiento_generado is None
        assert asist_2.expediente_generado is None
        assert asist_2.apercibimiento_generado is None


# ==============================================================================
# 4. Tests de MeetingNoticeNotificationService (CA7)
# ==============================================================================


@pytest.mark.django_db
class TestMeetingNoticeNotificationService:
    """Pruebas del encolador transaccional de correos Outbox."""

    def test_enqueue_meeting_notices_creates_outbox_with_idempotency(
        self, socio_convocante, socio_uno, socio_dos
    ):
        """Verifica la generación de correos Outbox con clave de idempotencia por socio."""
        ahora = timezone.now()
        inicio = ahora + timedelta(days=3)

        evento = EventoInstitucional.objects.create(
            titulo="Convocatoria Plenario General",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_SUBCOMISION,
            modalidad=ModalidadEventoEnum.VIRTUAL,
            ubicacion="https://meet.google.com/aveit-test",
            fecha_publicacion=ahora,
            fecha_programada=inicio,
            convocante=socio_convocante,
            modo_convocatoria=ModoConvocatoriaEnum.PERSONALIZADA,
            es_obligatoria=True,
            es_sancionable=True,
        )

        outboxes = MeetingNoticeNotificationService.enqueue_meeting_notices(
            evento=evento,
            socios_ids=[socio_uno.id, socio_dos.id],
        )

        assert len(outboxes) == 2
        for ob in outboxes:
            assert "Convocatoria" in ob.subject
            assert "https://meet.google.com/aveit-test" in ob.body_text
            assert "Asistencia obligatoria" in ob.body_text
            assert "sancionable" not in ob.body_text.lower()
            assert "/#/mis-convocatorias" in ob.body_text
            assert "/#/mis-convocatorias" in ob.body_html
            assert f"/eventos-asistencia/{evento.id}" not in ob.body_text

        # Reintento: idempotencia no debe crear filas duplicadas
        outboxes_retry = MeetingNoticeNotificationService.enqueue_meeting_notices(
            evento=evento,
            socios_ids=[socio_uno.id, socio_dos.id],
        )
        assert len(outboxes_retry) == 2
        assert EmailOutbox.objects.filter(metadata__evento_id=evento.id).count() == 2

    def test_frontend_link_and_resolve_convocados_empty_list_and_naive_datetime(
        self, socio_convocante, socio_uno
    ):
        """DA-5 (FRONTEND_URL vacío/trailing), B2 (socios_ids=[]) y naive datetime en correos."""
        from django.test import override_settings

        from expedientes.models import EventoConvocado
        from expedientes.services.meeting_notice_notification_service import frontend_link

        with override_settings(FRONTEND_URL="https://sgd.aveit.org.ar/"):
            assert (
                frontend_link("mis-convocatorias") == "https://sgd.aveit.org.ar/#/mis-convocatorias"
            )
        with override_settings(FRONTEND_URL=""):
            assert (
                frontend_link("/mis-convocatorias") == "http://localhost:4200/#/mis-convocatorias"
            )
        with override_settings(FRONTEND_URL=None):
            assert frontend_link("mis-convocatorias") == "http://localhost:4200/#/mis-convocatorias"

        naive_dt = datetime(2026, 12, 10, 18, 0)
        evento = EventoInstitucional.objects.create(
            titulo="Evento Convocados Persistidos",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_GRUPO,
            modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
            lugar="Sede AVEIT",
            fecha_publicacion=timezone.now(),
            fecha_programada=timezone.make_aware(naive_dt),
            convocante=socio_convocante,
            modo_convocatoria=ModoConvocatoriaEnum.GRUPO,
            grupo_convocado="58",
            es_obligatoria=True,
            es_sancionable=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_uno)
        resolved = MeetingNoticeNotificationService.resolve_convocados(evento, socios_ids=[])
        assert [s.id for s in resolved] == [socio_uno.id]

        evento.fecha_programada = naive_dt
        payload = MeetingNoticeNotificationService.build_notice_payload(evento, socio_uno)
        assert "10/12/2026 a las 18:00 hs" in payload["body_text"]

    def test_check_notice_advance_usa_fecha_local_art_y_sin_citas_art(self, mock_holiday_provider):
        """m-02 y M14: check_notice_advance normaliza a hora local ART y sin citas 'Art.'."""
        from datetime import timezone as dt_tz
        from zoneinfo import ZoneInfo

        art_tz = ZoneInfo("America/Argentina/Buenos_Aires")
        # Miércoles 2026-11-25 22:30 ART == Jueves 2026-11-26 01:30 UTC
        ahora_art = datetime(2026, 11, 25, 22, 30, tzinfo=art_tz)
        ahora_utc = ahora_art.astimezone(dt_tz.utc)
        # Viernes 2026-11-27 22:30 ART == Sábado 2026-11-28 01:30 UTC (2 días hábiles ART)
        prog_art = datetime(2026, 11, 27, 22, 30, tzinfo=art_tz)
        prog_utc = prog_art.astimezone(dt_tz.utc)

        res_utc = MeetingComplianceService.check_notice_advance(
            ahora=ahora_utc,
            fecha_programada=prog_utc,
            holiday_provider=mock_holiday_provider,
        )
        res_art = MeetingComplianceService.check_notice_advance(
            ahora=ahora_art,
            fecha_programada=prog_art,
            holiday_provider=mock_holiday_provider,
        )
        assert res_utc["dias_habiles"] == res_art["dias_habiles"] == 2
        assert "Art." not in MeetingComplianceService.MOTIVO_PREAVISO_INSUFICIENTE
        assert "Art." not in MeetingComplianceService.MOTIVO_REPORTE_EXTEMPORANEO

    def test_db_group_membership_adapter_and_preview_without_mass_fallback(self, make_legacy_socio):
        """DbGroupMembershipAdapter lee SocioEstadoHistorial.idGrupo y no hace fallback masivo."""
        from expedientes.domain.convocatoria import ConvocatoriaValidationError
        from expedientes.services.group_membership_adapter import DbGroupMembershipAdapter

        s_g58 = make_legacy_socio(nro_socio=6101, social_year=6, grupo=58)
        s_g62 = make_legacy_socio(nro_socio=6102, social_year=2, grupo=62)
        s_sin_grupo = make_legacy_socio(nro_socio=6103, social_year=4, grupo=None)

        adapter = DbGroupMembershipAdapter()
        groups = adapter.group_by_socio_id([s_g58.id, s_g62.id, s_sin_grupo.id])
        assert groups == {s_g58.id: 58, s_g62.id: 62, s_sin_grupo.id: None}

        socios, omitidos, _ = MeetingNoticeNotificationService.preview_convocados(
            modo_convocatoria=ModoConvocatoriaEnum.GRUPO,
            grupo_convocado="G58, 62",
            current_year=2026,
        )
        assert {s.id for s in socios} == {s_g58.id, s_g62.id}
        assert omitidos >= 1

        with pytest.raises(ConvocatoriaValidationError, match="G99"):
            MeetingNoticeNotificationService.preview_convocados(
                modo_convocatoria=ModoConvocatoriaEnum.GRUPO,
                grupo_convocado="G99",
                current_year=2026,
            )

    def test_biometrico_conserva_metadatos_en_guardado_manual_y_bloquea_ausente(
        self, socio_convocante, socio_uno, mock_holiday_provider
    ):
        """B1: El guardado manual preserva BIOMETRICO/horas y prohíbe pasar a AUSENTE."""
        ahora = timezone.now()
        prog = ahora - timedelta(hours=3)
        fin = ahora - timedelta(hours=1)
        hora_in = prog + timedelta(minutes=25)
        hora_out = fin - timedelta(minutes=5)

        evento = EventoInstitucional.objects.create(
            titulo="Reunión Biométrica B1",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_GRUPO,
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=prog,
            fecha_fin=fin,
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=socio_convocante,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_uno)
        AsistenciaEvento.objects.create(
            evento=evento,
            socio=socio_uno,
            estado_asistencia=EstadoAsistenciaEventoEnum.TARDE_LEVE,
            hora_registro=hora_in,
            hora_salida=hora_out,
            minutos_tardanza=25,
            minutos_retiro_anticipado=5,
            metodo_captura=MetodoCapturaAsistenciaEnum.BIOMETRICO,
            dispositivo_id="BIO-CENTRAL-02",
            motivo="",
        )

        # Guardar manualmente a JUSTIFICADO debe preservar BIOMETRICO y marcas de tiempo
        AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=[
                {
                    "socio_id": socio_uno.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.JUSTIFICADO,
                    "motivo": "Presentó certificado médico de guardia",
                }
            ],
            metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
            cerrar_evento=False,
            holiday_provider=mock_holiday_provider,
        )
        asist_db = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        assert asist_db.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert asist_db.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO
        assert asist_db.dispositivo_id == "BIO-CENTRAL-02"
        assert asist_db.hora_registro == hora_in
        assert asist_db.hora_salida == hora_out
        assert asist_db.minutos_tardanza == 25

        # Intentar pasarla a AUSENTE en guardado manual debe fallar sin alterar la fila
        with pytest.raises(ValidationError, match="Ausente"):
            AttendanceProcessingService.process_event_attendance(
                evento_id=evento.id,
                marcaciones=[
                    {
                        "socio_id": socio_uno.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "Intento inválido",
                    }
                ],
                metodo_captura=MetodoCapturaAsistenciaEnum.MANUAL,
                cerrar_evento=False,
                holiday_provider=mock_holiday_provider,
            )
        asist_db.refresh_from_db()
        assert asist_db.estado_asistencia == EstadoAsistenciaEventoEnum.JUSTIFICADO
        assert asist_db.metodo_captura == MetodoCapturaAsistenciaEnum.BIOMETRICO

    def test_cierre_con_motivo_medico_no_rompe_opening_notification_y_usa_caratula_neutra(
        self, socio_convocante, socio_uno, mock_holiday_provider
    ):
        """B2: Un motivo sensible queda solo en tribunal_asistente (sin contaminar expediente)."""
        from expedientes.models import Expediente
        from expedientes.services.opening_notification_service import OpeningNotificationService

        ahora = timezone.now()
        evento = EventoInstitucional.objects.create(
            titulo="Plenario de Sede B2",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_GRUPO,
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=socio_convocante,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=evento, socio=socio_uno)
        motivo_sensible = (
            "Ausente sin aviso; refirió internación médica y diagnóstico clínico no acreditado"
        )

        result = AttendanceProcessingService.process_event_attendance(
            evento_id=evento.id,
            marcaciones=[
                {
                    "socio_id": socio_uno.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": motivo_sensible,
                }
            ],
            cerrar_evento=True,
            holiday_provider=mock_holiday_provider,
        )
        assert len(result["expedientes_creados"]) == 1
        asist = AsistenciaEvento.objects.get(evento=evento, socio=socio_uno)
        assert asist.motivo == motivo_sensible

        exp = Expediente.objects.get(numero=result["expedientes_creados"][0]["numero"])
        assert motivo_sensible not in exp.motivo
        assert "internación" not in exp.motivo.lower()
        assert "Art." not in exp.motivo
        assert "Inasistencia sin justificar a Plenario de Sede B2" in exp.motivo

        # Notificar apertura no falla en NotificationSanitizer y no expone el motivo en EmailOutbox
        _, outbox = OpeningNotificationService.dispatch_opening(expediente_id=exp.id)
        assert motivo_sensible not in outbox.body_text
        assert "internación" not in outbox.body_text.lower()
        assert motivo_sensible not in outbox.subject

    def test_cierre_bloqueado_sin_fin_o_con_sin_registro_y_no_obligatorio_cero_actuaciones(
        self, socio_convocante, socio_uno, socio_dos, mock_holiday_provider
    ):
        """RF-61, RF-62 y RF-65: Bloqueos de cierre y cero actuaciones en no obligatorios."""
        ahora = timezone.now()
        ev_sin_fin = EventoInstitucional.objects.create(
            titulo="Evento Sin Fin",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_GRUPO,
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(hours=2),
            fecha_fin=None,
            estado=EstadoEventoEnum.ABIERTO,
            convocante=socio_convocante,
            es_obligatoria=True,
        )
        EventoConvocado.objects.create(evento=ev_sin_fin, socio=socio_uno)

        with pytest.raises(ValidationError, match="hora de fin"):
            AttendanceProcessingService.process_event_attendance(
                evento_id=ev_sin_fin.id,
                marcaciones=[
                    {
                        "socio_id": socio_uno.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.PRESENTE,
                        "motivo": "Asistió",
                    }
                ],
                cerrar_evento=True,
                holiday_provider=mock_holiday_provider,
            )

        ev_incompleto = EventoInstitucional.objects.create(
            titulo="Evento Incompleto",
            categoria=CategoriaEventoEnum.REUNION,
            tipo=SubtipoReunionEnum.DE_GRUPO,
            fecha_publicacion=ahora - timedelta(days=10),
            fecha_programada=ahora - timedelta(hours=3),
            fecha_fin=ahora - timedelta(hours=1),
            estado=EstadoEventoEnum.EN_CURSO,
            convocante=socio_convocante,
            es_obligatoria=False,
        )
        EventoConvocado.objects.create(evento=ev_incompleto, socio=socio_uno)
        EventoConvocado.objects.create(evento=ev_incompleto, socio=socio_dos)

        with pytest.raises(ValidationError, match="Sin registro"):
            AttendanceProcessingService.process_event_attendance(
                evento_id=ev_incompleto.id,
                marcaciones=[
                    {
                        "socio_id": socio_uno.id,
                        "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                        "motivo": "No vino",
                    }
                ],
                cerrar_evento=True,
                holiday_provider=mock_holiday_provider,
            )

        # Al completar todos en evento no obligatorio, cierra en FINALIZADO sin actuaciones (RF-65)
        res_ok = AttendanceProcessingService.process_event_attendance(
            evento_id=ev_incompleto.id,
            marcaciones=[
                {
                    "socio_id": socio_uno.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.AUSENTE,
                    "motivo": "No vino",
                },
                {
                    "socio_id": socio_dos.id,
                    "estado_asistencia": EstadoAsistenciaEventoEnum.TARDE_LEVE,
                    "motivo": "Llegó tarde",
                },
            ],
            cerrar_evento=True,
            holiday_provider=mock_holiday_provider,
        )
        assert res_ok["estado_evento"] == EstadoEventoEnum.FINALIZADO
        assert res_ok["expedientes_generados"] == 0
        assert res_ok["apercibimientos_generados"] == 0
