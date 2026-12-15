from __future__ import annotations

from typing import Any

from ..config import Settings
from .aws_ec2 import EC2Target
from .aws_lambda import LambdaTarget
from .base import BaseTargetAdapter
from .planned import UnconfiguredAdapter
from .virtualbox import VirtualBoxTarget


class TargetRegistry:
    """Registry mapping logical target identifiers to concrete infrastructure adapters."""

    def __init__(
        self,
        settings: Settings,
        ec2_target: EC2Target | None = None,
        virtualbox_target: VirtualBoxTarget | None = None,
        lambda_target: LambdaTarget | None = None,
    ) -> None:
        self._adapters: dict[str, BaseTargetAdapter] = {
            "aws_ec2": ec2_target or EC2Target(settings),
            "virtualbox": virtualbox_target or VirtualBoxTarget(settings),
            "aws_lambda": lambda_target or LambdaTarget(settings),
        }
        self._planned_providers: list[UnconfiguredAdapter] = [
            UnconfiguredAdapter("azure", "Microsoft Azure", "public", "cloud provider"),
            UnconfiguredAdapter("gcp", "Google Cloud (GCP)", "public", "cloud provider"),
            UnconfiguredAdapter("oracle", "Oracle Cloud (OCI)", "public", "cloud provider"),
        ]
        self._planned_hypervisors: list[UnconfiguredAdapter] = [
            UnconfiguredAdapter("vmware", "VMware Workstation / ESXi", "private", "hypervisor"),
            UnconfiguredAdapter("kvm", "Linux KVM / libvirt", "private", "hypervisor"),
            UnconfiguredAdapter("hyperv", "Microsoft Hyper-V", "private", "hypervisor"),
        ]

    def get(self, target_id: str) -> BaseTargetAdapter:
        adapter = self._adapters.get(target_id)
        if adapter is None:
            raise KeyError(f"Unknown target '{target_id}'.")
        return adapter

    def all_adapters(self) -> list[BaseTargetAdapter]:
        return [
            self._adapters["aws_ec2"],
            self._adapters["virtualbox"],
            self._adapters["aws_lambda"],
        ]

    def adapters_for_deployment_target(self, target_id: str) -> list[BaseTargetAdapter]:
        if target_id == "both":
            return [self._adapters["aws_ec2"], self._adapters["virtualbox"]]
        return [self.get(target_id)]

    def planned_adapters(self) -> list[UnconfiguredAdapter]:
        return [*self._planned_providers, *self._planned_hypervisors]

    def catalog_summary(self) -> dict[str, Any]:
        ec2_health = self._adapters["aws_ec2"].check_health()
        lambda_health = self._adapters["aws_lambda"].check_health()
        vbox_health = self._adapters["virtualbox"].check_health()

        aws_connected = ec2_health.reachable or lambda_health.reachable
        aws_configured = ec2_health.configured or lambda_health.configured
        aws_status = (
            "connected"
            if aws_connected
            else ("unavailable" if aws_configured else "unconfigured")
        )

        providers: list[dict[str, Any]] = [
            {
                "id": "aws",
                "name": "Amazon Web Services (AWS)",
                "implemented": True,
                "configured": aws_configured,
                "reachable": aws_connected,
                "status": aws_status,
                "message": (
                    "Connected to AWS compute targets (EC2 and Lambda)."
                    if aws_connected
                    else "AWS adapter implemented; configure EC2 or Lambda settings in .env."
                ),
                "services": [
                    {
                        "target_id": ec2_health.target_id,
                        "name": "AWS EC2 (Docker over SSH)",
                        "mode": "public",
                        "configured": ec2_health.configured,
                        "reachable": ec2_health.reachable,
                        "status": ec2_health.status,
                        "message": ec2_health.message,
                    },
                    {
                        "target_id": lambda_health.target_id,
                        "name": "AWS Lambda (Serverless ZIP)",
                        "mode": "lambda",
                        "configured": lambda_health.configured,
                        "reachable": lambda_health.reachable,
                        "status": lambda_health.status,
                        "message": lambda_health.message,
                    },
                ],
            }
        ]
        for adapter in self._planned_providers:
            health = adapter.check_health()
            providers.append(
                {
                    "id": adapter.target_id,
                    "name": adapter.display_name,
                    "implemented": False,
                    "configured": False,
                    "reachable": False,
                    "status": health.status,
                    "message": health.message,
                    "services": [],
                }
            )

        hypervisors: list[dict[str, Any]] = [
            {
                "id": vbox_health.target_id,
                "name": "Oracle VirtualBox (Ubuntu VM)",
                "implemented": True,
                "configured": vbox_health.configured,
                "reachable": vbox_health.reachable,
                "status": vbox_health.status,
                "message": vbox_health.message,
            }
        ]
        for adapter in self._planned_hypervisors:
            health = adapter.check_health()
            hypervisors.append(
                {
                    "id": adapter.target_id,
                    "name": adapter.display_name,
                    "implemented": False,
                    "configured": False,
                    "reachable": False,
                    "status": health.status,
                    "message": health.message,
                }
            )

        return {
            "providers": providers,
            "hypervisors": hypervisors,
        }
