from __future__ import annotations

import ipaddress
from typing import Any

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ..config import Settings
from ..security_policy import sanitize_text
from .base import BaseTargetAdapter, RuleApplyResult, TargetHealth


def _normalize_cidr_str(cidr: str) -> str:
    return str(ipaddress.ip_network(cidr.strip(), strict=False))


def _ip_permission(protocol: str, port: int, source_cidr: str, description: str | None = None) -> dict[str, Any]:
    net = ipaddress.ip_network(source_cidr, strict=False)
    perm: dict[str, Any] = {
        "IpProtocol": protocol.lower(),
        "FromPort": int(port),
        "ToPort": int(port),
    }
    entry: dict[str, Any] = {("CidrIpv6" if net.version == 6 else "CidrIp"): str(net)}
    if description:
        entry["Description"] = description[:255]
    if net.version == 6:
        perm["Ipv6Ranges"] = [entry]
    else:
        perm["IpRanges"] = [entry]
    return perm


def _permission_exists(
    existing_permissions: list[dict[str, Any]],
    *,
    protocol: str,
    port: int,
    source_cidr: str,
) -> bool:
    target_net = _normalize_cidr_str(source_cidr)
    proto = protocol.lower()
    is_v6 = ":" in target_net

    for perm in existing_permissions:
        if perm.get("IpProtocol", "").lower() != proto:
            continue
        if perm.get("FromPort") != port or perm.get("ToPort") != port:
            continue
        ranges = perm.get("Ipv6Ranges", []) if is_v6 else perm.get("IpRanges", [])
        key = "CidrIpv6" if is_v6 else "CidrIp"
        for item in ranges:
            cidr_val = item.get(key)
            if cidr_val and _normalize_cidr_str(cidr_val) == target_net:
                return True
    return False


class EC2Target(BaseTargetAdapter):
    target_id = "aws_ec2"
    display_name = "AWS EC2 (Public Cloud)"
    mode = "public"

    def __init__(self, settings: Settings, ec2_client: Any | None = None) -> None:
        self._settings = settings
        self._ec2_client = ec2_client

    def _client(self) -> Any:
        if self._ec2_client is not None:
            return self._ec2_client
        boto_cfg = BotoConfig(
            region_name=self._settings.aws_region,
            connect_timeout=self._settings.http_timeout_seconds,
            read_timeout=self._settings.http_timeout_seconds,
            retries={"max_attempts": 2, "mode": "standard"},
        )
        kwargs: dict[str, Any] = {"region_name": self._settings.aws_region, "config": boto_cfg}
        if self._settings.aws_access_key_id and self._settings.aws_secret_access_key:
            kwargs["aws_access_key_id"] = self._settings.aws_access_key_id
            kwargs["aws_secret_access_key"] = self._settings.aws_secret_access_key
            return boto3.client("ec2", **kwargs)
        if self._settings.aws_profile.strip():
            session = boto3.Session(
                profile_name=self._settings.aws_profile.strip(),
                region_name=self._settings.aws_region,
            )
            return session.client("ec2", config=boto_cfg)
        return boto3.client("ec2", **kwargs)

    def check_health(self) -> TargetHealth:
        if not self._settings.is_aws_ec2_configured():
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=False,
                status="unconfigured",
                reachable=False,
                message="Set AWS_REGION and AWS_EC2_INSTANCE_ID to connect the EC2 target.",
                details={"region": self._settings.aws_region},
            )

        try:
            client = self._client()
            resp = client.describe_instances(InstanceIds=[self._settings.aws_ec2_instance_id])
            reservations = resp.get("Reservations", [])
            if not reservations or not reservations[0].get("Instances"):
                return TargetHealth(
                    target_id=self.target_id,
                    display_name=self.display_name,
                    mode=self.mode,
                    configured=True,
                    status="unavailable",
                    reachable=False,
                    message=f"EC2 instance '{self._settings.aws_ec2_instance_id}' was not found.",
                    details={"instance_id": self._settings.aws_ec2_instance_id, "region": self._settings.aws_region},
                )

            instance = reservations[0]["Instances"][0]
            state = instance.get("State", {}).get("Name", "unknown")
            public_dns = instance.get("PublicDnsName") or None
            public_ip = instance.get("PublicIpAddress") or None

            sg_details: dict[str, Any] = {}
            if self._settings.is_aws_sg_configured():
                sg_resp = client.describe_security_groups(GroupIds=[self._settings.aws_security_group_id])
                groups = sg_resp.get("SecurityGroups", [])
                if groups:
                    sg_details = {
                        "security_group_id": groups[0].get("GroupId"),
                        "security_group_name": groups[0].get("GroupName"),
                        "ingress_rule_count": len(groups[0].get("IpPermissions", [])),
                    }

            is_running = state == "running"
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="connected" if is_running else "unavailable",
                reachable=is_running,
                message=(
                    f"Instance {self._settings.aws_ec2_instance_id} is running."
                    if is_running
                    else f"Instance {self._settings.aws_ec2_instance_id} is in state '{state}'."
                ),
                details={
                    "instance_id": self._settings.aws_ec2_instance_id,
                    "region": self._settings.aws_region,
                    "instance_state": state,
                    "public_dns": public_dns,
                    "public_ip": public_ip,
                    "configured_host": self._settings.aws_ec2_host or public_ip or public_dns,
                    "app_port": self._settings.aws_ec2_app_port,
                    **sg_details,
                },
            )
        except NoCredentialsError:
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="unavailable",
                reachable=False,
                message="AWS credentials are missing. Configure an IAM role or AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY.",
                details={"instance_id": self._settings.aws_ec2_instance_id, "region": self._settings.aws_region},
            )
        except (ClientError, BotoCoreError) as exc:
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="unavailable",
                reachable=False,
                message=sanitize_text(f"AWS EC2 check failed: {exc}", self._settings.secret_values())
                or "AWS EC2 check failed.",
                details={"instance_id": self._settings.aws_ec2_instance_id, "region": self._settings.aws_region},
            )

    def validate_pre_deploy(self) -> tuple[bool, str]:
        if not self._settings.is_aws_ec2_configured():
            return False, "AWS EC2 target is not configured (AWS_REGION and AWS_EC2_INSTANCE_ID are required)."
        if not self._settings.aws_ec2_host.strip():
            return False, "AWS_EC2_HOST is required for SSH deployment."
        if not self._settings.aws_ec2_ssh_user.strip():
            return False, "AWS_EC2_SSH_USER is required for SSH deployment."

        health = self.check_health()
        if not health.reachable:
            return False, health.message
        return True, "AWS EC2 target is ready for deployment."

    def apply_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
        description: str | None = None,
        previous_rule: tuple[str, int, str] | None = None,
    ) -> RuleApplyResult:
        if not self._settings.is_aws_sg_configured():
            return RuleApplyResult(
                success=False,
                supported=True,
                message="AWS_SECURITY_GROUP_ID is not configured; cannot apply EC2 Security Group rule.",
            )

        sg_id = self._settings.aws_security_group_id
        try:
            client = self._client()
            if previous_rule and previous_rule != (protocol.lower(), int(port), _normalize_cidr_str(source_cidr)):
                prev_proto, prev_port, prev_cidr = previous_rule
                try:
                    client.revoke_security_group_ingress(
                        GroupId=sg_id,
                        IpPermissions=[_ip_permission(prev_proto, prev_port, prev_cidr)],
                    )
                except ClientError as exc:
                    code = exc.response.get("Error", {}).get("Code", "")
                    if code != "InvalidPermission.NotFound":
                        raise

            sg_resp = client.describe_security_groups(GroupIds=[sg_id])
            groups = sg_resp.get("SecurityGroups", [])
            if not groups:
                return RuleApplyResult(
                    success=False,
                    supported=True,
                    message=f"Configured Security Group '{sg_id}' was not found.",
                )

            existing = groups[0].get("IpPermissions", [])
            if _permission_exists(existing, protocol=protocol, port=port, source_cidr=source_cidr):
                return RuleApplyResult(
                    success=True,
                    supported=True,
                    message=f"Rule already present in AWS Security Group {sg_id} (no duplicate created).",
                    details={"security_group_id": sg_id, "already_present": True},
                )

            try:
                client.authorize_security_group_ingress(
                    GroupId=sg_id,
                    IpPermissions=[_ip_permission(protocol, port, source_cidr, description)],
                )
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code == "InvalidPermission.Duplicate":
                    return RuleApplyResult(
                        success=True,
                        supported=True,
                        message=f"Rule already authorized in AWS Security Group {sg_id}.",
                        details={"security_group_id": sg_id, "already_present": True},
                    )
                raise

            return RuleApplyResult(
                success=True,
                supported=True,
                message=f"Authorized {protocol.upper()} {port} from {source_cidr} on Security Group {sg_id}.",
                details={"security_group_id": sg_id, "already_present": False},
            )
        except NoCredentialsError:
            return RuleApplyResult(
                success=False,
                supported=True,
                message="AWS credentials are missing; cannot update Security Group.",
            )
        except (ClientError, BotoCoreError) as exc:
            return RuleApplyResult(
                success=False,
                supported=True,
                message=sanitize_text(f"AWS Security Group update failed: {exc}", self._settings.secret_values())
                or "AWS Security Group update failed.",
            )

    def revoke_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
    ) -> RuleApplyResult:
        if not self._settings.is_aws_sg_configured():
            return RuleApplyResult(
                success=False,
                supported=True,
                message="AWS_SECURITY_GROUP_ID is not configured; cannot revoke EC2 Security Group rule.",
            )

        sg_id = self._settings.aws_security_group_id
        try:
            client = self._client()
            try:
                client.revoke_security_group_ingress(
                    GroupId=sg_id,
                    IpPermissions=[_ip_permission(protocol, port, source_cidr)],
                )
                return RuleApplyResult(
                    success=True,
                    supported=True,
                    message=f"Revoked {protocol.upper()} {port} from {source_cidr} on Security Group {sg_id}.",
                    details={"security_group_id": sg_id},
                )
            except ClientError as exc:
                code = exc.response.get("Error", {}).get("Code", "")
                if code == "InvalidPermission.NotFound":
                    return RuleApplyResult(
                        success=True,
                        supported=True,
                        message=f"Rule was not active in Security Group {sg_id} (already absent).",
                        details={"security_group_id": sg_id, "already_absent": True},
                    )
                raise
        except NoCredentialsError:
            return RuleApplyResult(
                success=False,
                supported=True,
                message="AWS credentials are missing; cannot revoke Security Group rule.",
            )
        except (ClientError, BotoCoreError) as exc:
            return RuleApplyResult(
                success=False,
                supported=True,
                message=sanitize_text(f"AWS Security Group revoke failed: {exc}", self._settings.secret_values())
                or "AWS Security Group revoke failed.",
            )
