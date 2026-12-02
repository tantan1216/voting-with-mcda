"""Database schema and data-access functions for the voting system.

Voters are identified by a one-way HMAC key derived from their student number.
The student number itself is never written to the database.
"""
import sqlite3
from datetime import date, datetime, timezone

from database.database import transaction
from services import college_access

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT COLLATE NOCASE UNIQUE NOT NULL,
    full_name TEXT,
    email TEXT COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student','admin')),
    email_verified INTEGER NOT NULL DEFAULT 0 CHECK (email_verified IN (0,1)),
    otp_hash TEXT,
    otp_expires_at TEXT,
    otp_attempts INTEGER NOT NULL DEFAULT 0,
    otp_last_sent_at TEXT,
    otp_send_count INTEGER NOT NULL DEFAULT 0,
    otp_window_started_at TEXT,
    created_at TEXT,
    course_id INTEGER REFERENCES courses(id) ON UPDATE CASCADE ON DELETE SET NULL
);

-- College/course reference data and the schedule the administrator assigns a
-- college to. Courses are never stored on the schedule directly: eligibility
-- is derived from courses.college_id = schedules.college_id.
CREATE TABLE IF NOT EXISTS colleges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE CHECK (code IN ('CAS','CCJ','CITCS')),
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    college_id INTEGER NOT NULL REFERENCES colleges(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    email_identifier TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    college_id INTEGER NOT NULL REFERENCES colleges(id) ON UPDATE CASCADE ON DELETE RESTRICT,
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_courses_college ON courses(college_id);
CREATE INDEX IF NOT EXISTS idx_schedules_college ON schedules(college_id);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    position TEXT NOT NULL,
    party TEXT,
    biography TEXT,
    education TEXT,
    image TEXT,
    qualifications TEXT,
    is_demo INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS criteria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT,
    rubric TEXT
);

CREATE TABLE IF NOT EXISTS candidate_evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    criteria_id INTEGER NOT NULL REFERENCES criteria(id) ON DELETE CASCADE,
    score INTEGER CHECK (score IS NULL OR (score BETWEEN 1 AND 10)),
    explanation TEXT,
    evidence_source TEXT,
    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CHECK (verification_status IN ('verified','unverified')),
    UNIQUE (candidate_id, criteria_id)
);

CREATE TABLE IF NOT EXISTS policy_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS candidate_platforms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_id INTEGER NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    policy_category_id INTEGER REFERENCES policy_categories(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT,
    position_value INTEGER CHECK (position_value IS NULL OR (position_value BETWEEN 1 AND 5)),
    source TEXT,
    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CHECK (verification_status IN ('verified','unverified')),
    date_recorded TEXT
);

CREATE TABLE IF NOT EXISTS ballots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    voter_key TEXT UNIQUE NOT NULL,
    submitted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ballot_id INTEGER NOT NULL REFERENCES ballots(id) ON DELETE CASCADE,
    position TEXT NOT NULL,
    candidate_id INTEGER NOT NULL REFERENCES candidates(id) ON DELETE RESTRICT,
    UNIQUE (ballot_id, position)
);

CREATE INDEX IF NOT EXISTS idx_votes_candidate ON votes(candidate_id);
CREATE INDEX IF NOT EXISTS idx_votes_position ON votes(position);

CREATE TABLE IF NOT EXISTS election_info (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


# Columns added after the original prototype schema. They are applied with
# ALTER TABLE so an existing instance/election.db keeps working.
_USER_EXTRA_COLUMNS = {
    "student_id": "TEXT",
    "full_name": "TEXT",
    "email": "TEXT",
    "email_verified": "INTEGER NOT NULL DEFAULT 0",
    "otp_hash": "TEXT",
    "otp_expires_at": "TEXT",
    "otp_attempts": "INTEGER NOT NULL DEFAULT 0",
    "otp_last_sent_at": "TEXT",
    "otp_send_count": "INTEGER NOT NULL DEFAULT 0",
    "otp_window_started_at": "TEXT",
    "created_at": "TEXT",
    "course_id": "INTEGER REFERENCES courses(id) ON UPDATE CASCADE ON DELETE SET NULL",
}


def _migrate_users_table(db):
    """Rename the legacy student_number column and add registration fields."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(users)").fetchall()}
    if "student_number" in columns and "student_id" not in columns:
        db.execute("ALTER TABLE users RENAME COLUMN student_number TO student_id")
        columns.discard("student_number")
        columns.add("student_id")
    for name, definition in _USER_EXTRA_COLUMNS.items():
        if name not in columns:
            db.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
    # Backfill the administrative account created by the original prototype.
    db.execute(
        "UPDATE users SET email_verified = 1 WHERE role = 'admin' AND email IS NULL"
    )
    db.execute(
        "UPDATE users SET created_at = ? WHERE created_at IS NULL",
        (datetime.now(timezone.utc).isoformat(timespec="seconds"),),
    )
    # Case-insensitive uniqueness for both identity fields. The application
    # normalises values, but these indexes protect against direct SQL inserts.
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_student_id_nocase"
        " ON users(student_id COLLATE NOCASE)"
    )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_nocase"
        " ON users(email COLLATE NOCASE) WHERE email IS NOT NULL AND email <> ''"
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_users_course ON users(course_id)")


def init_schema(db, demo_mode=True, default_schedule_college="CITCS",
                demo_course_code="BSIT"):
    db.executescript(SCHEMA)
    _migrate_users_table(db)
    _migrate_candidates_table(db)
    college_access.ensure_reference_data(
        db,
        default_schedule_college=default_schedule_college,
        demo_course_code=demo_course_code,
        demo_mode=demo_mode,
    )
    db.commit()


def _migrate_candidates_table(db):
    """Add the optional party/affiliation field to existing databases."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(candidates)").fetchall()}
    if "party" not in columns:
        db.execute("ALTER TABLE candidates ADD COLUMN party TEXT")


# --------------------------------------------------------------------- users
def get_user(db, user_id):
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def get_user_by_student_id(db, student_id):
    row = db.execute(
        "SELECT * FROM users WHERE student_id = ? COLLATE NOCASE", (student_id,)
    ).fetchone()
    return dict(row) if row else None


def get_user_by_email(db, email):
    row = db.execute(
        "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
    ).fetchone()
    return dict(row) if row else None


def create_student(db, student_id, full_name, email, password_hash, otp_hash,
                   otp_expires_at, otp_last_sent_at, otp_window_started_at, created_at,
                   course_id=None):
    """Insert a pending (unverified) student account.

    The UNIQUE constraints on student_id/email are the final duplicate guard;
    callers should also check first so they can show a friendly message.
    Raises sqlite3.IntegrityError for a duplicate identity.
    """
    with transaction(db, immediate=True):
        cur = db.execute(
            """INSERT INTO users
               (student_id, full_name, email, password_hash, role, email_verified,
                otp_hash, otp_expires_at, otp_attempts, otp_last_sent_at,
                otp_send_count, otp_window_started_at, created_at, course_id)
               VALUES (?,?,?,?,'student',0,?,?,0,?,1,?,?,?)""",
            (student_id, full_name, email, password_hash, otp_hash, otp_expires_at,
             otp_last_sent_at, otp_window_started_at, created_at, course_id),
        )
        return cur.lastrowid


def set_user_course(db, user_id, course_id):
    """Assign a course to an existing account (used for legacy demo accounts)."""
    with transaction(db, immediate=True):
        db.execute("UPDATE users SET course_id = ? WHERE id = ?", (course_id, user_id))


def update_user_otp(db, user_id, otp_hash, otp_expires_at, otp_last_sent_at,
                    otp_send_count, otp_window_started_at):
    """Replace the active OTP and reset its attempt counter."""
    with transaction(db, immediate=True):
        db.execute(
            """UPDATE users SET otp_hash = ?, otp_expires_at = ?, otp_attempts = 0,
               otp_last_sent_at = ?, otp_send_count = ?, otp_window_started_at = ?
               WHERE id = ?""",
            (otp_hash, otp_expires_at, otp_last_sent_at, otp_send_count,
             otp_window_started_at, user_id),
        )


def increment_otp_attempts(db, user_id):
    with transaction(db, immediate=True):
        db.execute(
            "UPDATE users SET otp_attempts = otp_attempts + 1 WHERE id = ?", (user_id,)
        )
        row = db.execute(
            "SELECT otp_attempts FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return int(row["otp_attempts"]) if row else 0


def mark_email_verified(db, user_id):
    """Activate the account and discard every OTP secret."""
    with transaction(db, immediate=True):
        db.execute(
            """UPDATE users SET email_verified = 1, otp_hash = NULL,
               otp_expires_at = NULL, otp_attempts = 0, otp_last_sent_at = NULL,
               otp_send_count = 0, otp_window_started_at = NULL
               WHERE id = ?""",
            (user_id,),
        )


# ---------------------------------------------------------------- positions
def list_position_rows(db):
    return [dict(r) for r in db.execute(
        "SELECT * FROM positions ORDER BY sort_order, name"
    ).fetchall()]


def list_positions(db):
    return [r["name"] for r in list_position_rows(db)]


def add_position(db, name):
    try:
        with transaction(db, immediate=True):
            order = db.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM positions").fetchone()[0]
            db.execute("INSERT INTO positions (name, sort_order) VALUES (?,?)", (name, order))
        return True
    except sqlite3.IntegrityError:
        return False


# ---------------------------------------------------------------- candidates
def list_candidates(db, position=None):
    if position:
        rows = db.execute(
            "SELECT * FROM candidates WHERE position = ? ORDER BY name", (position,)
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM candidates ORDER BY position, name").fetchall()
    return [dict(r) for r in rows]


def get_candidate(db, candidate_id):
    row = db.execute("SELECT * FROM candidates WHERE id = ?", (candidate_id,)).fetchone()
    return dict(row) if row else None


def create_candidate(db, name, position, biography, education, qualifications, party="", image=None):
    with transaction(db, immediate=True):
        cur = db.execute(
            "INSERT INTO candidates (name, position, party, biography, education, qualifications, image, is_demo)"
            " VALUES (?,?,?,?,?,?,?,0)",
            (name, position, party, biography, education, qualifications, image),
        )
        return cur.lastrowid


def update_candidate(db, cid, name, position, biography, education, qualifications, party="", image=None):
    with transaction(db, immediate=True):
        current = db.execute("SELECT position FROM candidates WHERE id = ?", (cid,)).fetchone()
        if current and current["position"] != position:
            recorded = db.execute(
                "SELECT COUNT(*) FROM votes WHERE candidate_id = ?", (cid,)
            ).fetchone()[0]
            if recorded:
                raise ValueError(
                    "This candidate has votes recorded for their current position and "
                    "cannot be moved to a different position. Reset the votes first."
                )
        if image:
            db.execute(
                "UPDATE candidates SET name=?, position=?, party=?, biography=?, education=?, qualifications=?, image=? WHERE id=?",
                (name, position, party, biography, education, qualifications, image, cid),
            )
        else:
            db.execute(
                "UPDATE candidates SET name=?, position=?, party=?, biography=?, education=?, qualifications=? WHERE id=?",
                (name, position, party, biography, education, qualifications, cid),
            )


def delete_candidate(db, cid):
    """Delete a candidate. Raise ValueError if votes already reference them."""
    try:
        with transaction(db, immediate=True):
            db.execute("DELETE FROM candidates WHERE id = ?", (cid,))
    except sqlite3.IntegrityError:
        raise ValueError(
            "This candidate already has votes recorded and cannot be deleted. "
            "Reset the votes first if you really need to remove them."
        )


# ------------------------------------------------------------------ criteria
def list_criteria(db):
    return [dict(r) for r in db.execute("SELECT * FROM criteria ORDER BY id").fetchall()]


def list_policy_categories(db):
    return [dict(r) for r in db.execute("SELECT * FROM policy_categories ORDER BY id").fetchall()]


# --------------------------------------------------------------- evaluations
def get_evaluations(db, candidate_id):
    rows = db.execute(
        """SELECT e.*, c.name AS criteria_name FROM candidate_evaluations e
           JOIN criteria c ON c.id = e.criteria_id WHERE e.candidate_id = ? ORDER BY c.id""",
        (candidate_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_evaluation(db, candidate_id, criteria_id, score, explanation, evidence_source, status):
    with transaction(db, immediate=True):
        db.execute(
            """INSERT INTO candidate_evaluations
               (candidate_id, criteria_id, score, explanation, evidence_source, verification_status)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(candidate_id, criteria_id) DO UPDATE SET
                 score=excluded.score, explanation=excluded.explanation,
                 evidence_source=excluded.evidence_source,
                 verification_status=excluded.verification_status""",
            (candidate_id, criteria_id, score, explanation, evidence_source, status),
        )


def delete_evaluation(db, candidate_id, criteria_id):
    with transaction(db, immediate=True):
        db.execute(
            "DELETE FROM candidate_evaluations WHERE candidate_id = ? AND criteria_id = ?",
            (candidate_id, criteria_id),
        )


# ----------------------------------------------------------------- platforms
def get_platforms(db, candidate_id):
    rows = db.execute(
        """SELECT p.*, pc.name AS category_name FROM candidate_platforms p
           LEFT JOIN policy_categories pc ON pc.id = p.policy_category_id
           WHERE p.candidate_id = ? ORDER BY p.id""",
        (candidate_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_platform(db, pid):
    row = db.execute("SELECT * FROM candidate_platforms WHERE id = ?", (pid,)).fetchone()
    return dict(row) if row else None


def create_platform(db, candidate_id, category_id, title, description, position_value, source, status):
    with transaction(db, immediate=True):
        cur = db.execute(
            """INSERT INTO candidate_platforms
               (candidate_id, policy_category_id, title, description, position_value, source,
                verification_status, date_recorded) VALUES (?,?,?,?,?,?,?,?)""",
            (candidate_id, category_id, title, description, position_value, source, status,
             date.today().isoformat()),
        )
        return cur.lastrowid


def update_platform(db, pid, category_id, title, description, position_value, source, status):
    with transaction(db, immediate=True):
        db.execute(
            """UPDATE candidate_platforms SET policy_category_id=?, title=?, description=?,
               position_value=?, source=?, verification_status=? WHERE id=?""",
            (category_id, title, description, position_value, source, status, pid),
        )


def delete_platform(db, pid):
    with transaction(db, immediate=True):
        db.execute("DELETE FROM candidate_platforms WHERE id = ?", (pid,))


# ------------------------------------------------------------- engine input
def candidate_engine_record(db, candidate_id):
    """Convert DB rows into the plain dict the recommendation engine consumes."""
    cand = get_candidate(db, candidate_id)
    if not cand:
        return None
    evaluations = {}
    for e in get_evaluations(db, candidate_id):
        evaluations[e["criteria_name"]] = {
            "score": e["score"],
            "explanation": e["explanation"],
            "evidence_source": e["evidence_source"],
            "verified": e["verification_status"] == "verified",
        }
    policies = {}
    for p in get_platforms(db, candidate_id):
        if not p["category_name"]:
            continue
        policies[p["category_name"]] = {
            "position": p["position_value"],
            "title": p["title"],
            "source": p["source"],
            "verified": p["verification_status"] == "verified",
        }
    return {
        "id": cand["id"], "name": cand["name"], "position": cand["position"],
        "evaluations": evaluations, "policies": policies,
    }


def all_engine_records(db):
    """Every candidate in the shape expected by the recommendation engine."""
    records = []
    for candidate in list_candidates(db):
        record = candidate_engine_record(db, candidate["id"])
        if record:
            records.append(record)
    return records


# ------------------------------------------------------------------- ballots
def has_voted(db, voter_key):
    return db.execute(
        "SELECT 1 FROM ballots WHERE voter_key = ?", (voter_key,)
    ).fetchone() is not None


def get_ballot(db, voter_key):
    row = db.execute("SELECT * FROM ballots WHERE voter_key = ?", (voter_key,)).fetchone()
    if not row:
        return None
    items = db.execute(
        """SELECT v.position, v.candidate_id, c.name AS candidate_name
           FROM votes v JOIN candidates c ON c.id = v.candidate_id
           WHERE v.ballot_id = ? ORDER BY v.position""",
        (row["id"],),
    ).fetchall()
    return {**dict(row), "selections": [dict(i) for i in items]}


def cast_ballot(db, voter_key, selections):
    """Store one ballot. `selections` maps position name -> candidate id.

    The whole ballot (header row plus every vote row) is written in a single
    ``BEGIN IMMEDIATE`` transaction, so a failure at any point leaves no partial
    ballot behind and two concurrent requests cannot both cast for one voter.

    Raises ValueError for an unknown candidate or a candidate running for a
    different position. Raises sqlite3.IntegrityError if this voter has already
    voted (or a concurrent request won the race).
    """
    with transaction(db, immediate=True):
        valid = {(c["position"], c["id"]) for c in list_candidates(db)}
        for position, candidate_id in selections.items():
            if (position, candidate_id) not in valid:
                raise ValueError("One of the selected candidates is not valid for that position.")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cur = db.execute(
            "INSERT INTO ballots (voter_key, submitted_at) VALUES (?,?)", (voter_key, now)
        )
        ballot_id = cur.lastrowid
        for position, candidate_id in selections.items():
            db.execute(
                "INSERT INTO votes (ballot_id, position, candidate_id) VALUES (?,?,?)",
                (ballot_id, position, candidate_id),
            )
        return ballot_id


def count_ballots(db):
    return db.execute("SELECT COUNT(*) FROM ballots").fetchone()[0]


def count_votes(db):
    return db.execute("SELECT COUNT(*) FROM votes").fetchone()[0]


def candidate_vote_counts(db):
    rows = db.execute(
        "SELECT candidate_id, COUNT(*) AS n FROM votes GROUP BY candidate_id"
    ).fetchall()
    return {r["candidate_id"]: r["n"] for r in rows}


def get_results(db):
    """Return tally data grouped by position, ready for templates."""
    ballots = count_ballots(db)
    counts = candidate_vote_counts(db)
    results = []
    for position in list_positions(db):
        candidates = list_candidates(db, position)
        entries = [{"candidate": c, "votes": counts.get(c["id"], 0)} for c in candidates]
        total_votes = sum(e["votes"] for e in entries)
        top = max((e["votes"] for e in entries), default=0)
        for entry in entries:
            entry["percent"] = round(entry["votes"] * 100 / total_votes, 1) if total_votes else 0.0
            entry["winner"] = top > 0 and entry["votes"] == top
        results.append({
            "name": position,
            "candidates": entries,
            "total_votes": total_votes,
            "abstentions": max(0, ballots - total_votes),
            "has_votes": total_votes > 0,
        })
    return {"ballots": ballots, "positions": results}


def get_voting_statistics(db):
    """Election-wide participation totals used by the admin overview.

    Turnout compares submitted ballots with registered student accounts. The
    denominator grows to include ballots if demo sessions produce more ballots
    than there are registered accounts, so turnout can never exceed 100%.
    """
    row = db.execute(
        """SELECT
             (SELECT COUNT(*) FROM users WHERE role = 'student') AS registered_students,
             (SELECT COUNT(*) FROM users WHERE role = 'student' AND email_verified = 1)
                 AS verified_voters,
             (SELECT COUNT(*) FROM ballots) AS ballots,
             (SELECT COUNT(*) FROM votes) AS votes"""
    ).fetchone()
    registered = int(row["registered_students"] or 0)
    verified = int(row["verified_voters"] or 0)
    ballots = int(row["ballots"] or 0)
    votes = int(row["votes"] or 0)
    turnout_base = max(registered, ballots)
    not_voted = max(0, turnout_base - ballots)
    return {
        "registered_students": registered,
        "verified_voters": verified,
        "ballots": ballots,
        "votes": votes,
        "turnout_base": turnout_base,
        "turnout_percent": round(ballots * 100 / turnout_base, 1) if turnout_base else 0.0,
        "not_voted": not_voted,
        "unregistered_ballots": max(0, ballots - registered),
        "unverified_students": max(0, registered - verified),
    }


def get_voting_dashboard(db, position=None, candidate_id=None, party=None,
                         vote_status="all", sort="votes_desc"):
    """Aggregated, privacy-safe results for the administrator dashboard.

    Only candidate totals and participation counts are returned. Ballot rows,
    voter keys and individual selections never leave the database layer.
    """
    valid_statuses = ("all", "with_votes", "without_votes")
    valid_sorts = ("votes_desc", "votes_asc", "name_asc", "name_desc")
    vote_status = vote_status if vote_status in valid_statuses else "all"
    sort = sort if sort in valid_sorts else "votes_desc"

    stats = get_voting_statistics(db)

    candidate_options = [dict(r) for r in db.execute(
        """SELECT c.id, c.name, c.position,
                  COALESCE(NULLIF(TRIM(c.party), ''), '') AS party
           FROM candidates c
           LEFT JOIN positions p ON p.name = c.position
           ORDER BY COALESCE(p.sort_order, 9999), c.position, c.name COLLATE NOCASE"""
    ).fetchall()]

    positions = [r["name"] for r in list_position_rows(db)]
    for candidate in candidate_options:
        if candidate["position"] not in positions:
            positions.append(candidate["position"])
    parties = sorted(
        {candidate["party"] for candidate in candidate_options if candidate["party"]},
        key=str.casefold,
    )

    # Aggregate every candidate first so ranks and "leading" badges always
    # describe the real position-wide race, even when filters hide some rows.
    all_rows = [dict(r) for r in db.execute(
        """SELECT c.id, c.name, c.position,
                  COALESCE(NULLIF(TRIM(c.party), ''), '') AS party,
                  COUNT(v.id) AS votes
           FROM candidates c
           LEFT JOIN votes v ON v.candidate_id = c.id
           GROUP BY c.id, c.name, c.position, c.party"""
    ).fetchall()]
    totals_by_position = {
        r["position"]: int(r["total"])
        for r in db.execute(
            "SELECT position, COUNT(*) AS total FROM votes GROUP BY position"
        ).fetchall()
    }

    for row in all_rows:
        row["votes"] = int(row["votes"])
        position_total = totals_by_position.get(row["position"], 0)
        row["percent_position"] = (
            round(row["votes"] * 100 / position_total, 1) if position_total else 0.0
        )
        row["percent_total"] = 0.0
        row["rank"] = None
        row["is_leader"] = False

    # Competition ranking inside each full position: ties share a rank and
    # every top-vote candidate is marked as a leader.
    for position_name in {row["position"] for row in all_rows}:
        entries = sorted(
            (row for row in all_rows if row["position"] == position_name),
            key=lambda row: (-row["votes"], row["name"].casefold()),
        )
        previous_votes = None
        current_rank = 0
        for index, entry in enumerate(entries, start=1):
            if entry["votes"] != previous_votes:
                current_rank = index
                previous_votes = entry["votes"]
            entry["rank"] = current_rank
            entry["is_leader"] = entry["votes"] > 0 and current_rank == 1

    # Apply the administrator's filters only after ranking is established.
    rows = []
    for row in all_rows:
        if position and row["position"] != position:
            continue
        if candidate_id is not None and row["id"] != candidate_id:
            continue
        if party == "__none__":
            if row["party"]:
                continue
        elif party and row["party"] != party:
            continue
        if vote_status == "with_votes" and row["votes"] == 0:
            continue
        if vote_status == "without_votes" and row["votes"] > 0:
            continue
        rows.append(row)

    filtered_total = sum(row["votes"] for row in rows)
    for row in rows:
        row["percent_total"] = (
            round(row["votes"] * 100 / filtered_total, 1) if filtered_total else 0.0
        )

    if sort == "name_asc":
        rows.sort(key=lambda row: (row["name"].casefold(), row["position"].casefold()))
    elif sort == "name_desc":
        rows.sort(
            key=lambda row: (row["name"].casefold(), row["position"].casefold()),
            reverse=True,
        )
    elif sort == "votes_asc":
        rows.sort(key=lambda row: (
            row["votes"], row["position"].casefold(), row["name"].casefold()
        ))
    else:
        rows.sort(key=lambda row: (
            -row["votes"], row["position"].casefold(), row["name"].casefold()
        ))

    info = get_election_info(db)
    is_open = election_open_from_info(info)
    position_summaries = [
        {
            "name": name,
            "total_votes": totals_by_position.get(name, 0),
            "candidate_count": sum(
                1 for candidate in candidate_options if candidate["position"] == name
            ),
        }
        for name in positions
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "election": {
            "title": info.get("title", ""),
            "status": "open" if is_open else "closed",
            "is_open": is_open,
        },
        "stats": stats,
        "filters": {
            "position": position or "",
            "candidate_id": candidate_id,
            "party": party or "",
            "vote_status": vote_status,
            "sort": sort,
        },
        "positions": position_summaries,
        "parties": parties,
        "candidate_options": candidate_options,
        "candidates": rows,
        "filtered_total_votes": filtered_total,
    }


def reset_votes(db):
    """Remove every ballot and vote (cascades to votes)."""
    with transaction(db, immediate=True):
        db.execute("DELETE FROM ballots")


# ----------------------------------------------------------------- election
def get_election_info(db):
    return {r["key"]: r["value"] for r in db.execute("SELECT * FROM election_info").fetchall()}


def set_election_info(db, key, value):
    with transaction(db, immediate=True):
        db.execute(
            "INSERT INTO election_info (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def parse_closing_time(value):
    """Read a ``datetime-local`` value as a naive local datetime.

    Returns ``None`` when the value is empty or cannot be understood.
    """
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment


def countdown_text(value):
    """Short, human-readable time remaining until a close time.

    Used as the server-rendered fallback before the live countdown runs.
    """
    moment = parse_closing_time(value)
    if moment is None:
        return ""
    seconds = int((moment - datetime.now()).total_seconds())
    if seconds <= 0:
        return "Voting closed"
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"Closes in {days}d {hours}h {minutes}m"
    if hours:
        return f"Closes in {hours}h {minutes}m"
    return f"Closes in {minutes}m"


def voting_closes_at(db):
    """Return the configured automatic close time as a datetime, or None."""
    return parse_closing_time(get_election_info(db).get("voting_closes_at"))


def election_open_from_info(info):
    """Voting is open unless an administrator closed it or the close time passed."""
    if str(info.get("voting_status", "open")).strip().lower() == "closed":
        return False
    closes_at = parse_closing_time(info.get("voting_closes_at"))
    if closes_at is None:
        return True
    return datetime.now() < closes_at


def election_open(db):
    """Voting is open unless it was closed manually or the close time has passed."""
    return election_open_from_info(get_election_info(db))


def clear_past_closing_time(db):
    """Drop the close time if it is already in the past. Returns True when cleared."""
    with transaction(db, immediate=True):
        closes_at = voting_closes_at(db)
        if closes_at is not None and closes_at <= datetime.now():
            set_election_info(db, "voting_closes_at", "")
            return True
    return False
