"""Tests for the database ACID guarantees and the hardened session cookie."""
import sqlite3

import pytest

from app import create_app
from config import Config
from database import models
from database.database import BUSY_TIMEOUT_MS, get_db, transaction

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


def _session_set_cookie(response):
    prefix = Config.SESSION_COOKIE_NAME + "="
    return next(c for c in response.headers.getlist("Set-Cookie") if c.startswith(prefix))


# --------------------------------------------------------------- transactions
def test_transaction_commits_on_success(tmp_path):
    db = sqlite3.connect(tmp_path / "plain.db")
    db.execute("CREATE TABLE t (v INTEGER)")
    with transaction(db):
        db.execute("INSERT INTO t VALUES (1)")
    assert db.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1


def test_transaction_rolls_back_every_row_on_error(tmp_path):
    db = sqlite3.connect(tmp_path / "plain.db")
    db.execute("CREATE TABLE t (v INTEGER)")
    with pytest.raises(RuntimeError):
        with transaction(db):
            db.execute("INSERT INTO t VALUES (1)")
            db.execute("INSERT INTO t VALUES (2)")
            raise RuntimeError("simulated failure")
    assert db.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0
    # The connection is reusable after the rollback.
    with transaction(db):
        db.execute("INSERT INTO t VALUES (3)")
    assert db.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1


def test_nested_transaction_joins_the_outer_one(tmp_path):
    db = sqlite3.connect(tmp_path / "plain.db")
    db.execute("CREATE TABLE t (v INTEGER)")
    with pytest.raises(RuntimeError):
        with transaction(db):
            db.execute("INSERT INTO t VALUES (1)")
            with transaction(db):
                db.execute("INSERT INTO t VALUES (2)")
            raise RuntimeError("simulated failure")
    assert db.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0


def test_connection_applies_acid_pragmas(app):
    with app.app_context():
        db = get_db()
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == BUSY_TIMEOUT_MS


def test_failed_ballot_write_leaves_no_partial_ballot(app):
    with app.app_context():
        db = get_db()
        ballots_before = models.count_ballots(db)
        votes_before = models.count_votes(db)
        with pytest.raises(sqlite3.IntegrityError):
            with transaction(db, immediate=True):
                db.execute(
                    "INSERT INTO ballots (voter_key, submitted_at) VALUES ('partial','now')"
                )
                # No such candidate: the vote insert fails with a foreign-key error.
                db.execute(
                    "INSERT INTO votes (ballot_id, position, candidate_id) "
                    "VALUES (999999, 'Mayor', 999999)"
                )
        assert models.count_ballots(db) == ballots_before
        assert models.count_votes(db) == votes_before


def test_duplicate_ballot_is_rejected_without_extra_votes(app):
    with app.app_context():
        db = get_db()
        candidate = db.execute("SELECT id, position FROM candidates LIMIT 1").fetchone()
        models.cast_ballot(db, "voter-key", {candidate["position"]: candidate["id"]})
        votes_before = models.count_votes(db)

        with pytest.raises(sqlite3.IntegrityError):
            models.cast_ballot(db, "voter-key", {candidate["position"]: candidate["id"]})

        assert models.count_ballots(db) == 1
        assert models.count_votes(db) == votes_before


# ------------------------------------------------------------- cookie policy
def test_login_sets_a_hardened_cookie_with_an_idle_expiry(app):
    client = _client(app)
    response = client.post(
        "/login",
        data={"student_number": "2026-00123", "password": "demo123", "csrf_token": TOKEN},
    )
    assert response.status_code == 302
    cookie = _session_set_cookie(response)
    lowered = cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "path=/" in lowered
    # A permanent session is what allows the idle timeout to expire server-issued data.
    assert "expires=" in lowered or "max-age=" in lowered


def test_logout_clears_the_authenticated_session(app):
    client = _client(app)
    client.post(
        "/login",
        data={"student_number": "2026-00123", "password": "demo123", "csrf_token": TOKEN},
    )
    # Login rotates the session (and therefore the CSRF token), so fetch the
    # current token before the logout POST.
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN
    response = client.post("/logout", data={"csrf_token": TOKEN})
    assert response.status_code == 302
    with client.session_transaction() as s:
        assert "role" not in s
        assert "voter_key" not in s
        assert "student_id" not in s
    assert client.get("/dashboard").status_code == 302
    assert client.get("/admin").status_code == 302


def test_default_secret_key_is_refused_when_demo_mode_is_off(tmp_path):
    with pytest.raises(RuntimeError):
        create_app({
            "TESTING": True,
            "DATABASE_PATH": str(tmp_path / "t.db"),
            "UPLOAD_FOLDER": str(tmp_path),
            "DEMO_AUTH_MODE": False,
            "SECRET_KEY": Config.DEFAULT_SECRET_KEY,
        })
