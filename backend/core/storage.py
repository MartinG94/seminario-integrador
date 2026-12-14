"""Backend de almacenamiento Django sobre Supabase Storage REST API (bucket privado)."""

from __future__ import annotations

import json
import mimetypes
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.files.base import ContentFile, File
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class SupabaseRestStorage(Storage):
    """Almacenamiento en Supabase Storage via REST API usando stdlib `urllib.request`.

    Permite operar sobre un bucket privado usando `SUPABASE_URL` + `SUPABASE_SECRET_KEY`
    sin requerir credenciales S3 separadas ni dependencias externas.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        bucket: str | None = None,
        signed_url_ttl: int | None = None,
        timeout: int = 15,
    ) -> None:
        self.base_url = (base_url or getattr(settings, "SUPABASE_URL", "")).rstrip("/")
        self.api_key = api_key or getattr(settings, "SUPABASE_SECRET_KEY", "")
        self.bucket = bucket or getattr(settings, "SUPABASE_STORAGE_BUCKET", "adjuntos")
        self.signed_url_ttl = int(
            signed_url_ttl
            if signed_url_ttl is not None
            else getattr(settings, "SUPABASE_SIGNED_URL_TTL", 3600)
        )
        self.timeout = timeout

    def _normalize_name(self, name: str) -> str:
        return name.replace("\\", "/").lstrip("/")

    def _object_url(self, name: str, *, action: str = "object") -> str:
        clean_name = self._normalize_name(name)
        encoded_bucket = quote(self.bucket, safe="")
        encoded_name = quote(clean_name, safe="/")
        return f"{self.base_url}/storage/v1/{action}/{encoded_bucket}/{encoded_name}"

    def _auth_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _save(self, name: str, content: File[Any]) -> str:
        clean_name = self._normalize_name(name)
        if hasattr(content, "seek"):
            try:
                content.seek(0)
            except (OSError, ValueError):
                pass
        raw = content.read()
        data = raw.encode("utf-8") if isinstance(raw, str) else raw

        content_type = (
            getattr(content, "content_type", None)
            or mimetypes.guess_type(clean_name)[0]
            or "application/octet-stream"
        )
        req = Request(
            self._object_url(clean_name, action="object"),
            data=data,
            headers=self._auth_headers(
                {
                    "Content-Type": content_type,
                    "x-upsert": "true",
                }
            ),
            method="POST",
        )
        with urlopen(req, timeout=self.timeout):
            pass
        return clean_name

    def _open(self, name: str, mode: str = "rb") -> File[bytes]:
        clean_name = self._normalize_name(name)
        req = Request(
            self._object_url(clean_name, action="object"),
            headers=self._auth_headers(),
            method="GET",
        )
        with urlopen(req, timeout=self.timeout) as resp:
            data = resp.read()
        return ContentFile(data, name=clean_name)

    def exists(self, name: str) -> bool:
        req = Request(
            self._object_url(name, action="object"),
            headers=self._auth_headers(),
            method="HEAD",
        )
        try:
            with urlopen(req, timeout=self.timeout):
                return True
        except HTTPError as exc:
            if exc.code in (400, 404):
                return False
            raise

    def delete(self, name: str) -> None:
        req = Request(
            self._object_url(name, action="object"),
            headers=self._auth_headers(),
            method="DELETE",
        )
        try:
            with urlopen(req, timeout=self.timeout):
                pass
        except HTTPError as exc:
            if exc.code in (400, 404):
                return
            raise

    def url(self, name: str) -> str:
        payload = json.dumps({"expiresIn": self.signed_url_ttl}).encode("utf-8")
        req = Request(
            self._object_url(name, action="object/sign"),
            data=payload,
            headers=self._auth_headers({"Content-Type": "application/json"}),
            method="POST",
        )
        with urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        signed_path = body.get("signedURL") or body.get("signedUrl") or ""
        if signed_path.startswith(("http://", "https://")):
            return signed_path
        if not signed_path.startswith("/"):
            signed_path = f"/{signed_path}"
        return f"{self.base_url}/storage/v1{signed_path}"
