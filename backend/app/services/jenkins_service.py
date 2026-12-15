from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from ..config import Settings
from ..security_policy import sanitize_text

_QUEUE_ID_RE = re.compile(r"/queue/item/(\d+)/?")


class JenkinsError(RuntimeError):
    """Raised when Jenkins cannot be reached, authenticated, or triggered."""


@dataclass(slots=True)
class JenkinsTriggerResult:
    queue_id: str | None
    build_url: str | None
    message: str


class JenkinsService:
    """Client for triggering parameterised BridgeOps Jenkins Pipeline builds."""

    def __init__(self, settings: Settings, http_client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._http_client = http_client

    def _build_client(self) -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        client = httpx.Client(
            timeout=httpx.Timeout(self._settings.http_timeout_seconds),
            follow_redirects=False,
        )
        return client, True

    def _auth(self) -> tuple[str, str]:
        return (self._settings.jenkins_user.strip(), self._settings.jenkins_api_token.strip())

    def _base_url(self) -> str:
        return self._settings.jenkins_url.rstrip("/")

    def _fetch_crumb_headers(self, client: httpx.Client) -> dict[str, str]:
        crumb_url = f"{self._base_url()}/crumbIssuer/api/json"
        resp = client.get(crumb_url, auth=self._auth())
        if resp.status_code == 404:
            # Jenkins CSRF protection disabled or crumb issuer not present
            return {}
        if resp.status_code in (401, 403):
            raise JenkinsError(
                f"Jenkins authentication failed while requesting CSRF crumb (HTTP {resp.status_code}). Check JENKINS_USER and JENKINS_API_TOKEN."
            )
        if resp.status_code >= 400:
            raise JenkinsError(f"Jenkins crumb request failed with HTTP {resp.status_code}.")
        data = resp.json()
        field = data.get("crumbRequestField")
        crumb = data.get("crumb")
        if field and crumb:
            return {str(field): str(crumb)}
        return {}

    def check_health(self) -> dict[str, Any]:
        if not self._settings.is_jenkins_configured():
            return {
                "configured": False,
                "reachable": False,
                "status": "unconfigured",
                "message": "Set JENKINS_URL, JENKINS_JOB, JENKINS_USER, and JENKINS_API_TOKEN.",
            }

        client, should_close = self._build_client()
        try:
            job_name = quote(self._settings.jenkins_job.strip(), safe="")
            url = f"{self._base_url()}/job/{job_name}/api/json"
            resp = client.get(url, auth=self._auth())
            if resp.status_code in (401, 403):
                return {
                    "configured": True,
                    "reachable": False,
                    "status": "unavailable",
                    "message": f"Jenkins authentication rejected (HTTP {resp.status_code}). Verify JENKINS_USER/JENKINS_API_TOKEN.",
                }
            if resp.status_code == 404:
                return {
                    "configured": True,
                    "reachable": False,
                    "status": "unavailable",
                    "message": f"Jenkins job '{self._settings.jenkins_job}' was not found at {self._base_url()}.",
                }
            if resp.status_code >= 400:
                return {
                    "configured": True,
                    "reachable": False,
                    "status": "unavailable",
                    "message": f"Jenkins returned HTTP {resp.status_code}.",
                }
            payload = resp.json()
            return {
                "configured": True,
                "reachable": True,
                "status": "connected",
                "message": f"Connected to Jenkins job '{self._settings.jenkins_job}'.",
                "job_url": payload.get("url"),
            }
        except httpx.RequestError as exc:
            return {
                "configured": True,
                "reachable": False,
                "status": "unavailable",
                "message": sanitize_text(
                    f"Cannot reach Jenkins at {self._base_url()}: {exc}",
                    self._settings.secret_values(),
                )
                or "Cannot reach Jenkins.",
            }
        finally:
            if should_close:
                client.close()

    def trigger_build(self, parameters: dict[str, str]) -> JenkinsTriggerResult:
        if not self._settings.is_jenkins_configured():
            raise JenkinsError(
                "Jenkins is not configured. Populate JENKINS_URL, JENKINS_JOB, JENKINS_USER, and JENKINS_API_TOKEN."
            )

        client, should_close = self._build_client()
        try:
            headers = self._fetch_crumb_headers(client)
            job_name = quote(self._settings.jenkins_job.strip(), safe="")
            trigger_url = f"{self._base_url()}/job/{job_name}/buildWithParameters"

            resp = client.post(
                trigger_url,
                auth=self._auth(),
                headers=headers,
                data=parameters,
            )
            if resp.status_code in (401, 403):
                raise JenkinsError(
                    f"Jenkins rejected build trigger (HTTP {resp.status_code}). Check user permissions and API token."
                )
            if resp.status_code == 404:
                raise JenkinsError(
                    f"Jenkins job '{self._settings.jenkins_job}' not found at {self._base_url()}."
                )
            if resp.status_code not in (200, 201, 202, 302):
                raise JenkinsError(
                    f"Jenkins buildWithParameters returned unexpected HTTP {resp.status_code}."
                )

            location = resp.headers.get("Location") or resp.headers.get("location") or ""
            match = _QUEUE_ID_RE.search(location)
            queue_id = match.group(1) if match else None
            job_url = f"{self._base_url()}/job/{job_name}/"

            return JenkinsTriggerResult(
                queue_id=queue_id,
                build_url=job_url,
                message=f"Triggered Jenkins job '{self._settings.jenkins_job}'.",
            )
        except httpx.TimeoutException as exc:
            raise JenkinsError(f"Jenkins request timed out: {exc}") from exc
        except httpx.RequestError as exc:
            msg = sanitize_text(f"Jenkins connection error: {exc}", self._settings.secret_values())
            raise JenkinsError(msg or "Jenkins connection error.") from exc
        finally:
            if should_close:
                client.close()
