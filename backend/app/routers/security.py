from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies import get_security_service
from ..schemas import (
    SecurityAuditLogResponse,
    SecurityRuleApplyRequest,
    SecurityRuleApplyResponse,
    SecurityRuleCreate,
    SecurityRuleResponse,
    SecurityRuleUpdate,
)
from ..security_policy import PolicyViolationError
from ..services.security_service import (
    PublicConfirmationRequiredError,
    RuleNotFoundError,
    SecurityService,
)

router = APIRouter(prefix="/api/security", tags=["security-rules"])


@router.get("/rules", response_model=list[SecurityRuleResponse])
def list_security_rules(
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> list[SecurityRuleResponse]:
    return [service.to_response(rule) for rule in service.list_rules(db)]


@router.post("/rules", response_model=SecurityRuleResponse, status_code=status.HTTP_201_CREATED)
def create_security_rule(
    payload: SecurityRuleCreate,
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> SecurityRuleResponse:
    try:
        rule = service.create_rule(db, payload)
        return service.to_response(rule)
    except PolicyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/rules/{rule_id}", response_model=SecurityRuleResponse)
def update_security_rule(
    rule_id: str,
    payload: SecurityRuleUpdate,
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> SecurityRuleResponse:
    try:
        rule = service.update_rule(db, rule_id, payload)
        return service.to_response(rule)
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PolicyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_security_rule(
    rule_id: str,
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> Response:
    try:
        service.delete_rule(db, rule_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/rules/{rule_id}/apply", response_model=SecurityRuleApplyResponse)
def apply_security_rule(
    rule_id: str,
    payload: SecurityRuleApplyRequest = Body(default=SecurityRuleApplyRequest()),
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> SecurityRuleApplyResponse:
    try:
        return service.apply_rule(
            db,
            rule_id,
            confirm_public_exposure=payload.confirm_public_exposure,
        )
    except RuleNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PublicConfirmationRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PolicyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/audit", response_model=list[SecurityAuditLogResponse])
def list_security_audit_logs(
    db: Session = Depends(get_db),
    service: SecurityService = Depends(get_security_service),
) -> list[SecurityAuditLogResponse]:
    return [SecurityAuditLogResponse.model_validate(item) for item in service.list_audit_logs(db)]
