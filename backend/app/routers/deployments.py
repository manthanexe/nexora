from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import get_db
from ..dependencies import get_deployment_service
from ..schemas import (
    DeploymentCallbackEvent,
    DeploymentCreate,
    DeploymentListResponse,
    DeploymentResponse,
    DeploymentTriggerResponse,
)
from ..security_policy import PolicyViolationError, verify_callback_token
from ..services.deployment_service import (
    ConflictError,
    DeploymentNotFoundError,
    DeploymentService,
    IntegrationUnavailableError,
)

MAX_CALLBACK_BODY_BYTES = 65536

router = APIRouter(tags=["deployments"])


@router.get("/api/deployments", response_model=DeploymentListResponse)
def list_deployments(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: DeploymentService = Depends(get_deployment_service),
) -> DeploymentListResponse:
    rows, total = service.list_deployments(db, limit=limit, offset=offset)
    return DeploymentListResponse(
        items=[service.to_response(row) for row in rows],
        total=total,
    )


@router.post("/api/deployments", response_model=DeploymentResponse, status_code=status.HTTP_201_CREATED)
def create_deployment(
    payload: DeploymentCreate,
    db: Session = Depends(get_db),
    service: DeploymentService = Depends(get_deployment_service),
) -> DeploymentResponse:
    try:
        record = service.create_deployment(db, payload)
        return service.to_response(record)
    except PolicyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/api/deployments/{deployment_id}", response_model=DeploymentResponse)
def get_deployment(
    deployment_id: str,
    db: Session = Depends(get_db),
    service: DeploymentService = Depends(get_deployment_service),
) -> DeploymentResponse:
    try:
        record = service.get_deployment(db, deployment_id)
        return service.to_response(record)
    except DeploymentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/api/deployments/{deployment_id}/trigger", response_model=DeploymentTriggerResponse)
def trigger_deployment(
    deployment_id: str,
    body: dict | None = Body(default=None),
    db: Session = Depends(get_db),
    service: DeploymentService = Depends(get_deployment_service),
) -> DeploymentTriggerResponse:
    retry = bool(body.get("retry", False)) if isinstance(body, dict) else False
    try:
        record, message = service.trigger_deployment(db, deployment_id, retry=retry)
        return DeploymentTriggerResponse(
            deployment=service.to_response(record),
            message=message,
        )
    except DeploymentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except IntegrationUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post("/api/internal/deployments/{deployment_id}/events", response_model=DeploymentResponse)
async def receive_jenkins_callback(
    deployment_id: str,
    request: Request,
    event: DeploymentCallbackEvent,
    x_nexora_callback_token: str | None = Header(default=None, alias="X-Nexora-Callback-Token"),
    x_bridgeops_callback_token: str | None = Header(default=None, alias="X-BridgeOps-Callback-Token"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    service: DeploymentService = Depends(get_deployment_service),
) -> DeploymentResponse:
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_CALLBACK_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Callback payload exceeds maximum allowed size.",
        )

    raw_body = await request.body()
    if len(raw_body) > MAX_CALLBACK_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Callback payload exceeds maximum allowed size.",
        )

    provided_token = x_nexora_callback_token or x_bridgeops_callback_token
    if not verify_callback_token(provided_token, settings.jenkins_callback_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing callback authentication token.",
        )

    try:
        record = service.process_callback(db, deployment_id, event)
        return service.to_response(record)
    except DeploymentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PolicyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
