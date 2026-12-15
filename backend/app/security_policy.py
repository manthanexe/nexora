from __future__ import annotations

import hmac
import ipaddress
import re
from urllib.parse import urlparse

MODE_TO_TARGET: dict[str, str] = {
    "public": "aws_ec2",
    "private": "virtualbox",
    "hybrid": "both",
    "lambda": "aws_lambda",
}

ALLOWED_RULE_TARGETS = {"aws_ec2", "virtualbox"}
ALLOWED_PROTOCOLS = {"tcp", "udp"}

_PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{1,63}$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_IMAGE_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9._:/-]{1,127}$")
_GIT_SSH_RE = re.compile(r"^git@([A-Za-z0-9.-]+):([A-Za-z0-9._-]+/[A-Za-z0-9._/-]+?)(?:\.git)?$")
_SHELL_META_RE = re.compile(r"[;&|`$<>\\!\n\r\t]")

_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "127.0.0.1",
    "::1",
    "0.0.0.0",
    "169.254.169.254",
    "metadata.google.internal",
}


class PolicyViolationError(ValueError):
    """Raised when input violates BridgeOps validation or security policy."""


def validate_mode_target(mode: str, target: str) -> None:
    expected = MODE_TO_TARGET.get(mode)
    if expected is None:
        raise PolicyViolationError(f"Unsupported deployment_mode '{mode}'.")
    if target != expected:
        raise PolicyViolationError(
            f"Invalid target '{target}' for deployment_mode '{mode}'; expected '{expected}'."
        )


def validate_project_name(name: str) -> str:
    cleaned = name.strip()
    if not _PROJECT_NAME_RE.match(cleaned):
        raise PolicyViolationError(
            "project_name must be 2–64 characters starting with alphanumeric and containing only letters, digits, spaces, '.', '_', or '-'."
        )
    return cleaned


def validate_branch_name(branch: str) -> str:
    cleaned = branch.strip()
    if (
        not cleaned
        or ".." in cleaned
        or cleaned.endswith("/")
        or cleaned.endswith(".lock")
        or not _BRANCH_RE.match(cleaned)
    ):
        raise PolicyViolationError("Invalid Git branch name.")
    return cleaned


def validate_image_tag(tag: str) -> str:
    cleaned = tag.strip()
    if cleaned == "latest" or cleaned.endswith(":latest") or not _IMAGE_TAG_RE.match(cleaned):
        raise PolicyViolationError(
            "image_tag must be a deterministic lowercase tag and cannot be bare 'latest'."
        )
    return cleaned


def validate_repository_url(url: str, allowed_prefixes: list[str] | None = None) -> str:
    cleaned = url.strip()
    if not cleaned:
        raise PolicyViolationError("repository_url is required.")
    if any(ch.isspace() for ch in cleaned) or _SHELL_META_RE.search(cleaned):
        raise PolicyViolationError("repository_url contains invalid whitespace or shell characters.")

    lowered = cleaned.lower()
    if lowered.startswith(("file://", "ftp://", "javascript:", "data:", "/", "\\", "./", "../")):
        raise PolicyViolationError("Local paths and non-Git schemes are not allowed in repository_url.")

    host: str | None = None
    if lowered.startswith("https://"):
        parsed = urlparse(cleaned)
        if not parsed.hostname or not parsed.path or parsed.path == "/":
            raise PolicyViolationError("HTTPS repository_url must include a host and repository path.")
        if parsed.username or parsed.password:
            raise PolicyViolationError("Embedded credentials in repository_url are not allowed.")
        host = parsed.hostname.lower()
    elif lowered.startswith("http://"):
        raise PolicyViolationError("Insecure http:// repository URLs are disallowed; use https:// or git@...")
    else:
        match = _GIT_SSH_RE.match(cleaned)
        if not match:
            raise PolicyViolationError(
                "repository_url must be a valid https:// URL or git@host:owner/repo.git reference."
            )
        host = match.group(1).lower()

    if host in _BLOCKED_HOSTS:
        raise PolicyViolationError(f"Host '{host}' is blocked by repository URL policy.")

    try:
        ip_obj = ipaddress.ip_address(host)
        if (
            ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_unspecified
            or ip_obj.is_private
            or ip_obj.is_multicast
        ):
            raise PolicyViolationError("Private, loopback, or metadata IP addresses are blocked in repository_url.")
    except ValueError:
        pass

    if allowed_prefixes:
        if not any(cleaned.startswith(prefix) for prefix in allowed_prefixes):
            raise PolicyViolationError(
                "repository_url does not match any configured ALLOWED_REPO_PREFIXES entry."
            )

    return cleaned


def normalize_cidr(source_cidr: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    cleaned = source_cidr.strip()
    if "/" not in cleaned:
        raise PolicyViolationError("source_cidr must use explicit CIDR notation (for example 203.0.113.10/32).")
    try:
        return ipaddress.ip_network(cleaned, strict=False)
    except ValueError as exc:
        raise PolicyViolationError(f"Invalid source_cidr '{source_cidr}': {exc}") from exc


def validate_security_rule(target: str, protocol: str, port: int, source_cidr: str) -> str:
    if target not in ALLOWED_RULE_TARGETS:
        raise PolicyViolationError(f"Unsupported security rule target '{target}'.")

    proto = protocol.strip().lower()
    if proto not in ALLOWED_PROTOCOLS:
        raise PolicyViolationError("Protocol must be 'tcp' or 'udp'.")

    if not (1 <= int(port) <= 65535):
        raise PolicyViolationError("Port must be between 1 and 65535.")

    network = normalize_cidr(source_cidr)

    # Safe SSH policy: never allow TCP 22 from 0.0.0.0/0, ::/0, or broad public ranges.
    if proto == "tcp" and int(port) == 22:
        if network.prefixlen == 0:
            raise PolicyViolationError(
                "Safe SSH policy blocks public SSH access (0.0.0.0/0 or ::/0) on port 22. Specify a trusted /32 or private CIDR."
            )
        min_prefix = 24 if network.version == 4 else 64
        if network.is_global and network.prefixlen < min_prefix:
            raise PolicyViolationError(
                f"Safe SSH policy requires a specific trusted CIDR (/{min_prefix} or narrower) for public IPv{network.version} SSH rules."
            )

    return str(network)


def is_broad_public_cidr(source_cidr: str) -> bool:
    network = normalize_cidr(source_cidr)
    if network.prefixlen == 0:
        return True
    if network.is_global:
        host_prefix = 32 if network.version == 4 else 128
        return network.prefixlen < host_prefix
    return False


def validate_safe_url(url: str | None) -> str | None:
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise PolicyViolationError("URL must use http:// or https://.")
    return cleaned


def verify_callback_token(provided: str | None, expected: str | None) -> bool:
    if not provided or not expected:
        return False
    cleaned_expected = expected.strip()
    if cleaned_expected in {"", "replace_me", "replace_with_long_random_secret"}:
        return False
    return hmac.compare_digest(provided.strip(), cleaned_expected)


def sanitize_text(text: str | None, secrets: list[str] | None = None, max_len: int = 4000) -> str | None:
    if text is None:
        return None
    cleaned = str(text)
    for secret in secrets or []:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = re.sub(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b", "[REDACTED_AWS_KEY]", cleaned)
    cleaned = re.sub(r"(?i)(authorization:\s*(?:bearer|basic)\s+)[^\s]+", r"\1[REDACTED]", cleaned)
    cleaned = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
        "[REDACTED_PRIVATE_KEY]",
        cleaned,
    )
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned
