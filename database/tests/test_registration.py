"""Registration, institutional email validation, OTP and login-gating tests."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from services import rate_limit

TOKEN = "test-token"

VALID = {
    "full_name": "Juan Dela Cruz",
    "student_id": "20231234",
    "email": "juan.delacruz@plmun.edu.ph",
    "password": "SecurePass123",
    "confirm_password": "SecurePass123",
}


@pytest.fixture()
def app(tmp_path):
    rate_limit.reset()
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(tmp_path / "registration.db"),
        "UPLOAD_FOLDER": str(tmp_path),
    })


@pytest.fixture()
def client(app):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    return c


def _db(app):
    con = sqlite3.connect(app.config["DATABASE_PATH"])
    con.row_factory = sqlite3.Row
    return con


def _restore_token(client):
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN


def _payload(**overrides):
    data = dict(VALID)
    data["csrf_token"] = TOKEN
    data.update(overrides)
    return data


def _register(client, **overrides):
    return client.post("/register", data=_payload(**overrides), follow_redirects=True)


def _student_row(app):
    con = _db(app)
    row = con.execute("SELECT * FROM users WHERE role = 'student'").fetchone()
    con.close()
    return dict(row) if row else None


def _outbox(app):
    return app.extensions.get("mail_outbox", [])


def _code(app):
    return _outbox(app)[-1]["code"]


def _login(client, password="SecurePass123", student_id="20231234"):
    return client.post("/login", data={
        "student_number": student_id,
        "password": password,
        "csrf_token": TOKEN,
    }, follow_redirects=True)


# ------------------------------------------------------------------ pages
def test_login_page_offers_registration(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert b"Register" in r.data
    assert b"@plmun.edu.ph" in r.data


def test_registration_page_has_required_fields(client):
    r = client.get("/register")
    assert r.status_code == 200
    for field in (b'name="full_name"', b'name="student_id"', b'name="email"',
                  b'name="password"', b'name="confirm_password"'):
        assert field in r.data
    assert b"@plmun.edu.ph" in r.data


@pytest.mark.parametrize("email", [
    "juan@gmail.com",
    "juan@yahoo.com",
    "juan@outlook.com",
    "juan@plmun.edu.ph.evil.example",
    "juan@sub.plmun.edu.ph",
    "not-an-email",
    "",
])
def test_non_institutional_or_malformed_email_is_rejected(client, app, email):
    r = _register(client, email=email)
    assert b"plmun.edu.ph" in r.data
    assert _student_row(app) is None


def test_institutional_email_is_normalized_and_stored(client, app):
    r = _register(client, email="  Juan.DelaCruz@PLMUN.EDU.PH ")
    assert b"Verify your email" in r.data
    row = _student_row(app)
    assert row["email"] == "juan.delacruz@plmun.edu.ph"
    assert row["email_verified"] == 0
    assert row["student_id"] == "20231234"
    assert row["full_name"] == "Juan Dela Cruz"
    assert row["created_at"]
    assert row["otp_hash"] and row["otp_hash"] != _code(app)


def test_password_mismatch_is_rejected(client, app):
    r = _register(client, confirm_password="DifferentPass123")
    assert b"passwords do not match" in r.data.lower()
    assert _student_row(app) is None


def test_student_id_must_be_exactly_eight_digits(client, app):
    for bad_id in ("2315133", "231513389", "2315-338", "2315133a", "2315 338"):
        r = _register(client, student_id=bad_id)
        assert b"exactly 8 digits" in r.data
        assert _student_row(app) is None


def test_duplicate_student_id_is_rejected_case_insensitively(client, app):
    _register(client)
    r = _register(client, student_id="20231234".lower(),
                  email="another.student@plmun.edu.ph")
    assert b"Student ID Number is already registered" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0] == 1
    con.close()


def test_duplicate_email_is_rejected_case_insensitively(client, app):
    _register(client)
    r = _register(client, student_id="20240056",
                  email="JUAN.DELACRUZ@PLMUN.EDU.PH")
    assert b"email address is already registered" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0] == 1
    con.close()


def test_database_enforces_unique_student_id_and_email(app, client):
    _register(client)
    con = _db(app)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO users (student_id, email, password_hash, role) VALUES (?,?,?,'student')",
            ("20231234", "other@plmun.edu.ph", generate_password_hash("x")),
        )
    con.rollback()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO users (student_id, email, password_hash, role) VALUES (?,?,?,'student')",
            ("20240999", "juan.delacruz@plmun.edu.ph", generate_password_hash("x")),
        )
    con.close()


# --------------------------------------------------------------- OTP flow
def test_otp_is_emailed_but_never_returned_or_stored_in_plaintext(client, app):
    page = _register(client)
    code = _code(app)
    assert code.isdigit() and len(code) == 6
    assert code.encode() not in page.data

    verify_page = client.get("/verify-email")
    assert code.encode() not in verify_page.data
    assert b"data-cooldown" in verify_page.data

    con = _db(app)
    dump = " ".join(
        str(row) for table in ("users", "ballots")
        for row in con.execute(f"SELECT * FROM {table}")
    )
    con.close()
    assert code not in dump
    assert VALID["password"] not in dump
    assert _student_row(app)["otp_hash"].startswith(("scrypt:", "pbkdf2:"))


def test_unverified_account_cannot_log_in_or_reach_dashboard(client, app):
    _register(client)
    _restore_token(client)
    r = _login(client)
    assert b"not verified" in r.data
    assert b"Verify your email" in r.data
    # Still not authenticated.
    assert client.get("/dashboard").status_code == 302
    assert client.get("/vote").status_code == 302


def test_wrong_otp_increments_attempts_and_does_not_verify(client, app):
    _register(client)
    code = _code(app)
    wrong = "000000" if code != "000000" else "111111"
    r = client.post("/verify-email", data={"otp": wrong, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"Incorrect verification code" in r.data
    row = _student_row(app)
    assert row["otp_attempts"] == 1
    assert row["email_verified"] == 0


def test_correct_otp_activates_account_and_allows_login(client, app):
    _register(client)
    code = _code(app)
    r = client.post("/verify-email", data={"otp": code, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"email is verified" in r.data
    assert b"active" in r.data

    row = _student_row(app)
    assert row["email_verified"] == 1
    assert row["otp_hash"] is None
    assert row["otp_expires_at"] is None
    assert row["otp_attempts"] == 0

    _restore_token(client)
    r = _login(client)
    assert r.status_code == 200
    assert b"Cast my vote" in r.data
    assert client.get("/dashboard").status_code == 200


@pytest.mark.parametrize("full_name, greeting", [
    ("Christian Peralta", b"Hello, Christian!"),
    ("Juan Dela Cruz", b"Hello, Juan!"),
    ("Maria Santos", b"Hello, Maria!"),
    ("juan dela cruz", b"Hello, Juan!"),
])
def test_dashboard_greets_the_logged_in_student_by_first_name(client, app, full_name, greeting):
    _register(client, full_name=full_name)
    client.post("/verify-email", data={"otp": _code(app), "csrf_token": TOKEN},
                follow_redirects=True)
    _restore_token(client)
    _login(client)

    page = client.get("/dashboard")
    assert page.status_code == 200
    assert greeting in page.data

    with client.session_transaction() as s:
        assert s["full_name"] == full_name
        assert s["student_id"] == "20231234"


def test_logout_clears_the_student_session(client, app):
    _register(client)
    client.post("/verify-email", data={"otp": _code(app), "csrf_token": TOKEN},
                follow_redirects=True)
    _restore_token(client)
    _login(client)

    _restore_token(client)
    r = client.post("/logout", data={"csrf_token": TOKEN}, follow_redirects=True)
    assert b"logged out" in r.data.lower()
    with client.session_transaction() as s:
        assert "full_name" not in s
        assert "student_id" not in s
        assert "voter_key" not in s
        assert "role" not in s
    assert client.get("/dashboard").status_code == 302


def test_login_with_wrong_password_for_registered_account_is_rejected(client, app):
    _register(client)
    client.post("/verify-email", data={"otp": _code(app), "csrf_token": TOKEN},
                follow_redirects=True)
    _restore_token(client)
    r = _login(client, password="WrongPassword123")
    assert b"Login failed" in r.data
    assert client.get("/dashboard").status_code == 302


def test_expired_otp_is_rejected(client, app):
    _register(client)
    code = _code(app)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="seconds")
    con = _db(app)
    con.execute("UPDATE users SET otp_expires_at = ? WHERE role='student'", (past,))
    con.commit()
    con.close()

    r = client.post("/verify-email", data={"otp": code, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"expired" in r.data.lower()
    assert _student_row(app)["email_verified"] == 0


def test_otp_is_locked_after_maximum_wrong_attempts(client, app):
    _register(client)
    code = _code(app)
    wrongs = ["000000", "111111", "222222", "333333", "444444", "555555"]
    wrongs = [w for w in wrongs if w != code][:5]
    for wrong in wrongs:
        client.post("/verify-email", data={"otp": wrong, "csrf_token": TOKEN},
                    follow_redirects=True)

    row = _student_row(app)
    assert row["otp_attempts"] >= 5
    r = client.post("/verify-email", data={"otp": code, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"Too many incorrect attempts" in r.data
    assert _student_row(app)["email_verified"] == 0


def test_resend_has_a_cooldown_then_issues_a_new_code(client, app):
    _register(client)
    first_hash = _student_row(app)["otp_hash"]
    count = len(_outbox(app))

    r = client.post("/verify-email/resend", data={"csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"Please wait" in r.data
    assert len(_outbox(app)) == count

    con = _db(app)
    old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(timespec="seconds")
    con.execute("UPDATE users SET otp_last_sent_at = ? WHERE role='student'", (old,))
    con.commit()
    con.close()

    r = client.post("/verify-email/resend", data={"csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"new 6-digit code was sent" in r.data
    assert len(_outbox(app)) == count + 1
    second = _code(app)
    assert _student_row(app)["otp_hash"] != first_hash

    r = client.post("/verify-email", data={"otp": second, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"email is verified" in r.data
    assert _student_row(app)["email_verified"] == 1
    assert _student_row(app)["otp_send_count"] == 0


def test_unverified_session_can_resume_verification_after_login(client, app):
    _register(client)
    code = _code(app)
    client.post("/logout", data={"csrf_token": TOKEN})
    _restore_token(client)

    r = _login(client)
    assert b"Verify your email" in r.data
    # The pending registration was restored by the login attempt.
    r = client.post("/verify-email", data={"otp": code, "csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"email is verified" in r.data


# ------------------------------------------------------- real SMTP path
def test_smtp_delivery_sends_the_code_to_the_student(app, monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["host"] = host
            sent["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def ehlo(self):
            return None

        def login(self, username, password):
            sent["login"] = (username, password)

        def send_message(self, message):
            sent["message"] = message

    import services.mailer as mailer

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    app.config.update(
        TESTING=False,
        MAIL_SUPPRESS_SEND=False,
        SMTP_HOST="smtp.plmun.edu.ph",
        SMTP_PORT=587,
        SMTP_USE_TLS=False,
        SMTP_USE_SSL=False,
        SMTP_USERNAME="mailer",
        SMTP_PASSWORD="secret",
    )

    with app.app_context():
        mailer.send_verification_email("student@plmun.edu.ph", "Student", "654321", 5)

    assert sent["host"] == "smtp.plmun.edu.ph"
    assert sent["login"] == ("mailer", "secret")
    message = sent["message"]
    assert message["To"] == "student@plmun.edu.ph"
    assert "654321" in message.get_body(preferencelist=("plain",)).get_content()


def test_missing_smtp_configuration_raises_without_leaking_the_code(app, monkeypatch):
    import services.mailer as mailer

    app.config.update(
        TESTING=False,
        MAIL_SUPPRESS_SEND=False,
        SMTP_HOST="",
    )
    with app.app_context(), pytest.raises(mailer.MailDeliveryError) as info:
        mailer.send_verification_email("student@plmun.edu.ph", "Student", "123456", 5)
    assert "123456" not in str(info.value)


# --------------------------------------------------------------- migration
def test_legacy_users_table_is_migrated(tmp_path):
    path = tmp_path / "legacy.db"
    con = sqlite3.connect(path)
    con.execute(
        """CREATE TABLE users (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               student_number TEXT UNIQUE NOT NULL,
               password_hash TEXT NOT NULL,
               role TEXT NOT NULL DEFAULT 'student'
           )"""
    )
    con.execute(
        "INSERT INTO users (student_number, password_hash, role) VALUES (?,?,?)",
        ("ADMIN-001", generate_password_hash("admin-demo-123"), "admin"),
    )
    con.commit()
    con.close()

    app = create_app({
        "TESTING": True,
        "DATABASE_PATH": str(path),
        "UPLOAD_FOLDER": str(tmp_path),
    })
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    columns = {row["name"] for row in con.execute("PRAGMA table_info(users)")}
    con.close()

    assert "student_id" in columns
    assert "student_number" not in columns
    assert {"full_name", "email", "email_verified", "otp_hash", "otp_expires_at",
            "otp_attempts", "created_at"} <= columns

    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    r = c.post("/admin/login", data={
        "student_number": "ADMIN-001",
        "password": "admin-demo-123",
        "csrf_token": TOKEN,
    }, follow_redirects=True)
    assert b"Admin" in r.data or b"Candidates" in r.data
