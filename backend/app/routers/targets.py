from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..adapters.registry import TargetRegistry
from ..dependencies import get_target_registry
from ..schemas import TargetHealthResponse

router = APIRouter(prefix="/api", tags=["targets"])


@router.get("/targets", response_model=list[TargetHealthResponse])
def list_targets(registry: TargetRegistry = Depends(get_target_registry)) -> list[TargetHealthResponse]:
    results: list[TargetHealthResponse] = []
    for adapter in registry.all_adapters():
        health = adapter.check_health()
        results.append(
            TargetHealthResponse(
                target_id=health.target_id,
                display_name=health.display_name,
                mode=health.mode,
                configured=health.configured,
                status=health.status,
                reachable=health.reachable,
                details=health.details,
                message=health.message,
            )
        )
    return results


@router.get("/catalog")
def get_adapter_catalog(registry: TargetRegistry = Depends(get_target_registry)) -> dict[str, Any]:
    return registry.catalog_summary()
