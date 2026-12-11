"""Tests de integración/API para los endpoints de detalle por ID y Legajo del padrón institucional.

Cobertura:
  - GET /api/v1/padron/socios/<id>/: 200 OK, 404 Not Found, 401 Unauthorized (CA2, H05).
  - GET /api/v1/padron/socios/legajo/<legajo>/: 200 OK, 404 Not Found, 401 Unauthorized (CA2, H05).

Referencia: spec.md §RF-PADRON-02, plan.md §5, tasks.md T5.2.
"""

from unittest.mock import MagicMock, patch

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from padron.domain import (
    MembershipStatusEnum,
    SocioCategoryEnum,
    SocioInstitucionalDTO,
    SubcomisionDTO,
)


def _make_dummy_user() -> MagicMock:
    """Crea un usuario autenticado mock para pruebas de endpoints protegidos."""
    user = MagicMock()
    user.is_authenticated = True
    return user


def _make_sample_socio_dto(socio_id: int = 1001, legajo: str = "85421") -> SocioInstitucionalDTO:
    """Genera un DTO canónico de prueba."""
    return SocioInstitucionalDTO(
        socio_id=socio_id,
        numero_socio=socio_id,
        legajo=legajo,
        dni="41234567",
        first_name="Esteban",
        last_name="Pérez",
        email="esteban.perez@aveit.utn.edu.ar",
        subcomision=SubcomisionDTO(id=10, name="Tribunal de Disciplina"),
        social_year=4,
        grupo="G57",
        category=SocioCategoryEnum.ACTIVE,
        is_active=True,
        membership_status=MembershipStatusEnum.ENABLED,
    )


# ==============================================================================
# Endpoint: GET /api/v1/padron/socios/<int:socio_id>/
# ==============================================================================


class TestPadronSocioDetailView:
    """Pruebas para el endpoint de ficha unívoca de socio por nroSocio."""

    def setup_method(self) -> None:
        self.client = APIClient()
        self.url = "/api/v1/padron/socios/1001/"

    def test_unauthenticated_request_returns_401(self) -> None:
        """Petición anónima es rechazada con HTTP 401 Unauthorized."""
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @patch("padron.views.get_padron_repository")
    def test_existing_socio_returns_200_and_canonical_payload(self, mock_get_repo) -> None:
        """Socio existente retorna HTTP 200 con la estructura canónica."""
        mock_repo = MagicMock()
        mock_repo.get_by_id.return_value = _make_sample_socio_dto(socio_id=1001)
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["socio_id"] == 1001
        assert data["numero_socio"] == 1001
        assert data["legajo"] == "85421"
        assert data["first_name"] == "Esteban"
        assert data["category"] == "ACTIVE"
        assert data["membership_status"] == "ENABLED"
        assert data["is_active"] is True
        assert data["grupo"] == "G57"
        mock_repo.get_by_id.assert_called_once_with(1001)

    @patch("padron.views.get_padron_repository")
    def test_nonexistent_socio_returns_404(self, mock_get_repo) -> None:
        """Socio inexistente retorna HTTP 404 Not Found."""
        mock_repo = MagicMock()
        mock_repo.get_by_id.return_value = None
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get("/api/v1/padron/socios/999999/")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        data = response.json()
        assert "detail" in data

    @patch("padron.views.get_padron_repository")
    def test_database_error_returns_503(self, mock_get_repo) -> None:
        """Falla de conectividad con la BD retorna HTTP 503 formateado según RFC 9457."""
        from django.db import OperationalError

        mock_repo = MagicMock()
        mock_repo.get_by_id.side_effect = OperationalError("Can't connect to MySQL server")
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == 503
        assert data["title"] == "Servicio no disponible"
        assert "detail" in data


# ==============================================================================
# Endpoint: GET /api/v1/padron/socios/legajo/<str:legajo>/
# ==============================================================================


class TestPadronSocioLegajoDetailView:
    """Pruebas para el endpoint de ficha unívoca de socio por número de legajo UTN."""

    def setup_method(self) -> None:
        self.client = APIClient()
        self.url = "/api/v1/padron/socios/legajo/85421/"

    def test_unauthenticated_request_returns_401(self) -> None:
        """Petición anónima es rechazada con HTTP 401 Unauthorized."""
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @patch("padron.views.get_padron_repository")
    def test_existing_legajo_returns_200_and_canonical_payload(self, mock_get_repo) -> None:
        """Legajo existente retorna HTTP 200 con la estructura canónica."""
        mock_repo = MagicMock()
        mock_repo.get_by_legajo.return_value = _make_sample_socio_dto(socio_id=1001, legajo="85421")
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["socio_id"] == 1001
        assert data["numero_socio"] == 1001
        assert data["legajo"] == "85421"
        assert data["first_name"] == "Esteban"
        mock_repo.get_by_legajo.assert_called_once_with("85421")

    @patch("padron.views.get_padron_repository")
    def test_nonexistent_legajo_returns_404(self, mock_get_repo) -> None:
        """Legajo inexistente retorna HTTP 404 Not Found."""
        mock_repo = MagicMock()
        mock_repo.get_by_legajo.return_value = None
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get("/api/v1/padron/socios/legajo/000000/")

        assert response.status_code == status.HTTP_404_NOT_FOUND
        data = response.json()
        assert "detail" in data

    @patch("padron.views.get_padron_repository")
    def test_database_error_returns_503(self, mock_get_repo) -> None:
        """Falla de conectividad con la BD retorna HTTP 503 formateado según RFC 9457."""
        from django.db import OperationalError

        mock_repo = MagicMock()
        mock_repo.get_by_legajo.side_effect = OperationalError("Connection timed out")
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == 503
        assert data["title"] == "Servicio no disponible"
        assert "detail" in data


# ==============================================================================
# Endpoint: GET /api/v1/padron/subcomisiones/ (CA1, H03, MED-IT2-001)
# ==============================================================================


class TestPadronSubcomisionListView:
    """Pruebas para el endpoint de catálogo institucional de subcomisiones."""

    def setup_method(self) -> None:
        self.client = APIClient()
        self.url = "/api/v1/padron/subcomisiones/"

    def test_unauthenticated_request_returns_401(self) -> None:
        """Petición anónima es rechazada con HTTP 401 Unauthorized."""
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @patch("padron.views.get_padron_repository")
    def test_authenticated_returns_200_and_subcomisiones_list(self, mock_get_repo) -> None:
        """Petición autenticada retorna HTTP 200 con la nómina de subcomisiones."""
        subcomisiones = [
            SubcomisionDTO(id=1, name="Cómputos"),
            SubcomisionDTO(id=10, name="Tribunal de Disciplina"),
        ]
        mock_repo = MagicMock()
        mock_repo.list_subcomisiones.return_value = subcomisiones
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 2
        assert data[0] == {"id": 1, "name": "Cómputos"}
        assert data[1] == {"id": 10, "name": "Tribunal de Disciplina"}
        mock_repo.list_subcomisiones.assert_called_once()

    @patch("padron.views.get_padron_repository")
    def test_subcomisiones_excludes_sentinel_99(self, mock_get_repo) -> None:
        """Verifica que ninguna subcomisión tenga id=99 ni nombre 'Sin Subcomisión'."""
        subcomisiones = [
            SubcomisionDTO(id=1, name="Cómputos"),
            SubcomisionDTO(id=2, name="Recursos Humanos"),
        ]
        mock_repo = MagicMock()
        mock_repo.list_subcomisiones.return_value = subcomisiones
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        for item in data:
            assert item["id"] != 99
            assert item["name"] != "Sin Subcomisión"

    @patch("padron.views.get_padron_repository")
    def test_subcomisiones_alphabetical_order(self, mock_get_repo) -> None:
        """Verifica que la nómina de subcomisiones esté ordenada alfabéticamente por nombre."""
        subcomisiones = [
            SubcomisionDTO(id=1, name="Cómputos"),
            SubcomisionDTO(id=7, name="Eventos"),
            SubcomisionDTO(id=2, name="Recursos Humanos"),
            SubcomisionDTO(id=10, name="Tribunal de Disciplina"),
        ]
        mock_repo = MagicMock()
        mock_repo.list_subcomisiones.return_value = subcomisiones
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        names = [item["name"] for item in data]
        assert names == sorted(names)

    @patch("padron.views.get_padron_repository")
    def test_database_error_returns_503(self, mock_get_repo) -> None:
        """Falla de conectividad con la BD retorna HTTP 503 formateado según RFC 9457."""
        from django.db import DatabaseError

        mock_repo = MagicMock()
        mock_repo.list_subcomisiones.side_effect = DatabaseError("Can't connect to MySQL server")
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == 503
        assert data["title"] == "Servicio no disponible"
        assert "detail" in data


# ==============================================================================
# Endpoint: GET /api/v1/padron/socios/ (CA1, CA3, CA4, HIGH-004, MED-001)
# ==============================================================================


class TestPadronSocioListView:
    """Pruebas para el endpoint de listado paginado y búsqueda de socios."""

    def setup_method(self) -> None:
        self.client = APIClient()
        self.url = "/api/v1/padron/socios/"

    def test_unauthenticated_request_returns_401(self) -> None:
        """Petición anónima es rechazada con HTTP 401 Unauthorized."""
        response = self.client.get(self.url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @patch("padron.views.get_padron_repository")
    def test_valid_request_returns_200_and_paginated_structure(self, mock_get_repo) -> None:
        """Petición válida retorna HTTP 200 con la estructura canónica count y results."""
        from padron.domain import PaginatedSociosDTO

        socio_dto = _make_sample_socio_dto(socio_id=1001)
        paginated_dto = PaginatedSociosDTO(
            count=1,
            results=[socio_dto],
            page=1,
            page_size=20,
        )
        mock_repo = MagicMock()
        mock_repo.list_socios.return_value = paginated_dto
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "count" in data
        assert "page" in data
        assert "page_size" in data
        assert "results" in data
        assert data["count"] == 1
        assert len(data["results"]) == 1
        assert data["results"][0]["socio_id"] == 1001
        assert data["results"][0]["grupo"] == "G57"

    def test_invalid_query_params_returns_400(self) -> None:
        """Query parameters inválidos (categoría espuria o página negativa) retornan HTTP 400."""
        self.client.force_authenticate(user=_make_dummy_user())

        response = self.client.get(f"{self.url}?category=CATEGORIA_INVALIDA")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "category" in response.json()

        response_page = self.client.get(f"{self.url}?page=0")
        assert response_page.status_code == status.HTTP_400_BAD_REQUEST
        assert "page" in response_page.json()

    @patch("padron.views.get_padron_repository")
    def test_filters_passed_to_repository(self, mock_get_repo) -> None:
        """Parámetros de consulta válidos se tipifican y transmiten al repositorio."""
        from padron.domain import PaginatedSociosDTO

        paginated_dto = PaginatedSociosDTO(count=0, results=[], page=2, page_size=10)
        mock_repo = MagicMock()
        mock_repo.list_socios.return_value = paginated_dto
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        params = {
            "search": "Gómez",
            "subcomision_id": 1,
            "category": "PASSIVE",
            "is_active": "true",
            "membership_status": "ENABLED",
            "page": 2,
            "page_size": 10,
        }
        response = self.client.get(self.url, params)

        assert response.status_code == status.HTTP_200_OK
        mock_repo.list_socios.assert_called_once_with(
            search="Gómez",
            subcomision_id=1,
            category=SocioCategoryEnum.PASSIVE,
            is_active=True,
            membership_status=MembershipStatusEnum.ENABLED,
            page=2,
            page_size=10,
        )

    @patch("padron.views.get_padron_repository")
    def test_database_error_returns_503(self, mock_get_repo) -> None:
        """Falla de conectividad con la BD retorna HTTP 503 formateado según RFC 9457."""
        from django.db import OperationalError

        mock_repo = MagicMock()
        mock_repo.list_socios.side_effect = OperationalError("Can't connect to MySQL server")
        mock_get_repo.return_value = mock_repo

        self.client.force_authenticate(user=_make_dummy_user())
        response = self.client.get(self.url)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == 503
        assert data["title"] == "Servicio no disponible"
        assert "detail" in data


# ==============================================================================
# SCRUM-138 A-17 and A-04: data minimization and the optional is_active filter
# ==============================================================================


def _make_user_with_role(role: str, legajo: str = "74907") -> MagicMock:
    """Authenticated user whose local member record carries a role and a legajo."""
    user = MagicMock()
    user.is_authenticated = True
    user.socio.role = role
    user.socio.is_enabled = True
    user.socio.legajo = legajo
    return user


def _paginated(*socios: SocioInstitucionalDTO):
    from padron.domain import PaginatedSociosDTO

    return PaginatedSociosDTO(count=len(socios), results=list(socios), page=1, page_size=20)


class TestPadronPersonalDataMinimization:
    """SCRUM-138 A-17: DNI and email are not exposed to every authenticated user."""

    def setup_method(self) -> None:
        self.client = APIClient()

    @patch("padron.views.get_padron_repository")
    def test_socio_search_hides_dni_and_email_of_other_members(self, mock_get_repo) -> None:
        mock_get_repo.return_value.list_socios.return_value = _paginated(_make_sample_socio_dto())
        self.client.force_authenticate(user=_make_user_with_role("SOCIO"))

        response = self.client.get("/api/v1/padron/socios/", {"search": "Pérez"})

        assert response.status_code == status.HTTP_200_OK
        result = response.json()["results"][0]
        assert "dni" not in result
        assert "email" not in result
        assert result["first_name"] == "Esteban"
        assert result["numero_socio"] == 1001
        assert result["grupo"] == "G57"

    @patch("padron.views.get_padron_repository")
    def test_socio_detail_of_another_member_hides_dni_and_email(self, mock_get_repo) -> None:
        mock_get_repo.return_value.get_by_id.return_value = _make_sample_socio_dto()
        mock_get_repo.return_value.get_by_legajo.return_value = _make_sample_socio_dto()
        self.client.force_authenticate(user=_make_user_with_role("SOCIO"))

        for url in ("/api/v1/padron/socios/1001/", "/api/v1/padron/socios/legajo/85421/"):
            data = self.client.get(url).json()
            assert "dni" not in data, url
            assert "email" not in data, url

    @patch("padron.views.get_padron_repository")
    def test_member_sees_own_dni_and_email(self, mock_get_repo) -> None:
        mock_get_repo.return_value.get_by_id.return_value = _make_sample_socio_dto(legajo="85421")
        self.client.force_authenticate(user=_make_user_with_role("SOCIO", legajo="85421"))

        data = self.client.get("/api/v1/padron/socios/1001/").json()

        assert data["dni"] == "41234567"
        assert data["email"] == "esteban.perez@aveit.utn.edu.ar"

    @patch("padron.views.get_padron_repository")
    def test_tribunal_sees_dni_and_email_to_identify_the_accused(self, mock_get_repo) -> None:
        mock_get_repo.return_value.list_socios.return_value = _paginated(_make_sample_socio_dto())
        self.client.force_authenticate(user=_make_user_with_role("TD", legajo="408917"))

        result = self.client.get("/api/v1/padron/socios/").json()["results"][0]

        assert result["dni"] == "41234567"
        assert result["email"] == "esteban.perez@aveit.utn.edu.ar"


class TestPadronPersonalDataAllowlist:
    """SCRUM-138 A-17: pins exactly who reads DNI and email."""

    def setup_method(self) -> None:
        self.client = APIClient()

    def _detail(self, mock_get_repo, user) -> dict:
        mock_get_repo.return_value.get_by_id.return_value = _make_sample_socio_dto()
        self.client.force_authenticate(user=user)
        return self.client.get("/api/v1/padron/socios/1001/").json()

    @pytest.mark.parametrize("role", ["TD", "CD", "ADMIN"])
    @patch("padron.views.get_padron_repository")
    def test_case_authorities_see_personal_data(self, mock_get_repo, role) -> None:
        data = self._detail(mock_get_repo, _make_user_with_role(role, legajo="1"))
        assert data["dni"] == "41234567"
        assert data["email"] == "esteban.perez@aveit.utn.edu.ar"

    @pytest.mark.parametrize("role", ["SOCIO", "AUTORIDAD_SC", "REVISORES"])
    @patch("padron.views.get_padron_repository")
    def test_other_roles_do_not_see_personal_data(self, mock_get_repo, role) -> None:
        data = self._detail(mock_get_repo, _make_user_with_role(role, legajo="1"))
        assert "dni" not in data
        assert "email" not in data

    @patch("padron.views.get_padron_repository")
    def test_disabled_tribunal_member_does_not_see_personal_data(self, mock_get_repo) -> None:
        user = _make_user_with_role("TD", legajo="1")
        user.socio.is_enabled = False
        data = self._detail(mock_get_repo, user)
        assert "dni" not in data

    @patch("padron.views.get_padron_repository")
    def test_user_without_member_record_does_not_see_personal_data(self, mock_get_repo) -> None:
        user = _make_user_with_role("TD")
        user.socio = None
        data = self._detail(mock_get_repo, user)
        assert "dni" not in data

    @patch("padron.views.get_padron_repository")
    def test_member_list_reveals_only_own_record(self, mock_get_repo) -> None:
        own = _make_sample_socio_dto(socio_id=74907, legajo="74907")
        other = _make_sample_socio_dto(socio_id=1001, legajo="85421")
        mock_get_repo.return_value.list_socios.return_value = _paginated(own, other)
        self.client.force_authenticate(user=_make_user_with_role("SOCIO", legajo="74907"))

        results = self.client.get("/api/v1/padron/socios/").json()["results"]

        assert results[0]["dni"] == "41234567"
        assert "dni" not in results[1]

    def test_serializer_without_viewer_hides_personal_data(self) -> None:
        from padron.serializers import SocioInstitucionalSerializer

        data = SocioInstitucionalSerializer(_make_sample_socio_dto()).data
        assert "dni" not in data
        assert "email" not in data


class TestPadronOptionalActiveFilter:
    """SCRUM-138 A-04: omitting is_active must not filter out inactive members."""

    def setup_method(self) -> None:
        self.client = APIClient()

    @patch("padron.views.get_padron_repository")
    def test_missing_is_active_does_not_filter(self, mock_get_repo) -> None:
        mock_get_repo.return_value.list_socios.return_value = _paginated()
        self.client.force_authenticate(user=_make_user_with_role("TD"))

        response = self.client.get("/api/v1/padron/socios/", {"search": "Gómez"})

        assert response.status_code == status.HTTP_200_OK
        kwargs = mock_get_repo.return_value.list_socios.call_args.kwargs
        assert kwargs["is_active"] is None

    @patch("padron.views.get_padron_repository")
    def test_explicit_is_active_false_still_filters(self, mock_get_repo) -> None:
        mock_get_repo.return_value.list_socios.return_value = _paginated()
        self.client.force_authenticate(user=_make_user_with_role("TD"))

        self.client.get("/api/v1/padron/socios/", {"is_active": "false"})

        kwargs = mock_get_repo.return_value.list_socios.call_args.kwargs
        assert kwargs["is_active"] is False
