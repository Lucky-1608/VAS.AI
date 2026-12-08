"""SSRF-safe URL and path validation primitives."""

from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

from vas_core.errors import PolicyBlockedError

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "0.0.0.0",
    "::1",
}


def _is_unsafe_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_safe_url(
    url: str,
    *,
    allowed_hosts: set[str] | None = None,
    resolve_dns: bool = True,
    allow_http: bool = False,
) -> str:
    """Validate that a URL is safe against SSRF and credential smuggling."""
    parsed = urlparse(url.strip())
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise PolicyBlockedError(f"Disallowed URL scheme: {parsed.scheme or 'missing'}")

    if parsed.username or parsed.password:
        raise PolicyBlockedError("Embedded URL credentials are forbidden")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise PolicyBlockedError("URL hostname is required")

    if host in BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise PolicyBlockedError(f"Blocked internal hostname: {host}")

    if allowed_hosts is not None:
        normalized_allow = {h.lower() for h in allowed_hosts}
        if host not in normalized_allow:
            raise PolicyBlockedError(f"Destination host '{host}' is not in allowlist")

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        if _is_unsafe_ip(host):
            raise PolicyBlockedError(f"Blocked non-public IP address: {host}")
        return url.strip()
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise PolicyBlockedError(f"Unable to resolve destination host: {host}") from exc
        if not infos:
            raise PolicyBlockedError(f"No DNS records for host: {host}")
        for info in infos:
            ip_addr = info[4][0]
            if _is_unsafe_ip(ip_addr):
                raise PolicyBlockedError(f"Host '{host}' resolves to non-public IP '{ip_addr}'")

    return url.strip()


def validate_safe_path(base_dir: Path, relative_path: str) -> Path:
    """Resolve a path strictly inside base_dir, preventing traversal or symlink escape."""
    if "\x00" in relative_path:
        raise PolicyBlockedError("Null byte in path is forbidden")
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / relative_path).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise PolicyBlockedError("Path escapes allowed workspace root") from exc
    return candidate
