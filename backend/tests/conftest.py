import pytest

from app.services import agent_control


@pytest.fixture(autouse=True)
def _reset_agent_control_snapshot():
    """Each test uses its own DB; the process snapshot must not leak."""
    agent_control.invalidate_snapshot()
    yield
    agent_control.invalidate_snapshot()


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """Outbound-host SSRF guard resolves DNS; keep tests offline and
    deterministic by resolving every hostname to a public address.
    SSRF-specific tests override this with private answers."""
    from app.core import netguard
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda host: ["93.184.216.34"])
