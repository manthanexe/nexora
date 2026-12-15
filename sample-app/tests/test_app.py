from __future__ import annotations

import importlib.util
from pathlib import Path

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
SPEC = importlib.util.spec_from_file_location("bridgeops_sample_app", APP_PATH)
assert SPEC and SPEC.loader
sample_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sample_module)


def test_health_returns_200_ok():
    client = sample_module.app.test_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_index_returns_html_with_metadata(monkeypatch):
    monkeypatch.setenv("APP_NAME", "Demo Service")
    monkeypatch.setenv("APP_VERSION", "dep-abc1234")
    monkeypatch.setenv("DEPLOY_ENV", "public")
    monkeypatch.setenv("DEPLOY_TARGET", "aws_ec2")

    client = sample_module.app.test_client()
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.content_type
    body = response.get_data(as_text=True)
    assert "Demo Service" in body
    assert "dep-abc1234" in body
    assert "public" in body
    assert "aws_ec2" in body


def test_index_returns_json_when_requested(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "v2026-test")
    monkeypatch.setenv("DEPLOY_ENV", "private")

    client = sample_module.app.test_client()
    response = client.get("/?format=json")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["version"] == "v2026-test"
    assert payload["environment"] == "private"
    assert "hostname" in payload
    assert "timestamp" in payload
