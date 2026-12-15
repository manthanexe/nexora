from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
_LOCAL_ENV = Path(__file__).resolve().parents[1] / ".env"

_PLACEHOLDER_VALUES = {
    "",
    "replace_me",
    "replace_with_long_random_secret",
    "changeme",
    "your_token_here",
}


def _is_populated(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip() not in _PLACEHOLDER_VALUES


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), str(_LOCAL_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Backend
    app_env: str = "development"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    database_url: str = "sqlite:///./bridgeops.db"
    frontend_origin: str = "http://localhost:5173"
    allowed_repo_prefixes: str = "https://github.com/"
    http_timeout_seconds: int = 15
    subprocess_timeout_seconds: int = 20
    ssh_timeout_seconds: int = 15

    # Jenkins
    jenkins_url: str = "http://localhost:8080"
    jenkins_job: str = "bridgeops-deploy"
    jenkins_user: str = "bridgeops-api-user"
    jenkins_api_token: str = ""
    jenkins_callback_token: str = ""
    backend_callback_url: str = "http://host.docker.internal:8000"

    # AWS
    aws_profile: str = ""
    aws_region: str = "ap-southeast-2"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_ec2_instance_id: str = ""
    aws_ec2_host: str = ""
    aws_ec2_ssh_user: str = "ubuntu"
    aws_ec2_app_port: int = 8000
    aws_security_group_id: str = ""
    aws_lambda_function_name: str = "bridgeops-demo-function"

    # Private VirtualBox VM
    vboxmanage_path: str = ""
    virtualbox_vm_name: str = "BridgeOps-Ubuntu"
    virtualbox_auto_start: bool = False
    private_vm_host: str = ""
    private_vm_ssh_user: str = "bridgeops"
    private_vm_ssh_port: int = 22
    private_vm_app_port: int = 8000
    private_vm_ssh_key_path: str = ""
    private_vm_admin_cidr: str = ""

    # Jenkins Credential IDs (identifiers only, never secrets)
    aws_ec2_ssh_credential_id: str = "aws-ec2-ssh-key"
    private_vm_ssh_credential_id: str = "private-vm-ssh-key"

    def frontend_origins_list(self) -> list[str]:
        origins = [item.strip() for item in self.frontend_origin.split(",") if item.strip()]
        return origins or ["http://localhost:5173"]

    def allowed_repo_prefixes_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_repo_prefixes.split(",") if item.strip()]

    def is_jenkins_configured(self) -> bool:
        return (
            _is_populated(self.jenkins_url)
            and _is_populated(self.jenkins_job)
            and _is_populated(self.jenkins_user)
            and _is_populated(self.jenkins_api_token)
        )

    def is_callback_configured(self) -> bool:
        return _is_populated(self.jenkins_callback_token)

    def is_aws_ec2_configured(self) -> bool:
        return _is_populated(self.aws_region) and _is_populated(self.aws_ec2_instance_id)

    def is_aws_sg_configured(self) -> bool:
        return _is_populated(self.aws_region) and _is_populated(self.aws_security_group_id)

    def is_aws_lambda_configured(self) -> bool:
        return _is_populated(self.aws_region) and _is_populated(self.aws_lambda_function_name)

    def is_virtualbox_configured(self) -> bool:
        return _is_populated(self.virtualbox_vm_name)

    def secret_values(self) -> list[str]:
        """Return populated secret values for output redaction."""
        candidates = [
            self.jenkins_api_token,
            self.jenkins_callback_token,
            self.aws_access_key_id,
            self.aws_secret_access_key,
            self.private_vm_ssh_key_path,
        ]
        return [value.strip() for value in candidates if _is_populated(value)]

    def safe_public_config(self) -> dict[str, Any]:
        """Return non-secret readiness flags and non-sensitive identifiers only."""
        return {
            "app_env": self.app_env,
            "jenkins": {
                "configured": self.is_jenkins_configured(),
                "callback_token_configured": self.is_callback_configured(),
                "url": self.jenkins_url if _is_populated(self.jenkins_url) else None,
                "job": self.jenkins_job if _is_populated(self.jenkins_job) else None,
            },
            "aws": {
                "profile": self.aws_profile or None,
                "region": self.aws_region,
                "ec2_configured": self.is_aws_ec2_configured(),
                "ec2_instance_id": self.aws_ec2_instance_id or None,
                "ec2_host_configured": _is_populated(self.aws_ec2_host),
                "ec2_app_port": self.aws_ec2_app_port,
                "security_group_configured": self.is_aws_sg_configured(),
                "security_group_id": self.aws_security_group_id or None,
                "lambda_configured": self.is_aws_lambda_configured(),
                "lambda_function_name": self.aws_lambda_function_name or None,
                "explicit_env_credentials_present": _is_populated(self.aws_access_key_id)
                and _is_populated(self.aws_secret_access_key),
            },
            "virtualbox": {
                "configured": self.is_virtualbox_configured(),
                "vm_name": self.virtualbox_vm_name or None,
                "auto_start": self.virtualbox_auto_start,
                "private_host_configured": _is_populated(self.private_vm_host),
                "private_app_port": self.private_vm_app_port,
                "ssh_key_configured": _is_populated(self.private_vm_ssh_key_path),
            },
            "policy": {
                "allowed_repo_prefixes": self.allowed_repo_prefixes_list(),
                "public_ssh_blocked": True,
                "supported_modes": ["public", "private", "hybrid", "lambda"],
            },
        }


def get_settings() -> Settings:
    return Settings()
