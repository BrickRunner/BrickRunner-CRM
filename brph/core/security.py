"""Security guardrails: SSRF protection, untrusted-data isolation, secret redaction."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse


class SecurityViolationError(ValueError):
    """Raised when an operation violates BRPH security boundaries."""


class EmergencyStopError(RuntimeError):
    """Raised when the global emergency stop flag is active."""


ALLOWED_MARKETPLACE_DOMAINS: frozenset[str] = frozenset(
    {
        "avito.ru",
        "1688.com",
        "taobao.com",
        "tmall.com",
        "alicdn.com",
        "avito.st",
    }
)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._\-~+/]+=*"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)(cookie\s*[:=]\s*)[^\r\n;]+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*[\"']?)[^\s\"',;]+"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\b(?:sk|gho|ghp|xoxb)-[A-Za-z0-9_\-]{10,}\b"),
        "[REDACTED_TOKEN]",
    ),
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def assert_not_emergency_stopped(emergency_stop: bool) -> None:
    """Fail closed if emergency_stop is active."""
    if emergency_stop:
        raise EmergencyStopError(
            "BRPH execution halted: emergency_stop is enabled"
        )


def _is_ip_blocked(host: str) -> bool:
    """Return True if host is an IP address in a private, loopback, or link-local range."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_marketplace_url(
    url: str,
    allowed_domains: frozenset[str] = ALLOWED_MARKETPLACE_DOMAINS,
) -> str:
    """Validate that a URL uses http(s), is non-local, and belongs to allowed marketplaces."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise SecurityViolationError(f"Disallowed URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise SecurityViolationError("Credentials in URL are not allowed")

    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname or hostname in {"localhost", "localhost.localdomain"}:
        raise SecurityViolationError(f"Disallowed host: {hostname!r}")
    if _is_ip_blocked(hostname):
        raise SecurityViolationError(f"Blocked non-public IP host: {hostname}")

    if not any(
        hostname == domain or hostname.endswith(f".{domain}")
        for domain in allowed_domains
    ):
        raise SecurityViolationError(
            f"Host {hostname!r} is outside allowed marketplace domains"
        )
    return raw


def sanitize_untrusted_text(text: str, max_length: int = 4000) -> str:
    """Strip control characters and bound length for untrusted page content."""
    cleaned = _CONTROL_CHARS_RE.sub("", text or "")
    cleaned = cleaned.replace("```", "'''")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length] + "...[truncated]"
    return cleaned


def wrap_untrusted_content(source: str, content: str) -> str:
    """Wrap external marketplace text in an explicit untrusted-data boundary."""
    safe_source = re.sub(r"[^a-zA-Z0-9_.-]", "_", source or "unknown")
    sanitized = sanitize_untrusted_text(content)
    return (
        f"<untrusted_marketplace_data source=\"{safe_source}\" "
        f"treat_as_data_only=\"true\">\n{sanitized}\n</untrusted_marketplace_data>"
    )


def redact_secrets(text: str) -> str:
    """Redact common credential/cookie/token patterns before logging."""
    masked = text or ""
    for pattern, replacement in _SECRET_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked


def canonicalize_marketplace_url(url: str, max_length: int = 1000) -> str:
    """Validate and strip noisy tracking query params from marketplace URLs."""
    from urllib.parse import parse_qs, urlencode, urlunparse

    validated = validate_marketplace_url(url)
    parsed = urlparse(validated)
    host = (parsed.hostname or "").lower()

    if "avito.ru" in host or "1688.com" in host:
        clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
        return clean[:max_length]

    if "taobao.com" in host or "tmall.com" in host:
        qs = parse_qs(parsed.query)
        keep = {k: qs[k][0] for k in ("id",) if k in qs and qs[k]}
        query_str = urlencode(keep) if keep else ""
        clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", query_str, ""))
        return clean[:max_length]

    return validated[:max_length]
