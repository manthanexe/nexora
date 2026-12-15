from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..adapters.registry import TargetRegistry
from ..config import Settings
from ..models import SecurityRule, SecurityRuleAuditLog
from ..schemas import (
    SecurityRuleApplyResponse,
    SecurityRuleCreate,
    SecurityRuleResponse,
    SecurityRuleUpdate,
)
from ..security_policy import is_broad_public_cidr, sanitize_text, validate_security_rule


class RuleNotFoundError(LookupError):
    """Raised when a security rule ID does not exist."""


class PublicConfirmationRequiredError(RuntimeError):
    """Raised when applying a broad public CIDR rule without explicit operator confirmation."""


class SecurityService:
    """Manages saved firewall rules, policy validation, infrastructure application, and audit logs."""

    def __init__(self, settings: Settings, registry: TargetRegistry) -> None:
        self._settings = settings
        self._registry = registry

    def to_response(self, rule: SecurityRule) -> SecurityRuleResponse:
        return SecurityRuleResponse(
            id=rule.id,
            target=rule.target,
            name=rule.name,
            protocol=rule.protocol,
            port=rule.port,
            source_cidr=rule.source_cidr,
            description=rule.description,
            enabled=rule.enabled,
            apply_status=rule.apply_status,
            applied_protocol=rule.applied_protocol,
            applied_port=rule.applied_port,
            applied_source_cidr=rule.applied_source_cidr,
            last_applied_at=rule.last_applied_at,
            last_apply_message=rule.last_apply_message,
            is_broad_public=is_broad_public_cidr(rule.source_cidr),
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )

    def _record_audit(
        self,
        db: Session,
        *,
        rule_id: str,
        rule_name: str,
        target: str,
        action: str,
        status: str,
        details: str | None,
    ) -> None:
        log = SecurityRuleAuditLog(
            rule_id=rule_id,
            rule_name=rule_name,
            target=target,
            action=action,
            status=status,
            details=sanitize_text(details, self._settings.secret_values()),
        )
        db.add(log)

    def list_rules(self, db: Session) -> list[SecurityRule]:
        return list(db.scalars(select(SecurityRule).order_by(desc(SecurityRule.created_at))))

    def list_audit_logs(self, db: Session, limit: int = 50) -> list[SecurityRuleAuditLog]:
        return list(
            db.scalars(select(SecurityRuleAuditLog).order_by(desc(SecurityRuleAuditLog.created_at)).limit(limit))
        )

    def get_rule(self, db: Session, rule_id: str) -> SecurityRule:
        rule = db.get(SecurityRule, rule_id)
        if rule is None:
            raise RuleNotFoundError(f"Security rule '{rule_id}' was not found.")
        return rule

    def create_rule(self, db: Session, payload: SecurityRuleCreate) -> SecurityRule:
        normalized_cidr = validate_security_rule(
            payload.target.value,
            payload.protocol.value,
            payload.port,
            payload.source_cidr,
        )
        rule = SecurityRule(
            target=payload.target.value,
            name=payload.name,
            protocol=payload.protocol.value,
            port=payload.port,
            source_cidr=normalized_cidr,
            description=payload.description,
            enabled=payload.enabled,
            apply_status="not_applied",
        )
        db.add(rule)
        db.flush()
        self._record_audit(
            db,
            rule_id=rule.id,
            rule_name=rule.name,
            target=rule.target,
            action="create",
            status="saved",
            details=f"Saved {rule.protocol.upper()} {rule.port} from {rule.source_cidr} (not yet applied).",
        )
        db.commit()
        db.refresh(rule)
        return rule

    def update_rule(self, db: Session, rule_id: str, payload: SecurityRuleUpdate) -> SecurityRule:
        rule = self.get_rule(db, rule_id)

        new_target = payload.target.value if payload.target is not None else rule.target
        new_protocol = payload.protocol.value if payload.protocol is not None else rule.protocol
        new_port = payload.port if payload.port is not None else rule.port
        new_cidr = payload.source_cidr if payload.source_cidr is not None else rule.source_cidr
        new_name = payload.name.strip() if payload.name is not None else rule.name
        new_desc = payload.description if payload.description is not None else rule.description
        new_enabled = payload.enabled if payload.enabled is not None else rule.enabled

        normalized_cidr = validate_security_rule(new_target, new_protocol, new_port, new_cidr)

        rule.target = new_target
        rule.name = new_name
        rule.protocol = new_protocol
        rule.port = new_port
        rule.source_cidr = normalized_cidr
        rule.description = new_desc
        rule.enabled = new_enabled

        if rule.applied_port is not None:
            matches_applied = (
                rule.enabled
                and rule.applied_protocol == rule.protocol
                and rule.applied_port == rule.port
                and rule.applied_source_cidr == rule.source_cidr
            )
            rule.apply_status = "applied" if matches_applied else "drift_pending_apply"

        self._record_audit(
            db,
            rule_id=rule.id,
            rule_name=rule.name,
            target=rule.target,
            action="update",
            status="saved",
            details=f"Updated saved rule to {rule.protocol.upper()} {rule.port} from {rule.source_cidr} (enabled={rule.enabled}).",
        )
        db.commit()
        db.refresh(rule)
        return rule

    def delete_rule(self, db: Session, rule_id: str) -> None:
        rule = self.get_rule(db, rule_id)
        self._record_audit(
            db,
            rule_id=rule.id,
            rule_name=rule.name,
            target=rule.target,
            action="delete",
            status="saved",
            details="Deleted saved rule from BridgeOps database.",
        )
        db.delete(rule)
        db.commit()

    def apply_rule(
        self,
        db: Session,
        rule_id: str,
        *,
        confirm_public_exposure: bool = False,
    ) -> SecurityRuleApplyResponse:
        rule = self.get_rule(db, rule_id)
        validate_security_rule(rule.target, rule.protocol, rule.port, rule.source_cidr)

        if rule.enabled and is_broad_public_cidr(rule.source_cidr) and not confirm_public_exposure:
            raise PublicConfirmationRequiredError(
                f"Applying {rule.protocol.upper()} {rule.port} from broad public CIDR '{rule.source_cidr}' requires explicit confirmation."
            )

        adapter = self._registry.get(rule.target)
        now = datetime.now(timezone.utc)

        if not rule.enabled:
            if rule.applied_protocol and rule.applied_port and rule.applied_source_cidr:
                result = adapter.revoke_security_rule(
                    protocol=rule.applied_protocol,
                    port=rule.applied_port,
                    source_cidr=rule.applied_source_cidr,
                )
            else:
                result = adapter.revoke_security_rule(
                    protocol=rule.protocol,
                    port=rule.port,
                    source_cidr=rule.source_cidr,
                )
            action = "revoke"
        else:
            previous_tuple: tuple[str, int, str] | None = None
            if rule.applied_protocol and rule.applied_port and rule.applied_source_cidr:
                previous_tuple = (
                    rule.applied_protocol,
                    int(rule.applied_port),
                    rule.applied_source_cidr,
                )
            result = adapter.apply_security_rule(
                protocol=rule.protocol,
                port=rule.port,
                source_cidr=rule.source_cidr,
                description=rule.description or rule.name,
                previous_rule=previous_tuple,
            )
            action = "apply"

        sanitized_msg = sanitize_text(result.message, self._settings.secret_values()) or result.message
        rule.last_applied_at = now
        rule.last_apply_message = sanitized_msg

        if result.success:
            if rule.enabled:
                rule.apply_status = "applied"
                rule.applied_protocol = rule.protocol
                rule.applied_port = rule.port
                rule.applied_source_cidr = rule.source_cidr
            else:
                rule.apply_status = "revoked"
                rule.applied_protocol = None
                rule.applied_port = None
                rule.applied_source_cidr = None
            audit_status = "success"
        else:
            rule.apply_status = "failed"
            audit_status = "failed" if result.supported else "unsupported"

        self._record_audit(
            db,
            rule_id=rule.id,
            rule_name=rule.name,
            target=rule.target,
            action=action,
            status=audit_status,
            details=sanitized_msg,
        )
        db.commit()
        db.refresh(rule)

        return SecurityRuleApplyResponse(
            rule=self.to_response(rule),
            applied=result.success,
            supported=result.supported,
            message=sanitized_msg,
        )
