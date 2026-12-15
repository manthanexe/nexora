from __future__ import annotations

from fastapi import Depends

from .adapters.registry import TargetRegistry
from .config import Settings, get_settings
from .services.deployment_service import DeploymentService
from .services.jenkins_service import JenkinsService
from .services.security_service import SecurityService


def get_target_registry(settings: Settings = Depends(get_settings)) -> TargetRegistry:
    return TargetRegistry(settings)


def get_jenkins_service(settings: Settings = Depends(get_settings)) -> JenkinsService:
    return JenkinsService(settings)


def get_deployment_service(
    settings: Settings = Depends(get_settings),
    registry: TargetRegistry = Depends(get_target_registry),
    jenkins_service: JenkinsService = Depends(get_jenkins_service),
) -> DeploymentService:
    return DeploymentService(settings, registry, jenkins_service)


def get_security_service(
    settings: Settings = Depends(get_settings),
    registry: TargetRegistry = Depends(get_target_registry),
) -> SecurityService:
    return SecurityService(settings, registry)
