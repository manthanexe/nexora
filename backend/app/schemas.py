from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .security_policy import (
    PolicyViolationError,
    validate_branch_name,
    validate_mode_target,
    validate_project_name,
    validate_repository_url,
    validate_safe_url,
    validate_security_rule,
)


class DeploymentMode(str, Enum):
    public = "public"
    private = "private"
    hybrid = "hybrid"
    lambda_ = "lambda"


class DeploymentTarget(str, Enum):
    aws_ec2 = "aws_ec2"
    virtualbox = "virtualbox"
    both = "both"
    aws_lambda = "aws_lambda"


class DeploymentStatus(str, Enum):
    queued = "queued"
    running = "running"
    success = "success"
    failed = "failed"
    partially_failed = "partially_failed"
    cancelled = "cancelled"


class SecurityRuleTarget(str, Enum):
    aws_ec2 = "aws_ec2"
    virtualbox = "virtualbox"


class Protocol(str, Enum):
    tcp = "tcp"
    udp = "udp"


class DeploymentCreate(BaseModel):
    project_name: str = Field(..., min_length=2, max_length=64)
    repository_url: str = Field(..., min_length=10, max_length=500)
    branch: str = Field(default="main", min_length=1, max_length=128)
    deployment_mode: DeploymentMode
    target: DeploymentTarget

    @field_validator("project_name")
    @classmethod
    def _clean_project_name(cls, value: str) -> str:
        return validate_project_name(value)

    @field_validator("repository_url")
    @classmethod
    def _validate_repo(cls, value: str) -> str:
        return validate_repository_url(value)

    @field_validator("branch")
    @classmethod
    def _validate_branch(cls, value: str) -> str:
        return validate_branch_name(value)

    @model_validator(mode="after")
    def _validate_pair(self) -> DeploymentCreate:
        validate_mode_target(self.deployment_mode.value, self.target.value)
        return self


class DeploymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_name: str
    repository_url: str
    branch: str
    deployment_mode: str
    target: str
    status: str
    jenkins_queue_id: str | None = None
    jenkins_build_number: int | None = None
    jenkins_build_url: str | None = None
    image_tag: str
    target_result: dict[str, Any] | None = None
    error_message: str | None = None
    log_excerpt: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class DeploymentListResponse(BaseModel):
    items: list[DeploymentResponse]
    total: int


class DeploymentTriggerResponse(BaseModel):
    deployment: DeploymentResponse
    message: str


class DeploymentCallbackEvent(BaseModel):
    status: DeploymentStatus
    jenkins_queue_id: str | None = Field(default=None, max_length=64)
    jenkins_build_number: int | None = Field(default=None, ge=1)
    jenkins_build_url: str | None = Field(default=None, max_length=500)
    image_tag: str | None = Field(default=None, max_length=160)
    target_result: dict[str, Any] | None = None
    error_message: str | None = Field(default=None, max_length=4000)
    log_excerpt: str | None = Field(default=None, max_length=8000)

    @field_validator("jenkins_build_url")
    @classmethod
    def _safe_build_url(cls, value: str | None) -> str | None:
        return validate_safe_url(value)


class SecurityRuleCreate(BaseModel):
    target: SecurityRuleTarget
    name: str = Field(..., min_length=2, max_length=120)
    protocol: Protocol
    port: int = Field(..., ge=1, le=65535)
    source_cidr: str = Field(..., min_length=3, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise PolicyViolationError("Rule name cannot be empty.")
        return cleaned

    @model_validator(mode="after")
    def _check_policy(self) -> SecurityRuleCreate:
        self.source_cidr = validate_security_rule(
            self.target.value,
            self.protocol.value,
            self.port,
            self.source_cidr,
        )
        return self


class SecurityRuleUpdate(BaseModel):
    target: SecurityRuleTarget | None = None
    name: str | None = Field(default=None, min_length=2, max_length=120)
    protocol: Protocol | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    source_cidr: str | None = Field(default=None, min_length=3, max_length=64)
    description: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None


class SecurityRuleApplyRequest(BaseModel):
    confirm_public_exposure: bool = False


class SecurityRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    target: str
    name: str
    protocol: str
    port: int
    source_cidr: str
    description: str | None = None
    enabled: bool
    apply_status: str
    applied_protocol: str | None = None
    applied_port: int | None = None
    applied_source_cidr: str | None = None
    last_applied_at: datetime | None = None
    last_apply_message: str | None = None
    is_broad_public: bool = False
    created_at: datetime
    updated_at: datetime


class SecurityRuleApplyResponse(BaseModel):
    rule: SecurityRuleResponse
    applied: bool
    supported: bool = True
    message: str


class SecurityAuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_id: str
    rule_name: str
    target: str
    action: str
    status: str
    details: str | None = None
    created_at: datetime


class TargetHealthResponse(BaseModel):
    target_id: str
    display_name: str
    mode: str
    configured: bool
    status: str
    reachable: bool
    details: dict[str, Any] = Field(default_factory=dict)
    message: str


class HealthResponse(BaseModel):
    status: str
    api: str
    database: str
    timestamp: datetime


class ConfigResponse(BaseModel):
    app_env: str
    jenkins: dict[str, Any]
    aws: dict[str, Any]
    virtualbox: dict[str, Any]
    policy: dict[str, Any]
