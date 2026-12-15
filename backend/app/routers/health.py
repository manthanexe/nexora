from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import get_db
from ..dependencies import get_jenkins_service
from ..schemas import ConfigResponse, HealthResponse
from ..services.jenkins_service import JenkinsService

router = APIRouter(prefix="/api", tags=["health-and-config"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database health check failed.",
        ) from exc

    return HealthResponse(
        status="ok",
        api="ok",
        database=db_status,
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/config", response_model=ConfigResponse)
def get_public_config(
    settings: Settings = Depends(get_settings),
    jenkins_service: JenkinsService = Depends(get_jenkins_service),
) -> ConfigResponse:
    payload = settings.safe_public_config()
    payload["jenkins"]["health"] = jenkins_service.check_health()
    return ConfigResponse(**payload)
