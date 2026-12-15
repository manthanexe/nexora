from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_security_rule_crud_and_apply_lifecycle(api_client: TestClient, stub_adapters):
    create_resp = api_client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "Operator SSH",
            "protocol": "tcp",
            "port": 22,
            "source_cidr": "203.0.113.10/32",
            "description": "Trusted office IP",
            "enabled": True,
        },
    )
    assert create_resp.status_code == 201
    rule = create_resp.json()
    assert rule["apply_status"] == "not_applied"

    apply_resp = api_client.post(f"/api/security/rules/{rule['id']}/apply")
    assert apply_resp.status_code == 200
    applied = apply_resp.json()
    assert applied["applied"] is True
    assert applied["rule"]["apply_status"] == "applied"
    assert len(stub_adapters["aws_ec2"].applied_calls) == 1

    # Editing saved rule marks drift until re-applied
    edit_resp = api_client.put(
        f"/api/security/rules/{rule['id']}",
        json={"source_cidr": "203.0.113.11/32"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["apply_status"] == "drift_pending_apply"

    reapply_resp = api_client.post(f"/api/security/rules/{rule['id']}/apply")
    assert reapply_resp.status_code == 200
    assert reapply_resp.json()["rule"]["apply_status"] == "applied"
    assert stub_adapters["aws_ec2"].applied_calls[-1]["previous_rule"] == (
        "tcp",
        22,
        "203.0.113.10/32",
    )

    audit = api_client.get("/api/security/audit").json()
    assert len(audit) >= 4

    del_resp = api_client.delete(f"/api/security/rules/{rule['id']}")
    assert del_resp.status_code == 204


@pytest.mark.parametrize(
    "bad_payload",
    [
        {
            "target": "aws_ec2",
            "name": "Unsafe Public SSH IPv4",
            "protocol": "tcp",
            "port": 22,
            "source_cidr": "0.0.0.0/0",
        },
        {
            "target": "virtualbox",
            "name": "Unsafe Public SSH IPv6",
            "protocol": "tcp",
            "port": 22,
            "source_cidr": "::/0",
        },
        {
            "target": "aws_ec2",
            "name": "Broad Public SSH",
            "protocol": "tcp",
            "port": 22,
            "source_cidr": "198.51.100.0/16",
        },
        {
            "target": "aws_ec2",
            "name": "Invalid Port",
            "protocol": "tcp",
            "port": 70000,
            "source_cidr": "203.0.113.10/32",
        },
        {
            "target": "aws_ec2",
            "name": "Missing Mask",
            "protocol": "tcp",
            "port": 8000,
            "source_cidr": "203.0.113.10",
        },
    ],
)
def test_invalid_or_unsafe_security_rules_blocked(api_client: TestClient, bad_payload: dict):
    resp = api_client.post("/api/security/rules", json=bad_payload)
    assert resp.status_code == 422


def test_broad_public_non_ssh_rule_requires_explicit_confirmation(api_client: TestClient):
    created = api_client.post(
        "/api/security/rules",
        json={
            "target": "aws_ec2",
            "name": "Public App HTTP",
            "protocol": "tcp",
            "port": 8000,
            "source_cidr": "0.0.0.0/0",
        },
    ).json()

    blocked = api_client.post(f"/api/security/rules/{created['id']}/apply")
    assert blocked.status_code == 400

    confirmed = api_client.post(
        f"/api/security/rules/{created['id']}/apply",
        json={"confirm_public_exposure": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["applied"] is True
