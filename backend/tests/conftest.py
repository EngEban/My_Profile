import pytest

from app.services import agent_control


@pytest.fixture(autouse=True)
def _reset_agent_control_snapshot():
    """Each test uses its own DB; the process snapshot must not leak."""
    agent_control.invalidate_snapshot()
    yield
    agent_control.invalidate_snapshot()
