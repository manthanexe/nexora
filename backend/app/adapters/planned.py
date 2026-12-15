from __future__ import annotations

from .base import BaseTargetAdapter, TargetHealth


class UnconfiguredAdapter(BaseTargetAdapter):
    """Honest placeholder adapter for extensible providers and hypervisors not yet provisioned."""

    def __init__(self, target_id: str, display_name: str, mode: str, category: str) -> None:
        self.target_id = target_id
        self.display_name = display_name
        self.mode = mode
        self.category = category

    def check_health(self) -> TargetHealth:
        return TargetHealth(
            target_id=self.target_id,
            display_name=self.display_name,
            mode=self.mode,
            configured=False,
            status="not_configured",
            reachable=False,
            message=(
                f"{self.display_name} adapter slot is defined behind BaseTargetAdapter, "
                f"but no {self.category} credentials or infrastructure are configured in this prototype."
            ),
            details={"implemented": False, "category": self.category},
        )

    def validate_pre_deploy(self) -> tuple[bool, str]:
        return False, f"{self.display_name} is not configured; live deployment is disabled."
