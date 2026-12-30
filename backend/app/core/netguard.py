"""SSRF guard for owner-configured outbound hosts (LLM providers, SMTP).

A dashboard-entered hostname must not let the server connect to
private/loopback/link-local/reserved addresses. Literal IPs are
checked directly; hostnames are resolved and *every* A/AAAA answer
must be public. Resolution happens again immediately before each
connection (callers invoke ``assert_public_host`` at connect time),
which narrows DNS-rebinding to the residual TOCTOU window between
this check and the socket connect inside urllib/smtplib; redirects
are refused by the provider client so the checked host is the host
actually contacted. Internal relays are possible only through the
explicit operator opt-ins in settings.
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


def assert_public_host(host: str, *, allow_internal: bool = False,
                       allow_loopback: bool = False) -> None:
    """Raise BlockedHostError unless host is (resolves to) public IPs."""
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        raise BlockedHostError("host is empty")
    if host in {"169.254.169.254", "metadata.google.internal"}:
        raise BlockedHostError("host is not allowed")
    if allow_internal:
        return
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if allow_loopback and literal.is_loopback:
            return
        if not _is_public(literal):
            raise BlockedHostError("host is not a public address")
        return
    if host == "localhost":
        if allow_loopback:
            return
        raise BlockedHostError("host is not a public address")
    try:
        ips = resolve_host_ips(host)
    except OSError:
        # Unresolvable: the real connection fails on its own; blocking
        # here would only mask the provider/SMTP error. Private answers
        # below are the rebinding case and are blocked.
        return
    if not ips:
        return
    for ip in ips:
        address = ipaddress.ip_address(ip)
        if allow_loopback and address.is_loopback:
            continue
        if not _is_public(address):
            raise BlockedHostError("host resolves to a non-public address")
