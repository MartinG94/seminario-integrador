"""Adaptador de persistencia para leer el grupo vigente (Gxx) desde el padrón legado (SCRUM-86).

Sigue exactamente el mismo vínculo que `LegacyTribunalRosterAdapter` (`tribunal_roster.py:56-105`):
- Vincula `socios_socio` con `socio_lista` por `user_id` (y solo por `nroSocio` cuando `user_id` sea
  nulo en filas semilla legacy).
- Obtiene el último `idGrupo` de `SocioEstadoHistorial` ordenado por `-fechaHora` y
  `-idEstadoHistorial`.
- Nunca recurre a `Socio.social_year` como fallback (I1).
"""

from __future__ import annotations

from collections.abc import Iterable

from padron.models import Socio as LegacySocio
from padron.models import SocioEstadoHistorial
from socios.models import Socio


class DbGroupMembershipAdapter:
    """Implementación ORM de `GroupMembershipPort` sobre `socio_lista` y `socio_estadoHistorial`."""

    def group_by_socio_id(self, socio_ids: Iterable[int]) -> dict[int, int | None]:
        ids = list(dict.fromkeys(socio_ids))
        if not ids:
            return {}

        result: dict[int, int | None] = {sid: None for sid in ids}
        socios_rows = list(Socio.objects.filter(id__in=ids).values("id", "user_id", "numero_socio"))

        user_ids = [row["user_id"] for row in socios_rows if row["user_id"] is not None]
        numero_socios = [
            row["numero_socio"] for row in socios_rows if row["numero_socio"] is not None
        ]

        nro_by_user_id: dict[int, int] = {}
        if user_ids:
            for legacy in LegacySocio.objects.filter(user_id__in=user_ids).values(
                "user_id", "nroSocio"
            ):
                if legacy["user_id"] is not None:
                    nro_by_user_id[legacy["user_id"]] = legacy["nroSocio"]

        legacy_nros_without_user: set[int] = set()
        if numero_socios:
            legacy_nros_without_user = set(
                LegacySocio.objects.filter(
                    nroSocio__in=numero_socios, user_id__isnull=True
                ).values_list("nroSocio", flat=True)
            )

        nro_by_socio_id: dict[int, int] = {}
        for row in socios_rows:
            nro = nro_by_user_id.get(row["user_id"])
            if nro is None and row["numero_socio"] in legacy_nros_without_user:
                nro = row["numero_socio"]
            if nro is not None:
                nro_by_socio_id[row["id"]] = nro

        if not nro_by_socio_id:
            return result

        grupos_by_nro: dict[int, int] = {}
        historial = SocioEstadoHistorial.objects.filter(
            socio_id__in=list(set(nro_by_socio_id.values()))
        ).order_by("-fechaHora", "-idEstadoHistorial")
        for fila in historial.values("socio_id", "idGrupo"):
            if fila["idGrupo"] is not None:
                grupos_by_nro.setdefault(fila["socio_id"], int(fila["idGrupo"]))

        for sid, nro in nro_by_socio_id.items():
            result[sid] = grupos_by_nro.get(nro)

        return result
