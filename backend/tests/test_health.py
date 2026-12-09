"""Пробні тести етапу 0: сервер відповідає, налаштування не розкривають секретів."""

from fastapi.testclient import TestClient
from pydantic import SecretStr

from supplier_copilot.api.main import app
from supplier_copilot.config import Settings

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_empty_values_mean_not_set(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "")

    settings = Settings(_env_file=None)

    assert settings.google_api_key is None


def test_secret_is_hidden_when_printed():
    settings = Settings(_env_file=None, google_api_key=SecretStr("demo-not-a-real-key"))

    assert "demo-not-a-real-key" not in str(settings)
    assert "demo-not-a-real-key" not in repr(settings.google_api_key)
