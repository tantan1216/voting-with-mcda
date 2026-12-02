"""Tests for the "remember me" option on the login form."""
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import pytest

from app import create_app
from config import Config

TOKEN = "test-token"


@pytest.fixture()
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE_PATH": str(tmp_path / "t.db"),
                       "UPLOAD_FOLDER": str(tmp_path)})


def _client(app):
    client = app.test_client()
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN
    return client


def _session_cookie(response):
    prefix = Config.SESSION_COOKIE_NAME + "="
    return next(c for c in response.headers.getlist("Set-Cookie") if c.startswith(prefix))


def _expiry(cookie):
    match = re.search(r"[Ee]xpires=([^;]+)", cookie)
    assert match, cookie
    return parsedate_to_datetime(match.group(1))


def _login(client, remember=False):
    data = {"student_number": "2026-00123", "password": "demo123", "csrf_token": TOKEN}
    if remember:
        data["remember"] = "1"
    return client.post("/login", data=data)


def test_remember_me_checkbox_is_on_the_login_page(app):
    page = _client(app).get("/login")
    assert page.status_code == 200
    assert b'name="remember"' in page.data
    assert b"Remember me" in page.data


def test_login_without_remember_keeps_the_idle_timeout(app):
    client = _client(app)
    response = _login(client)
    assert response.status_code == 302
    minutes = (_expiry(_session_cookie(response)) - datetime.now(timezone.utc)).total_seconds() / 60
    assert 25 <= minutes <= 31, minutes
    with client.session_transaction() as s:
        assert "remember_days" not in s


def test_remember_me_extends_the_session_cookie(app):
    client = _client(app)
    response = _login(client, remember=True)
    assert response.status_code == 302
    days = (_expiry(_session_cookie(response)) - datetime.now(timezone.utc)).days
    assert 29 <= days <= 31, days
    with client.session_transaction() as s:
        assert s["remember_days"] == Config.REMEMBER_ME_DAYS


def test_remember_me_can_be_disabled_with_zero_days(tmp_path):
    app = create_app({"TESTING": True, "DATABASE_PATH": str(tmp_path / "t.db"),
                      "UPLOAD_FOLDER": str(tmp_path), "REMEMBER_ME_DAYS": 0})
    client = _client(app)
    response = _login(client, remember=True)
    minutes = (_expiry(_session_cookie(response)) - datetime.now(timezone.utc)).total_seconds() / 60
    assert minutes <= 31
    with client.session_transaction() as s:
        assert "remember_days" not in s


def test_logout_clears_the_remember_me_session(app):
    client = _client(app)
    _login(client, remember=True)
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN
    client.post("/logout", data={"csrf_token": TOKEN})
    with client.session_transaction() as s:
        assert "remember_days" not in s
        assert "role" not in s
