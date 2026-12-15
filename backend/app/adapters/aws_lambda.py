from __future__ import annotations

from typing import Any

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from ..config import Settings
from ..security_policy import sanitize_text
from .base import BaseTargetAdapter, RuleApplyResult, TargetHealth


class LambdaTarget(BaseTargetAdapter):
    target_id = "aws_lambda"
    display_name = "AWS Lambda (Serverless)"
    mode = "lambda"

    def __init__(self, settings: Settings, lambda_client: Any | None = None) -> None:
        self._settings = settings
        self._lambda_client = lambda_client

    def _client(self) -> Any:
        if self._lambda_client is not None:
            return self._lambda_client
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
            return boto3.client("lambda", **kwargs)
        if self._settings.aws_profile.strip():
            session = boto3.Session(
                profile_name=self._settings.aws_profile.strip(),
                region_name=self._settings.aws_region,
            )
            return session.client("lambda", config=boto_cfg)
        return boto3.client("lambda", **kwargs)

    def check_health(self) -> TargetHealth:
        if not self._settings.is_aws_lambda_configured():
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=False,
                status="unconfigured",
                reachable=False,
                message="Set AWS_REGION and AWS_LAMBDA_FUNCTION_NAME to connect the Lambda target.",
                details={"region": self._settings.aws_region},
            )

        fn_name = self._settings.aws_lambda_function_name
        try:
            client = self._client()
            cfg = client.get_function_configuration(FunctionName=fn_name)
            state = cfg.get("State", "Active")
            last_update_status = cfg.get("LastUpdateStatus", "Successful")
            ready = state == "Active" and last_update_status != "Failed"
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="connected" if ready else "unavailable",
                reachable=ready,
                message=(
                    f"Lambda function '{fn_name}' is {state} (last update: {last_update_status})."
                ),
                details={
                    "function_name": cfg.get("FunctionName", fn_name),
                    "runtime": cfg.get("Runtime"),
                    "state": state,
                    "last_update_status": last_update_status,
                    "region": self._settings.aws_region,
                    "public_access": False,
                    "invoke_command": (
                        f"aws lambda invoke --region {self._settings.aws_region} "
                        f"--function-name {fn_name} --payload '{{\"action\":\"ping\"}}' "
                        "--cli-binary-format raw-in-base64-out response.json"
                    ),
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
                message="AWS credentials are missing; cannot inspect Lambda function configuration.",
                details={"function_name": fn_name, "region": self._settings.aws_region, "public_access": False},
            )
        except (ClientError, BotoCoreError) as exc:
            return TargetHealth(
                target_id=self.target_id,
                display_name=self.display_name,
                mode=self.mode,
                configured=True,
                status="unavailable",
                reachable=False,
                message=sanitize_text(f"AWS Lambda check failed: {exc}", self._settings.secret_values())
                or "AWS Lambda check failed.",
                details={"function_name": fn_name, "region": self._settings.aws_region, "public_access": False},
            )

    def validate_pre_deploy(self) -> tuple[bool, str]:
        if not self._settings.is_aws_lambda_configured():
            return False, "AWS Lambda target is not configured (AWS_REGION and AWS_LAMBDA_FUNCTION_NAME required)."
        health = self.check_health()
        if not health.reachable:
            return False, health.message
        return True, "AWS Lambda target is ready for ZIP deployment."

    def apply_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
        description: str | None = None,
        previous_rule: tuple[str, int, str] | None = None,
    ) -> RuleApplyResult:
        return RuleApplyResult(
            success=False,
            supported=False,
            message="Inbound Security Group/UFW firewall rules do not apply to serverless AWS Lambda targets.",
        )
