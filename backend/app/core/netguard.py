"""SSRF guard for owner-configured outbound hosts (LLM providers, SMTP).

A dashboard-entered hostname must not let the server connect to
private/loopback/link-local/reserved addresses. Literal IPs are
checked directly; hostnames are resolved and *every* A/AAAA answer
must be public.

Fail-closed: a DNS error or an empty answer rejects the destination.
Returning "safe" on resolution failure would let the HTTP/SMTP client
resolve the name a second time during connect, which is exactly the
DNS-rebinding window this guard exists to close.

Callers that connect must use ``resolve_validated_ips`` and connect
to one of the returned addresses (pinning), keeping the original
hostname for the HTTP Host header and TLS SNI/certificate checks, so
no second, unvalidated resolution happens. Redirects are refused by
the provider client, so a redirect target is never contacted at all.
Internal relays are possible only through the explicit operator
opt-ins in settings (``allow_internal`` / ``allow_loopback``), which
are never enabled by default.
"""
import ipaddress
import socket


class BlockedHostError(ValueError):
    """Raised when an outbound host resolves to a non-public address."""


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        address.is_private or address.is_loopback or address.is_link_local
        or address.is_reserved or address.is_multicast
        or address.is_unspecified or not address.is_global
    )


def resolve_host_ips(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})


def resolve_validated_ips(host: str, *, allow_internal: bool = False,
                          allow_loopback: bool = False) -> list[str]:
    """Resolve ``host`` and return addresses that are safe to connect to.

    Raises BlockedHostError on empty host, metadata endpoints, DNS
    failure, empty DNS answers, or any resolved address violating the
    public-address policy. The caller must connect to a returned IP
    (not re-resolve the hostname) to close the TOCTOU gap.
    """
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        raise BlockedHostError("host is empty")
    if host in {"169.254.169.254", "metadata.google.internal"}:
        raise BlockedHostError("host is not allowed")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if allow_internal or (allow_loopback and literal.is_loopback):
            return [host]
        if not _is_public(literal):
            raise BlockedHostError("host is not a public address")
        return [host]
    if host == "localhost":
        if allow_internal or allow_loopback:
            return ["127.0.0.1"]
        raise BlockedHostError("host is not a public address")
    try:
        ips = resolve_host_ips(host)
    except OSError as exc:
        # Fail closed: never let the client re-resolve unchecked.
        raise BlockedHostError("host could not be resolved") from exc
    if not ips:
        raise BlockedHostError("host could not be resolved")
    if allow_internal:
        return ips
    for ip in ips:
        address = ipaddress.ip_address(ip)
        if allow_loopback and address.is_loopback:
            continue
        if not _is_public(address):
            raise BlockedHostError("host resolves to a non-public address")
    return ips


def assert_public_host(host: str, *, allow_internal: bool = False,
                       allow_loopback: bool = False) -> None:
    """Raise BlockedHostError unless host is (resolves to) public IPs.

    Validation only; connecting callers should prefer
    ``resolve_validated_ips`` + IP pinning.
    """
    resolve_validated_ips(host, allow_internal=allow_internal,
                          allow_loopback=allow_loopback)
