"""Захист API: заголовки, адреса відвідувачів, відхилення чужих наборів і хибних параметрів, закриті завантаження."""

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from supplier_copilot.api.deps import client_ip
from supplier_copilot.api.main import app
from supplier_copilot.config import Settings, get_settings

client = TestClient(app)


def test_security_headers_on_every_response():
    response = client.get("/api/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"


def _request(headers: dict[str, str], peer: str = "10.0.0.1") -> Request:
    return Request(
        {
            "type": "http",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": (peer, 1234),
        }
    )


def test_visitor_address_prefers_the_proxy_header_set_by_the_platform():
    assert (
        client_ip(_request({"x-vercel-forwarded-for": "198.51.100.5", "x-forwarded-for": "1.1.1.1"})) == "198.51.100.5"
    )
    assert client_ip(_request({"x-forwarded-for": "203.0.113.9, 10.0.0.2"})) == "203.0.113.9"
    assert client_ip(_request({})) == "10.0.0.1"


@pytest.mark.parametrize("dataset", ["../ua", "ua; DROP TABLE core.invoices", "x" * 50, "xx", "' OR '1'='1"])
def test_unknown_or_malicious_dataset_is_rejected(dataset):
    assert client.get("/api/config", headers={"X-Dataset": dataset}).status_code in (400, 422)
    assert client.get("/api/config", params={"dataset": dataset}).status_code in (400, 422)


def test_uploads_are_refused_when_disabled_on_the_server():
    app.dependency_overrides[get_settings] = lambda: Settings(allow_uploads=False, environment="demo")
    try:
        for path in ("/api/invoices", "/api/contracts"):
            response = client.post(path, files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")})
            assert response.status_code == 403
        decision = client.post("/api/invoices/review/00000000-0000-0000-0000-000000000000", json={"action": "confirm"})
        assert decision.status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "path",
    ["/api/invoices?limit=100000", "/api/invoices?offset=-1", "/api/contracts/search?q=ab", "/api/documents/abc"],
)
def test_bad_parameters_are_rejected(path):
    assert client.get(path).status_code == 422


def test_question_too_long_is_rejected():
    assert client.post("/api/agent/ask", json={"question": "x" * 100_000}).status_code == 422
