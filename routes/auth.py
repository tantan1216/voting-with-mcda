"""Login / logout and server-side college access control.

A browser never tells the server which college or course a student belongs to.
The course is derived from the verified institutional email (or, for accounts
that predate this feature, from the stored email in the database) and the
schedule's college is read from the database on every request.
"""
import hashlib
import hmac
import re
import secrets
import time
from functools import wraps

from flask import (Blueprint, current_app, flash, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash

from database import models
from database.database import get_db
from services import college_access
from services import registration as reg

bp = Blueprint("auth", __name__)

STUDENT_NUMBER_RE = re.compile(r"^[A-Za-z0-9\-]{4,20}$")
_FAILED = {}  # (ip, identifier) -> list of timestamps
MAX_FAILS, WINDOW = 5, 300


def _voter_key(number):
    """One-way key used to enforce one ballot per student without storing the number."""
    return hmac.new(
        current_app.config["SECRET_KEY"].encode("utf-8"),
        number.strip().upper().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("role"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def student_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("role") != "student":
            flash("A student account is required for that page.", "error")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Administrator access required.", "error")
            return redirect(url_for("auth.admin_login"))
        return view(*args, **kwargs)
    return wrapped


# ------------------------------------------------------------- rate limiting
def _lockout_keys(identifier=None):
    keys = [(request.remote_addr or "unknown", "*")]
    if identifier:
        keys.append((request.remote_addr or "unknown", identifier.strip().lower()))
    return keys


def _locked_out(identifier=None):
    now = time.time()
    for key in _lockout_keys(identifier):
        attempts = [stamp for stamp in _FAILED.get(key, []) if now - stamp < WINDOW]
        _FAILED[key] = attempts
        if len(attempts) >= MAX_FAILS:
            return True
    return False


def _record_failure(identifier=None):
    now = time.time()
    for key in _lockout_keys(identifier):
        attempts = [stamp for stamp in _FAILED.get(key, []) if now - stamp < WINDOW]
        attempts.append(now)
        _FAILED[key] = attempts


def reset_login_attempts():
    """Clear in-memory lockouts (used by the test suite)."""
    _FAILED.clear()


# -------------------------------------------------------------- form helpers
def _identifier_from_form():
    """Accept the institutional email as the primary login identifier.

    ``student_number``/``student_id`` are kept as aliases so existing bookmarks
    and the legacy demo sign-in continue to work.
    """
    email = (
        request.form.get("email")
        or request.form.get("institutional_email")
        or ""
    ).strip()
    if email:
        return email
    return (
        request.form.get("student_id")
        or request.form.get("student_number")
        or request.form.get("student_id_number")
        or ""
    ).strip()


def _remember_requested():
    """True when the login form's "remember me" box was ticked."""
    return request.form.get("remember", "").strip().lower() in ("1", "on", "true", "yes")


def _login_page():
    return render_template("login.html", admin=False)


# ------------------------------------------------------------------- session
def _start_student_session(student_id, full_name=None, remember=False, user_id=None,
                           course_id=None, schedule_id=None, is_demo=False,
                           login_identifier=None):
    """Rotate the session and grant the student role for an authorised login."""
    key = _voter_key(student_id)
    session.clear()
    session.permanent = True  # enables the idle timeout / Secure cookie settings
    # A fresh nonce makes every successful login a new session even for cookie
    # sessions (Flask signs but does not encrypt the cookie).
    session["sid"] = secrets.token_urlsafe(18)
    session["role"] = "student"
    session["voter_key"] = key
    session["voter_ref"] = key[:10].upper()
    session["student_id"] = student_id.strip().upper()
    session["full_name"] = (full_name or "").strip()
    session["user_id"] = user_id
    session["course_id"] = course_id
    session["schedule_id"] = schedule_id
    session["is_demo"] = bool(is_demo)
    session["login_identifier"] = login_identifier or student_id
    days = current_app.config.get("REMEMBER_ME_DAYS", 0)
    if remember and days:
        session["remember_days"] = int(days)


# ------------------------------------------------------------ access checks
def schedule_access_error(db, sess):
    """Return an error string when this session may not use the active schedule.

    Called on login and again on every student request. The student's course is
    re-derived from the trusted database row (never the session cookie or a
    request value), and the active schedule's college is re-read from the
    database, so an administrator's change takes effect immediately.
    """
    if sess.get("role") != "student":
        return None

    schedule = college_access.get_active_schedule(db)
    if schedule is None:
        return "No schedule is configured. Ask an administrator to assign a college to the schedule."

    demo_mode = bool(current_app.config.get("DEMO_AUTH_MODE", False))
    demo_code = current_app.config.get("DEMO_STUDENT_COURSE", "BSIT")
    course_id = None

    if sess.get("user_id"):
        user = models.get_user(db, sess["user_id"])
        if not user or user.get("role") != "student" or not user.get("email_verified"):
            return "This account is no longer active. Please log in again."
        course = college_access.resolve_student_course(
            db, user, demo_mode=demo_mode, demo_course_code=demo_code
        )
        if course is None:
            return college_access.ACCESS_DENIED_MESSAGE
        course_id = course["id"]
    elif sess.get("is_demo"):
        course = _demo_course(db)
        if course is None:
            return college_access.ACCESS_DENIED_MESSAGE
        identifier = sess.get("login_identifier") or sess.get("student_id") or ""
        if college_access.unmapped_course_claim(identifier):
            return college_access.ACCESS_DENIED_MESSAGE
        claim = (college_access.course_claim_from_email(identifier)
                 or college_access.course_code_from_email(identifier))
        if claim and claim != course["code"]:
            return college_access.ACCESS_DENIED_MESSAGE
        course_id = course["id"]
    else:
        # A signed cookie alone is not proof of a registered course; fail closed.
        return "This session is no longer valid. Please log in again."

    return college_access.access_error_for_course(db, course_id, schedule)


def _demo_course(db):
    code = current_app.config.get("DEMO_STUDENT_COURSE", "BSIT")
    return college_access.get_course(db, code)


# ------------------------------------------------------------------- login
def _try_login(db, identifier, password, lock_key, is_email):
    """Authenticate one submitted identifier. Returns a Flask response."""
    email = reg.normalize_email(identifier) if is_email else None
    email_course_code = college_access.course_code_from_email(email) if email else None
    user = models.get_user_by_email(db, email) if email else models.get_user_by_student_id(db, identifier)

    if user and user.get("role") == "student":
        if not check_password_hash(user["password_hash"], password):
            _record_failure(lock_key)
            flash("Login failed. Check your institutional email/Student ID Number and password.", "error")
            return _login_page()

        if not user.get("email_verified"):
            # Do not authenticate the account. Drop any previous session
            # identity (but keep the CSRF token) and resume the OTP flow.
            csrf = session.get("_csrf")
            session.clear()
            if csrf:
                session["_csrf"] = csrf
            session["pending_registration_id"] = user["id"]
            session["pending_student_id"] = user["student_id"]
            flash(
                "Your institutional email is not verified yet. Enter the "
                "verification code we sent, or request a new one.",
                "info",
            )
            return redirect(url_for("registration.verify_email"))

        # The stored institutional email is authoritative. A course_id saved by
        # an older demo build may be a guessed BSIT for an unmapped address, so
        # re-derive the course from the trusted database row on every login.
        course = college_access.resolve_student_course(
            db, user,
            demo_mode=bool(current_app.config.get("DEMO_AUTH_MODE", False)),
            demo_course_code=current_app.config.get("DEMO_STUDENT_COURSE", "BSIT"),
        )
        if course is None:
            _record_failure(lock_key)
            flash(college_access.ACCESS_DENIED_MESSAGE, "access_denied")
            return _login_page()
        course_id = course["id"]

        # Keep the stored row consistent with the server-derived course.
        if user.get("course_id") != course_id:
            models.set_user_course(db, user["id"], course_id)

        error = college_access.access_error_for_course(db, course_id)
        if error:
            _record_failure(lock_key)
            flash(error, "access_denied" if error == college_access.ACCESS_DENIED_MESSAGE else "error")
            return _login_page()

        schedule = college_access.get_active_schedule(db)
        _start_student_session(
            user["student_id"], user.get("full_name"),
            remember=_remember_requested(), user_id=user["id"],
            course_id=course_id, schedule_id=schedule["id"] if schedule else None,
            login_identifier=user.get("email") or identifier,
        )
        return redirect(url_for("candidates.dashboard"))

    if user and user.get("role") == "admin":
        flash("Administrators must use the administrator portal.", "error")
        return _login_page()

    if (current_app.config.get("DEMO_AUTH_MODE")
            and password == current_app.config.get("DEMO_STUDENT_PASSWORD")):
        # Even the shared demo password must not turn an unmapped course claim
        # (student_xyz@ or <name>_bsxyz@) into the demo course. A mapped BSBA
        # claim still has to pass the active schedule's college check below.
        if college_access.unmapped_course_claim(identifier):
            _record_failure(lock_key)
            flash(college_access.ACCESS_DENIED_MESSAGE, "access_denied")
            return _login_page()

        claim = (college_access.course_claim_from_email(identifier)
                 or email_course_code)
        course = college_access.get_course(db, claim) if claim else _demo_course(db)
        if course is None:
            flash("That course identifier is not recognised.", "error")
            return _login_page()

        error = college_access.access_error_for_course(db, course["id"])
        if error:
            _record_failure(lock_key)
            flash(error, "access_denied" if error == college_access.ACCESS_DENIED_MESSAGE else "error")
            return _login_page()

        schedule = college_access.get_active_schedule(db)
        _start_student_session(
            identifier, remember=_remember_requested(), course_id=course["id"],
            schedule_id=schedule["id"] if schedule else None, is_demo=True,
            login_identifier=identifier,
        )
        return redirect(url_for("candidates.dashboard"))

    _record_failure(lock_key)
    flash(
        "Login failed. Use your registered institutional email and password, "
        "or the demo credentials shown on this page.",
        "error",
    )
    return _login_page()


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = _identifier_from_form()
        password = request.form.get("password", "")
        lock_key = identifier.strip().lower()

        if _locked_out(lock_key):
            flash("Too many attempts. Please wait a few minutes.", "error")
        elif not identifier:
            flash("Enter your institutional email address or Student ID Number.", "error")
        elif "@" in identifier:
            if not reg.is_institutional_email(identifier):
                _record_failure(lock_key)
                flash(
                    f"Use your official @{reg.institutional_domain()} institutional "
                    "email address.", "error",
                )
            else:
                return _try_login(get_db(), identifier, password, lock_key, is_email=True)
        elif not STUDENT_NUMBER_RE.match(identifier):
            flash(
                "Enter a valid institutional email address or a Student ID Number "
                "(4-20 letters, digits or hyphens).", "error",
            )
        elif identifier.upper().startswith("ADMIN"):
            flash("Administrators must use the administrator portal.", "error")
        else:
            return _try_login(get_db(), identifier, password, lock_key, is_email=False)
    return _login_page()


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        number = _student_id_from_form()
        password = request.form.get("password", "")
        lock_key = number.strip().lower()
        if _locked_out(lock_key):
            flash("Too many attempts. Please wait a few minutes.", "error")
        else:
            row = get_db().execute(
                "SELECT * FROM users WHERE student_id = ? COLLATE NOCASE AND role = 'admin'",
                (number,),
            ).fetchone()
            if row and check_password_hash(row["password_hash"], password):
                session.clear()
                session.permanent = True
                session["sid"] = secrets.token_urlsafe(18)
                session["role"] = "admin"
                session["admin_id"] = row["id"]
                days = current_app.config.get("REMEMBER_ME_DAYS", 0)
                if _remember_requested() and days:
                    session["remember_days"] = int(days)
                return redirect(url_for("admin.dashboard"))
            _record_failure(lock_key)
            flash("Invalid administrator credentials.", "error")
    return render_template("login.html", admin=True)


def _student_id_from_form():
    return (
        request.form.get("student_id")
        or request.form.get("student_number")
        or request.form.get("student_id_number")
        or ""
    ).strip()


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
