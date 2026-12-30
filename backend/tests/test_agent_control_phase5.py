"""Phase 5: security review fixes for the agent-control surface."""
import pytest
from fastapi import HTTPException

from app.services.agent_control import _validate_smtp_host, validate_base_url


@pytest.mark.parametrize("url", [
    "https://10.0.0.5/v1",
    "https://192.168.1.10/v1",
    "https://172.16.0.9/v1",
    "https://[::1]/v1".replace("::1", "fe80::1"),
    "https://0.0.0.0/v1",
    "https://user:pass@api.groq.com/openai/v1",
    "http://api.groq.com/openai/v1",
    "ftp://api.groq.com/v1",
])
def test_base_url_ssrf_guards(url):
    with pytest.raises(HTTPException):
        validate_base_url(url)


@pytest.mark.parametrize("url", [
    "https://api.groq.com/openai/v1",
    "https://generativelanguage.googleapis.com/v1beta/openai",
    "http://localhost:11434/v1",
    "http://127.0.0.1:1234/v1",
])
def test_base_url_allowed(url):
    assert validate_base_url(url) == url


def test_smtp_host_and_port_guards():
    _validate_smtp_host("smtp.gmail.com", 587)
    _validate_smtp_host("", 587)
    for host, port in [("smtp.gmail.com", 22), ("169.254.169.254", 587),
                       ("bad host", 587), ("https://smtp.gmail.com", 587)]:
        with pytest.raises(HTTPException):
            _validate_smtp_host(host, port)
