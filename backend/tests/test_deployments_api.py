from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings


def test_create_list_and_trigger_deployment(api_client: TestClient):
    create_resp = api_client.post(
        "/api/deployments",
        json={
            "project_name": "BridgeOps Sample",
            "repository_url": "https://github.com/example/bridgeops.git",
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["status"] == "queued"
    assert created["image_tag"] != "latest"
    assert "dep-" in created["image_tag"]

    trigger_resp = api_client.post(f"/api/deployments/{created['id']}/trigger")
    assert trigger_resp.status_code == 200
    triggered = trigger_resp.json()["deployment"]
    assert triggered["jenkins_queue_id"] == "42"
    assert triggered["jenkins_build_url"] == "http://localhost:8080/job/bridgeops-deploy/"

    # Duplicate trigger without retry on an already-queued build must be blocked (409)
    dup_resp = api_client.post(f"/api/deployments/{created['id']}/trigger")
    assert dup_resp.status_code == 409

    list_resp = api_client.get("/api/deployments")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


@pytest.mark.parametrize(
    "mode,target",
    [
        ("public", "virtualbox"),
        ("private", "aws_ec2"),
        ("hybrid", "aws_ec2"),
        ("lambda", "both"),
    ],
)
def test_invalid_mode_target_combinations_rejected(api_client: TestClient, mode: str, target: str):
    resp = api_client.post(
        "/api/deployments",
        json={
            "project_name": "Bad Combo",
            "repository_url": "https://github.com/example/bridgeops.git",
            "branch": "main",
            "deployment_mode": mode,
            "target": target,
        },
    )
    assert resp.status_code == 422


@pytest.mark.parametrize(
    "bad_repo",
    [
        "file:///etc/passwd",
        "https://localhost/org/repo.git",
        "https://127.0.0.1/org/repo.git",
        "https://169.254.169.254/latest/meta-data",
        "https://github.com/org/repo.git;rm -rf /",
        "https://gitlab.com/not-in-allowlist/repo.git",
    ],
)
def test_unsafe_or_disallowed_repository_urls_rejected(api_client: TestClient, bad_repo: str):
    resp = api_client.post(
        "/api/deployments",
        json={
            "project_name": "Bad Repo",
            "repository_url": bad_repo,
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    )
    assert resp.status_code == 422


def test_jenkins_callback_authentication_and_secret_redaction(
    api_client: TestClient,
    test_settings: Settings,
):
    created = api_client.post(
        "/api/deployments",
        json={
            "project_name": "Callback Demo",
            "repository_url": "https://github.com/example/bridgeops.git",
            "branch": "main",
            "deployment_mode": "public",
            "target": "aws_ec2",
        },
    ).json()

    # Missing/wrong token must be rejected
    bad_cb = api_client.post(
        f"/api/internal/deployments/{created['id']}/events",
        headers={"X-BridgeOps-Callback-Token": "wrong-token"},
        json={"status": "running"},
    )
    assert bad_cb.status_code == 401

    # Valid token updates deployment and redacts leaked secret substrings
    ok_cb = api_client.post(
        f"/api/internal/deployments/{created['id']}/events",
        headers={"X-BridgeOps-Callback-Token": test_settings.jenkins_callback_token},
        json={
            "status": "failed",
            "jenkins_build_number": 7,
            "jenkins_build_url": "http://localhost:8080/job/bridgeops-deploy/7/",
            "error_message": f"Failed using token {test_settings.jenkins_api_token}",
        },
    )
    assert ok_cb.status_code == 200
    data = ok_cb.json()
    assert data["status"] == "failed"
    assert data["jenkins_build_number"] == 7
    assert test_settings.jenkins_api_token not in data["error_message"]
    assert "[REDACTED]" in data["error_message"]


def test_hybrid_deployment_requires_both_targets_to_succeed(
    api_client: TestClient,
    test_settings: Settings,
):
    created = api_client.post(
        "/api/deployments",
        json={
            "project_name": "Hybrid Demo",
            "repository_url": "https://github.com/example/bridgeops.git",
            "branch": "main",
            "deployment_mode": "hybrid",
            "target": "both",
        },
    ).json()

    # Even if callback claims 'success', one failed target must downgrade to 'partially_failed'
    partial = api_client.post(
        f"/api/internal/deployments/{created['id']}/events",
        headers={"X-BridgeOps-Callback-Token": test_settings.jenkins_callback_token},
        json={
            "status": "success",
            "target_result": {
                "aws_ec2": {"status": "success", "url": "http://203.0.113.20:8000"},
                "virtualbox": {"status": "failed", "error": "SSH timeout"},
            },
        },
    )
    assert partial.status_code == 200
    body = partial.json()
    assert body["status"] == "partially_failed"
    assert body["target_result"]["aws_ec2"]["status"] == "success"
    assert body["target_result"]["virtualbox"]["status"] == "failed"
