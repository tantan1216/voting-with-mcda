"""College/course reference data and schedule access-control helpers.

The constants below are the single source of truth used both to seed the
database tables and to validate values at runtime.  Every decision about a
student's college is made by joining database rows (``courses`` ->
``colleges`` and ``schedules`` -> ``colleges``); a college or course value sent
by a browser is never used to grant access.
"""
import re

from database.database import transaction

# Shown verbatim in the response and browser pop-up when a student's course
# does not belong to the college assigned to the active schedule.
ACCESS_DENIED_MESSAGE = (
    "Access Denied! Your registered course does not belong to the college "
    "assigned to this voting schedule."
)

COLLEGES = (
    {"code": "CAS", "name": "College of Arts and Science", "sort_order": 1},
    {"code": "CCJ", "name": "College of Criminal Justice", "sort_order": 2},
    {"code": "CITCS", "name": "College of Information Technology and Computer Studies",
     "sort_order": 3},
)

# ``email_identifier`` is the exact token expected in the local part of an
# institutional address: student_<identifier>@<official domain>.
COURSES = (
    {"code": "BSPSY", "name": "Bachelor of Science in Psychology",
     "college": "CAS", "sort_order": 1},
    {"code": "BACOM", "name": "Bachelor of Arts in Communication",
     "college": "CAS", "sort_order": 2},
    {"code": "BAPOL", "name": "Bachelor of Arts in Political Science",
     "college": "CAS", "sort_order": 3},
    {"code": "BSBA", "name": "Bachelor of Science in Business Administration",
     "college": "CAS", "sort_order": 4},
    {"code": "BSCRIM", "name": "Bachelor of Science in Criminology",
     "college": "CCJ", "sort_order": 5},
    {"code": "BSIT", "name": "Bachelor of Science in Information Technology",
     "college": "CITCS", "sort_order": 6},
    {"code": "BSCS", "name": "Bachelor of Science in Computer Science",
     "college": "CITCS", "sort_order": 7},
    {"code": "ACT", "name": "Associate in Computer Technology",
     "college": "CITCS", "sort_order": 8},
)

# Deliberately strict: no dots, plus-addressing or extra suffixes are accepted,
# so a course identifier cannot be smuggled into an arbitrary mailbox name.
STUDENT_LOCAL_PART_RE = re.compile(r"^student_([a-z0-9]+)$", re.IGNORECASE)

# Real accounts use ``<name>_<course>@<domain>`` (e.g.
# ``peraltarhian_bsba@plmun.edu.ph``), so looking only at ``student_<token>``
# misses them entirely. This matches a *course-code-shaped* token anywhere in
# the local part: BS/BA followed by 2-4 letters, or exactly ACT. Recognised
# claims (including BSBA, which belongs to CAS) are resolved through the
# courses table; unknown tokens are still rejected.
COURSE_SHAPE_RE = re.compile(
    r"(?<![a-z0-9])(bs[a-z]{2,4}|ba[a-z]{2,4}|act)(?![a-z0-9])", re.IGNORECASE
)

COURSE_CODES = frozenset(course["code"] for course in COURSES)
COLLEGE_CODES = frozenset(college["code"] for college in COLLEGES)


def normalize_code(value):
    return (value or "").strip().upper()


def valid_college_code(value):
    return normalize_code(value) in COLLEGE_CODES


def college_name(code):
    for college in COLLEGES:
        if college["code"] == normalize_code(code):
            return college["name"]
    return ""


def college_code_for_course(code):
    for course in COURSES:
        if course["code"] == normalize_code(code):
            return course["college"]
    return None


def student_identifier_from_email(email):
    """Return the token in ``student_<token>@<domain>``, or ``None``.

    A non-None result means the address *claims* a course.  The token may still
    be unrecognised; callers must fail closed for those addresses instead of
    substituting a demo course.  ``None`` means the address is a legacy mailbox
    with no course claim.
    """
    email = (email or "").strip().lower()
    if email.count("@") != 1:
        return None
    local_part = email.rsplit("@", 1)[0]
    match = STUDENT_LOCAL_PART_RE.match(local_part)
    return match.group(1).upper() if match else None


def course_code_from_email(email):
    """Return the configured course encoded in ``student_<code>@<domain>``.

    The domain is checked by ``services.registration.is_institutional_email``
    before this is called; this function only inspects the local part.  It
    returns ``None`` for legacy/personal mailbox styles and for unknown
    identifiers such as ``student_xyz``, never a guessed default.
    """
    code = student_identifier_from_email(email)
    return code if code in COURSE_CODES else None


def course_claim_from_email(email):
    """Return the course token claimed by an institutional address.

    ``BSIT`` for ``peraltachristianbenedict_bsit@plmun.edu.ph`` and for
    ``student_bsit@plmun.edu.ph``; ``BSBA`` for ``peraltarhian_bsba@plmun.edu.ph``.
    ``None`` means the address makes no course claim at all (a legacy mailbox).
    A claim is never trusted on its own: callers must resolve it through the
    configured mapping and the database before granting access.
    """
    email = (email or "").strip().lower()
    if email.count("@") != 1:
        return None
    local_part = email.rsplit("@", 1)[0]
    match = COURSE_SHAPE_RE.search(local_part)
    return match.group(1).upper() if match else None


def unmapped_course_claim(email):
    """Return a non-empty course token in the address that is NOT configured.

    Both strict ``student_<token>`` addresses and real ``<name>_<token>``
    addresses are inspected. This is a deny-list check only; an empty result
    means "no unmapped claim", not "authorised".
    """
    identifier = student_identifier_from_email(email)
    if identifier and identifier not in COURSE_CODES:
        return identifier
    claim = course_claim_from_email(email)
    if claim and claim not in COURSE_CODES:
        return claim
    return None


def is_unmapped_course_claim(email):
    """True when the address claims a course that is not officially mapped."""
    return unmapped_course_claim(email) is not None


# ------------------------------------------------------------------ reference
def ensure_reference_data(db, default_schedule_college="CITCS",
                          demo_course_code="BSIT", demo_mode=True):
    """Insert the three colleges, seven courses and the first schedule.

    Safe to call on every startup: ``INSERT OR IGNORE`` keeps administrator
    edits (including the active schedule's college) intact.  Existing student
    rows are backfilled from their stored institutional email; in demo mode
    only, legacy addresses without a course identifier get the configured demo
    course so the historical demo accounts keep working.
    """
    default_college = normalize_code(default_schedule_college)
    if default_college not in COLLEGE_CODES:
        default_college = "CITCS"
    demo_code = normalize_code(demo_course_code)
    if demo_code not in COURSE_CODES:
        demo_code = "BSIT"

    with transaction(db, immediate=True):
        for college in COLLEGES:
            db.execute(
                "INSERT OR IGNORE INTO colleges (code, name, sort_order) VALUES (?,?,?)",
                (college["code"], college["name"], college["sort_order"]),
            )
        for course in COURSES:
            college = db.execute(
                "SELECT id FROM colleges WHERE code = ?", (course["college"],)
            ).fetchone()
            if college is None:
                continue
            db.execute(
                """INSERT OR IGNORE INTO courses
                   (code, name, college_id, email_identifier, sort_order)
                   VALUES (?,?,?,?,?)""",
                (course["code"], course["name"], college[0],
                 course["code"].lower(), course["sort_order"]),
            )

        first = db.execute("SELECT id FROM schedules ORDER BY id LIMIT 1").fetchone()
        if first is None:
            college = db.execute(
                "SELECT id FROM colleges WHERE code = ?", (default_college,)
            ).fetchone()
            if college is not None:
                db.execute(
                    """INSERT INTO schedules (name, college_id, created_at)
                       VALUES (?,?,?)""",
                    (f"{default_college} election schedule", college[0],
                     "2026-01-01T00:00:00+00:00"),
                )

        active = db.execute(
            "SELECT value FROM election_info WHERE key = 'active_schedule_id'"
        ).fetchone()
        active_id = None
        if active:
            try:
                active_id = int(str(active[0]).strip())
            except (TypeError, ValueError):
                active_id = None
        valid_active = None
        if active_id is not None:
            valid_active = db.execute(
                "SELECT id FROM schedules WHERE id = ?", (active_id,)
            ).fetchone()
        if valid_active is None:
            first = db.execute("SELECT id FROM schedules ORDER BY id LIMIT 1").fetchone()
            if first is not None:
                db.execute(
                    """INSERT INTO election_info (key, value) VALUES ('active_schedule_id', ?)
                       ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                    (str(first[0]),),
                )

        # Repair/normalise every student from the trusted stored email. A
        # course claim in the address (``student_bsit@`` or
        # ``<name>_bsit@``) is authoritative: a mapped claim corrects the stored
        # course (including BSBA, which belongs to CAS), while an unmapped one
        # (e.g. UNKNOWN) clears any course previously coerced by an older
        # demo-mode build. Only addresses with no course claim at all may
        # keep/be given the legacy demo course.
        students = db.execute(
            "SELECT id, email, course_id FROM users WHERE role = 'student'"
        ).fetchall()
        for student in students:
            email = student[1] or ""
            if unmapped_course_claim(email):
                # Deny unmapped claims such as student_unknown@ or
                # <name>_bsxyz@ instead of inheriting the demo course.
                if student[2] is not None:
                    db.execute(
                        "UPDATE users SET course_id = NULL WHERE id = ?",
                        (student[0],),
                    )
                continue
            claim = course_claim_from_email(email)
            if claim:
                code = claim
            else:
                if student[2] is not None:
                    continue
                code = demo_code if demo_mode else None
            if code is None:
                continue
            course = db.execute("SELECT id FROM courses WHERE code = ?", (code,)).fetchone()
            if course is not None and course[0] != student[2]:
                db.execute(
                    "UPDATE users SET course_id = ? WHERE id = ?",
                    (course[0], student[0]),
                )


def list_colleges(db):
    return [dict(row) for row in db.execute(
        "SELECT id, code, name FROM colleges ORDER BY sort_order, code"
    ).fetchall()]


def get_college(db, code):
    row = db.execute(
        "SELECT id, code, name FROM colleges WHERE code = ? COLLATE NOCASE",
        (normalize_code(code),),
    ).fetchone()
    return dict(row) if row else None


def list_courses(db, college_code=None):
    sql = """SELECT c.id, c.code, c.name, c.email_identifier, c.college_id,
                    co.code AS college_code, co.name AS college_name
             FROM courses c JOIN colleges co ON co.id = c.college_id"""
    params = ()
    if college_code:
        sql += " WHERE co.code = ? COLLATE NOCASE"
        params = (normalize_code(college_code),)
    sql += " ORDER BY c.sort_order, c.code"
    return [dict(row) for row in db.execute(sql, params).fetchall()]


def get_course(db, code):
    row = db.execute(
        """SELECT c.id, c.code, c.name, c.email_identifier, c.college_id,
                  co.code AS college_code, co.name AS college_name
           FROM courses c JOIN colleges co ON co.id = c.college_id
           WHERE c.code = ? COLLATE NOCASE""",
        (normalize_code(code),),
    ).fetchone()
    return dict(row) if row else None


def get_course_by_id(db, course_id):
    if not course_id:
        return None
    row = db.execute(
        """SELECT c.id, c.code, c.name, c.college_id,
                  co.code AS college_code, co.name AS college_name
           FROM courses c JOIN colleges co ON co.id = c.college_id
           WHERE c.id = ?""",
        (course_id,),
    ).fetchone()
    return dict(row) if row else None


# ------------------------------------------------------------------ schedules
def list_schedules(db):
    return [dict(row) for row in db.execute(
        """SELECT s.id, s.name, s.college_id, s.created_at,
                  co.code AS college_code, co.name AS college_name
           FROM schedules s JOIN colleges co ON co.id = s.college_id
           ORDER BY s.id"""
    ).fetchall()]


def get_schedule(db, schedule_id):
    if not schedule_id:
        return None
    row = db.execute(
        """SELECT s.id, s.name, s.college_id, s.created_at,
                  co.code AS college_code, co.name AS college_name
           FROM schedules s JOIN colleges co ON co.id = s.college_id
           WHERE s.id = ?""",
        (schedule_id,),
    ).fetchone()
    return dict(row) if row else None


def get_active_schedule(db):
    """Read the active schedule's college from the database, never the request."""
    row = db.execute(
        "SELECT value FROM election_info WHERE key = 'active_schedule_id'"
    ).fetchone()
    schedule = None
    if row:
        try:
            schedule = get_schedule(db, int(str(row["value"]).strip()))
        except (TypeError, ValueError):
            schedule = None
    if schedule is None:
        first = db.execute("SELECT id FROM schedules ORDER BY id LIMIT 1").fetchone()
        if first:
            schedule = get_schedule(db, first["id"])
    return schedule


def course_allowed_for_schedule(db, course_id, schedule_id):
    if not course_id or not schedule_id:
        return False
    row = db.execute(
        """SELECT 1 FROM courses c
           JOIN schedules s ON s.college_id = c.college_id
           WHERE c.id = ? AND s.id = ?""",
        (course_id, schedule_id),
    ).fetchone()
    return row is not None


def resolve_student_course(db, user, demo_mode=False, demo_course_code="BSIT"):
    """Return the trusted course for a stored student row, or ``None``.

    The institutional email saved in the database is authoritative: a mapped
    course claim (``student_bsit@`` or ``<name>_bsit@``, including BSBA) is
    resolved through the ``courses`` table, while an unmapped claim such as
    ``<name>_bsxyz@`` fails closed. Only addresses with no course claim at all
    may use the stored ``course_id`` (legacy accounts), and only while demo
    mode is enabled.
    """
    email = user.get("email") or ""
    if unmapped_course_claim(email):
        return None

    claim = course_claim_from_email(email)
    if claim:
        return get_course(db, claim)

    if not demo_mode:
        return None
    stored = get_course_by_id(db, user.get("course_id"))
    if stored is not None:
        return stored
    return get_course(db, demo_course_code)


def access_error_for_course(db, course_id, schedule=None):
    """Single source of truth for the schedule/college decision.

    ``course_id`` must come from a trusted database row (never a form field or
    an unvalidated email token). The active schedule and its college are read
    from the database inside this call, so an administrator's change takes
    effect on the very next request without relying on session state.
    """
    schedule = schedule if schedule is not None else get_active_schedule(db)
    if schedule is None:
        return "No schedule is configured. Ask an administrator to assign a college to the schedule."
    if not course_id or not course_allowed_for_schedule(db, course_id, schedule["id"]):
        return ACCESS_DENIED_MESSAGE
    return None


def create_schedule(db, name, college_code):
    college = get_college(db, college_code)
    if college is None:
        raise ValueError("Choose one of the three supported colleges.")
    label = (name or "").strip()[:120] or f"{college['code']} election schedule"
    with transaction(db, immediate=True):
        cur = db.execute(
            "INSERT INTO schedules (name, college_id, created_at) VALUES (?,?,?)",
            (label, college["id"], "2026-01-01T00:00:00+00:00"),
        )
        return cur.lastrowid


def update_schedule(db, schedule_id, college_code, name=None):
    college = get_college(db, college_code)
    if college is None:
        raise ValueError("Choose one of the three supported colleges.")
    if get_schedule(db, schedule_id) is None:
        raise ValueError("That schedule does not exist.")
    with transaction(db, immediate=True):
        if name is None:
            db.execute(
                "UPDATE schedules SET college_id = ? WHERE id = ?",
                (college["id"], schedule_id),
            )
        else:
            db.execute(
                "UPDATE schedules SET name = ?, college_id = ? WHERE id = ?",
                ((name or "").strip()[:120] or f"{college['code']} election schedule",
                 college["id"], schedule_id),
            )


def set_active_schedule(db, schedule_id):
    if get_schedule(db, schedule_id) is None:
        raise ValueError("That schedule does not exist.")
    with transaction(db, immediate=True):
        db.execute(
            """INSERT INTO election_info (key, value) VALUES ('active_schedule_id', ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (str(schedule_id),),
        )


def delete_schedule(db, schedule_id):
    """Delete an inactive schedule.

    The active schedule is protected so the app always has a college source of
    truth for login checks. An administrator must activate another schedule
    first; ballots and students are not affected by this delete.
    """
    schedule = get_schedule(db, schedule_id)
    if schedule is None:
        raise ValueError("That schedule does not exist.")
    active = get_active_schedule(db)
    if active and active["id"] == schedule["id"]:
        raise ValueError(
            "The active schedule cannot be deleted. Make another schedule active first."
        )
    with transaction(db, immediate=True):
        db.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
