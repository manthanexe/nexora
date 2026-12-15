from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from app.adapters.aws_ec2 import EC2Target
from app.adapters.aws_lambda import LambdaTarget
from app.adapters.virtualbox import CommandResult, VirtualBoxTarget
from app.config import Settings


class FakeEC2Client:
    def __init__(self, instance_state: str = "running", existing_permissions: list[dict[str, Any]] | None = None):
        self.instance_state = instance_state
        self.existing_permissions = existing_permissions or []
        self.authorized: list[dict[str, Any]] = []
        self.revoked: list[dict[str, Any]] = []

    def describe_instances(self, InstanceIds: list[str]) -> dict[str, Any]:
        return {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": InstanceIds[0],
                            "State": {"Name": self.instance_state},
                            "PublicDnsName": "ec2-203-0-113-20.compute.amazonaws.com",
                            "PublicIpAddress": "203.0.113.20",
                        }
                    ]
                }
            ]
        }

    def describe_security_groups(self, GroupIds: list[str]) -> dict[str, Any]:
        return {
            "SecurityGroups": [
                {
                    "GroupId": GroupIds[0],
                    "GroupName": "bridgeops-demo-sg",
                    "IpPermissions": self.existing_permissions,
                }
            ]
        }

    def authorize_security_group_ingress(self, GroupId: str, IpPermissions: list[dict[str, Any]]) -> dict[str, Any]:
        self.authorized.append({"GroupId": GroupId, "IpPermissions": IpPermissions})
        return {"Return": True}

    def revoke_security_group_ingress(self, GroupId: str, IpPermissions: list[dict[str, Any]]) -> dict[str, Any]:
        self.revoked.append({"GroupId": GroupId, "IpPermissions": IpPermissions})
        return {"Return": True}


class FakeLambdaClient:
    def __init__(self, state: str = "Active", update_status: str = "Successful"):
        self.state = state
        self.update_status = update_status

    def get_function_configuration(self, FunctionName: str) -> dict[str, Any]:
        return {
            "FunctionName": FunctionName,
            "Runtime": "python3.12",
            "State": self.state,
            "LastUpdateStatus": self.update_status,
        }


def test_ec2_target_mocked_health_and_idempotent_sg_rules(test_settings: Settings):
    # Note: Mocked boto3 client unit test (not a live AWS test).
    client = FakeEC2Client(
        instance_state="running",
        existing_permissions=[
            {
                "IpProtocol": "tcp",
                "FromPort": 8000,
                "ToPort": 8000,
                "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
            }
        ],
    )
    adapter = EC2Target(test_settings, ec2_client=client)

    health = adapter.check_health()
    assert health.status == "connected"
    assert health.reachable is True
    assert health.details["security_group_id"] == test_settings.aws_security_group_id

    dup_res = adapter.apply_security_rule(protocol="tcp", port=8000, source_cidr="0.0.0.0/0")
    assert dup_res.success is True
    assert dup_res.details["already_present"] is True
    assert len(client.authorized) == 0

    edit_res = adapter.apply_security_rule(
        protocol="tcp",
        port=8080,
        source_cidr="203.0.113.10/32",
        description="New port",
        previous_rule=("tcp", 8000, "203.0.113.10/32"),
    )
    assert edit_res.success is True
    assert len(client.revoked) == 1
    assert len(client.authorized) == 1


def test_ec2_target_revoke_handles_not_found(test_settings: Settings):
    client = FakeEC2Client()

    def _raise_not_found(**_kwargs):
        raise ClientError(
            {"Error": {"Code": "InvalidPermission.NotFound", "Message": "Not found"}},
            "RevokeSecurityGroupIngress",
        )

    client.revoke_security_group_ingress = _raise_not_found  # type: ignore[method-assign]
    adapter = EC2Target(test_settings, ec2_client=client)
    res = adapter.revoke_security_rule(protocol="tcp", port=8000, source_cidr="203.0.113.10/32")
    assert res.success is True
    assert res.details["already_absent"] is True


def test_virtualbox_target_mocked_status_autostart_and_ufw(test_settings: Settings, monkeypatch):
    # Note: Mocked VBoxManage/SSH runner unit test (not a live VirtualBox VM test).
    calls: list[list[str]] = []
    state = {"running": False}

    def fake_runner(args: list[str], _timeout: int) -> CommandResult:
        calls.append(args)
        if "showvminfo" in args:
            vm_state = "running" if state["running"] else "poweroff"
            return CommandResult(0, f'VMState="{vm_state}"\n', "")
        if "startvm" in args:
            state["running"] = True
            return CommandResult(0, "VM started\n", "")
        if "ufw" in args and "status" in args:
            return CommandResult(0, "Status: active\n", "")
        if "ufw" in args and ("allow" in args or "delete" in args):
            return CommandResult(0, "Rule updated\n", "")
        return CommandResult(1, "", "Unexpected command")

    settings = test_settings.model_copy(
        update={
            "vboxmanage_path": "VBoxManage",
            "virtualbox_auto_start": True,
        }
    )
    monkeypatch.setattr(VirtualBoxTarget, "resolve_vboxmanage", lambda _self: "VBoxManage")
    adapter = VirtualBoxTarget(
        settings,
        command_runner=fake_runner,
        tcp_probe=lambda _host, _port, _timeout: state["running"],
    )

    stopped_health = adapter.check_health()
    assert stopped_health.status == "stopped"
    assert stopped_health.reachable is False

    ok, msg = adapter.validate_pre_deploy()
    assert ok is True
    assert "started" in msg.lower()
    assert any(cmd[1:3] == ["startvm", "BridgeOps-Ubuntu"] for cmd in calls)

    apply_res = adapter.apply_security_rule(
        protocol="tcp",
        port=8000,
        source_cidr="192.168.56.0/24",
    )
    assert apply_res.success is True
    assert any("ufw" in cmd and "allow" in cmd for cmd in calls)

    # Admin SSH lockout check blocks revoking admin CIDR on SSH port
    lockout_res = adapter.revoke_security_rule(
        protocol="tcp",
        port=22,
        source_cidr="192.168.56.0/24",
    )
    assert lockout_res.success is False
    assert "lock" in lockout_res.message.lower()


def test_lambda_target_mocked_health_and_unsupported_firewall(test_settings: Settings):
    # Note: Mocked boto3 Lambda unit test (not a live AWS Lambda test).
    adapter = LambdaTarget(test_settings, lambda_client=FakeLambdaClient())
    health = adapter.check_health()
    assert health.status == "connected"
    assert health.details["public_access"] is False
    assert "aws lambda invoke" in health.details["invoke_command"]

    fw_res = adapter.apply_security_rule(protocol="tcp", port=80, source_cidr="0.0.0.0/0")
    assert fw_res.supported is False
    assert fw_res.success is False
