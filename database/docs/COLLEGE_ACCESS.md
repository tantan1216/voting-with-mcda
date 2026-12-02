# Institutional email login with college-based schedule access

This document describes the college/course access control layer added to the
existing Flask + SQLite election app. It reuses the current registration, OTP
verification, scrypt password hashing, CSRF protection, rate limiting and
session-cookie settings; it does not replace them.

## 1. What changed

| Area | Files |
|---|---|
| College/course reference data and access checks | `services/college_access.py` |
| Schema + automatic migration | `database/models.py`, `database/seed.py` |
| Registration derives the course from the email | `services/registration.py`, `routes/registration.py` |
| Login validates identity, course and schedule college | `routes/auth.py` |
| Every student request re-checks the active schedule's college | `app.py` |
| Admin dropdown, schedule create/edit/activate/delete | `routes/admin.py`, `templates/admin/election.html` |
| Updated login/registration/admin screens | `templates/login.html`, `templates/register.html`, `templates/admin/dashboard.html` |
| Integration/security tests | `tests/test_college_access.py` |

The existing "schedule" in this application is the election window stored in
`election_info` (`voting_period`, `voting_closes_at`, `voting_status`). Rather
than duplicating it, a new `schedules` table stores only the **college assigned
to a schedule**, and `election_info['active_schedule_id']` points at the active
row. There is still one election; administrators may create additional named
schedules and switch which one is active.

## 2. College and course mapping

| College | Code | Courses (email identifier) |
|---|---|---|
| College of Arts and Science | `CAS` | BSPSY (`student_bspsy@…`), BACOM (`student_bacom@…`), BAPOL (`student_bapol@…`), BSBA (`student_bsba@…`) |
| College of Criminal Justice | `CCJ` | BSCRIM (`student_bscrim@…`) |
| College of Information Technology and Computer Studies | `CITCS` | BSIT (`student_bsit@…`), BSCS (`student_bscs@…`), ACT (`student_act@…`) |

The mapping lives in `services/college_access.py` and is mirrored into the
`colleges`/`courses` tables on startup. The college dropdown is generated from
`colleges`, so it contains **only** `CAS`, `CCJ` and `CITCS` — never a course.

The official domain is configurable. The default is `plmun.edu.ph`, matching the
existing app. To use the example domain from the requirements, set:

```powershell
$env:INSTITUTIONAL_EMAIL_DOMAIN = "institution.edu"
python app.py
```

The exact local part `student_<course>` is required. Look-alike addresses such
as `student_bsit.1@…`, `student_bsit@sub.plmun.edu.ph` and
`student_bsit@plmun.edu.ph.evil.example` are rejected.

## 3. Database changes

The migration runs automatically the next time the app starts (through
`database.models.init_schema` / `database.seed`). It is additive: existing
users, ballots, candidates and election settings are preserved.

For reference, this is the equivalent SQL:

```sql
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
    college_id INTEGER NOT NULL REFERENCES colleges(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    email_identifier TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    college_id INTEGER NOT NULL REFERENCES colleges(id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    created_at TEXT
);

ALTER TABLE users ADD COLUMN course_id INTEGER
    REFERENCES courses(id) ON UPDATE CASCADE ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_courses_college ON courses(college_id);
CREATE INDEX IF NOT EXISTS idx_schedules_college ON schedules(college_id);
CREATE INDEX IF NOT EXISTS idx_users_course ON users(course_id);

-- The active schedule is a key in the existing election_info table.
INSERT OR IGNORE INTO election_info (key, value) VALUES ('active_schedule_id', '1');
```

Seed rows: the three colleges, the eight courses listed above, and one schedule
(`CITCS election schedule` by default). Existing student rows are backfilled
from their stored institutional email; legacy demo addresses without a course
identifier are assigned `DEMO_STUDENT_COURSE` only while `DEMO_AUTH_MODE` is on.
In production those accounts must be re-registered with a course email or
assigned a course by an administrator.

## 4. Login workflow enforced by the server

1. Student submits institutional email (preferred) or Student ID Number and
   password. A single email form field is used; `student_number` remains as a
   compatibility alias.
2. `services.registration.is_institutional_email` validates format and the
   exact configured domain.
3. `college_access.resolve_student_course` derives the authoritative course from
   the **stored database email** (not from a form value). It recognises both
   `student_<course>@…` and the real `<name>_<course>@…` format, maps the token
   through the `courses` table, and fails closed for unmapped claims such as
   `student_xyz@…`. `BSBA` is a mapped CAS course, so
   `peraltarhian_bsba@…` resolves to CAS; a stale `course_id` previously
   coerced to BSIT by demo mode is never trusted.
4. The password is checked with the existing scrypt hash. If the account is not
   OTP-verified, it is sent to the verification page and no session is granted.
5. The course derived from the stored email is repaired onto the user row so
   later database reads agree; no browser-supplied course/college is accepted.
6. The active schedule's `college_id` is read from the database and joined to
   `courses.college_id`. If the colleges differ, login is denied. The exact
   server-side message is shown in the response and in the browser pop-up:

   > Access Denied! Your registered course does not belong to the college
   > assigned to this voting schedule.

7. Only after all checks pass is the session rotated: `session.clear()`, a new
   random `sid`, and the role, voter key, user id, course id and schedule id are
   stored.
8. `app.py`'s `before_request` hook repeats the database check on **every**
   student request, so changing the schedule's college immediately revokes
   students of the old college — even if they already had a valid cookie.

Extra `college_code`, `course_id` or `schedule_id` fields inserted into a
request are ignored. The selected schedule is always resolved from
`election_info` in the database.

## 5. Admin dashboard behavior

1. Log in at `/admin/login` with `ADMIN-001` / `admin-demo-123` (demo).
2. Open **Election settings** (`/admin/election`).
3. In *Election details*, choose **College / Department**: `CAS`, `CCJ` or
   `CITCS`, then **Save details**. The selected code is written to the active
   `schedules` row in the same database transaction as the other settings.
4. The **Schedules and college access** card lists schedules, lets you create
   another named schedule with a college, make one active, and delete an
   inactive schedule. New schedules start inactive, so there is no
   "Activate now" checkbox. The active schedule is locked from deletion until
   another schedule is activated. Only an administrator can change these values.
5. The admin home and election pages display the active college so the current
   restriction is visible.

## 6. Step-by-step manual test

Use a clean database for the clearest result:
`python -m database.seed --reset` (or point `DATABASE_PATH` at a temporary file).

1. **Admin sets CITCS.** Log in as admin, open Election settings, select
   `CITCS – College of Information Technology and Computer Studies`, save.
2. **Register a CITCS student.** Log out, open Register, use
   `student_bsit@plmun.edu.ph` (or `student_bscs@…` / `student_act@…`), an 8-digit
   Student ID and a password of at least 8 characters.
3. **Verify the email.** The 6-digit code is written to `instance/mail_outbox/`
   in demo mode (or captured in tests). Enter it on `/verify-email`. The account
   is not usable before this step.
4. **Allowed login.** Log in with that email and password. The student
   dashboard should load.
5. **Register a CAS student.** Repeat with `student_bspsy@plmun.edu.ph`
   (or `student_bacom@…` / `student_bapol@…`).
6. **Denied login.** With CITCS still active, try to log in as the CAS student.
   A **Course not scheduled** pop-up shows the exact message from section 4,
   and no session is created. Repeat for `student_bscrim@…` (CCJ).
7. **BSBA on CITCS.** Registering `student_bsba@plmun.edu.ph` (or
   `peraltarhian_bsba@plmun.edu.ph`) succeeds, but login is denied while CITCS
   is active because BSBA belongs to CAS. A legacy account whose stored
   `course_id` was coerced to BSIT is also denied: the course is re-derived
   from its stored BSBA email at startup and on every login.
8. **Switch the college.** As admin, set the active schedule to `CAS`. The CAS
   student and the BSBA student can now log in; the CITCS student is denied. A
   CITCS student who was already logged in gets a 403 with the same message on
   the next protected page.
9. **Try tampering.** Add hidden/`POST` fields such as `college_code=CITCS`,
   `course_id=…`, `schedule_id=…` to the CAS-schedule login attempt. The result
   is unchanged: the database still decides access.
10. **Check invalid domains.** `student_bsit@gmail.com`,
    `student_bsit@sub.plmun.edu.ph` and
    `student_bsit@plmun.edu.ph.evil.example` are rejected at login and registration.
11. **Check lockout.** Five failed login attempts for one identifier produce
    "Too many attempts. Please wait a few minutes." for the next 5 minutes.

## 7. Automated tests

```bash
pytest -q
```

The tests in `tests/test_college_access.py` cover the mapping, the three-option
dropdown, admin schedule CRUD, the full course/college access matrix (BSBA is
denied on CITCS and allowed on CAS, in both `student_bsba@…` and
`<name>_bsba@…` formats), Student-ID
login, request tampering, protected-endpoint rejection for a BSBA session,
session revocation after a college change, domain validation, lockout, session
regeneration and production-mode email validation. Existing tests
(registration/OTP, voting, results, migrations, remember-me, NLP) also pass
unchanged.

## 8. Security notes and deployment checklist

- Email ownership is proven by the existing emailed OTP before activation; an
  address string alone never enables an account.
- Passwords remain scrypt-hashed (`generate_password_hash(..., "scrypt")`);
  OTP codes are scrypt-hashed and cleared after verification.
- All new queries use `?` placeholders. College/course values from forms are
  checked against the database before any write.
- Login failures are rate-limited per IP **and** per identifier; OTP and
  registration already had their own sliding-window limits.
- Session cookies are `HttpOnly`, `SameSite=Lax`, signed, and regenerated at
  login. Set `SESSION_COOKIE_SECURE=1` when serving over HTTPS.
- Set a real `SECRET_KEY` (32+ random bytes) and `DEMO_AUTH_MODE=0` in
  production. The app refuses to start with the development key when demo mode
  is off. Configure real SMTP so OTP messages are actually delivered.
- `DEMO_AUTH_MODE=1` intentionally allows the shared demo password and legacy
  personal-style institutional addresses **with no course claim at all**. An
  address that claims an unmapped course (for example `student_xyz@…`) is
  rejected even in demo mode. Demo mode must never be enabled in a real
  deployment.
