from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

LAMBDA_PATH = Path(__file__).resolve().parents[1] / "lambda_function.py"
SPEC = importlib.util.spec_from_file_location("bridgeops_sample_lambda", LAMBDA_PATH)
assert SPEC and SPEC.loader
lambda_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lambda_module)


def test_lambda_handler_dict_event_with_context(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "lambda-42")
    ctx = SimpleNamespace(aws_request_id="req-999")
    result = lambda_module.lambda_handler({"action": "ping", "user": "demo"}, ctx)

    assert result["statusCode"] == 200
    assert result["headers"]["Content-Type"] == "application/json"
    body = json.loads(result["body"])
    assert body["status"] == "ok"
    assert body["version"] == "lambda-42"
    assert body["received_keys"] == ["action", "user"]
    assert body["request_id"] == "req-999"


def test_lambda_handler_empty_event_none_context():
    result = lambda_module.lambda_handler({}, None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["received_keys"] == []
    assert body["request_id"] == "local-test"


def test_lambda_handler_non_dict_event():
    result = lambda_module.lambda_handler("hello", None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["received_keys"] == ["raw_event"]
