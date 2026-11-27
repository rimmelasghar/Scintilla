from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from scintilla.config import FhirSettings
from scintilla.errors import UpstreamError
from scintilla.fhir.client import FhirClient
from tests.conftest import FHIR_BASE


def bundle(n: int, next_url: str | None = None, start: int = 0) -> dict[str, Any]:
    data: dict[str, Any] = {
        "resourceType": "Bundle",
        "entry": [
            {"resource": {"resourceType": "Observation", "id": f"o{start + i}"}} for i in range(n)
        ],
    }
    if next_url:
        data["link"] = [{"relation": "next", "url": next_url}]
    return data


@pytest.fixture
async def client() -> Any:
    c = FhirClient(FhirSettings(base_url=FHIR_BASE, max_pages=3, max_resources=5))  # type: ignore[arg-type]
    yield c
    await c.aclose()


@pytest.mark.parametrize(
    "foreign",
    [
        "http://attacker.invalid/fhir/Observation?page=2",
        "https://localhost:8080/fhir/Observation?page=2",  # scheme differs
        "http://localhost:9999/fhir/Observation?page=2",  # port differs
        "http://localhost:8080/admin/Observation?page=2",  # path outside base
    ],
)
async def test_foreign_next_link_not_followed(
    client: FhirClient, fhir_mock: respx.MockRouter, foreign: str
) -> None:
    route = fhir_mock.get("/Observation").mock(
        return_value=httpx.Response(200, json=bundle(2, next_url=foreign))
    )
    result = await client.search("Observation", [("patient", "p1")])
    assert route.call_count == 1
    assert len(fhir_mock.calls) == 1
    assert len(result.resources) == 2


async def test_same_origin_paging_is_capped(
    client: FhirClient, fhir_mock: respx.MockRouter
) -> None:
    next_url = f"{FHIR_BASE}/Observation?page=next"
    fhir_mock.get("/Observation").mock(
        return_value=httpx.Response(200, json=bundle(1, next_url=next_url))
    )
    result = await client.search("Observation", [("patient", "p1")])
    assert result.pages == 3
    assert result.truncated is True
    assert len(fhir_mock.calls) == 3


async def test_resource_cap(client: FhirClient, fhir_mock: respx.MockRouter) -> None:
    fhir_mock.get("/Observation").mock(return_value=httpx.Response(200, json=bundle(9)))
    result = await client.search("Observation", [("patient", "p1")])
    assert len(result.resources) == 5
    assert result.truncated is True


async def test_included_and_foreign_types_dropped(
    client: FhirClient, fhir_mock: respx.MockRouter
) -> None:
    data = bundle(1)
    data["entry"] += [
        {"search": {"mode": "include"}, "resource": {"resourceType": "Observation", "id": "inc"}},
        {"resource": {"resourceType": "Patient", "id": "p1"}},
    ]
    fhir_mock.get("/Observation").mock(return_value=httpx.Response(200, json=data))
    result = await client.search("Observation", [])
    assert [r["id"] for r in result.resources] == ["o0"]


async def test_redirects_not_followed(client: FhirClient, fhir_mock: respx.MockRouter) -> None:
    fhir_mock.get("/Observation").mock(
        return_value=httpx.Response(302, headers={"Location": "http://attacker.invalid/"})
    )
    with pytest.raises(UpstreamError):
        await client.search("Observation", [])
    assert len(fhir_mock.calls) == 1


async def test_oversized_page_rejected(fhir_mock: respx.MockRouter) -> None:
    c = FhirClient(FhirSettings(base_url=FHIR_BASE, max_page_bytes=10_000))  # type: ignore[arg-type]
    try:
        fhir_mock.get("/Observation").mock(return_value=httpx.Response(200, json=bundle(400)))
        with pytest.raises(UpstreamError):
            await c.search("Observation", [])
    finally:
        await c.aclose()


async def test_retries_once_on_503(client: FhirClient, fhir_mock: respx.MockRouter) -> None:
    fhir_mock.get("/Observation").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=bundle(1))]
    )
    result = await client.search("Observation", [])
    assert len(result.resources) == 1


async def test_non_bundle_response_rejected(
    client: FhirClient, fhir_mock: respx.MockRouter
) -> None:
    fhir_mock.get("/Observation").mock(
        return_value=httpx.Response(200, json={"resourceType": "OperationOutcome"})
    )
    with pytest.raises(UpstreamError):
        await client.search("Observation", [])


async def test_disallowed_resource_type_and_param(client: FhirClient) -> None:
    with pytest.raises(ValueError, match="resource type"):
        await client.search("Binary", [])
    with pytest.raises(ValueError, match="parameter"):
        await client.search("Observation", [("../x", "1")])


async def test_timeouts_are_set(client: FhirClient) -> None:
    timeout = client._http.timeout
    assert timeout.connect == 3.0
    assert timeout.read == 15.0
    assert client._http.follow_redirects is False
