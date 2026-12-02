"""End-to-end tests for the voting system (Flask test client + throw-away DB)."""
import json
import sqlite3

import pytest

from app import create_app

TOKEN = "test-token"


@pytest.fixture()
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE_PATH": str(tmp_path / "t.db"),
                       "UPLOAD_FOLDER": str(tmp_path)})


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
    # Login clears the session (good practice), which also rotates the CSRF token.
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN


def student(client, number="2026-00123"):
    r = client.post("/login", data={"student_number": number, "password": "demo123",
                                    "csrf_token": TOKEN}, follow_redirects=True)
    _restore_token(client)
    return r


def admin(client):
    r = client.post("/admin/login", data={"student_number": "ADMIN-001", "password": "admin-demo-123",
                                          "csrf_token": TOKEN}, follow_redirects=True)
    _restore_token(client)
    return r


def new_client(app, number):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    student(c, number)
    return c


def ballot_payload(app, pick="first"):
    """Build a ballot choosing the first (or last) candidate for every position."""
    con = _db(app)
    positions = con.execute("SELECT id, name FROM positions ORDER BY sort_order, name").fetchall()
    data = {"csrf_token": TOKEN}
    chosen = {}
    for p in positions:
        order = "ASC" if pick == "first" else "DESC"
        cand = con.execute(
            f"SELECT id, name FROM candidates WHERE position=? ORDER BY name {order} LIMIT 1",
            (p["name"],),
        ).fetchone()
        if cand:
            data[f"position_{p['id']}"] = str(cand["id"])
            chosen[p["name"]] = cand["name"]
    con.close()
    return data, chosen


def cast_ballot(client, app, pick="first"):
    data, chosen = ballot_payload(app, pick)
    r = client.post("/vote", data=data, follow_redirects=True)
    return r, chosen


# ------------------------------------------------------------------ access
def test_login_page_renders_with_demo_label(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert b"DEMO MODE" in r.data
    assert b"Student Elections" in r.data
    assert b"cast" in r.data.lower()


def test_protected_pages_redirect_to_login(client):
    for url in ("/dashboard", "/vote", "/results", "/candidates"):
        assert client.get(url).status_code == 302, url


def test_wrong_password_rejected(client):
    r = client.post("/login", data={"student_number": "2026-00123", "password": "nope",
                                    "csrf_token": TOKEN})
    assert b"Login failed" in r.data


def test_post_without_csrf_token_rejected(client):
    assert client.post("/login", data={"student_number": "x", "password": "y"}).status_code == 400
    student(client)
    assert client.post("/vote", data={}).status_code == 400


def test_student_cannot_open_admin(client):
    student(client)
    assert client.get("/admin").status_code == 302


def test_passwords_are_hashed(app):
    con = _db(app)
    h = con.execute("SELECT password_hash FROM users").fetchone()[0]
    assert "admin-demo-123" not in h and h.startswith(("scrypt:", "pbkdf2:"))


# ---------------------------------------------------------------- vote flow
def test_dashboard_prompts_student_to_vote(client):
    page = student(client)
    assert b"Cast my vote" in page.data
    assert b"Juan Dela Cruz" in page.data
    assert b"Not yet" in page.data


def test_voting_starts_empty(app):
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM votes").fetchone()[0] == 0


def test_ballot_page_lists_every_position(client):
    student(client)
    r = client.get("/vote")
    assert r.status_code == 200
    assert b"Cast your vote" in r.data
    assert b"Mayor" in r.data and b"Vice Mayor" in r.data and b"Councilor" in r.data
    assert b"Abstain" in r.data


def test_full_vote_flow_and_receipt(client, app):
    student(client)
    r, chosen = cast_ballot(client, app)
    assert b"Thank you for voting" in r.data
    assert b"Ballot recorded" in r.data
    for name in chosen.values():
        assert name.encode() in r.data

    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM votes").fetchone()[0] == len(chosen)

    receipt = client.get("/vote/receipt")
    assert receipt.status_code == 200 and b"Voter reference" in receipt.data


def test_student_cannot_vote_twice(client, app):
    student(client)
    cast_ballot(client, app)
    r, _ = cast_ballot(client, app)
    assert b"already been recorded" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 1


def test_same_student_cannot_vote_again_after_logout(client, app):
    student(client, "2026-00777")
    cast_ballot(client, app)
    client.post("/logout", data={"csrf_token": TOKEN})
    with client.session_transaction() as s:
        s["_csrf"] = TOKEN
    student(client, "2026-00777")
    r = client.get("/vote", follow_redirects=True)
    assert b"already been recorded" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 1


def test_abstaining_positions_are_allowed(client, app):
    student(client)
    con = _db(app)
    position = con.execute("SELECT id FROM positions WHERE name='Mayor'").fetchone()[0]
    cand = con.execute("SELECT id FROM candidates WHERE position='Mayor' LIMIT 1").fetchone()[0]
    r = client.post("/vote", data={"csrf_token": TOKEN, f"position_{position}": str(cand)},
                    follow_redirects=True)
    assert b"Thank you for voting" in r.data
    row = con.execute("SELECT COUNT(*) FROM votes").fetchone()[0]
    assert row == 1  # the other positions were abstentions


def test_student_pages_render_after_voting(client, app):
    student(client)
    cast_ballot(client, app)
    for url in ("/dashboard", "/vote/receipt", "/candidates", "/candidates/1", "/results"):
        assert client.get(url).status_code == 200, url


def test_empty_ballot_is_rejected(client):
    student(client)
    r = client.post("/vote", data={"csrf_token": TOKEN}, follow_redirects=True)
    assert b"Select at least one candidate" in r.data


def test_candidate_from_wrong_position_is_rejected(client, app):
    student(client)
    con = _db(app)
    mayor = con.execute("SELECT id FROM positions WHERE name='Mayor'").fetchone()[0]
    councilor = con.execute("SELECT id FROM candidates WHERE position='Councilor' LIMIT 1").fetchone()[0]
    r = client.post("/vote", data={"csrf_token": TOKEN, f"position_{mayor}": str(councilor)},
                    follow_redirects=True)
    assert b"not on the ballot" in r.data


def test_vote_is_anonymous_in_the_database(client, app):
    student(client, "2026-00999")
    cast_ballot(client, app)
    con = _db(app)
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )]
    dump = " ".join(str(row) for t in tables for row in con.execute(f"SELECT * FROM {t}"))
    assert "2026-00999" not in dump
    assert "voter_key" in [c[1] for c in con.execute("PRAGMA table_info(ballots)")]


# ------------------------------------------------------------------ results
def test_results_hidden_until_vote_or_close(client):
    student(client)
    r = client.get("/results")
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/dashboard")


def test_results_visible_after_voting(client, app):
    student(client)
    cast_ballot(client, app)
    r = client.get("/results")
    assert r.status_code == 200
    assert b"Live results" in r.data
    assert b"Ballots submitted" in r.data


def test_tally_counts_multiple_ballots(app):
    c1 = new_client(app, "2026-00001")
    c2 = new_client(app, "2026-00002")
    cast_ballot(c1, app, "first")
    cast_ballot(c2, app, "last")
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 2
    page = c1.get("/results")
    assert page.status_code == 200
    assert b"2" in page.data
    assert b"Votes recorded" in page.data


def test_final_results_public_after_close(client, app):
    admin_client = app.test_client()
    with admin_client.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(admin_client)
    admin_client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                               "voting_status": "closed",
                                               "password": "admin-demo-123"}, follow_redirects=True)

    student_client = new_client(app, "2026-00003")
    r = student_client.get("/results")
    assert r.status_code == 200
    assert b"Final results" in r.data


# ------------------------------------------------------------- admin pages
def test_admin_pages_render(client):
    admin(client)
    for url in ("/admin", "/admin/candidates", "/admin/candidates/new", "/admin/candidates/1/edit",
                "/admin/candidates/1/delete", "/admin/election", "/results"):
        assert client.get(url).status_code == 200, url


def test_admin_add_candidate(client, app):
    admin(client)
    r = client.post("/admin/candidates/new", data={
        "csrf_token": TOKEN, "name": "Test Person", "position": "Mayor", "biography": "bio",
        "education": "BS Test", "qualifications": "a; b"}, follow_redirects=True)
    assert b"Candidate added" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM candidates WHERE name='Test Person'").fetchone()[0] == 1


def test_admin_add_position(client, app):
    admin(client)
    r = client.post("/admin/election", data={"csrf_token": TOKEN, "action": "position",
                                             "position_name": "Secretary"}, follow_redirects=True)
    assert b"Secretary" in r.data
    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM positions WHERE name='Secretary'").fetchone()[0] == 1


def test_closing_voting_requires_admin_password(client, app):
    admin(client)
    con = _db(app)
    status = lambda: con.execute(
        "SELECT value FROM election_info WHERE key='voting_status'"
    ).fetchone()[0]
    assert status() == "open"

    # No password supplied: voting stays open.
    client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                         "voting_status": "closed"}, follow_redirects=True)
    assert status() == "open"

    # Wrong password: voting stays open.
    client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                         "voting_status": "closed", "password": "wrong"},
                follow_redirects=True)
    assert status() == "open"

    # Correct password: voting closes.
    r = client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                             "voting_status": "closed", "password": "admin-demo-123"},
                    follow_redirects=True)
    assert b"Voting is now closed" in r.data
    assert status() == "closed"


def test_admin_closes_and_reopens_voting(client, app):
    admin(client)
    client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                         "voting_status": "closed",
                                         "password": "admin-demo-123"}, follow_redirects=True)
    con = _db(app)
    assert con.execute("SELECT value FROM election_info WHERE key='voting_status'").fetchone()[0] == "closed"

    student_client = new_client(app, "2026-00004")
    r = student_client.get("/vote", follow_redirects=True)
    assert b"Voting is currently closed" in r.data

    admin_client = app.test_client()
    with admin_client.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(admin_client)
    # Reopening does not require a password.
    admin_client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                               "voting_status": "open"}, follow_redirects=True)
    assert new_client(app, "2026-00005").get("/vote").status_code == 200


def test_admin_auto_close_time_closes_voting(client, app):
    admin(client)
    r = client.post("/admin/election", data={"csrf_token": TOKEN, "action": "info",
                                             "voting_closes_at": "2020-01-01T09:00"},
                    follow_redirects=True)
    assert b"Election information updated" in r.data
    con = _db(app)
    assert con.execute(
        "SELECT value FROM election_info WHERE key='voting_closes_at'"
    ).fetchone()[0] == "2020-01-01T09:00"
    # A close time in the past pauses new ballots even though the status is still open.
    assert new_client(app, "2026-00006").get("/vote", follow_redirects=True).data.count(
        b"Voting is currently closed") == 1


def test_admin_reopening_clears_past_close_time(client, app):
    admin(client)
    client.post("/admin/election", data={"csrf_token": TOKEN, "action": "info",
                                         "voting_closes_at": "2020-01-01T09:00"},
                follow_redirects=True)
    client.post("/admin/election", data={"csrf_token": TOKEN, "action": "status",
                                         "voting_status": "open"}, follow_redirects=True)
    con = _db(app)
    assert con.execute(
        "SELECT value FROM election_info WHERE key='voting_closes_at'"
    ).fetchone()[0] == ""
    assert new_client(app, "2026-00007").get("/vote").status_code == 200


def test_admin_reset_requires_confirmation(client, app):
    student(client)
    cast_ballot(client, app)
    admin_client = app.test_client()
    with admin_client.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(admin_client)

    con = _db(app)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 1

    admin_client.post("/admin/election", data={"csrf_token": TOKEN, "action": "reset_votes",
                                               "confirm": "nope"}, follow_redirects=True)
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 1

    r = admin_client.post("/admin/election", data={"csrf_token": TOKEN, "action": "reset_votes",
                                                   "confirm": "RESET"}, follow_redirects=True)
    assert b"cleared" in r.data
    assert con.execute("SELECT COUNT(*) FROM ballots").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM votes").fetchone()[0] == 0


def test_candidate_with_votes_cannot_be_deleted(client, app):
    student(client)
    cast_ballot(client, app)
    admin_client = app.test_client()
    with admin_client.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(admin_client)

    con = _db(app)
    row = con.execute(
        "SELECT c.id, c.name FROM votes v JOIN candidates c ON c.id = v.candidate_id LIMIT 1"
    ).fetchone()
    r = admin_client.post(f"/admin/candidates/{row['id']}/delete",
                          data={"csrf_token": TOKEN, "confirm_name": row["name"]},
                          follow_redirects=True)
    assert b"cannot be deleted" in r.data
    assert con.execute("SELECT COUNT(*) FROM candidates WHERE id=?", (row["id"],)).fetchone()[0] == 1


def test_candidate_with_votes_cannot_change_position(client, app):
    student(client)
    cast_ballot(client, app)
    admin_client = app.test_client()
    with admin_client.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(admin_client)

    con = _db(app)
    row = con.execute(
        "SELECT c.id, c.name, c.position FROM votes v JOIN candidates c ON c.id = v.candidate_id LIMIT 1"
    ).fetchone()
    other = con.execute("SELECT name FROM positions WHERE name != ? LIMIT 1", (row["position"],)).fetchone()[0]
    r = admin_client.post(f"/admin/candidates/{row['id']}/edit", data={
        "csrf_token": TOKEN, "name": row["name"], "position": other,
        "biography": "", "education": "", "qualifications": "",
    }, follow_redirects=True)
    assert b"cannot be moved" in r.data
    assert con.execute("SELECT position FROM candidates WHERE id=?", (row["id"],)).fetchone()[0] == row["position"]


def test_delete_candidate_requires_matching_name(client, app):
    admin(client)
    r = client.post("/admin/candidates/7/delete",
                    data={"csrf_token": TOKEN, "confirm_name": "wrong"}, follow_redirects=True)
    assert b"does not match" in r.data
    r = client.post("/admin/candidates/7/delete",
                    data={"csrf_token": TOKEN, "confirm_name": "Paolo Bautista"}, follow_redirects=True)
    assert b"removed from the ballot" in r.data


def test_image_upload_rejects_fake_images(client):
    import io
    admin(client)
    r = client.post("/admin/candidates/1/edit", data={
        "csrf_token": TOKEN, "name": "Juan Dela Cruz", "position": "Mayor",
        "image": (io.BytesIO(b"<script>alert(1)</script>"), "evil.png")},
        content_type="multipart/form-data", follow_redirects=True)
    assert b"does not look like a real image" in r.data


# ---------------------------------------------------- results dashboard
def _admin_client(app):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(c)
    return c


def _results_json(app, query=""):
    return _admin_client(app).get("/admin/results/data" + query).get_json()


def test_results_dashboard_is_admin_only(client, app):
    assert client.get("/admin/results").status_code == 302
    assert client.get("/admin/results/data").status_code == 302
    student(client)
    assert client.get("/admin/results").status_code == 302
    assert client.get("/admin/results/data").status_code == 302
    assert _admin_client(app).get("/admin/results").status_code == 200


def test_results_dashboard_renders_live_totals(client, app):
    c1 = new_client(app, "2026-00021")
    c2 = new_client(app, "2026-00022")
    cast_ballot(c1, app, "first")
    cast_ballot(c2, app, "last")

    page = _admin_client(app).get("/admin/results")
    assert page.status_code == 200
    for text in (
        b"Voting results dashboard",
        b"Registered students",
        b"Votes submitted",
        b"Voter turnout",
        b"Not voted yet",
        b"Candidate rankings",
        b"resultsChart",
        b"chart.umd.min.js",
        b"admin_results.js",
    ):
        assert text in page.data, text
    # Real candidate names and the server-rendered ballot total.
    assert b"Juan Dela Cruz" in page.data
    assert b"Rafael Reyes" in page.data
    assert b">2<" in page.data
    # Only the vertical bar chart remains: no chart-type switcher or other tabs.
    assert b"chart-switcher" not in page.data
    for chart in (b"horizontal", b"donut", b"turnout"):
        assert b'data-chart="' + chart + b'"' not in page.data


def test_results_page_honours_url_filters_before_js(app):
    for index, pick in enumerate(("first", "first", "last"), start=1):
        cast_ballot(new_client(app, f"2026-0007{index}"), app, pick)

    html = _admin_client(app).get(
        "/admin/results?position=Mayor&sort=votes_asc"
    ).get_data(as_text=True)
    assert 'value="Mayor" selected' in html
    assert 'value="votes_asc" selected' in html

    marker = '<script id="initialResultsData" type="application/json">'
    start = html.index(marker) + len(marker)
    payload = json.loads(html[start:html.index("</script>", start)])
    assert payload["filters"]["position"] == "Mayor"
    assert payload["filters"]["sort"] == "votes_asc"
    assert {row["position"] for row in payload["candidates"]} == {"Mayor"}
    assert [row["votes"] for row in payload["candidates"]] == [0, 1, 2]


def test_results_api_counts_every_ballot_once(app):
    c1 = new_client(app, "2026-00031")
    c2 = new_client(app, "2026-00032")
    cast_ballot(c1, app, "first")
    cast_ballot(c2, app, "last")

    data = _results_json(app)
    assert data["stats"]["ballots"] == 2
    assert data["stats"]["votes"] == 6  # three positions on each ballot
    assert data["filtered_total_votes"] == 6

    by_name = {row["name"]: row for row in data["candidates"]}
    assert by_name["Juan Dela Cruz"]["votes"] == 1
    assert by_name["Rafael Reyes"]["votes"] == 1
    assert by_name["Ana Villanueva"]["votes"] == 1
    assert by_name["Carlo Mendoza"]["votes"] == 1
    assert by_name["Lea Garcia"]["votes"] == 1
    assert by_name["Paolo Bautista"]["votes"] == 1
    assert by_name["Maria Santos"]["votes"] == 0


def test_results_api_filters_position_candidate_party_and_status(app):
    c1 = new_client(app, "2026-00041")
    c2 = new_client(app, "2026-00042")
    cast_ballot(c1, app, "first")
    cast_ballot(c2, app, "last")

    mayors = _results_json(app, "?position=Mayor")
    assert {row["name"] for row in mayors["candidates"]} == {
        "Juan Dela Cruz", "Maria Santos", "Rafael Reyes"
    }
    assert mayors["filtered_total_votes"] == 2
    assert mayors["filters"]["position"] == "Mayor"

    con = _db(app)
    maria = con.execute("SELECT id FROM candidates WHERE name='Maria Santos'").fetchone()[0]
    single = _results_json(app, f"?candidate={maria}")
    assert [row["name"] for row in single["candidates"]] == ["Maria Santos"]
    assert single["candidates"][0]["votes"] == 0

    green = _results_json(app, "?party=Student+Green+Alliance")
    assert {row["name"] for row in green["candidates"]} == {"Maria Santos", "Carlo Mendoza"}

    independent = _results_json(app, "?party=__none__")
    assert independent["candidates"] == []

    with_votes = _results_json(app, "?status=with_votes")
    assert all(row["votes"] > 0 for row in with_votes["candidates"])
    assert "Maria Santos" not in {row["name"] for row in with_votes["candidates"]}

    without_votes = _results_json(app, "?status=without_votes")
    assert {row["name"] for row in without_votes["candidates"]} == {"Maria Santos"}


def test_results_api_sorts_without_changing_ranks(app):
    for index, pick in enumerate(("first", "first", "last"), start=1):
        cast_ballot(new_client(app, f"2026-0005{index}"), app, pick)

    descending = _results_json(app, "?position=Mayor&sort=votes_desc")["candidates"]
    assert [row["name"] for row in descending] == ["Juan Dela Cruz", "Rafael Reyes", "Maria Santos"]
    assert [row["votes"] for row in descending] == [2, 1, 0]
    assert [row["rank"] for row in descending] == [1, 2, 3]
    assert [row["is_leader"] for row in descending] == [True, False, False]
    assert descending[0]["percent_position"] == 66.7
    assert descending[1]["percent_position"] == 33.3

    ascending = _results_json(app, "?position=Mayor&sort=votes_asc")["candidates"]
    assert [row["name"] for row in ascending] == ["Maria Santos", "Rafael Reyes", "Juan Dela Cruz"]
    # Sorting changes display order only; ranks remain tied to the vote totals.
    assert [row["rank"] for row in ascending] == [3, 2, 1]

    alphabetical = _results_json(app, "?position=Mayor&sort=name_asc")["candidates"]
    assert [row["name"] for row in alphabetical] == ["Juan Dela Cruz", "Maria Santos", "Rafael Reyes"]


def test_results_rank_stays_true_when_filtering(app):
    for index, pick in enumerate(("first", "first", "last"), start=1):
        cast_ballot(new_client(app, f"2026-0006{index}"), app, pick)

    # Filtering to one party must not promote that party's candidate to leader.
    team_lakas = _results_json(app, "?position=Mayor&party=Team+Lakas")["candidates"]
    assert [row["name"] for row in team_lakas] == ["Rafael Reyes"]
    assert team_lakas[0]["votes"] == 1
    assert team_lakas[0]["rank"] == 2
    assert team_lakas[0]["is_leader"] is False

    con = _db(app)
    maria = con.execute("SELECT id FROM candidates WHERE name='Maria Santos'").fetchone()[0]
    single = _results_json(app, f"?candidate={maria}")["candidates"]
    assert single[0]["rank"] == 3
    assert single[0]["is_leader"] is False


def test_results_turnout_uses_registered_students(app):
    con = _db(app)
    for index in range(4):
        con.execute(
            "INSERT INTO users (student_id, full_name, password_hash, role, email_verified)"
            " VALUES (?,?,?,'student',1)",
            (f"2026-1000{index}", f"Student {index}", "hash"),
        )
    con.commit()
    cast_ballot(new_client(app, "2026-20001"), app, "first")

    stats = _results_json(app)["stats"]
    assert stats["registered_students"] == 4
    assert stats["verified_voters"] == 4
    assert stats["ballots"] == 1
    assert stats["turnout_base"] == 4
    assert stats["turnout_percent"] == 25.0
    assert stats["not_voted"] == 3
    assert stats["unregistered_ballots"] == 0


def test_results_refresh_reflects_new_ballots(app):
    before = _results_json(app)
    assert before["stats"]["ballots"] == 0
    assert before["filtered_total_votes"] == 0

    cast_ballot(new_client(app, "2026-30001"), app, "first")
    after = _results_json(app)
    assert after["stats"]["ballots"] == 1
    assert after["filtered_total_votes"] == 3


def test_results_api_never_exposes_individual_voter_data(app):
    cast_ballot(new_client(app, "2026-40001"), app, "first")
    response = _admin_client(app).get("/admin/results/data")
    body = response.get_data(as_text=True)

    assert response.headers["Cache-Control"] == "no-store"
    assert "2026-40001" not in body
    for forbidden in ("voter_key", "ballot_id", "student_id", "password_hash", "created_at"):
        assert forbidden not in body

    data = response.get_json()
    allowed = {"id", "name", "position", "party", "votes",
               "percent_position", "percent_total", "rank", "is_leader"}
    for row in data["candidates"]:
        assert set(row) <= allowed
    assert set(data["stats"]) == {
        "registered_students", "verified_voters", "ballots", "votes",
        "turnout_base", "turnout_percent", "not_voted",
        "unregistered_ballots", "unverified_students",
    }


def test_candidate_party_is_saved_and_displayed(client, app):
    admin(client)
    r = client.post("/admin/candidates/new", data={
        "csrf_token": TOKEN, "name": "Party Person", "position": "Mayor",
        "party": "Unity Party", "biography": "bio", "education": "BS Test",
        "qualifications": "a; b"}, follow_redirects=True)
    assert b"Candidate added" in r.data

    con = _db(app)
    row = con.execute("SELECT id, party FROM candidates WHERE name='Party Person'").fetchone()
    assert row["party"] == "Unity Party"

    profile = client.get(f"/candidates/{row['id']}")
    assert profile.status_code == 200 and b"Unity Party" in profile.data
    assert b"Unity Party" in client.get("/admin/candidates").data

    client.post(f"/admin/candidates/{row['id']}/edit", data={
        "csrf_token": TOKEN, "name": "Party Person", "position": "Mayor",
        "party": "Unity Party", "biography": "updated", "education": "BS Test",
        "qualifications": "a; b"}, follow_redirects=True)
    assert con.execute("SELECT party FROM candidates WHERE id=?", (row["id"],)).fetchone()[0] == "Unity Party"


def test_party_migration_upgrades_existing_candidates_table(tmp_path):
    from database import models

    path = tmp_path / "legacy.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE candidates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
        " position TEXT NOT NULL, biography TEXT, education TEXT, image TEXT,"
        " qualifications TEXT, is_demo INTEGER NOT NULL DEFAULT 1)"
    )
    con.commit()

    models.init_schema(con)
    columns = [row[1] for row in con.execute("PRAGMA table_info(candidates)")]
    assert "party" in columns
    con.close()


# ------------------------------------------------------- recommendation flow
MATCH_ANSWERS = {
    "criteria_weights": {
        "Integrity": 10,
        "Leadership Ability": 9,
        "Public Service Record": 7,
    },
    "policies": {
        "Transparency": {"preference": 5, "weight": 10},
        "Campus Facilities": {"preference": 4, "weight": 8},
    },
    "include_unverified": False,
}


def save_match_answers(client, payload=None):
    return client.post(
        "/recommendations/calculate",
        json=payload or MATCH_ANSWERS,
        headers={"X-CSRF-Token": TOKEN},
    )


def test_recommendation_pages_require_login(client):
    for url in ("/questionnaire", "/recommendations", "/recommendations/compare",
                "/recommendations/breakdown/1"):
        assert client.get(url).status_code == 302, url


def test_questionnaire_lists_criteria_and_policy_topics(client):
    student(client)
    r = client.get("/questionnaire")
    assert r.status_code == 200
    assert b"Qualification priorities" in r.data
    assert b"Integrity" in r.data
    assert b"Transparency" in r.data
    assert b"Calculate my matches" in r.data


def test_recommendations_redirect_to_questionnaire_without_answers(client):
    student(client)
    r = client.get("/recommendations", follow_redirects=True)
    assert b"Answer the questionnaire" in r.data
    assert b"How do you choose" not in r.data


def test_calculate_api_returns_grouped_matches(client):
    student(client)
    r = save_match_answers(client)
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["redirect"].endswith("/recommendations")
    assert "Mayor" in data["results"]
    assert any(row["name"] == "Juan Dela Cruz" for row in data["results"]["Mayor"])
    assert all("compatibility" in row for row in data["results"]["Mayor"])


def test_match_results_page_is_separate_from_election_results(client):
    student(client)
    save_match_answers(client)
    r = client.get("/recommendations")
    assert r.status_code == 200
    assert b"Your candidate match" in r.data
    assert b"Decision support" in r.data
    assert b"Election results" not in r.data
    assert b"Ballots submitted" not in r.data


def test_breakdown_page_explains_the_score(client):
    student(client)
    save_match_answers(client)
    r = client.get("/recommendations/breakdown/1")
    assert r.status_code == 200
    assert b"Score breakdown" in r.data
    assert b"How the score was calculated" in r.data
    assert b"Decision support" in r.data
    assert b"Qualification" in r.data


def test_comparison_page_shows_selected_candidates(client):
    student(client)
    save_match_answers(client)
    r = client.post("/recommendations/compare",
                    data={"csrf_token": TOKEN, "candidate_ids": ["1", "2"]},
                    follow_redirects=True)
    assert r.status_code == 200
    assert b"Compare candidates" in r.data
    assert b"Juan Dela Cruz" in r.data
    assert b"Maria Santos" in r.data
    assert b"Overall compatibility" in r.data


def test_candidate_profile_shows_match_after_questionnaire(client):
    student(client)
    save_match_answers(client)
    r = client.get("/candidates/1")
    assert r.status_code == 200
    assert b"compatibility match" in r.data
    assert b"Qualification evidence" in r.data
    assert b"Policy platform" in r.data


def test_calculate_api_rejects_invalid_answers(client):
    student(client)
    r = save_match_answers(client, {"criteria_weights": {"Integrity": 99}})
    assert r.status_code == 400
    assert "1 to 10" in r.get_json()["error"]


def test_calculate_form_fallback_redirects(client):
    student(client)
    r = client.post("/recommendations/calculate", data={
        "csrf_token": TOKEN,
        "criteria_weight__Integrity": "10",
        "criteria_weight__Competence": "6",
        "policy_preference__Transparency": "5",
        "policy_weight__Transparency": "8",
    }, follow_redirects=True)
    assert r.status_code == 200
    assert b"Your candidate match" in r.data


def test_clearing_answers_removes_matches(client):
    student(client)
    save_match_answers(client)
    r = client.post("/recommendations/clear", data={"csrf_token": TOKEN},
                    follow_redirects=True)
    assert b"cleared" in r.data
    r = client.get("/recommendations", follow_redirects=True)
    assert b"Answer the questionnaire" in r.data


# ------------------------------------------ administrator evidence / NLP tools
def test_admin_evidence_pages_render(client):
    admin(client)
    for url in ("/admin/candidates/1/recommendation",
                "/admin/candidates/1/evaluations"):
        r = client.get(url)
        assert r.status_code == 200, url
        assert b"Qualification evaluations" in r.data
        assert b"Policy platform" in r.data
        assert b"NLP policy suggestions" in r.data


def test_admin_saves_evaluation_and_platform(client, app):
    admin(client)
    con = _db(app)
    criterion_id = con.execute("SELECT id FROM criteria WHERE name='Integrity'").fetchone()[0]
    category_id = con.execute("SELECT id FROM policy_categories WHERE name='Transparency'").fetchone()[0]

    r = client.post("/admin/candidates/1/evaluations", data={
        "csrf_token": TOKEN,
        f"score__{criterion_id}": "10",
        f"explanation__{criterion_id}": "Updated evidence",
        f"source__{criterion_id}": "Demo source",
        f"status__{criterion_id}": "verified",
    }, follow_redirects=True)
    assert b"evaluations saved" in r.data
    row = con.execute(
        "SELECT score, explanation, verification_status FROM candidate_evaluations"
        " WHERE candidate_id=1 AND criteria_id=?", (criterion_id,)
    ).fetchone()
    assert row["score"] == 10
    assert row["explanation"] == "Updated evidence"

    r = client.post("/admin/candidates/1/platforms", data={
        "csrf_token": TOKEN,
        "title": "Publish a transparency dashboard",
        "policy_category_id": str(category_id),
        "position_value": "5",
        "description": "Show income and spending every term.",
        "source": "Demo platform",
        "verification_status": "verified",
    }, follow_redirects=True)
    assert b"Policy platform added" in r.data
    assert con.execute(
        "SELECT COUNT(*) FROM candidate_platforms WHERE candidate_id=1 AND title=?",
        ("Publish a transparency dashboard",),
    ).fetchone()[0] == 1


def test_admin_nlp_suggestions_api(client):
    admin(client)
    r = client.post("/admin/candidates/1/suggestions",
                    json={"statement": "Improve student welfare, campus facilities and transparent reporting."},
                    headers={"X-CSRF-Token": TOKEN})
    assert r.status_code == 200
    data = r.get_json()
    assert data["categories"][:3] == ["Student Welfare", "Campus Facilities", "Transparency"]
    assert "welfare" in data["keywords"]


def test_admin_verify_source_api_falls_back_to_rules(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = create_app({
        "TESTING": True,
        "DATABASE_PATH": str(tmp_path / "ai.db"),
        "UPLOAD_FOLDER": str(tmp_path),
        "LLM_API_KEY": "",
    })
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(c)

    r = c.post(
        "/admin/candidates/1/verify-source",
        json={"source": "Facebook post", "claim": "Spoke at the forum"},
        headers={"X-CSRF-Token": TOKEN},
    )

    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["ai_used"] is False
    assert data["improvements"]
    assert data["suggested_status"] == "unverified"


def test_admin_verify_source_api_uses_ai_when_configured(tmp_path, monkeypatch):
    import nlp.llm_source_review as ai_review

    monkeypatch.setattr(
        ai_review, "_call_llm",
        lambda *args, **kwargs: json.dumps({
            "score": 82,
            "verdict": "Looks verifiable",
            "verdict_level": "good",
            "suggested_status": "verified",
            "claim_support": "supported",
            "confidence": "high",
            "summary": "The URL points to a dated leadership report.",
            "signals": [],
            "improvements": [],
        }),
    )
    app = create_app({
        "TESTING": True,
        "DATABASE_PATH": str(tmp_path / "ai-enabled.db"),
        "UPLOAD_FOLDER": str(tmp_path),
        "LLM_API_KEY": "test-key",
        "LLM_MODEL": "test-model",
    })
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = TOKEN
    admin(c)

    r = c.post(
        "/admin/candidates/1/verify-source",
        json={
            "source": "https://plmun.edu.ph/records/2025/leadership-report.pdf",
            "claim": "Led a 40-member volunteer drive.",
        },
        headers={"X-CSRF-Token": TOKEN},
    )

    assert r.status_code == 200
    data = r.get_json()
    assert data["ai_used"] is True
    assert data["ai_model"] == "test-model"
    assert data["suggested_status"] == "verified"
    assert data["confidence"] == "high"


def test_results_route_still_shows_election_results(client, app):
    student(client)
    cast_ballot(client, app)
    r = client.get("/results")
    assert r.status_code == 200
    assert b"Ballots submitted" in r.data
    assert b"Your candidate match" not in r.data

