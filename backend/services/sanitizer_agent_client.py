import os
from typing import Any
from urllib.parse import urlparse

import httpx


class SanitizerAgentError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


AGENT_TIMEOUT = httpx.Timeout(
    connect=10.0,
    read=72 * 60 * 60,
    write=30.0,
    pool=10.0,
)


def _agent_configuration() -> tuple[str, str, str | bool]:
    base_url = os.getenv("ASVRF_SANITIZER_AGENT_URL", "").rstrip("/")
    token = os.getenv("ASVRF_SANITIZER_AGENT_TOKEN", "")
    ca_file = os.getenv("ASVRF_SANITIZER_AGENT_CA_FILE", "").strip()
    if not base_url or len(token) < 32:
        raise SanitizerAgentError(
            "SANITIZER_AGENT_NOT_CONFIGURED",
            "Physical mode requires a configured, authenticated host sanitizer agent.",
        )
    parsed_url = urlparse(base_url)
    if (
        parsed_url.scheme.casefold() != "https"
        or not parsed_url.hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
        or parsed_url.path not in ("", "/")
    ):
        raise SanitizerAgentError(
            "SANITIZER_AGENT_TLS_REQUIRED",
            "The host sanitizer agent must use an HTTPS origin without embedded credentials or URL parameters.",
        )
    if ca_file and not os.path.isfile(ca_file):
        raise SanitizerAgentError(
            "SANITIZER_AGENT_CA_UNAVAILABLE",
            "The configured host agent CA certificate is not available in the backend container.",
        )
    return base_url, token, ca_file if ca_file else True


def _request(path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    base_url, token, verify = _agent_configuration()
    try:
        with httpx.Client(timeout=AGENT_TIMEOUT, verify=verify) as client:
            response = client.request(
                "POST" if payload is not None else "GET",
                f"{base_url}{path}",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
    except httpx.TimeoutException as error:
        raise SanitizerAgentError(
            "SANITIZER_AGENT_TIMEOUT",
            "The host sanitizer agent timed out. Treat the target as potentially partially sanitized and inspect it before reuse.",
        ) from error
    except httpx.HTTPStatusError as error:
        raise SanitizerAgentError(
            "SANITIZER_AGENT_REQUEST_FAILED",
            f"The host sanitizer agent returned HTTP {error.response.status_code}.",
        ) from error
    except (httpx.HTTPError, OSError, ValueError) as error:
        raise SanitizerAgentError(
            "SANITIZER_AGENT_UNAVAILABLE",
            "The authenticated HTTPS connection to the host sanitizer agent failed.",
        ) from error
    if not isinstance(result, dict):
        raise SanitizerAgentError(
            "SANITIZER_AGENT_RESPONSE_INVALID",
            "The host sanitizer agent returned an invalid response.",
        )
    return result


def scan_host_devices() -> dict[str, Any]:
    return _request("/v1/scan")


def erase_host_device(payload: dict[str, Any]) -> dict[str, Any]:
    return _request("/v1/erase", payload)


def is_agent_configured() -> bool:
    try:
        _agent_configuration()
    except SanitizerAgentError:
        return False
    return True
