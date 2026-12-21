"""Temporary single-user login + "use my own API key". Offline: no AI call is ever made."""

import time

import pytest
from fastapi.testclient import TestClient
from policy_report import auth, config, llm
from policy_report.api import app
from policy_report.jobs import TERMINAL, manager

KEY = "sk-ant-test-0000000000000000000000"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "auth.db")
    monkeypatch.setattr("policy_report.api.UPLOADS", tmp_path / "uploads")
    return TestClient(app)


@pytest.fixture
def login_on(monkeypatch):
    monkeypatch.setenv("APP_USER", "team")
    monkeypatch.setenv("APP_PASSWORD", "s3cret-pass")


def _login(client):
    r = client.post("/api/login", json={"username": "team", "password": "s3cret-pass"})
    assert r.status_code == 200, r.text


def test_no_login_when_not_configured(client):
    assert client.get("/api/session").json() == {"auth_required": False, "logged_in": True}
    assert client.get("/api/samples").status_code == 200


def test_login_guards_the_api_but_not_the_health_check(client, login_on):
    assert client.get("/api/samples").status_code == 401
    assert client.get("/api/status").status_code == 200  # the host's health check
    assert client.get("/api/session").json() == {"auth_required": True, "logged_in": False}
    bad = client.post("/api/login", json={"username": "team", "password": "wrong"})
    assert bad.status_code == 401
    assert client.get("/api/samples").status_code == 401
    _login(client)
    assert client.get("/api/samples").status_code == 200
    assert client.get("/api/session").json()["logged_in"] is True


def test_forged_or_expired_session_is_rejected(login_on):
    good = auth.new_token()
    assert auth.valid(good)
    exp, sig = good.split(".")
    assert not auth.valid(f"{int(exp) + 9999}.{sig}")  # extended expiry, old signature
    assert not auth.valid("garbage")
    assert not auth.valid(auth.new_token(now=time.time() - auth.SESSION_S - 5))


def test_changing_the_password_logs_everyone_out(monkeypatch, login_on):
    token = auth.new_token()
    monkeypatch.setenv("APP_PASSWORD", "a-new-one")
    assert not auth.valid(token)


def test_logout_refused_while_a_run_is_in_progress(client, login_on, monkeypatch):
    _login(client)
    monkeypatch.setattr(manager, "active", lambda: 1)
    r = client.post("/api/logout")
    assert r.status_code == 409
    assert client.get("/api/samples").status_code == 200  # still logged in
    monkeypatch.setattr(manager, "active", lambda: 0)
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/samples").status_code == 401


def test_own_key_switches_to_the_api_even_on_the_public_demo(client, login_on, monkeypatch):
    monkeypatch.delenv("POLICY_REPORT_OFFLINE")
    monkeypatch.setenv("POLICY_REPORT_PUBLIC", "1")
    assert client.get("/api/status").json()["backend"] == "none"
    s = client.get("/api/status", headers={"X-Anthropic-Key": KEY}).json()
    assert s["backend"] == "api" and s["own_key"] is True
    assert KEY not in str(s)  # never echoed back
    # Offline switch still wins: no AI call
    off = client.get("/api/status?offline=true", headers={"X-Anthropic-Key": KEY}).json()
    assert off["backend"] == "none"


def test_public_demo_without_login_ignores_a_pasted_key(client, monkeypatch):
    monkeypatch.delenv("POLICY_REPORT_OFFLINE")
    monkeypatch.setenv("POLICY_REPORT_PUBLIC", "1")
    s = client.get("/api/status", headers={"X-Anthropic-Key": KEY}).json()
    assert s["backend"] == "none" and s["own_key"] is False


def test_malformed_key_is_refused(client):
    r = client.get("/api/status", headers={"X-Anthropic-Key": "hello"})
    assert r.status_code == 400
    assert "hello" not in r.text


def test_own_key_reaches_the_background_job_and_only_that_job(client, tmp_path, monkeypatch):
    """The key must follow the job into its worker thread, and not leak into later requests."""
    monkeypatch.delenv("POLICY_REPORT_OFFLINE")
    monkeypatch.setenv("POLICY_REPORT_BACKEND", "api")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(config, "SAVED_DIR", tmp_path / "saved")  # forces a cache miss
    seen = []

    def fake_api(step, output_model, system, content, stream, step_name):
        seen.append(config.user_key())
        raise llm.ModelOutputError("stub: no real call in tests")

    monkeypatch.setattr(llm, "_call_api", fake_api)
    r = client.post(
        "/api/jobs",
        data={"sample": "synthetic_renters.pdf", "engine": "ai"},
        headers={"X-Anthropic-Key": KEY},
    )
    assert r.status_code == 200, r.text
    end = time.time() + 20
    while client.get(f"/api/jobs/{r.json()['job_id']}").json()["status"] not in TERMINAL:
        assert time.time() < end
        time.sleep(0.05)
    assert seen == [KEY]
    assert config.USER_API_KEY.get() is None
    assert client.get("/api/status").json()["own_key"] is False
