from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TargetHealth:
    target_id: str
    display_name: str
    mode: str
    configured: bool
    status: str  # connected | unavailable | unconfigured | stopped
    reachable: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RuleApplyResult:
    success: bool
    supported: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class BaseTargetAdapter(ABC):
    """Common interface for all BridgeOps deployment and firewall targets."""

    target_id: str
    display_name: str
    mode: str

    @abstractmethod
    def check_health(self) -> TargetHealth:
        """Inspect target configuration and live reachability without side effects."""

    @abstractmethod
    def validate_pre_deploy(self) -> tuple[bool, str]:
        """Verify target prerequisites before triggering Jenkins."""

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
            message=f"Firewall rules are not supported for target '{self.target_id}'.",
        )

    def revoke_security_rule(
        self,
        *,
        protocol: str,
        port: int,
        source_cidr: str,
    ) -> RuleApplyResult:
        return RuleApplyResult(
            success=False,
            supported=False,
            message=f"Firewall rule revocation is not supported for target '{self.target_id}'.",
        )
