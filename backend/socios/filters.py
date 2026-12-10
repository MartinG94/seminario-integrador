import re
import unicodedata

from django.db.models import Q, QuerySet
from rest_framework.filters import BaseFilterBackend
from rest_framework.request import Request
from rest_framework.views import APIView

from core.domain.search_query import parse_safe_positive_int, sanitize_search_query


def make_accent_insensitive_regex(term: str) -> str:
    """
    Construye una expresión regular tolerante a variantes diacríticas en español.
    Ejemplo: 'sanchez' matchea 's[aá]nch[eé]z'.
    """
    accent_map = {
        "a": "[aáÁA]",
        "á": "[aáÁA]",
        "e": "[eéÉE]",
        "é": "[eéÉE]",
        "i": "[iíÍI]",
        "í": "[iíÍI]",
        "o": "[oóÓO]",
        "ó": "[oóÓO]",
        "u": "[uúüÚÜU]",
        "ú": "[uúüÚÜU]",
        "ü": "[uúüÚÜU]",
        "n": "[nñÑN]",
        "ñ": "[nñÑN]",
    }

    normalized = unicodedata.normalize("NFC", term)
    pattern_parts = []
    for char in normalized:
        low = char.lower()
        if low in accent_map:
            pattern_parts.append(accent_map[low])
        else:
            pattern_parts.append(re.escape(char))
    return "".join(pattern_parts)


class AccentInsensitiveSearchFilter(BaseFilterBackend):
    """
    Filtro de búsqueda multi-término para el Padrón de Socios (CA1).
    Permite filtrar por first_name, last_name, numero_socio, legajo y subcomision__name
    de forma insensible a mayúsculas y acentos tanto en SQLite como en MySQL.
    """

    search_param = "search"

    def filter_queryset(self, request: Request, queryset: QuerySet, view: APIView) -> QuerySet:
        raw_search = request.query_params.get(self.search_param) or request.query_params.get("q")
        search_terms = sanitize_search_query(raw_search)
        if not search_terms:
            return queryset

        terms = search_terms.split()
        if not terms:
            return queryset

        for term in terms:
            queryset = queryset.filter(self.term_query(term))

        return queryset

    @staticmethod
    def term_query(term: str) -> Q:
        """Condición de un término: nombre, apellido, N° de socio, legajo o subcomisión."""
        regex_pattern = make_accent_insensitive_regex(term)
        numero_socio_query = Q()
        numero_socio = parse_safe_positive_int(term)
        if numero_socio is not None:
            numero_socio_query = Q(numero_socio=numero_socio)

        return (
            Q(first_name__icontains=term)
            | Q(first_name__iregex=regex_pattern)
            | Q(last_name__icontains=term)
            | Q(last_name__iregex=regex_pattern)
            | numero_socio_query
            | Q(legajo__icontains=term)
            | Q(subcomision__name__icontains=term)
            | Q(subcomision__name__iregex=regex_pattern)
        )
