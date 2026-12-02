"""Institutional-email college access control: integration and attack tests."""
import sqlite3

import pytest

from app import create_app
from routes import auth as auth_routes
from services import college_access, rate_limit

TOKEN = "test-token"
DOMAIN = "plmun.edu.ph"
DENIED = college_access.ACCESS_DENIED_MESSAGE.encode()
REQUIRED_DENIAL = (
    b"Access Denied! Your registered course does not belong to the college "
    b"assigned to this voting schedule."
)

EXPECTED_MAP = {
    "CAS": {"BSPSY", "BACOM", "BAPOL", "BSBA"},
    "CCJ": {"BSCRIM"},
    "CITCS": {"BSIT", "BSCS", "ACT"},
}


@pytest.fixture()
def app(tmp_path):
    rate_limit.reset()
    auth_routes.reset_login_attempts()
    return create_app({
        "TESTING": True,
        "DATABASE_PATH": str(tmp_path / "college.db"),
        "UPLOAD_FOLDER": str(tmp_path),
        "SECRET_KEY": "a-long-test-secret-key-for-college-access-tests",
        "DEFAULT_SCHEDULE_COLLEGE": "CITCS",
        "DEMO_STUDENT_COURSE": "BSIT",
    })


@pytest.fixture()
def client(app):
    return _client(app)


def _client(app):
    c = app.test_client()
    with c.session_transaction() as session:
        session["_csrf"] = TOKEN
    return c


def _restore_token(c):
    with c.session_transaction() as session:
        session["_csrf"] = TOKEN


def _db(app):
    con = sqlite3.connect(app.config["DATABASE_PATH"])
    con.row_factory = sqlite3.Row
    return con


def _admin(c):
    c.post("/admin/login", data={
        "student_number": "ADMIN-001", "password": "admin-demo-123", "csrf_token": TOKEN,
    })
    _restore_token(c)


def _register_and_verify(app, c, student_id, email, name="Test Student"):
    c.post("/register", data={
        "csrf_token": TOKEN,
        "full_name": name,
        "student_id": student_id,
        "email": email,
        "password": "SecurePass123",
        "confirm_password": "SecurePass123",
    })
    code = app.extensions["mail_outbox"][-1]["code"]
    c.post("/verify-email", data={"csrf_token": TOKEN, "otp": code})
    _restore_token(c)


def _login(c, identifier, password="SecurePass123"):
    return c.post("/login", data={
        "csrf_token": TOKEN, "email": identifier, "password": password,
    }, follow_redirects=True)


def _set_active_college(app, c, code):
    _admin(c)
    response = c.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "info",
        "title": "Student Elections 2026-2027",
        "university": "Demo University",
        "voting_period": "Test schedule",
        "voting_closes_at": "",
        "college_code": code,
    })
    _restore_token(c)
    assert response.status_code == 302
    with app.app_context():
        from database.database import get_db
        active = college_access.get_active_schedule(get_db())
    assert active["college_code"] == code


def _corrupt_stored_email(app, student_id, email):
    """Simulate an old DB row coerced to BSIT but now bearing a BSBA email."""
    with app.app_context():
        from database.database import get_db
        db = get_db()
        db.execute("UPDATE users SET email = ? WHERE student_id = ?", (email, student_id))
        db.commit()


def _identifiers(app, student_id):
    with app.app_context():
        from database.database import get_db
        db = get_db()
        row = db.execute(
            "SELECT id FROM users WHERE student_id = ?", (student_id,)
        ).fetchone()
        return (
            row["id"],
            college_access.get_course(db, "BSIT")["id"],
            college_access.get_active_schedule(db)["id"],
        )


def _forced_student_session(client, user_id, course_id, schedule_id):
    with client.session_transaction() as session:
        session["_csrf"] = TOKEN
        session["role"] = "student"
        session["voter_key"] = "forged-voter-key"
        session["user_id"] = user_id
        session["course_id"] = course_id
        session["schedule_id"] = schedule_id


# ------------------------------------------------------------- reference data
def test_only_three_colleges_and_the_required_courses_are_seeded(app):
    with app.app_context():
        from database.database import get_db
        db = get_db()
        colleges = college_access.list_colleges(db)
        assert {c["code"] for c in colleges} == {"CAS", "CCJ", "CITCS"}
        for college in colleges:
            codes = {c["code"] for c in college_access.list_courses(db, college["code"])}
            assert codes == EXPECTED_MAP[college["code"]]
        active = college_access.get_active_schedule(db)
        assert active["college_code"] == "CITCS"


@pytest.mark.parametrize("email,expected", [
    ("student_bsit@plmun.edu.ph", "BSIT"),
    ("STUDENT_BSCS@PLMUN.EDU.PH", "BSCS"),
    ("student_act@plmun.edu.ph", "ACT"),
    ("student_bspsy@plmun.edu.ph", "BSPSY"),
    ("student_bacom@plmun.edu.ph", "BACOM"),
    ("student_bapol@plmun.edu.ph", "BAPOL"),
    ("student_bsba@plmun.edu.ph", "BSBA"),
    ("student_bscrim@plmun.edu.ph", "BSCRIM"),
    ("student_unknown@plmun.edu.ph", None),
    ("juan.delacruz@plmun.edu.ph", None),
    ("student_bsit.1@plmun.edu.ph", None),
])
def test_course_identifier_extraction_is_strict(email, expected):
    assert college_access.course_code_from_email(email) == expected


@pytest.mark.parametrize("email,claim,unmapped", [
    ("peraltachristianbenedict_bsit@plmun.edu.ph", "BSIT", False),
    ("student_bsit@plmun.edu.ph", "BSIT", False),
    ("peraltarhian_bsba@plmun.edu.ph", "BSBA", False),
    ("student_bsba@plmun.edu.ph", "BSBA", False),
    ("student_unknown@plmun.edu.ph", None, True),
    ("juan.delacruz@plmun.edu.ph", None, False),
])
def test_course_claims_detect_unmapped_addresses(email, claim, unmapped):
    assert college_access.course_claim_from_email(email) == claim
    assert college_access.is_unmapped_course_claim(email) is unmapped


@pytest.mark.parametrize("email", [
    "student_bsit@gmail.com",
    "student_bsit@sub.plmun.edu.ph",
    "student_bsit@plmun.edu.ph.evil.example",
    "student_bsit@plmun.edu.ph@example.com",
])
def test_wrong_domain_is_rejected_at_login(app, client, email):
    response = _login(client, email, "demo123")
    assert b"official @" in response.data
    with client.session_transaction() as session:
        assert "role" not in session


# --------------------------------------------------------------- admin forms
def test_admin_college_dropdown_only_lists_three_colleges(app, client):
    _admin(client)
    page = client.get("/admin/election")
    assert page.status_code == 200
    assert b'name="college_code"' in page.data
    assert page.data.count(b'<option value="CAS"') >= 1
    assert page.data.count(b'<option value="CCJ"') >= 1
    assert page.data.count(b'<option value="CITCS"') >= 1
    assert b'<option value="BSIT"' not in page.data
    assert b"College / Department" in page.data


def test_admin_election_hides_mapping_card_and_shows_new_status_panel(app, client):
    _admin(client)
    page = client.get("/admin/election")
    assert page.status_code == 200
    assert b"Email-to-course mapping" not in page.data
    assert b'id="mappingHeading"' not in page.data
    assert b'class="glass election-status rise status-panel' in page.data
    assert b'class="status-hero"' in page.data
    assert b'class="status-details"' in page.data
    assert b'class="status-metrics"' in page.data
    assert b"Assigned college" in page.data
    assert b"Auto-close" in page.data
    assert b"Ballots submitted" in page.data
    assert b"Votes recorded" in page.data
    assert b"Close voting" in page.data or b"Open voting" in page.data
    assert b"Email-derived student access" not in page.data
    assert b'class="btn ghost" href="/admin"' in page.data
    assert b'class="btn ghost" href="/admin/results"' in page.data
    assert b'class="btn ghost back-btn"' not in page.data


def test_admin_selects_college_and_ignores_injected_values(app, client):
    _admin(client)
    with app.app_context():
        from database.database import get_db
        db = get_db()
        schedule_id = college_access.get_active_schedule(db)["id"]

    injected = client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "info",
        "title": "Student Elections 2026-2027",
        "voting_closes_at": "",
        "college_code": "CITCS' OR 1=1 --",
        "schedule_id": "999999",
    })
    assert injected.status_code == 302
    with app.app_context():
        from database.database import get_db
        db = get_db()
        assert college_access.get_active_schedule(db)["id"] == schedule_id
        assert college_access.get_active_schedule(db)["college_code"] == "CITCS"

    _set_active_college(app, client, "CCJ")
    with app.app_context():
        from database.database import get_db
        db = get_db()
        assert college_access.get_active_schedule(db)["college_code"] == "CCJ"


def test_admin_can_create_edit_and_activate_schedules(app, client):
    _admin(client)
    created = client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "schedule_create",
        "schedule_name": "CAS morning schedule",
        "college_code": "CAS",
        "activate": "1",  # ignored: the checkbox was removed
    })
    assert created.status_code == 302
    with app.app_context():
        from database.database import get_db
        db = get_db()
        first = college_access.get_active_schedule(db)
        schedules = college_access.list_schedules(db)
        new = next(s for s in schedules if s["name"] == "CAS morning schedule")
        assert new["college_code"] == "CAS"
        assert college_access.get_active_schedule(db)["id"] == first["id"]

        activated = client.post("/admin/election", data={
            "csrf_token": TOKEN,
            "action": "schedule_activate",
            "schedule_id": str(new["id"]),
        })
        assert activated.status_code == 302
        assert college_access.get_active_schedule(db)["id"] == new["id"]

        updated = client.post("/admin/election", data={
            "csrf_token": TOKEN,
            "action": "schedule_update",
            "schedule_id": str(new["id"]),
            "schedule_name": "CCJ afternoon schedule",
            "college_code": "CCJ",
        })
        assert updated.status_code == 302
        edited = college_access.get_schedule(db, new["id"])
        assert edited["name"] == "CCJ afternoon schedule"
        assert edited["college_code"] == "CCJ"


def test_admin_can_delete_inactive_schedule_but_not_active_one(app, client):
    _admin(client)
    with app.app_context():
        from database.database import get_db
        db = get_db()
        active_id = college_access.get_active_schedule(db)["id"]

    blocked = client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "schedule_delete",
        "schedule_id": str(active_id),
    }, follow_redirects=True)
    assert b"active schedule cannot be deleted" in blocked.data
    with app.app_context():
        from database.database import get_db
        assert college_access.get_schedule(get_db(), active_id) is not None

    client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "schedule_create",
        "schedule_name": "Temporary schedule",
        "college_code": "CCJ",
    })
    with app.app_context():
        from database.database import get_db
        db = get_db()
        temp = next(s for s in college_access.list_schedules(db)
                    if s["name"] == "Temporary schedule")

    deleted = client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "schedule_delete",
        "schedule_id": str(temp["id"]),
    }, follow_redirects=True)
    assert b"Schedule deleted" in deleted.data
    with app.app_context():
        from database.database import get_db
        db = get_db()
        assert college_access.get_schedule(db, temp["id"]) is None
        assert college_access.get_active_schedule(db)["id"] == active_id


def test_schedule_card_has_delete_buttons_and_no_activate_checkbox(app, client):
    _admin(client)
    client.post("/admin/election", data={
        "csrf_token": TOKEN,
        "action": "schedule_create",
        "schedule_name": "Deletable schedule",
        "college_code": "CCJ",
    })
    page = client.get("/admin/election")
    assert page.status_code == 200
    assert b"Schedules and college access" in page.data
    assert b'class="btn small danger schedule-delete"' in page.data
    assert b'class="btn small schedule-activate"' in page.data
    assert b'id="deleteScheduleDialog"' in page.data
    assert b'id="activateScheduleDialog"' in page.data
    assert b'id="activateScheduleForm"' in page.data
    assert b'name="activate"' not in page.data
    assert b"Activate now" not in page.data

    # No row shows numeric IDs, a college editor, or a Save button; rows only
    # expose Make active / Delete (the active row stays locked instead).
    with app.app_context():
        from database.database import get_db
        active_id = college_access.get_active_schedule(get_db())["id"]
    assert b'class="schedule-id"' not in page.data
    assert b'value="schedule_update"' not in page.data
    assert b'edit_college_' not in page.data
    assert b'data-schedule-id="' + str(active_id).encode() + b'"' not in page.data
    assert "Active · locked".encode() in page.data


# -------------------------------------------------------------- login control
def test_denial_message_uses_the_required_wording():
    assert DENIED == REQUIRED_DENIAL


@pytest.mark.parametrize("index,email", [
    (0, "student_unknown@plmun.edu.ph"),
    (1, "peraltarhian_bsxyz@plmun.edu.ph"),
])
def test_unmapped_course_claim_is_rejected_at_registration(app, client, index, email):
    response = client.post("/register", data={
        "csrf_token": TOKEN,
        "full_name": "Unmapped Course Student",
        "student_id": f"20249{index:03d}",
        "email": email,
        "password": "SecurePass123",
        "confirm_password": "SecurePass123",
    })
    assert b"not recognised" in response.data
    with app.app_context():
        from database.database import get_db
        row = get_db().execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE", (email,)
        ).fetchone()
        assert row is None


def test_bsba_account_cannot_login_or_view_citcs_dashboard(app):
    _set_active_college(app, _client(app), "CITCS")
    client = _client(app)
    student_id = "20249990"
    _register_and_verify(app, client, student_id, f"seed{student_id}_bsit@plmun.edu.ph")
    _corrupt_stored_email(app, student_id, "peraltarhian_bsba@plmun.edu.ph")

    denied = _login(client, "peraltarhian_bsba@plmun.edu.ph")
    assert REQUIRED_DENIAL in denied.data
    assert b"Course not scheduled" in denied.data
    assert b"Cast my vote" not in denied.data
    with client.session_transaction() as session:
        assert "role" not in session
    assert client.get("/dashboard").status_code == 302


def test_bsba_account_can_log_in_when_cas_schedule_is_active(app):
    """The live BSBA account must be admitted under its own college's schedule."""
    _set_active_college(app, _client(app), "CAS")
    client = _client(app)
    student_id = "20249992"
    email = "peraltarhian_bsba@plmun.edu.ph"
    _register_and_verify(app, client, student_id, email)

    allowed = _login(client, email)
    assert allowed.status_code == 200
    assert b"Cast my vote" in allowed.data
    assert b"Course not scheduled" not in allowed.data
    with client.session_transaction() as session:
        assert session.get("role") == "student"
        assert session.get("student_id") == student_id
    assert client.get("/dashboard").status_code == 200

    with app.app_context():
        from database.database import get_db
        db = get_db()
        row = db.execute(
            """SELECT c.code AS course_code, co.code AS college_code
               FROM users u
               JOIN courses c ON c.id = u.course_id
               JOIN colleges co ON co.id = c.college_id
               WHERE u.student_id = ?""",
            (student_id,),
        ).fetchone()
    assert row["course_code"] == "BSBA"
    assert row["college_code"] == "CAS"


def test_existing_bsba_account_is_repaired_and_logs_in_under_cas(app):
    """Older rows whose BSBA email overwrote a demo BSIT course are repaired."""
    _set_active_college(app, _client(app), "CAS")
    client = _client(app)
    student_id = "20249993"
    _register_and_verify(app, client, student_id, f"seed{student_id}_bsit@plmun.edu.ph")
    _corrupt_stored_email(app, student_id, "peraltarhian_bsba@plmun.edu.ph")

    allowed = _login(client, "peraltarhian_bsba@plmun.edu.ph")
    assert b"Cast my vote" in allowed.data
    with app.app_context():
        from database.database import get_db
        db = get_db()
        row = db.execute(
            "SELECT course_id FROM users WHERE student_id = ?", (student_id,)
        ).fetchone()
        assert row["course_id"] == college_access.get_course(db, "BSBA")["id"]


def test_demo_password_does_not_convert_bsba_into_citcs(app):
    _set_active_college(app, _client(app), "CITCS")
    client = _client(app)
    with app.app_context():
        from database.database import get_db
        db = get_db()
        course_id = college_access.get_course(db, "BSIT")["id"]
        schedule_id = college_access.get_active_schedule(db)["id"]

    denied = client.post("/login", data={
        "csrf_token": TOKEN,
        "email": "peraltarhian_bsba@plmun.edu.ph",
        "password": "demo123",
        # Forged browser values must never decide access.
        "course_id": str(course_id),
        "college_code": "CITCS",
        "schedule_id": str(schedule_id),
    }, follow_redirects=True)
    assert REQUIRED_DENIAL in denied.data
    with client.session_transaction() as session:
        assert "role" not in session


@pytest.mark.parametrize("index,course,college,allowed", [
    (0, "BSIT", "CITCS", True),
    (1, "BSCS", "CITCS", True),
    (2, "ACT", "CITCS", True),
    (3, "BSBA", "CITCS", False),
    (4, "BSPSY", "CITCS", False),
    (5, "BSCRIM", "CITCS", False),
    (6, "BSPSY", "CAS", True),
    (7, "BSBA", "CAS", True),  # BSBA is a CAS course.
    (8, "BSCRIM", "CCJ", True),
    (9, "BSIT", "CCJ", False),
])
def test_college_course_access_matrix(app, index, course, college, allowed):
    _set_active_college(app, _client(app), college)
    client = _client(app)
    student_id = str(40000000 + index)

    email = f"student_{course.lower()}@plmun.edu.ph"
    _register_and_verify(app, client, student_id, email)

    response = _login(client, email)
    if allowed:
        assert b"Cast my vote" in response.data, (course, college)
        with client.session_transaction() as session:
            assert session.get("role") == "student"
    else:
        assert REQUIRED_DENIAL in response.data, (course, college)
        assert b"Cast my vote" not in response.data, (course, college)
        with client.session_transaction() as session:
            assert "role" not in session


def test_bsba_session_cannot_reach_any_protected_voting_endpoint(app):
    _set_active_college(app, _client(app), "CITCS")
    client = _client(app)
    student_id = "20249991"
    _register_and_verify(app, client, student_id, f"seed{student_id}_bsit@plmun.edu.ph")
    _corrupt_stored_email(app, student_id, "peraltarhian_bsba@plmun.edu.ph")
    user_id, course_id, schedule_id = _identifiers(app, student_id)

    checks = [
        ("GET", "/dashboard", {}),
        ("GET", "/candidates", {}),
        ("GET", "/vote", {}),
        ("GET", "/results", {}),
        ("GET", "/questionnaire", {}),
        ("POST", "/vote", {"data": {"csrf_token": TOKEN}}),
        ("POST", "/recommendations/calculate", {"json": {}, "headers": {"X-CSRF-Token": TOKEN}}),
    ]
    for method, url, kwargs in checks:
        _forced_student_session(client, user_id, course_id, schedule_id)
        response = client.open(url, method=method, **kwargs)
        assert response.status_code == 403, url
        assert REQUIRED_DENIAL in response.data, url

    with app.app_context():
        from database.database import get_db
        assert get_db().execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 0


def test_email_derived_course_controls_login(app):
    _set_active_college(app, _client(app), "CITCS")

    citcs_client = _client(app)
    _register_and_verify(app, citcs_client, "20240001", "student_bsit@plmun.edu.ph", "CITCS Student")
    page = _login(citcs_client, "student_bsit@plmun.edu.ph")
    assert page.status_code == 200
    assert b"Cast my vote" in page.data

    cas_client = _client(app)
    _register_and_verify(app, cas_client, "20240002", "student_bspsy@plmun.edu.ph", "CAS Student")
    denied = _login(cas_client, "student_bspsy@plmun.edu.ph")
    assert denied.status_code == 200
    assert DENIED in denied.data
    assert b'id="accessDeniedDialog"' in denied.data
    assert b"Course not scheduled" in denied.data
    assert b"Cast my vote" not in denied.data
    with cas_client.session_transaction() as session:
        assert "role" not in session
    assert cas_client.get("/dashboard").status_code == 302


def test_student_id_login_uses_the_stored_institutional_email(app):
    client = _client(app)
    _register_and_verify(app, client, "20240003", "student_bspsy@plmun.edu.ph", "CAS Student")

    _set_active_college(app, _client(app), "CITCS")
    denied = client.post("/login", data={
        "csrf_token": TOKEN, "student_number": "20240003", "password": "SecurePass123",
    }, follow_redirects=True)
    assert DENIED in denied.data

    _set_active_college(app, _client(app), "CAS")
    allowed = client.post("/login", data={
        "csrf_token": TOKEN, "student_number": "20240003", "password": "SecurePass123",
    }, follow_redirects=True)
    assert b"Cast my vote" in allowed.data


def test_all_citcs_courses_allowed_and_all_other_colleges_denied(app):
    _set_active_college(app, _client(app), "CITCS")
    allowed = ["BSIT", "BSCS", "ACT"]
    denied = ["BSPSY", "BACOM", "BAPOL", "BSBA", "BSCRIM"]
    for index, code in enumerate(allowed + denied):
        c = _client(app)
        email = f"student_{code.lower()}@plmun.edu.ph"
        _register_and_verify(app, c, f"20241{index:03d}", email, f"Student {code}")
        response = _login(c, email)
        if code in allowed:
            assert b"Cast my vote" in response.data, code
        else:
            assert DENIED in response.data, code


def test_submitted_course_and_college_fields_cannot_bypass_the_check(app):
    _set_active_college(app, _client(app), "CAS")
    client = _client(app)
    _register_and_verify(app, client, "20240004", "student_bsit@plmun.edu.ph", "CITCS Student")

    with app.app_context():
        from database.database import get_db
        db = get_db()
        citcs_course_id = college_access.get_course(db, "BSIT")["id"]
        cas_schedule_id = college_access.get_active_schedule(db)["id"]

    response = client.post("/login", data={
        "csrf_token": TOKEN,
        "email": "student_bsit@plmun.edu.ph",
        "password": "SecurePass123",
        "college_code": "CITCS",
        "course_id": str(citcs_course_id),
        "schedule_id": str(cas_schedule_id),
    }, follow_redirects=True)
    assert DENIED in response.data
    with client.session_transaction() as session:
        assert "role" not in session


def test_changing_the_active_college_revokes_an_existing_session(app):
    _set_active_college(app, _client(app), "CITCS")
    client = _client(app)
    _register_and_verify(app, client, "20240005", "student_bsit@plmun.edu.ph", "CITCS Student")
    assert b"Cast my vote" in _login(client, "student_bsit@plmun.edu.ph").data

    # Keep an otherwise valid student session for each protected endpoint; the
    # college check must reject the request itself, not just hide a nav link.
    with app.app_context():
        from database.database import get_db
        db = get_db()
        user = db.execute(
            "SELECT id FROM users WHERE student_id = ?", ("20240005",)
        ).fetchone()
        course_id = college_access.get_course(db, "BSIT")["id"]

    _set_active_college(app, _client(app), "CAS")
    for url in ("/dashboard", "/vote", "/candidates", "/results"):
        with client.session_transaction() as session:
            session["role"] = "student"
            session["voter_key"] = "test-voter-key"
            session["user_id"] = user["id"]
            session["course_id"] = course_id
        response = client.get(url)
        assert response.status_code == 403, url
        assert DENIED in response.data


def test_session_is_regenerated_on_successful_login(app):
    _set_active_college(app, _client(app), "CITCS")
    client = _client(app)
    _register_and_verify(app, client, "20240006", "student_bsit@plmun.edu.ph", "CITCS Student")
    with client.session_transaction() as session:
        before = dict(session)

    _login(client, "student_bsit@plmun.edu.ph")
    with client.session_transaction() as session:
        after = dict(session)
    assert "sid" in after
    assert after["sid"] != before.get("sid")
    assert after["student_id"] == "20240006"
    with app.app_context():
        from database.database import get_db
        db = get_db()
        assert after["course_id"] == college_access.get_course(db, "BSIT")["id"]


def test_demo_login_still_respects_the_schedule_college(app, client):
    _set_active_college(app, client, "CITCS")
    allowed = client.post("/login", data={
        "csrf_token": TOKEN, "student_number": "2026-00123", "password": "demo123",
    }, follow_redirects=True)
    assert b"Cast my vote" in allowed.data

    denied_client = _client(app)
    _set_active_college(app, denied_client, "CCJ")
    denied = denied_client.post("/login", data={
        "csrf_token": TOKEN, "student_number": "2026-00123", "password": "demo123",
    }, follow_redirects=True)
    assert DENIED in denied.data


def test_repeated_failures_trigger_lockout(app, client):
    for _ in range(5):
        _login(client, "student_bsit@plmun.edu.ph", "wrong-password")
    locked = _login(client, "student_bsit@plmun.edu.ph", "demo123")
    assert b"Too many attempts" in locked.data


# ------------------------------------------------------------- production mode
def test_production_requires_a_course_identifier_in_the_email(tmp_path):
    rate_limit.reset()
    auth_routes.reset_login_attempts()
    app = create_app({
        "TESTING": True,
        "DATABASE_PATH": str(tmp_path / "prod.db"),
        "UPLOAD_FOLDER": str(tmp_path),
        "SECRET_KEY": "a-long-test-secret-key-for-production-mode",
        "DEMO_AUTH_MODE": False,
    })
    client = _client(app)

    legacy = client.post("/register", data={
        "csrf_token": TOKEN,
        "full_name": "Legacy Student",
        "student_id": "20240007",
        "email": "juan.delacruz@plmun.edu.ph",
        "password": "SecurePass123",
        "confirm_password": "SecurePass123",
    })
    assert b"recognised course identifier" in legacy.data

    modern = client.post("/register", data={
        "csrf_token": TOKEN,
        "full_name": "Modern Student",
        "student_id": "20240008",
        "email": "student_bsit@plmun.edu.ph",
        "password": "SecurePass123",
        "confirm_password": "SecurePass123",
    }, follow_redirects=True)
    assert b"Verify your email" in modern.data
    with app.app_context():
        from database.database import get_db
        db = get_db()
        row = db.execute(
            "SELECT c.code FROM users u JOIN courses c ON c.id = u.course_id "
            "WHERE u.student_id = ?", ("20240008",),
        ).fetchone()
        assert row["code"] == "BSIT"
