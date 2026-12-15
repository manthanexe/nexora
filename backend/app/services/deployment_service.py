from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..adapters.registry import TargetRegistry
from ..config import Settings
from ..models import Deployment
from ..schemas import (
    DeploymentCallbackEvent,
    DeploymentCreate,
    DeploymentResponse,
    DeploymentStatus,
)
from ..security_policy import sanitize_text, validate_image_tag, validate_repository_url
from .jenkins_service import JenkinsError, JenkinsService

_TERMINAL_STATUSES = {
    DeploymentStatus.success.value,
    DeploymentStatus.failed.value,
    DeploymentStatus.partially_failed.value,
    DeploymentStatus.cancelled.value,
}


class DeploymentNotFoundError(LookupError):
    """Raised when a deployment ID does not exist."""


class ConflictError(RuntimeError):
    """Raised on duplicate or invalid state transition trigger requests."""


class IntegrationUnavailableError(RuntimeError):
    """Raised when Jenkins or target prerequisites are not ready."""


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return (slug or "app")[:32]


def _serialize_target_result(payload: dict[str, Any] | None) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload)


def _deserialize_target_result(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    except json.JSONDecodeError:
        return {"raw": raw}


def _sanitize_nested(value: Any, secrets: list[str]) -> Any:
    if isinstance(value, str):
        return sanitize_text(value, secrets)
    if isinstance(value, list):
        return [_sanitize_nested(item, secrets) for item in value]
    if isinstance(value, dict):
        return {str(k): _sanitize_nested(v, secrets) for k, v in value.items()}
    return value


class DeploymentService:
    """Coordinates validation, persistence, Jenkins triggering, and status callbacks."""

    def __init__(
        self,
        settings: Settings,
        registry: TargetRegistry,
        jenkins_service: JenkinsService,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._jenkins = jenkins_service

    def to_response(self, record: Deployment) -> DeploymentResponse:
        return DeploymentResponse(
            id=record.id,
            project_name=record.project_name,
            repository_url=record.repository_url,
            branch=record.branch,
            deployment_mode=record.deployment_mode,
            target=record.target,
            status=record.status,
            jenkins_queue_id=record.jenkins_queue_id,
            jenkins_build_number=record.jenkins_build_number,
            jenkins_build_url=record.jenkins_build_url,
            image_tag=record.image_tag,
            target_result=_deserialize_target_result(record.target_result),
            error_message=record.error_message,
            log_excerpt=record.log_excerpt,
            created_at=record.created_at,
            updated_at=record.updated_at,
            completed_at=record.completed_at,
        )

    def create_deployment(self, db: Session, payload: DeploymentCreate) -> Deployment:
        validate_repository_url(
            payload.repository_url,
            allowed_prefixes=self._settings.allowed_repo_prefixes_list(),
        )
        record = Deployment(
            project_name=payload.project_name,
            repository_url=payload.repository_url,
            branch=payload.branch,
            deployment_mode=payload.deployment_mode.value,
            target=payload.target.value,
            status=DeploymentStatus.queued.value,
            image_tag="pending",
        )
        db.add(record)
        db.flush()

        short_id = record.id.replace("-", "")[:12]
        slug = _slugify(payload.project_name)
        record.image_tag = validate_image_tag(f"bridgeops-{slug}:dep-{short_id}")
        db.commit()
        db.refresh(record)
        return record

    def list_deployments(self, db: Session, limit: int = 50, offset: int = 0) -> tuple[list[Deployment], int]:
        rows = list(
            db.scalars(
                select(Deployment).order_by(desc(Deployment.created_at)).offset(offset).limit(limit)
            )
        )
        total = len(list(db.scalars(select(Deployment.id))))
        return rows, total

    def get_deployment(self, db: Session, deployment_id: str) -> Deployment:
        record = db.get(Deployment, deployment_id)
        if record is None:
            raise DeploymentNotFoundError(f"Deployment '{deployment_id}' was not found.")
        return record

    def trigger_deployment(
        self,
        db: Session,
        deployment_id: str,
        *,
        retry: bool = False,
    ) -> tuple[Deployment, str]:
        record = self.get_deployment(db, deployment_id)

        if record.status == DeploymentStatus.running.value:
            raise ConflictError("Deployment is already running in Jenkins.")
        if record.status == DeploymentStatus.success.value:
            raise ConflictError("Deployment has already succeeded. Create a new deployment to re-deploy.")
        if record.status == DeploymentStatus.queued.value and record.jenkins_queue_id and not retry:
            raise ConflictError("Deployment has already been queued in Jenkins.")
        if record.status == DeploymentStatus.failed.value and not retry:
            raise ConflictError("Deployment previously failed. Pass retry=true explicitly to re-trigger.")

        if not self._settings.is_jenkins_configured():
            msg = "Jenkins integration is not configured. Populate JENKINS_URL, JENKINS_JOB, JENKINS_USER, and JENKINS_API_TOKEN."
            record.status = DeploymentStatus.failed.value
            record.error_message = msg
            record.completed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(record)
            raise IntegrationUnavailableError(msg)

        if not self._settings.is_callback_configured():
            msg = "JENKINS_CALLBACK_TOKEN is not configured; refusing to trigger an unauthenticated callback pipeline."
            record.status = DeploymentStatus.failed.value
            record.error_message = msg
            record.completed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(record)
            raise IntegrationUnavailableError(msg)

        # Verify target adapters before dispatching to Jenkins
        for adapter in self._registry.adapters_for_deployment_target(record.target):
            ok, reason = adapter.validate_pre_deploy()
            if not ok:
                sanitized = sanitize_text(reason, self._settings.secret_values())
                record.status = DeploymentStatus.failed.value
                record.error_message = sanitized
                record.completed_at = datetime.now(timezone.utc)
                db.commit()
                db.refresh(record)
                raise IntegrationUnavailableError(sanitized or "Target pre-deployment check failed.")

        params = {
            "DEPLOYMENT_ID": record.id,
            "REPOSITORY_URL": record.repository_url,
            "BRANCH": record.branch,
            "DEPLOYMENT_MODE": record.deployment_mode,
            "DEPLOYMENT_TARGET": record.target,
            "IMAGE_TAG": record.image_tag,
        }

        try:
            trigger_res = self._jenkins.trigger_build(params)
        except JenkinsError as exc:
            sanitized = sanitize_text(str(exc), self._settings.secret_values())
            record.status = DeploymentStatus.failed.value
            record.error_message = sanitized
            record.completed_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(record)
            raise IntegrationUnavailableError(sanitized or "Failed to trigger Jenkins job.") from exc

        record.status = DeploymentStatus.queued.value
        record.jenkins_queue_id = trigger_res.queue_id
        record.jenkins_build_url = trigger_res.build_url
        record.error_message = None
        record.completed_at = None
        db.commit()
        db.refresh(record)
        return record, trigger_res.message

    def process_callback(
        self,
        db: Session,
        deployment_id: str,
        event: DeploymentCallbackEvent,
    ) -> Deployment:
        record = self.get_deployment(db, deployment_id)
        secrets = self._settings.secret_values()

        if event.jenkins_queue_id is not None:
            record.jenkins_queue_id = event.jenkins_queue_id
        if event.jenkins_build_number is not None:
            record.jenkins_build_number = event.jenkins_build_number
        if event.jenkins_build_url is not None:
            record.jenkins_build_url = event.jenkins_build_url
        if event.image_tag is not None:
            record.image_tag = validate_image_tag(event.image_tag)

        existing_result = _deserialize_target_result(record.target_result) or {}
        if event.target_result is not None:
            sanitized_result = _sanitize_nested(event.target_result, secrets)
            existing_result.update(sanitized_result)
            record.target_result = _serialize_target_result(existing_result)

        computed_status = event.status.value
        computed_error = sanitize_text(event.error_message, secrets)

        # Enforce Hybrid invariant: overall success ONLY when both aws_ec2 and virtualbox succeed.
        if record.target == "both" and computed_status in {
            DeploymentStatus.success.value,
            DeploymentStatus.partially_failed.value,
        }:
            ec2_res = existing_result.get("aws_ec2")
            vbox_res = existing_result.get("virtualbox")
            ec2_ok = isinstance(ec2_res, dict) and ec2_res.get("status") == "success"
            vbox_ok = isinstance(vbox_res, dict) and vbox_res.get("status") == "success"
            if ec2_ok and vbox_ok:
                computed_status = DeploymentStatus.success.value
            elif ec2_ok or vbox_ok:
                computed_status = DeploymentStatus.partially_failed.value
                if not computed_error:
                    computed_error = "Hybrid deployment succeeded on one target and failed on the other."
            else:
                computed_status = DeploymentStatus.failed.value
                if not computed_error:
                    computed_error = "Hybrid deployment did not pass health checks on both required targets."

        record.status = computed_status
        if computed_error is not None:
            record.error_message = computed_error
        elif computed_status == DeploymentStatus.success.value:
            record.error_message = None

        if event.log_excerpt is not None:
            record.log_excerpt = sanitize_text(event.log_excerpt, secrets, max_len=8000)

        if computed_status in _TERMINAL_STATUSES:
            record.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(record)
        return record
