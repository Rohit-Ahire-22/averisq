"""URL validation and SSRF protection for outbound monitor checks.

A monitor URL is user-controlled.  This module turns it into a ``SafeTarget``
that contains a validated public IP address, so the HTTP client can connect to
that exact address instead of resolving the hostname again.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Callable, Sequence

import httpx

from app.core.config import settings


DEFAULT_PORTS = {
    "http": 80,
    "https": 443,
}

BLOCKED_HOSTNAMES = {
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "instance-data.ec2.internal",
}

BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in (
        "169.254.169.254/32",
        "169.254.169.253/32",
        "169.254.170.2/32",
        "100.100.100.200/32",
        "168.63.129.16/32",
        "fd00:ec2::254/128",
    )
)

HOSTNAME_PATTERN = re.compile(r"^[a-z0-9.-]+$")


class URLSafetyError(ValueError):
    """Raised when a monitor URL is unsafe or cannot be validated."""


Resolver = Callable[[str, int], Sequence[str]]


@dataclass(frozen=True)
class SafeTarget:
    """A validated URL and the exact IP address the client must connect to."""

    scheme: str
    hostname: str
    port: int
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address
    host_header: str
    sni_hostname: str
    pinned_url: httpx.URL


def _normalize_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Convert a resolver value into an ``ipaddress`` object."""
    try:
        return ipaddress.ip_address(value.strip().split("%", 1)[0])
    except ValueError as exc:
        raise URLSafetyError("DNS returned an invalid address") from exc


def _is_ip_literal(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def is_public_ip(
    value: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    """Return True only for addresses that are safe to contact on the internet."""
    if isinstance(value, ipaddress.IPv6Address) and value.ipv4_mapped is not None:
        value = value.ipv4_mapped

    if (
        value.is_private
        or value.is_loopback
        or value.is_link_local
        or value.is_multicast
        or value.is_reserved
        or value.is_unspecified
    ):
        return False

    if not value.is_global:
        return False

    return not any(value in network for network in BLOCKED_NETWORKS)


_DNS_EXECUTOR = ThreadPoolExecutor(
    max_workers=8,
    thread_name_prefix="averisq-dns",
)


def _resolve_host_addresses_sync(hostname: str, port: int) -> list[str]:
    try:
        results = socket.getaddrinfo(
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise URLSafetyError("Hostname could not be resolved") from exc

    addresses: list[str] = []

    for _family, _type, _proto, _canonname, sockaddr in results:
        address = sockaddr[0]

        if address not in addresses:
            addresses.append(address)

    return addresses


def resolve_host_addresses(hostname: str, port: int) -> list[str]:
    """Resolve a hostname with a hard timeout so a check cannot hang in DNS."""
    future = _DNS_EXECUTOR.submit(_resolve_host_addresses_sync, hostname, port)
    try:
        return future.result(timeout=settings.monitor_dns_timeout_seconds)
    except FutureTimeoutError as exc:
        future.cancel()
        raise URLSafetyError("DNS resolution timed out") from exc


def _parse_url(url: str) -> httpx.URL:
    try:
        return httpx.URL(url)
    except (httpx.InvalidURL, ValueError) as exc:
        raise URLSafetyError("Invalid URL") from exc


def _host_header(hostname: str) -> str:
    if _is_ip_literal(hostname) and ":" in hostname:
        return f"[{hostname}]"
    return hostname


def _enforce_private_target_policy() -> None:
    """Fail closed unless the centralized policy still blocks private targets."""
    if settings.monitor_private_target_policy != "block":
        raise URLSafetyError("Private-target protection is not enabled")


def validate_and_pin_url(
    url: str,
    resolver: Resolver = resolve_host_addresses,
) -> SafeTarget:
    """Validate a monitor URL and pin it to one checked public IP address.

    The centralized private-target policy must be ``block``.  All DNS answers
    are checked.  If any answer is private, loopback, link-local, multicast,
    reserved, unspecified, or a known metadata address, the URL is rejected.
    The returned ``pinned_url`` contains the selected IP literal, so the HTTP
    client cannot resolve the hostname a second time.
    """
    _enforce_private_target_policy()

    parsed = _parse_url(url)
    scheme = parsed.scheme.lower()

    if scheme not in DEFAULT_PORTS:
        raise URLSafetyError("URL scheme must be http or https")

    if not parsed.raw_host:
        raise URLSafetyError("URL must include a hostname")

    if parsed.username or parsed.password:
        raise URLSafetyError("URL must not contain embedded credentials")

    hostname = parsed.raw_host.decode("ascii").rstrip(".").lower()
    default_port = DEFAULT_PORTS[scheme]
    port = parsed.port or default_port

    if parsed.port is not None and parsed.port != default_port:
        raise URLSafetyError("URL port is not allowed")

    if hostname in BLOCKED_HOSTNAMES:
        raise URLSafetyError("URL hostname is not allowed")

    if _is_ip_literal(hostname):
        raw_addresses = [hostname]
    else:
        if len(hostname) > 253 or not HOSTNAME_PATTERN.fullmatch(hostname):
            raise URLSafetyError("Invalid hostname")

        try:
            raw_addresses = list(resolver(hostname, port))
        except URLSafetyError:
            raise
        except OSError as exc:
            raise URLSafetyError("Hostname could not be resolved") from exc

        if not raw_addresses:
            raise URLSafetyError("Hostname did not resolve")

    validated_addresses: list[
        ipaddress.IPv4Address | ipaddress.IPv6Address
    ] = []

    for raw_address in raw_addresses:
        address = _normalize_ip(raw_address)

        if not is_public_ip(address):
            raise URLSafetyError(
                "URL resolves to a non-public or blocked address"
            )

        validated_addresses.append(address)

    selected_ip = next(
        (address for address in validated_addresses if address.version == 4),
        validated_addresses[0],
    )

    return SafeTarget(
        scheme=scheme,
        hostname=hostname,
        port=port,
        ip=selected_ip,
        host_header=_host_header(hostname),
        sni_hostname=hostname,
        pinned_url=parsed.copy_with(host=selected_ip.compressed),
    )
