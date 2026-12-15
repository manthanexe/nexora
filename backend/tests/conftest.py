from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.adapters.aws_ec2 import EC2Target
from app.adapters.aws_lambda import LambdaTarget
from app.adapters.base import BaseTargetAdapter, RuleApplyResult, TargetHealth
from app.adapters.registry import TargetRegistry
from app.adapters.virtualbox import VirtualBoxTarget
from app.config import Settings, get_settings
from app.database import Base, create_db_engine, get_db
from app.dependencies import get_jenkins_service, get_target_registry
from app.main import create_app
from app.services.jenkins_service import JenkinsService, JenkinsTriggerResult


class StubTargetAdapter(BaseTargetAdapter):
    def __init__(
        self,
        target_id: str,
        display_name: str,
        mode: str,
        *,
        ready: bool = True,
        apply_ok: bool = True,
        supported: bool = True,
    ) -> None:
        self.target_id = target_id
        self.display_name = display_name
        self.mode = mode
        self.ready = ready
        self.apply_ok = apply_ok
        self.supported = supported
        self.applied_calls: list[dict[str, Any]] = []
        self.revoked_calls: list[dict[str, Any]] = []

    def check_health(self) -> TargetHealth:
        return TargetHealth(
            target_id=self.target_id,
            display_name=self.display_name,
            mode=self.mode,
            configured=True,
            status="connected" if self.ready else "unavailable",
            reachable=self.ready,
            message="Stub healthy" if self.ready else "Stub unavailable",
            details={"stubbed": True},
        )

    def validate_pre_deploy(self) -> tuple[bool, str]:
        return (True, "Ready") if self.ready else (False, f"{self.target_id} is unavailable")

    def apply_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
        description: str | None = None,
        previous_rule: tuple[str, int, str] | None = None,
    ) -> RuleApplyResult:
        self.applied_calls.append(
            {
                "protocol": protocol,
                "port": port,
                "source_cidr": source_cidr,
                "description": description,
                "previous_rule": previous_rule,
            }
        )
        return RuleApplyResult(
            success=self.apply_ok,
            supported=self.supported,
            message="Stub applied rule" if self.apply_ok else "Stub apply failed",
        )

    def revoke_security_rule(self, *, protocol: str, port: int, source_cidr: str) -> RuleApplyResult:
        self.revoked_calls.append(
            {"protocol": protocol, "port": port, "source_cidr": source_cidr}
        )
        return RuleApplyResult(
            success=self.apply_ok,
            supported=self.supported,
            message="Stub revoked rule" if self.apply_ok else "Stub revoke failed",
        )


class StubJenkinsService(JenkinsService):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.triggered: list[dict[str, str]] = []

    def check_health(self) -> dict[str, Any]:
        return {
            "configured": True,
            "reachable": True,
            "status": "connected",
            "message": "Stubbed Jenkins connected",
        }

    def trigger_build(self, parameters: dict[str, str]) -> JenkinsTriggerResult:
        self.triggered.append(parameters)
        return JenkinsTriggerResult(
            queue_id="42",
            build_url="http://localhost:8080/job/bridgeops-deploy/",
            message="Triggered stubbed Jenkins build.",
        )


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "test_bridgeops.db"
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        frontend_origin="http://localhost:5173",
        allowed_repo_prefixes="https://github.com/",
        jenkins_url="http://localhost:8080",
        jenkins_job="bridgeops-deploy",
        jenkins_user="bridgeops-api-user",
        jenkins_api_token="super-secret-jenkins-token-1234",
        jenkins_callback_token="super-secret-callback-token-5678",
        aws_region="ap-south-1",
        aws_access_key_id="AKIAIOSFODNN7EXAMPLE",
        aws_secret_access_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        aws_ec2_instance_id="i-0123456789abcdef0",
        aws_ec2_host="203.0.113.20",
        aws_security_group_id="sg-0123456789abcdef0",
        aws_lambda_function_name="bridgeops-demo-function",
        virtualbox_vm_name="BridgeOps-Ubuntu",
        private_vm_host="192.168.56.101",
        private_vm_ssh_user="bridgeops",
        private_vm_admin_cidr="192.168.56.1/32",
    )


@pytest.fixture()
def db_session_factory(test_settings: Settings) -> Generator[sessionmaker[Session], None, None]:
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture()
def stub_adapters() -> dict[str, StubTargetAdapter]:
    return {
        "aws_ec2": StubTargetAdapter("aws_ec2", "AWS EC2", "public"),
        "virtualbox": StubTargetAdapter("virtualbox", "VirtualBox", "private"),
        "aws_lambda": StubTargetAdapter("aws_lambda", "AWS Lambda", "lambda", supported=False),
    }


@pytest.fixture()
def api_client(
    test_settings: Settings,
    db_session_factory: sessionmaker[Session],
    stub_adapters: dict[str, StubTargetAdapter],
) -> Generator[TestClient, None, None]:
    app = create_app()
    registry = TargetRegistry(
        test_settings,
        ec2_target=stub_adapters["aws_ec2"],  # type: ignore[arg-type]
        virtualbox_target=stub_adapters["virtualbox"],  # type: ignore[arg-type]
        lambda_target=stub_adapters["aws_lambda"],  # type: ignore[arg-type]
    )
    jenkins = StubJenkinsService(test_settings)

    def _override_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_target_registry] = lambda: registry
    app.dependency_overrides[get_jenkins_service] = lambda: jenkins

    with TestClient(app) as client:
        yield client


def make_unconfigured_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=f"sqlite:///{(tmp_path / 'unconfigured.db').as_posix()}",
        jenkins_api_token="",
        jenkins_callback_token="",
        aws_access_key_id="",
        aws_secret_access_key="",
        aws_ec2_instance_id="",
        aws_security_group_id="",
        aws_lambda_function_name="",
        virtualbox_vm_name="",
    )


__all__ = [
    "EC2Target",
    "LambdaTarget",
    "StubJenkinsService",
    "StubTargetAdapter",
    "VirtualBoxTarget",
    "make_unconfigured_settings",
]
