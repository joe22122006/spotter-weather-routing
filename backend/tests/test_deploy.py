"""Deployment config: the container must listen on 0.0.0.0:$PORT and the health check must pass."""
import re
from pathlib import Path

import requests
from rest_framework.test import APIClient

ROOT = Path(__file__).resolve().parents[2]


def test_dockerfile_binds_render_port_in_foreground():
    cmd = [l for l in (ROOT / "Dockerfile").read_text().splitlines() if l.startswith("CMD")]
    assert len(cmd) == 1
    assert "exec gunicorn config.wsgi" in cmd[0]
    assert "--bind 0.0.0.0:${PORT:-8000}" in cmd[0]
    assert "10000" not in cmd[0] and "--daemon" not in cmd[0]


def test_render_health_check_path_answers_200_without_network(monkeypatch):
    path = re.search(r"healthCheckPath:\s*(\S+)", (ROOT / "render.yaml").read_text()).group(1)

    def no_network(*a, **k):
        raise AssertionError("startup or health check must not call outside services")

    monkeypatch.setattr(requests.Session, "request", no_network)
    from config.wsgi import application  # noqa: F401  (loads the app like gunicorn does)
    res = APIClient().get(path)
    assert res.status_code == 200 and res.json() == {"status": "ok"}
