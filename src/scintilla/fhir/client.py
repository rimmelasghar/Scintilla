"""Async FHIR R4 search client.

Hardening (ARCHITECTURE.md §6.7, AGENTS.md rules 6, 13, 14):
- base URL from config only; callers pass a resource type from an allowlist
  and typed parameters, never a URL
- pagination links followed only when they stay on the configured origin and path
- redirects disabled, explicit timeouts, TLS verification always on
- page, resource and byte caps on every search
- the client's bearer token is never forwarded; only Scintilla's own
  service token (fhir/auth.py) is sent, when configured
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from scintilla.config import FhirSettings, url_origin
from scintilla.errors import UpstreamError
from scintilla.fhir.auth import ServiceTokenProvider

logger = logging.getLogger(__name__)

ALLOWED_RESOURCE_TYPES = frozenset(
    {
        "AllergyIntolerance",
        "CareTeam",
        "Condition",
        "Consent",
        "Encounter",
        "Library",
        "Measure",
        "Medication",
        "MedicationRequest",
        "MedicationStatement",
        "Observation",
        "Patient",
    }
)
# Read-only operations only, each bound to the resource type it runs on.
ALLOWED_OPERATIONS = frozenset({("Measure", "$evaluate-measure")})
_PARAM_NAME = re.compile(r"^_?[a-z][a-zA-Z0-9\-]*(:[a-z\-]+)?$")
_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
_RETRY_STATUS = frozenset({502, 503, 504})
_MAX_ATTEMPTS = 2

FhirResource = dict[str, Any]


@dataclass(frozen=True, slots=True)
class SearchResult:
    resources: list[FhirResource]
    truncated: bool
    pages: int
    # `_include`d resources, keyed "Type/id", only of the types the caller allowed.
    included: dict[str, FhirResource] = field(default_factory=dict)


class FhirClient:
    def __init__(
        self,
        settings: FhirSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        credentials: ServiceTokenProvider | None = None,
    ) -> None:
        self._settings = settings
        self._credentials = credentials
        base = str(settings.base_url).rstrip("/")
        self._base = base
        self._origin = url_origin(base)
        self._base_path = urlsplit(base).path.rstrip("/")
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    @property
    def _http(self) -> httpx.AsyncClient:
        # Created lazily and re-created after aclose(): FastMCP may run the server
        # lifespan (which closes us) once per client session.
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    self._settings.read_timeout_s,
                    connect=self._settings.connect_timeout_s,
                ),
                follow_redirects=False,
                verify=True,
                transport=self._transport,
                headers={"Accept": "application/fhir+json"},
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        if self._credentials is not None:
            await self._credentials.aclose()

    async def _auth_headers(self) -> dict[str, str]:
        if self._credentials is None:
            return {}
        return {"Authorization": f"Bearer {await self._credentials.token()}"}

    async def search(
        self,
        resource_type: str,
        params: Sequence[tuple[str, str]],
        *,
        max_resources: int | None = None,
        include_types: frozenset[str] = frozenset(),
    ) -> SearchResult:
        if (
            resource_type not in ALLOWED_RESOURCE_TYPES
            or not include_types <= ALLOWED_RESOURCE_TYPES
        ):
            raise ValueError("resource type not allowed")
        for name, _ in params:
            if not _PARAM_NAME.fullmatch(name):
                raise ValueError("search parameter name not allowed")

        cap = min(max_resources or self._settings.max_resources, self._settings.max_resources)
        url: str | None = f"{self._base}/{resource_type}"
        query: Sequence[tuple[str, str]] | None = params
        resources: list[FhirResource] = []
        included: dict[str, FhirResource] = {}
        pages = 0
        truncated = False

        while url is not None:
            if pages >= self._settings.max_pages:
                truncated = True
                break
            bundle = await self._get_json(url, query)
            pages += 1
            query = None  # next links already carry their query string

            if bundle.get("resourceType") != "Bundle":
                raise UpstreamError()
            for entry in bundle.get("entry") or []:
                if not isinstance(entry, dict):
                    continue
                search = entry.get("search")
                resource = entry.get("resource")
                if isinstance(search, dict) and search.get("mode", "match") != "match":
                    if (
                        search.get("mode") == "include"
                        and isinstance(resource, dict)
                        and resource.get("resourceType") in include_types
                        and isinstance(resource.get("id"), str)
                        and len(included) < cap
                    ):
                        included[f"{resource['resourceType']}/{resource['id']}"] = resource
                    continue
                if isinstance(resource, dict) and resource.get("resourceType") == resource_type:
                    if len(resources) >= cap:
                        truncated = True
                        break
                    resources.append(resource)
            if truncated:
                break
            url = self._next_link(bundle)

        return SearchResult(
            resources=resources, truncated=truncated, pages=pages, included=included
        )

    async def operation(
        self,
        resource_type: str,
        resource_id: str,
        operation: str,
        params: Sequence[tuple[str, str]],
    ) -> FhirResource:
        """GET an allowlisted instance-level operation, e.g. Measure/{id}/$evaluate-measure."""
        if (resource_type, operation) not in ALLOWED_OPERATIONS:
            raise ValueError("operation not allowed")
        if not _ID.fullmatch(resource_id):
            raise ValueError("invalid resource id")
        for name, _ in params:
            if not _PARAM_NAME.fullmatch(name):
                raise ValueError("search parameter name not allowed")
        return await self._get_json(
            f"{self._base}/{resource_type}/{resource_id}/{operation}", params
        )

    async def ping(self) -> bool:
        """Readiness: the server answers its CapabilityStatement."""
        try:
            data = await self._get_json(f"{self._base}/metadata", [("_summary", "true")])
        except Exception as exc:  # noqa: BLE001 - readiness reports, never raises
            logger.warning("fhir not ready", extra={"error_type": type(exc).__name__})
            return False
        return data.get("resourceType") == "CapabilityStatement"

    def _next_link(self, bundle: Mapping[str, Any]) -> str | None:
        for link in bundle.get("link") or []:
            if isinstance(link, dict) and link.get("relation") == "next":
                href = link.get("url")
                if isinstance(href, str) and self._is_same_origin(href):
                    return href
                # A foreign next link is an SSRF attempt or a misconfigured
                # server. Stop paging; never follow it.
                logger.warning("fhir next link rejected: origin mismatch")
                return None
        return None

    def _is_same_origin(self, href: str) -> bool:
        if url_origin(href) != self._origin:
            return False
        path = urlsplit(href).path
        return path == self._base_path or path.startswith(self._base_path + "/")

    async def _get_json(self, url: str, params: Sequence[tuple[str, str]] | None) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(_MAX_ATTEMPTS):
            try:
                async with self._http.stream(
                    "GET",
                    url,
                    params=list(params) if params is not None else None,
                    headers=await self._auth_headers(),
                ) as resp:
                    if resp.status_code == 401 and self._credentials is not None:
                        # Expired or revoked service token: fetch a new one, retry once.
                        self._credentials.invalidate()
                        last_exc = UpstreamError()
                    elif resp.status_code in _RETRY_STATUS:
                        last_exc = UpstreamError()
                    elif resp.status_code != 200:
                        logger.warning("fhir search failed", extra={"status": resp.status_code})
                        raise UpstreamError()
                    else:
                        body = await self._read_capped(resp)
                        data = json.loads(body)
                        if not isinstance(data, dict):
                            raise UpstreamError()
                        return data
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
            except json.JSONDecodeError:
                raise UpstreamError() from None
            if attempt + 1 < _MAX_ATTEMPTS:
                await asyncio.sleep(0.2 * (attempt + 1))
        logger.warning(
            "fhir search unavailable",
            extra={"error_type": type(last_exc).__name__ if last_exc else "unknown"},
        )
        raise UpstreamError() from None

    async def _read_capped(self, resp: httpx.Response) -> bytes:
        limit = self._settings.max_page_bytes
        declared = resp.headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            raise UpstreamError()
        chunks: list[bytes] = []
        size = 0
        async for chunk in resp.aiter_bytes():
            size += len(chunk)
            if size > limit:
                raise UpstreamError()
            chunks.append(chunk)
        return b"".join(chunks)
