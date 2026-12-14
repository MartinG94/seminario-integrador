"""Tests de normalización, truncamiento (100 chars) y seguridad numérica en búsquedas."""

from __future__ import annotations

import pytest
from rest_framework.test import APIRequestFactory

from core.domain.search_query import (
    MAX_SEARCH_QUERY_LENGTH,
    parse_safe_positive_int,
    sanitize_search_query,
)
from expedientes.filters import ExpedienteFilter
from expedientes.models import Expediente
from socios.filters import AccentInsensitiveSearchFilter
from socios.models import Socio


def test_sanitize_search_query_trims_and_truncates_to_100_chars() -> None:
    assert sanitize_search_query(None) == ""
    assert sanitize_search_query("   ") == ""
    assert sanitize_search_query("  hola mundo  ") == "hola mundo"

    long_query = "a" * 250
    result = sanitize_search_query(long_query)
    assert len(result) == MAX_SEARCH_QUERY_LENGTH == 100
    assert result == "a" * 100


def test_parse_safe_positive_int_prevents_sql_overflow() -> None:
    assert parse_safe_positive_int("74907") == 74907
    assert parse_safe_positive_int("999999999") == 999999999
    assert parse_safe_positive_int("1" * 10) is None
    assert parse_safe_positive_int("9" * 100) is None
    assert parse_safe_positive_int("abc") is None
    assert parse_safe_positive_int("") is None


@pytest.mark.django_db
def test_socio_search_filter_handles_overlong_and_huge_numeric_queries() -> None:
    factory = APIRequestFactory()
    filter_backend = AccentInsensitiveSearchFilter()

    req_long = factory.get("/api/v1/socios/", {"search": "x" * 300})
    req_long.query_params = req_long.GET  # type: ignore[attr-defined]
    qs_long = filter_backend.filter_queryset(req_long, Socio.objects.all(), view=None)  # type: ignore[arg-type]
    assert list(qs_long) == []

    req_digits = factory.get("/api/v1/socios/", {"q": "9" * 150})
    req_digits.query_params = req_digits.GET  # type: ignore[attr-defined]
    qs_digits = filter_backend.filter_queryset(req_digits, Socio.objects.all(), view=None)  # type: ignore[arg-type]
    assert list(qs_digits) == []


@pytest.mark.django_db
def test_expediente_filter_handles_overlong_and_huge_numeric_queries() -> None:
    qs_long = ExpedienteFilter({"search": "z" * 300}, queryset=Expediente.objects.all()).qs
    assert list(qs_long) == []

    qs_digits = ExpedienteFilter({"socio": "9" * 150}, queryset=Expediente.objects.all()).qs
    assert list(qs_digits) == []
