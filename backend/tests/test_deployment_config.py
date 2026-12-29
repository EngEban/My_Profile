"""Deployment configuration regression tests (Task 1: Docker and nginx).

These tests intentionally read the checked-in deployment files. They do not
require Docker, so CI catches configuration drift even where no daemon exists.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def env_example_keys() -> set[str]:
    keys = set()
    for line in read(".env.example").splitlines():
        match = re.match(r"^([A-Z][A-Z0-9_]*)=", line)
        if match:
            keys.add(match.group(1))
    return keys


def compose_service_block(service: str) -> str:
    compose = read("docker-compose.yml")
    match = re.search(
        rf"^  {re.escape(service)}:\n(.*?)(?=^  [a-z][a-z0-9_-]*:|^volumes:|\Z)",
        compose,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match, f"service {service!r} missing from docker-compose.yml"
    return match.group(1)


def compose_environment_keys(service: str) -> set[str]:
    block = compose_service_block(service)
    environment = re.search(
        r"^    environment:\n(.*?)(?=^    [a-z][a-z0-9_-]*:|\Z)",
        block,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert environment, f"service {service!r} has no environment block"
    return set(re.findall(r"^      ([A-Z][A-Z0-9_]*):", environment.group(1), re.MULTILINE))


def test_every_documented_backend_variable_is_passed_by_compose():
    documented = env_example_keys()
    # POSTGRES_PASSWORD belongs to the database service; DATABASE_URL is
    # constructed by Compose from that same password for the backend.
    backend_keys = compose_environment_keys("backend")
    assert documented - {"POSTGRES_PASSWORD"} <= backend_keys
    assert "POSTGRES_PASSWORD" in compose_environment_keys("db")
    assert {
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        "SMTP_USE_TLS",
        "NOTIFY_EMAIL_TO",
        "AGENT_ENABLED",
        "AGENT_LLM_ENABLED",
        "AGENT_LLM_API_KEY",
        "CONTACT_RETENTION_DAYS",
        "ACTIVITY_RETENTION_DAYS",
        "AGENT_RETENTION_DAYS",
        "TRUSTED_PROXY_IPS",
    } <= documented
    assert {
        "SMTP_HOST",
        "NOTIFY_EMAIL_TO",
        "AGENT_LLM_ENABLED",
        "CONTACT_RETENTION_DAYS",
        "ACTIVITY_RETENTION_DAYS",
        "TRUSTED_PROXY_IPS",
    } <= backend_keys


def test_compose_uses_fixed_subnet_and_trusts_only_frontend_container():
    compose = read("docker-compose.yml")
    backend = compose_service_block("backend")
    frontend = compose_service_block("frontend")

    assert "subnet: 172.31.254.0/24" in compose
    assert "ipv4_address: 172.31.254.10" in frontend
    assert "ipv4_address: 172.31.254.20" in backend
    assert "TRUSTED_PROXY_IPS: ${TRUSTED_PROXY_IPS:-172.31.254.10}" in backend
    assert "127.0.0.1,::1" not in backend


def test_nginx_allows_microphone_and_preserves_security_headers_in_uploads():
    nginx = read("frontend/deploy-nginx.conf")
    headers_path = ROOT / "frontend/nginx-security-headers.conf"
    assert headers_path.exists(), "shared nginx security-header snippet is missing"
    headers = headers_path.read_text(encoding="utf-8")

    assert 'Permissions-Policy "camera=(), microphone=(self), geolocation=()"' in headers
    assert "microphone=()" not in nginx + headers
    assert nginx.count("include /etc/nginx/snippets/security-headers.conf;") >= 2
    uploads = re.search(r"location \^~ /uploads/ \{(.*?)\n  \}", nginx, re.DOTALL)
    assert uploads and "include /etc/nginx/snippets/security-headers.conf;" in uploads.group(1)
    assert "COPY nginx-security-headers.conf /etc/nginx/snippets/security-headers.conf" in read(
        "frontend/Dockerfile"
    )


def test_feed_is_proxied_by_nginx_and_vite():
    nginx = read("frontend/deploy-nginx.conf")
    vite = read("frontend/vite.config.ts")

    assert "location = /feed.xml" in nginx
    assert "proxy_pass http://backend:8000/feed.xml;" in nginx
    assert vite.count("'/feed.xml':") == 2


def test_robots_allows_public_api_but_not_admin_or_auth():
    main = read("backend/app/main.py")
    assert "Allow: /api/v1/public/" in main
    assert "Disallow: /api/v1/admin/" in main
    assert "Disallow: /api/v1/auth/" in main
    assert "Disallow: /api/" in main


def test_frontend_build_receives_public_site_url_and_postdeploy_prerender_exists():
    dockerfile = read("frontend/Dockerfile")
    compose = read("docker-compose.yml")
    script_path = ROOT / "scripts/prerender-postdeploy.sh"

    assert "ARG PUBLIC_SITE_URL" in dockerfile
    assert "ENV PUBLIC_SITE_URL=$PUBLIC_SITE_URL" in dockerfile
    assert "PUBLIC_SITE_URL: ${PUBLIC_SITE_URL:?" in compose
    assert script_path.exists(), "post-deploy detail prerender script is missing"
    script = script_path.read_text(encoding="utf-8")
    assert "PRERENDER_API_URL" in script
    assert "docker compose cp" in script
    assert "nginx -s reload" in script


def test_frontend_nginx_keeps_only_capabilities_it_needs():
    # cap_drop ALL alone makes nginx:1.27-alpine exit at startup: its master
    # chowns cache dirs to the nginx user, then setgid/setuids the workers.
    frontend = compose_service_block("frontend")
    assert "cap_drop:\n      - ALL" in frontend
    for capability in ("CHOWN", "SETGID", "SETUID"):
        assert f"      - {capability}" in frontend


def test_nginx_redirects_are_relative():
    # The container listens on 80 but Compose publishes another port (8080),
    # so absolute redirects would drop the published port and be refused.
    assert "absolute_redirect off;" in read("frontend/deploy-nginx.conf")
