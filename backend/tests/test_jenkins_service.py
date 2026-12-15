from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.services.jenkins_service import JenkinsError, JenkinsService


def test_jenkins_trigger_with_crumb_and_queue_location(test_settings: Settings):
    seen_requests: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, request.url.path, dict(request.headers)))
        if request.url.path == "/crumbIssuer/api/json":
            return httpx.Response(
                200,
                json={"crumbRequestField": "Jenkins-Crumb", "crumb": "abc-crumb-123"},
            )
        if request.url.path == "/job/bridgeops-deploy/buildWithParameters":
            assert request.headers.get("Jenkins-Crumb") == "abc-crumb-123"
            return httpx.Response(
                201,
                headers={"Location": "http://localhost:8080/queue/item/99/"},
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        service = JenkinsService(test_settings, http_client=client)
        result = service.trigger_build({"DEPLOYMENT_ID": "dep-1"})

    assert result.queue_id == "99"
    assert result.build_url == "http://localhost:8080/job/bridgeops-deploy/"
    assert len(seen_requests) == 2


def test_jenkins_trigger_handles_404_crumb_issuer_and_auth_error(test_settings: Settings):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/crumbIssuer/api/json":
            return httpx.Response(404)
        return httpx.Response(401, text="Invalid token")

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        service = JenkinsService(test_settings, http_client=client)
        with pytest.raises(JenkinsError, match="401"):
            service.trigger_build({"DEPLOYMENT_ID": "dep-2"})
