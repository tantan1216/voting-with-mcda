import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for
from flask.sessions import SecureCookieSessionInterface

from config import Config
from database import database
from database.models import (countdown_text, election_open_from_info, get_election_info,
                             parse_closing_time)
from database.seed import seed
from nlp.llm_source_review import llm_status
from services import college_access


def readable_datetime(value):
    """Format a stored UTC ISO timestamp as readable local date and time."""
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone()
    return f"{moment:%B} {moment.day}, {moment.year} at {moment:%I:%M %p}"


class RememberMeSessionInterface(SecureCookieSessionInterface):
    """Give "remember me" sessions a longer cookie than an idle session.

    The lifetime is read from the session itself: a remembered student stays
    signed in for ``REMEMBER_ME_DAYS``, while everyone else keeps the short
    ``SESSION_LIFETIME_MINUTES`` idle timeout.
    """

    def get_expiration_time(self, app, session):
        if not session.permanent:
            return None
        days = session.get("remember_days")
        if days:
            return datetime.now(timezone.utc) + timedelta(days=int(days))
        return datetime.now(timezone.utc) + app.permanent_session_lifetime


def _check_secret_key(app):
    """Refuse to run with the public development key outside demo mode."""
    secret = str(app.config.get("SECRET_KEY") or "")
    if secret == Config.DEFAULT_SECRET_KEY:
        if not app.config.get("DEMO_AUTH_MODE"):
            raise RuntimeError(
                "Refusing to start with the development SECRET_KEY while "
                "DEMO_AUTH_MODE is off. Set SECRET_KEY in the environment or in "
                "instance/local_settings.json."
            )
        app.logger.warning(
            "SECRET_KEY is the development default, so session cookies can be "
            "forged. Set a real SECRET_KEY before deploying."
        )
    elif len(secret) < 32:
        app.logger.warning(
            "SECRET_KEY is shorter than 32 characters. Use a long random value."
        )


def _check_college_config(app):
    """Reject misconfigured college/course defaults at startup."""
    from services import college_access as access

    college = access.normalize_code(app.config.get("DEFAULT_SCHEDULE_COLLEGE", "CITCS"))
    course = access.normalize_code(app.config.get("DEMO_STUDENT_COURSE", "BSIT"))
    if college not in access.COLLEGE_CODES:
        raise RuntimeError(
            "DEFAULT_SCHEDULE_COLLEGE must be one of CAS, CCJ or CITCS."
        )
    if course not in access.COURSE_CODES:
        raise RuntimeError(
            "DEMO_STUDENT_COURSE must be one of the configured course identifiers."
        )
    if access.college_code_for_course(course) != college:
        app.logger.warning(
            "DEMO_STUDENT_COURSE %s does not belong to DEFAULT_SCHEDULE_COLLEGE %s; "
            "demo sign-in will be denied by the college check.",
            course, college,
        )


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    app.session_interface = RememberMeSessionInterface()

    _check_secret_key(app)
    _check_college_config(app)

    database_folder = os.path.dirname(app.config["DATABASE_PATH"])
    if database_folder:
        os.makedirs(database_folder, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    app.add_template_filter(readable_datetime)  

    # Create tables and (only if empty) load the fictional demo data.
    # Reference data (colleges/courses/schedules) is migrated on every startup,
    # even when the demo content already exists.
    seed(
        app.config["DATABASE_PATH"],
        demo_mode=app.config["DEMO_AUTH_MODE"],
        default_schedule_college=app.config.get("DEFAULT_SCHEDULE_COLLEGE", "CITCS"),
        demo_course_code=app.config.get("DEMO_STUDENT_COURSE", "BSIT"),
    )
    database.init_app(app)

    from routes.admin import bp as admin_bp
    from routes.auth import bp as auth_bp
    from routes.candidates import bp as candidates_bp
    from routes.questionnaire import bp as questionnaire_bp
    from routes.recommendations import bp as recommendations_bp
    from routes.registration import bp as registration_bp
    from routes.results import bp as results_bp
    from routes.vote import bp as vote_bp

    for bp in (auth_bp, registration_bp, candidates_bp, vote_bp, results_bp, admin_bp,
               questionnaire_bp, recommendations_bp):
        app.register_blueprint(bp)

    # ------------------------------------------------------------- CSRF
    def csrf_token():
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_hex(16)
        return session["_csrf"]

    @app.before_request
    def protect_against_csrf():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
            expected = session.get("_csrf", "")
            if not expected or not hmac.compare_digest(str(sent), expected):
                abort(400, description="Security token missing or invalid. Please reload the page and try again.")

    # ------------------------------------ college/schedule access control
    @app.before_request
    def enforce_schedule_college_access():
        # Login and logout must remain reachable so a denied student can sign
        # in with the correct account or end the current session.
        if request.endpoint in ("static", "auth.login", "auth.logout"):
            return
        if session.get("role") != "student":
            return
        from routes.auth import schedule_access_error

        error = schedule_access_error(database.get_db(), session)
        if error:
            csrf = session.get("_csrf")
            session.clear()
            if csrf:
                session["_csrf"] = csrf
            category = (
                "access_denied"
                if error == college_access.ACCESS_DENIED_MESSAGE
                else "error"
            )
            flash(error, category)
            abort(403, description=error)

    # ------------------------------------------------- template context
    @app.context_processor
    def inject_globals():
        try:
            db = database.get_db()
            info = get_election_info(db)
            is_open = election_open_from_info(info)
            active_schedule = college_access.get_active_schedule(db)
        except sqlite3.Error:
            info = {}
            is_open = True
            active_schedule = None
        closes_at = (info.get("voting_closes_at") or "").strip()
        closes_moment = parse_closing_time(closes_at)
        if closes_moment is None:
            closes_state = ""
        elif closes_moment <= datetime.now():
            closes_state = "is-passed"
        elif closes_moment - datetime.now() <= timedelta(hours=1):
            closes_state = "is-soon"
        else:
            closes_state = "is-upcoming"
        return {
            "csrf_token": csrf_token,
            "election": {
                "title": info.get("title", app.config["ELECTION_TITLE"]),
                "status": "Voting open" if is_open else "Voting closed",
                "university": info.get("university", app.config["UNIVERSITY_NAME"]),
                "voting_period": info.get("voting_period", ""),
                "open": is_open,
                "closes_at": closes_at,
                "closes_display": (
                    f"{closes_moment:%B} {closes_moment.day}, {closes_moment.year} "
                    f"at {closes_moment:%I:%M %p}" if closes_moment else ""
                ),
                "closes_remaining": countdown_text(closes_at),
                "closes_state": closes_state,
            },
            "schedule": active_schedule,
            "institutional_email_domain": app.config["INSTITUTIONAL_EMAIL_DOMAIN"],
            "disclaimer": app.config["DISCLAIMER"],
            "min_evidence_coverage": app.config["MIN_EVIDENCE_COVERAGE"],
            "ai_source_review_enabled": llm_status(app.config)["enabled"],
            "role": session.get("role"),
            "voter_ref": session.get("voter_ref"),
            "demo_mode": app.config["DEMO_AUTH_MODE"],
            "remember_me_days": app.config.get("REMEMBER_ME_DAYS", 0),
        }

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Cache-Control"] = "no-store" if request.endpoint != "static" else resp.headers.get("Cache-Control", "")
        return resp

    # --------------------------------------------------------- errors
    @app.errorhandler(400)
    def bad_request(err):
        return render_template("error.html", code=400, message=getattr(err, "description", "Bad request.")), 400

    @app.errorhandler(403)
    def forbidden(err):
        message = getattr(err, "description", None) or "You do not have access to this page."
        return render_template("error.html", code=403, message=message), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, message="We could not find that page."), 404

    @app.errorhandler(413)
    def too_large(_err):
        return render_template("error.html", code=413, message="That file is too large (maximum 2 MB)."), 413

    @app.errorhandler(500)
    def server_error(_err):
        return render_template("error.html", code=500, message="Something went wrong on our side."), 500

    @app.route("/")
    def index():
        if session.get("role"):
            return redirect(url_for("admin.dashboard") if session["role"] == "admin" else url_for("candidates.dashboard"))
        return redirect(url_for("auth.login"))

    return app


if __name__ == "__main__":
    # debug=True is for local development only.
    create_app().run(debug=True)
