"""Security validators: URL validation, SSRF prevention, private IP blocking.

This is the single chokepoint all outbound requests to user-supplied URLs
must pass through.
"""
from __future__ import annotations

import ipaddress
import logging
import socket
from typing import Optional
from urllib.parse import urlparse

import dns.resolver

logger = logging.getLogger(__name__)

BLOCKED_HOSTNAMES = {
    "localhost",
    "metadata.google.internal",
    "instance-data",
    "169.254.169.254",
}

ALLOWED_SCHEMES = {"http", "https"}


class ValidationError(Exception):
    """Raised when a URL or domain fails validation."""


def _is_private_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def is_private_host(host: str) -> bool:
    """Check if a hostname resolves to a private/blocked address.

    Returns True if ANY resolved address is private (DNS rebinding style
    protection) or if resolution fails.
    """
    host = host.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES:
        return True
    if not host:
        return True
    try:
        ipaddress.ip_address(host)
        return _is_private_ip(host)
    except ValueError:
        pass
    try:
        addrinfos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    for addrinfo in addrinfos:
        addr = addrinfo[4][0]
        try:
            if _is_private_ip(addr):
                return True
        except ValueError:
            return True
    return False


def validate_public_url(url: str) -> str:
    """Validate a user-supplied URL for scraping/recon. Returns normalized URL."""
    if not url or len(url) > 2048:
        raise ValidationError("Invalid URL")
    if not url.lower().startswith(("http://", "https://")):
        raise ValidationError("Only http(s) URLs are supported")

    parsed = urlparse(url)
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise ValidationError("Only http(s) URLs are supported")
    if not parsed.hostname:
        raise ValidationError("URL has no hostname")

    host = parsed.hostname.lower()
    if host in BLOCKED_HOSTNAMES:
        raise ValidationError("Target is not allowed")
    if is_private_host(host):
        raise ValidationError("Private or internal addresses are not allowed")

    return url


def extract_domain(url: str) -> Optional[str]:
    parsed = urlparse(url)
    host = parsed.hostname
    return host.lower() if host else None


def validate_domain(domain: str) -> str:
    """Validate a bare domain name for recon/authorization purposes."""
    if not domain or len(domain) > 253:
        raise ValidationError("Invalid domain")
    domain = domain.lower().strip()
    if domain in BLOCKED_HOSTNAMES:
        raise ValidationError("Domain not allowed")
    try:
        ipaddress.ip_address(domain)
        raise ValidationError("Bare domains only; IP addresses not accepted")
    except ValueError:
        pass
    if not all(part and len(part) <= 63 for part in domain.split(".")) or "." not in domain:
        raise ValidationError("Invalid domain format")
    if is_private_host(domain):
        raise ValidationError("Private or internal domains are not allowed")
    return domain


def dns_lookup(domain: str, record_type: str = "A") -> list:
    """Perform a DNS query; empty list on failure."""
    try:
        answers = dns.resolver.resolve(domain, record_type)
        return [rdata.to_text().strip('"') for rdata in answers]
    except Exception:
        return []