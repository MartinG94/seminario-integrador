"""Tests de integración para el comando import_historical_expedientes."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import Sum

from expedientes.models import (
    AsientoLibroMayor,
    AtencionFelicitacion,
    CambioEstadoExpediente,
    DecisionCausalDescargo,
    DecisionCausalEnum,
    DescargoExpediente,
    EstadoExpedienteEnum,
    EstadoResolucionEnum,
    Expediente,
    ExpedienteNumberSequence,
    Resolucion,
    SolicitudT01,
    TipoAsientoLibroMayorEnum,
    TipoDescargoEnum,
    detectar_medida_expediente,
)
from expedientes.services.ledger_service import LedgerService
from expedientes.services.publication_service import calcular_hash_resolucion
from expedientes.services.reportes_service import ReportesMetricsService, ReportesService
from padron.models import Socio as PadronSocio
from padron.models import SocioEmail, SocioEstudio
from padron.models import Subcomision as PadronSubcomision
from ranking.models import PuntajeAplicado, PuntajeGeneral
from socios.models import Role, Socio, Subcomision

UserModel = get_user_model()


def _create_padron_socio(
    *,
    nro_socio: int,
    apellido: str,
    nombre: str,
    legajo: int,
    email: str,
    subcomision: PadronSubcomision,
    ano_social: int = 3,
) -> PadronSocio:
    ps = PadronSocio(
        nroSocio=nro_socio,
        apellido=apellido,
        nombre=nombre,
        fechaIngreso=date(2021, 3, 1),
        codTipoDoc=1,
        nroDoc=30000000 + nro_socio,
        fechaNac=date(2001, 5, 10),
        codSexo=1,
        subcomision=subcomision,
        anoSocial=ano_social,
        idTipoSocio=1,
    )
    ps._allow_write = True
    ps.save(force_insert=True)

    est = SocioEstudio(
        compositeKey=nro_socio * 10 + 1,
        socio=ps,
        nroLegajo=legajo,
        codEspecialidad=1,
    )
    est._allow_write = True
    est.save(force_insert=True)

    em = SocioEmail(
        compositeKey=nro_socio * 10 + 1,
        socio=ps,
        idEmail=1,
        email=email,
        comprobado=True,
        habilitado=True,
    )
    em._allow_write = True
    em.save(force_insert=True)
    return ps


def _write_sample_dataset(tmp_path: Path) -> Path:
    expedientes_json = [
        {
            "numero_expediente": "01/2022",
            "resolucion": "Resolución 01/2022",
            "lo_visto": "Inasistencia injustificada a Asamblea General Ordinaria.",
            "considerando": "Que el socio no presentó justificativo para la asamblea.",
            "se_resuelve": (
                "Artículo N° 1: Sancionar con un (1) punto negativo (-1.0) a:\n"
                "91001 Perez, Juan\n"
                "Artículo N° 2: Considerar como válidos los justificativos presentados por:\n"
                "91002 Gomez, Ana\n"
                "Artículo N° 3: Notifíquese y publíquese."
            ),
        },
        {
            "numero_expediente": "02/2024",
            "resolucion": "Resolución 02/2024",
            "lo_visto": "Solicitud T01 por limpieza de sede social.",
            "considerando": "Desempeño destacado en limpieza de anfiteatro y reunión.",
            "se_resuelve": (
                "Artículo N° 1: Otorgar una felicitación (0.33) a:\n"
                "91001 Perez, Juan\n"
                "Artículo N° 2: Notifíquese."
            ),
        },
        {
            "numero_expediente": "05/2026",
            "resolucion": "Resolución 05/2026",
            "lo_visto": "Llamado de atención por impuntualidad en reunión.",
            "considerando": "Tardanza en reunión de subcomisión.",
            "se_resuelve": (
                "Artículo N° 1: Aplicar un (1) llamado de atención (-0.33) a:\n"
                "91003 Diaz, Sofia\n"
                "Artículo N° 2: Notifíquese."
            ),
        },
    ]
    (tmp_path / "expedientes.json").write_text(
        json.dumps(expedientes_json, ensure_ascii=False),
        encoding="utf-8",
    )

    csv_rows = [
        {
            "Nº de Expediente": "02/2024",
            "Expediente": "2",
            "Año": "2024",
            "Razón": "Limpieza de sede social",
            "Reglamento Respaldante": "Art. 83",
            "Solicitante": "91002 - Ana Gomez",
            "Puntuación": "0,33",
            "Tipo": "Premiación",
            "Graduación": "Baja",
            "Motivo": "Jornada de limpieza previa a asamblea",
        },
        {
            "Nº de Expediente": "05/2026",
            "Expediente": "5",
            "Año": "2026",
            "Razón": "Impuntualidad en reunión",
            "Reglamento Respaldante": "Art. 15",
            "Solicitante": "91001 - Juan Perez",
            "Puntuación": "-0,33",
            "Tipo": "Sanción",
            "Graduación": "Leve",
            "Motivo": "Inasistencia parcial a reunión de subcomisión",
        },
    ]
    fieldnames = list(csv_rows[0].keys())
    with (tmp_path / "Registro - T01.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(csv_rows)

    return tmp_path


@pytest.fixture
def sample_historical_env(db, tmp_path: Path, make_socio):
    """Prepara padrón, socio existente sin numero_socio y dataset histórico mínimo."""
    padron_sub = PadronSubcomision.objects.filter(codSubcomision=991).first()
    if padron_sub is None:
        padron_sub = PadronSubcomision(codSubcomision=991, nombre="Cómputos")
        padron_sub._allow_write = True
        padron_sub.save(force_insert=True)
    if not Subcomision.objects.filter(name="Cómputos").exists():
        Subcomision.objects.create(name="Cómputos")

    # Socio existente cuyo username coincide con nroSocio y tiene numero_socio=None (para backfill)
    make_socio(
        legajo="91001",
        role=Role.TD,
        social_year=5,
        email="perez.juan@aveit.test",
        numero_socio=None,
    )
    _create_padron_socio(
        nro_socio=91001,
        apellido="Perez",
        nombre="Juan",
        legajo=81001,
        email="perez.juan@aveit.test",
        subcomision=padron_sub,
        ano_social=5,
    )
    # Socios históricos ausentes en socios_socio (deben crearse deshabilitados)
    _create_padron_socio(
        nro_socio=91002,
        apellido="Gomez",
        nombre="Ana",
        legajo=81002,
        email="gomez.ana@aveit.test",
        subcomision=padron_sub,
        ano_social=4,
    )
    _create_padron_socio(
        nro_socio=91003,
        apellido="Diaz",
        nombre="Sofia",
        legajo=81003,
        email="diaz.sofia@aveit.test",
        subcomision=padron_sub,
        ano_social=2,
    )

    data_dir = _write_sample_dataset(tmp_path)
    return data_dir


@pytest.mark.django_db
class TestImportHistoricalExpedientes:
    def test_sample_import_creates_full_graph_and_updates_reports(self, sample_historical_env):
        call_command("import_historical_expedientes", data_dir=str(sample_historical_env))

        # 1. Backfill + creación de socios históricos inactivos
        socio_91001 = Socio.objects.get(numero_socio=91001)
        assert socio_91001.is_enabled is True
        socio_91002 = Socio.objects.get(numero_socio=91002)
        assert socio_91002.is_enabled is False
        assert socio_91002.user.is_active is False
        assert not socio_91002.user.has_usable_password()
        assert socio_91002.legajo == "81002"
        assert socio_91002.email == "gomez.ana@aveit.test"

        # 2. Expedientes, T01, Resoluciones, Cambios de estado, Descargos y Libro Mayor
        assert Expediente.objects.count() == 3
        exp1 = Expediente.objects.get(numero="1/2022")
        assert exp1.estado == EstadoExpedienteEnum.EMITIDO
        assert exp1.created_at.year == 2022
        assert exp1.updated_at >= exp1.created_at
        assert set(exp1.socios.values_list("numero_socio", flat=True)) == {91001, 91002}

        res1 = Resolucion.objects.get(expediente=exp1, version=1)
        assert res1.estado == EstadoResolucionEnum.ISSUED
        assert res1.contenido_hash == calcular_hash_resolucion(res1)
        assert res1.created_at == exp1.created_at

        cambio1 = CambioEstadoExpediente.objects.get(expediente=exp1)
        assert cambio1.estado_anterior == EstadoExpedienteEnum.CREADO
        assert cambio1.estado_nuevo == EstadoExpedienteEnum.EMITIDO
        assert cambio1.fecha_hora == res1.issued_at

        descargo = DescargoExpediente.objects.get(expediente=exp1, socio=socio_91002)
        assert descargo.tipo == TipoDescargoEnum.T02_CERTIFICADO
        assert descargo.es_vigente is True
        decision = DecisionCausalDescargo.objects.get(descargo=descargo)
        assert decision.decision == DecisionCausalEnum.ACCEPTED

        # T01 reglas de clean() para felicitación (0.25) y llamado de atención (-0.25)
        # Expediente.puntos y Resolucion.puntos_finales almacenan 0.00 para medidas 3:1
        exp2 = Expediente.objects.get(numero="2/2024")
        assert exp2.puntos == Decimal("0.00")
        assert detectar_medida_expediente(exp2) == "FELICITACION"
        t01_2 = SolicitudT01.objects.get(expediente=exp2)
        assert t01_2.estado == SolicitudT01.Estado.ISSUED
        assert t01_2.puntos == Decimal("0.25")
        assert t01_2.puntaje_especial == SolicitudT01.PuntajeEspecial.FELICITACION
        assert t01_2.created_at == exp2.created_at

        exp5 = Expediente.objects.get(numero="5/2026")
        assert exp5.puntos == Decimal("0.00")
        assert detectar_medida_expediente(exp5) == "LLAMADO_ATENCION"
        t01_5 = SolicitudT01.objects.get(expediente=exp5)
        assert t01_5.puntos == Decimal("-0.25")
        assert t01_5.puntaje_especial == SolicitudT01.PuntajeEspecial.LLAMADO_ATENCION

        # Libro mayor, contadores 3:1 y cadena SHA-256 por socio
        assert PuntajeAplicado.objects.filter(socio_id=91001).count() == 1
        assert PuntajeAplicado.objects.filter(socio_id=91003).count() == 0
        assert AtencionFelicitacion.objects.get(socio=socio_91001).felicitaciones == 1
        socio_91003 = Socio.objects.get(numero_socio=91003)
        assert AtencionFelicitacion.objects.get(socio=socio_91003).llamadosAtencion == 1
        assert AsientoLibroMayor.objects.filter(socio=socio_91001).count() == 2
        assert LedgerService.verificar_cadena(socio_91001).valida is True
        asiento_91003 = AsientoLibroMayor.objects.get(socio=socio_91003)
        assert asiento_91003.tipo == TipoAsientoLibroMayorEnum.LLAMADO_ATENCION
        assert asiento_91003.puntos == Decimal("0.00")
        assert asiento_91003.contador_resultante == 1
        assert asiento_91003.puntaje_aplicado_id is None
        assert LedgerService.verificar_cadena(socio_91003).valida is True

        # Secuencias 2022..2026
        assert ExpedienteNumberSequence.objects.get(year=2022).last_value == 1
        assert ExpedienteNumberSequence.objects.get(year=2024).last_value == 2
        assert ExpedienteNumberSequence.objects.get(year=2026).last_value == 5

        # ReportesService / ReportesMetricsService
        t01_metrics = ReportesService.obtener_metricas_t01()
        assert t01_metrics["kpis"]["expedientes_generados"] == 3

        reuniones_metrics = ReportesService.obtener_metricas_reuniones()
        assert reuniones_metrics["kpis"]["expedientes_generados"] == 3

        resumen = ReportesMetricsService.calculate_resumen()
        assert resumen["kpis_resumen"]["total_expedientes"] == 3
        assert resumen["kpis_resumen"]["emitidos"] == 3
        assert resumen["kpis_resumen"]["tiempo_vida_promedio_dias"] > 0

    def test_dry_run_rolls_back_everything(self, sample_historical_env):
        initial_socios = Socio.objects.count()
        call_command(
            "import_historical_expedientes",
            data_dir=str(sample_historical_env),
            dry_run=True,
        )
        assert Expediente.objects.count() == 0
        assert SolicitudT01.objects.count() == 0
        assert Resolucion.objects.count() == 0
        assert AsientoLibroMayor.objects.count() == 0
        assert PuntajeAplicado.objects.count() == 0
        assert Socio.objects.count() == initial_socios

    def test_idempotency_skips_existing_without_reset(self, sample_historical_env):
        call_command("import_historical_expedientes", data_dir=str(sample_historical_env))
        call_command("import_historical_expedientes", data_dir=str(sample_historical_env))

        assert Expediente.objects.count() == 3
        assert SolicitudT01.objects.count() == 2
        assert Resolucion.objects.count() == 3
        assert AsientoLibroMayor.objects.count() == 3
        assert PuntajeAplicado.objects.count() == 1

    def test_reset_preserves_and_renumbers_in_progress_and_keeps_puntaje_general(
        self, sample_historical_env
    ):
        socio_91001 = Socio.objects.get(user__username="91001")

        # PuntajeGeneral previo que jamás debe tocarse
        pg = PuntajeGeneral(socio_id=91001, puntos=Decimal("42.50"))
        pg._allow_write = True
        pg.save(force_insert=True)

        # Expediente emitido previo que debe eliminarse con --reset
        old_emitted = Expediente.objects.create(
            numero="1/2022",
            socio=socio_91001,
            motivo="Viejo emitido",
            puntos=Decimal("-2.00"),
            estado=EstadoExpedienteEnum.EMITIDO,
        )
        old_res = Resolucion.objects.create(
            expediente=old_emitted,
            version=1,
            estado=EstadoResolucionEnum.ISSUED,
            numero_expediente_snapshot="1/2022",
            created_by=socio_91001.user,
            issued_by=socio_91001.user,
        )
        CambioEstadoExpediente.objects.create(
            expediente=old_emitted,
            estado_anterior=EstadoExpedienteEnum.CREADO,
            estado_nuevo=EstadoExpedienteEnum.EMITIDO,
        )
        mov = PuntajeAplicado.registrar_movimiento(
            nro_socio=91001,
            puntos=Decimal("-2.00"),
            expediente_id=old_emitted.pk,
        )
        AsientoLibroMayor.objects.create(
            resolucion=old_res,
            expediente=old_emitted,
            socio=socio_91001,
            nro_socio=91001,
            tipo=TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS,
            puntos=Decimal("-2.00"),
            puntaje_aplicado_id=mov.pk,
            hash_anterior="0" * 64,
            hash_transaccion="f" * 64,
        )

        # Dos expedientes en trámite (estado != emitido) que deben conservarse y renumerarse
        in_prog_1 = Expediente.objects.create(
            numero="1/2026",
            socio=socio_91001,
            motivo="En trámite 1",
            puntos=Decimal("-1.00"),
            estado=EstadoExpedienteEnum.JUSTIFICANDO,
        )
        t01_in_prog = SolicitudT01.objects.create(
            estado=SolicitudT01.Estado.ISSUED,
            solicitante=socio_91001,
            destinatario_socio_id=socio_91001.pk,
            destinatarios_socios_ids=[socio_91001.pk],
            tipo_accion=SolicitudT01.TipoAccion.SANCTION,
            puntos=Decimal("-1.00"),
            numero_expediente="1/2026",
            expediente=in_prog_1,
        )
        in_prog_2 = Expediente.objects.create(
            numero="2/2026",
            socio=socio_91001,
            motivo="En trámite 2",
            puntos=Decimal("1.00"),
            estado=EstadoExpedienteEnum.REVISION_RESOLUCION,
        )
        res_in_prog_2 = Resolucion.objects.create(
            expediente=in_prog_2,
            version=1,
            estado=EstadoResolucionEnum.DRAFT,
            numero_expediente_snapshot="2/2026",
            created_by=socio_91001.user,
        )

        call_command(
            "import_historical_expedientes",
            data_dir=str(sample_historical_env),
            reset=True,
        )

        # Se preservan los 2 en trámite + se importan los 3 históricos = 5 expedientes
        assert Expediente.objects.count() == 5
        in_prog_1.refresh_from_db()
        in_prog_2.refresh_from_db()
        t01_in_prog.refresh_from_db()
        res_in_prog_2.refresh_from_db()

        assert in_prog_1.numero == "6/2026"
        assert t01_in_prog.numero_expediente == "6/2026"
        assert in_prog_2.numero == "7/2026"
        assert res_in_prog_2.numero_expediente_snapshot == "7/2026"

        # El viejo emitido y sus movimientos se reemplazaron; PuntajeGeneral intacto
        assert not Expediente.objects.filter(pk=old_emitted.pk).exists()
        assert PuntajeAplicado.objects.count() == 1
        pg.refresh_from_db()
        assert pg.puntos == Decimal("42.50")

        # La secuencia 2026 refleja max(5) + 2 en trámite = 7
        assert ExpedienteNumberSequence.objects.get(year=2026).last_value == 7

    def test_3_to_1_felicitaciones_accumulation_consolidates_and_leaves_pending(
        self, db, tmp_path: Path, make_socio
    ):
        padron_sub = PadronSubcomision.objects.filter(codSubcomision=992).first()
        if padron_sub is None:
            padron_sub = PadronSubcomision(codSubcomision=992, nombre="Deportes")
            padron_sub._allow_write = True
            padron_sub.save(force_insert=True)
        if not Subcomision.objects.filter(name="Deportes").exists():
            Subcomision.objects.create(name="Deportes")

        socio = make_socio(
            legajo="11779",
            role=Role.SOCIO,
            social_year=4,
            email="socio11779@aveit.test",
            numero_socio=11779,
        )
        _create_padron_socio(
            nro_socio=11779,
            apellido="Test",
            nombre="Socio",
            legajo=11779,
            email="socio11779@aveit.test",
            subcomision=padron_sub,
            ano_social=4,
        )

        expedientes_json = [
            {
                "numero_expediente": "01/2023",
                "resolucion": "Resolución 01/2023",
                "lo_visto": "Solicitud T01 por mérito acumulado.",
                "considerando": "Participación destacada en actividades.",
                "se_resuelve": (
                    "Artículo N° 1: Otorgar veintitrés con cincuenta (23.50) puntos positivos a:\n"
                    "11779 Test, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            },
            {
                "numero_expediente": "02/2023",
                "resolucion": "Resolución 02/2023",
                "lo_visto": "Felicitación 1.",
                "considerando": "Desempeño destacado en evento.",
                "se_resuelve": (
                    "Artículo N° 1: Otorgar una felicitación (0.33) a:\n"
                    "11779 Test, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            },
            {
                "numero_expediente": "03/2023",
                "resolucion": "Resolución 03/2023",
                "lo_visto": "Felicitación 2.",
                "considerando": "Desempeño destacado en evento.",
                "se_resuelve": (
                    "Artículo N° 1: Otorgar una felicitación (0.33) a:\n"
                    "11779 Test, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            },
            {
                "numero_expediente": "04/2023",
                "resolucion": "Resolución 04/2023",
                "lo_visto": "Felicitación 3.",
                "considerando": "Desempeño destacado en evento.",
                "se_resuelve": (
                    "Artículo N° 1: Otorgar una felicitación (0.33) a:\n"
                    "11779 Test, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            },
            {
                "numero_expediente": "05/2023",
                "resolucion": "Resolución 05/2023",
                "lo_visto": "Felicitación 4.",
                "considerando": "Desempeño destacado en evento.",
                "se_resuelve": (
                    "Artículo N° 1: Otorgar una felicitación (0.33) a:\n"
                    "11779 Test, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            },
        ]
        (tmp_path / "expedientes.json").write_text(
            json.dumps(expedientes_json, ensure_ascii=False),
            encoding="utf-8",
        )

        call_command("import_historical_expedientes", data_dir=str(tmp_path))

        total_puntos = PuntajeAplicado.objects.filter(socio_id=11779).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert total_puntos == Decimal("24.50")
        assert (
            PuntajeAplicado.objects.filter(
                socio_id=11779, puntajeAplicado__in=[Decimal("0.33"), Decimal("-0.33")]
            ).count()
            == 0
        )

        af = AtencionFelicitacion.objects.get(socio=socio)
        assert af.felicitaciones == 1
        assert af.llamadosAtencion == 0

        asientos = list(
            AsientoLibroMayor.objects.filter(socio=socio).order_by("created_at", "id")
        )
        assert len(asientos) == 5
        assert asientos[0].tipo == TipoAsientoLibroMayorEnum.PUNTOS_DIRECTOS
        assert asientos[0].puntos == Decimal("23.50")
        assert asientos[1].tipo == TipoAsientoLibroMayorEnum.FELICITACION
        assert asientos[1].puntos == Decimal("0.00")
        assert asientos[1].contador_resultante == 1
        assert asientos[2].tipo == TipoAsientoLibroMayorEnum.FELICITACION
        assert asientos[2].puntos == Decimal("0.00")
        assert asientos[2].contador_resultante == 2
        assert asientos[3].tipo == TipoAsientoLibroMayorEnum.CONSOLIDACION_FELICITACIONES
        assert asientos[3].puntos == Decimal("1.00")
        assert asientos[3].contador_resultante == 0
        assert asientos[3].puntaje_aplicado_id is not None
        assert asientos[4].tipo == TipoAsientoLibroMayorEnum.FELICITACION
        assert asientos[4].puntos == Decimal("0.00")
        assert asientos[4].contador_resultante == 1
        assert asientos[4].puntaje_aplicado_id is None
        assert LedgerService.verificar_cadena(socio).valida is True

    def test_3_to_1_llamados_atencion_consolidates_to_minus_one(
        self, db, tmp_path: Path, make_socio
    ):
        padron_sub = PadronSubcomision.objects.filter(codSubcomision=993).first()
        if padron_sub is None:
            padron_sub = PadronSubcomision(codSubcomision=993, nombre="Cultura")
            padron_sub._allow_write = True
            padron_sub.save(force_insert=True)
        if not Subcomision.objects.filter(name="Cultura").exists():
            Subcomision.objects.create(name="Cultura")

        socio = make_socio(
            legajo="11880",
            role=Role.SOCIO,
            social_year=2,
            email="socio11880@aveit.test",
            numero_socio=11880,
        )
        _create_padron_socio(
            nro_socio=11880,
            apellido="Llamado",
            nombre="Socio",
            legajo=11880,
            email="socio11880@aveit.test",
            subcomision=padron_sub,
            ano_social=2,
        )

        expedientes_json = [
            {
                "numero_expediente": f"0{idx}/2024",
                "resolucion": f"Resolución 0{idx}/2024",
                "lo_visto": f"Llamado {idx}.",
                "considerando": "Llegada tarde a reunión.",
                "se_resuelve": (
                    "Artículo N° 1: Aplicar un llamado de atención (-0.33) a:\n"
                    "11880 Llamado, Socio\n"
                    "Artículo N° 2: Notifíquese."
                ),
            }
            for idx in (1, 2, 3)
        ]
        (tmp_path / "expedientes.json").write_text(
            json.dumps(expedientes_json, ensure_ascii=False),
            encoding="utf-8",
        )

        call_command("import_historical_expedientes", data_dir=str(tmp_path))

        total_puntos = PuntajeAplicado.objects.filter(socio_id=11880).aggregate(
            total=Sum("puntajeAplicado")
        )["total"]
        assert total_puntos == Decimal("-1.00")
        af = AtencionFelicitacion.objects.get(socio=socio)
        assert af.llamadosAtencion == 0
        assert af.felicitaciones == 0

        for exp in Expediente.objects.all():
            assert exp.puntos == Decimal("0.00")
            assert exp.resoluciones.first().puntos_finales == Decimal("0.00")

        asientos = list(
            AsientoLibroMayor.objects.filter(socio=socio).order_by("created_at", "id")
        )
        assert len(asientos) == 3
        assert asientos[0].tipo == TipoAsientoLibroMayorEnum.LLAMADO_ATENCION
        assert asientos[0].contador_resultante == 1
        assert asientos[1].tipo == TipoAsientoLibroMayorEnum.LLAMADO_ATENCION
        assert asientos[1].contador_resultante == 2
        assert asientos[2].tipo == TipoAsientoLibroMayorEnum.CONSOLIDACION_LLAMADOS
        assert asientos[2].puntos == Decimal("-1.00")
        assert asientos[2].contador_resultante == 0
        assert asientos[2].puntaje_aplicado_id is not None
        assert LedgerService.verificar_cadena(socio).valida is True

    def test_descriptive_titles_generated_when_t01_absent(self, sample_historical_env):
        import re

        call_command("import_historical_expedientes", data_dir=str(sample_historical_env))
        exp1 = Expediente.objects.get(numero="1/2022")
        assert exp1.titulo
        assert not re.match(r"^\d+/\d{4}$", exp1.titulo)
        assert not exp1.titulo.startswith("Resolución ")
