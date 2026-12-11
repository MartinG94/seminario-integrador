"""Pruebas de visibilidad por convocante en EventoInstitucionalViewSet (solo ADMIN ve todos)."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from expedientes.models import (
    CategoriaEventoEnum,
    EstadoEventoEnum,
    EventoConvocado,
    EventoInstitucional,
    ModalidadEventoEnum,
    SubtipoReunionEnum,
)
from socios.models import Role, Socio


def _make_evento(
    *,
    titulo: str,
    convocante: Socio,
    estado: str = EstadoEventoEnum.NOTIFICADO,
    fecha_programada=None,
) -> EventoInstitucional:
    now = timezone.now()
    return EventoInstitucional.objects.create(
        titulo=titulo,
        categoria=CategoriaEventoEnum.REUNION,
        tipo=SubtipoReunionEnum.ESPECIAL,
        modalidad=ModalidadEventoEnum.PRESENCIAL_SEDE,
        lugar="Sede AVEIT · Aula 1",
        fecha_publicacion=now,
        fecha_programada=fecha_programada or (now + timedelta(days=5)),
        estado=estado,
        convocante=convocante,
        es_obligatoria=True,
        es_sancionable=True,
    )


@pytest.mark.django_db
class TestEventoVisibilityByRole:
    """CD, TD y AUTORIDAD_SC solo ven/gestionan eventos propios; ADMIN ve todos."""

    @pytest.mark.parametrize("role", [Role.CD, Role.TD, Role.AUTORIDAD_SC])
    def test_non_admin_lists_only_own_events_and_scoped_pendientes_hora_fin(
        self, make_socio, role: str
    ) -> None:
        actor = make_socio(legajo=f"9100{len(role)}", role=role)
        otro = make_socio(legajo=f"9200{len(role)}", role=Role.CD)

        propio = _make_evento(titulo="Evento Propio", convocante=actor)
        ajeno = _make_evento(titulo="Evento Ajeno", convocante=otro)
        # Evento ABIERTO ajeno no debe sumarse a pendientes_hora_fin del actor
        _make_evento(
            titulo="Abierto Ajeno",
            convocante=otro,
            estado=EstadoEventoEnum.ABIERTO,
            fecha_programada=timezone.now() - timedelta(hours=2),
        )
        # Evento ABIERTO propio sí debe sumarse
        abierto_propio = _make_evento(
            titulo="Abierto Propio",
            convocante=actor,
            estado=EstadoEventoEnum.ABIERTO,
            fecha_programada=timezone.now() - timedelta(hours=2),
        )

        client = APIClient()
        client.force_authenticate(user=actor.user)

        res = client.get("/api/v1/expedientes/eventos/")
        assert res.status_code == status.HTTP_200_OK
        returned_ids = {item["id"] for item in res.data["results"]}
        assert returned_ids == {propio.id, abierto_propio.id}
        assert ajeno.id not in returned_ids
        assert res.data["pendientes_hora_fin"] == 1

    def test_non_admin_empty_list_has_zero_pendientes_hora_fin_even_when_others_have_open(
        self, make_socio
    ) -> None:
        actor = make_socio(legajo="91101", role=Role.CD)
        otro = make_socio(legajo="91102", role=Role.CD)
        _make_evento(
            titulo="Abierto Ajeno",
            convocante=otro,
            estado=EstadoEventoEnum.ABIERTO,
            fecha_programada=timezone.now() - timedelta(hours=3),
        )

        client = APIClient()
        client.force_authenticate(user=actor.user)

        res = client.get("/api/v1/expedientes/eventos/")
        assert res.status_code == status.HTTP_200_OK
        assert res.data["results"] == []
        assert res.data["pendientes_hora_fin"] == 0

    @pytest.mark.parametrize("role", [Role.CD, Role.TD, Role.AUTORIDAD_SC])
    def test_non_admin_gets_404_on_foreign_event_detail_and_actions(
        self, make_socio, role: str
    ) -> None:
        actor = make_socio(legajo=f"9300{len(role)}", role=role)
        otro = make_socio(legajo=f"9400{len(role)}", role=Role.CD)
        ajeno_creado = _make_evento(
            titulo="Borrador Ajeno", convocante=otro, estado=EstadoEventoEnum.CREADO
        )

        client = APIClient()
        client.force_authenticate(user=actor.user)

        assert (
            client.get(f"/api/v1/expedientes/eventos/{ajeno_creado.id}/").status_code
            == status.HTTP_404_NOT_FOUND
        )
        assert (
            client.get(f"/api/v1/expedientes/eventos/{ajeno_creado.id}/asistencias/").status_code
            == status.HTTP_404_NOT_FOUND
        )
        assert (
            client.post(f"/api/v1/expedientes/eventos/{ajeno_creado.id}/notificar/").status_code
            == status.HTTP_404_NOT_FOUND
        )
        assert (
            client.post(
                f"/api/v1/expedientes/eventos/{ajeno_creado.id}/anular/",
                {"motivo": "Intento de anulación ajena"},
                format="json",
            ).status_code
            == status.HTTP_404_NOT_FOUND
        )

    def test_admin_sees_all_events_and_can_filter_with_mis_eventos(self, make_socio) -> None:
        admin = make_socio(legajo="95001", role=Role.ADMIN)
        cd = make_socio(legajo="95002", role=Role.CD)

        ev_admin = _make_evento(titulo="Evento Admin", convocante=admin)
        ev_cd = _make_evento(titulo="Evento CD", convocante=cd)
        ev_cd_abierto = _make_evento(
            titulo="Abierto CD",
            convocante=cd,
            estado=EstadoEventoEnum.ABIERTO,
            fecha_programada=timezone.now() - timedelta(hours=2),
        )

        client = APIClient()
        client.force_authenticate(user=admin.user)

        # Listado completo para ADMIN
        res_all = client.get("/api/v1/expedientes/eventos/")
        assert res_all.status_code == status.HTTP_200_OK
        all_ids = {item["id"] for item in res_all.data["results"]}
        assert {ev_admin.id, ev_cd.id, ev_cd_abierto.id}.issubset(all_ids)
        assert res_all.data["pendientes_hora_fin"] >= 1

        # Detalle de evento ajeno accesible para ADMIN
        res_detail = client.get(f"/api/v1/expedientes/eventos/{ev_cd.id}/")
        assert res_detail.status_code == status.HTTP_200_OK

        # Filtro ?mis_eventos=true sigue acotando a los propios del ADMIN
        res_mine = client.get("/api/v1/expedientes/eventos/?mis_eventos=true")
        assert res_mine.status_code == status.HTTP_200_OK
        mine_ids = {item["id"] for item in res_mine.data["results"]}
        assert mine_ids == {ev_admin.id}

    def test_mis_convocatorias_still_shows_events_created_by_others(self, make_socio) -> None:
        convocante = make_socio(legajo="96001", role=Role.CD)
        citado = make_socio(legajo="96002", role=Role.TD)

        evento = _make_evento(titulo="Reunión con Citación", convocante=convocante)
        EventoConvocado.objects.create(evento=evento, socio=citado)

        client = APIClient()
        client.force_authenticate(user=citado.user)

        # En Gestión de Eventos no lo ve (no es convocante ni ADMIN)
        res_gestion = client.get("/api/v1/expedientes/eventos/")
        assert res_gestion.status_code == status.HTTP_200_OK
        assert evento.id not in {item["id"] for item in res_gestion.data["results"]}

        # En Mis Convocatorias SÍ lo ve porque fue citado
        res_conv = client.get("/api/v1/expedientes/mis-convocatorias/")
        assert res_conv.status_code == status.HTTP_200_OK
        assert evento.id in {item["id"] for item in res_conv.data}
