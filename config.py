"""Application configuration."""
import json
import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _load_local_settings():
    """Load optional secrets from ``instance/local_settings.json``.

    The ``instance/`` folder is already ignored by version control, so this is
    a safer place for an API key than editing this file. The file is optional;
    missing or invalid files simply fall back to environment variables.
    """
    path = os.path.join(BASE_DIR, "instance", "local_settings.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items() if key.isupper()}


_LOCAL_SETTINGS = _load_local_settings()


def _as_bool(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Config:
    # The development placeholder. create_app() refuses to start with this value
    # when DEMO_AUTH_MODE is off, because a known key means anyone can forge an
    # administrator session cookie.
    DEFAULT_SECRET_KEY = "dev-only-change-me"
    # Set SECRET_KEY in the environment or instance/local_settings.json for any
    # real deployment. It also protects the one-way voter keys stored with each
    # ballot.
    SECRET_KEY = (
        _LOCAL_SETTINGS.get("SECRET_KEY")
        or os.environ.get("SECRET_KEY")
        or DEFAULT_SECRET_KEY
    )
    DATABASE_PATH = os.environ.get(
        "DATABASE_PATH", os.path.join(BASE_DIR, "instance", "election.db")
    )
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "images", "candidates")
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB uploads
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    UNIVERSITY_NAME = "Demo University"
    ELECTION_TITLE = "Student Elections 2026–2027"

    # Demo authentication: clearly labelled, no real student credentials.
    DEMO_AUTH_MODE = True
    DEMO_ADMIN_NUMBER = "ADMIN-001"
    DEMO_ADMIN_PASSWORD = "admin-demo-123"
    DEMO_STUDENT_PASSWORD = "demo123"
    # Demo logins that do not present an institutional email use this course.
    # It must belong to DEFAULT_SCHEDULE_COLLEGE or demo sign-in will be denied
    # by the same server-side college check used for real accounts.
    DEMO_STUDENT_COURSE = _LOCAL_SETTINGS.get(
        "DEMO_STUDENT_COURSE", os.environ.get("DEMO_STUDENT_COURSE", "BSIT")
    ).strip().upper()
    # College assigned to the first schedule created in a fresh database.
    DEFAULT_SCHEDULE_COLLEGE = _LOCAL_SETTINGS.get(
        "DEFAULT_SCHEDULE_COLLEGE", os.environ.get("DEFAULT_SCHEDULE_COLLEGE", "CITCS")
    ).strip().upper()

    # ------------------------------------------------------- registration
    # Only official PLMUN student email addresses may create an account.
    INSTITUTIONAL_EMAIL_DOMAIN = _LOCAL_SETTINGS.get(
        "INSTITUTIONAL_EMAIL_DOMAIN",
        os.environ.get("INSTITUTIONAL_EMAIL_DOMAIN", "plmun.edu.ph"),
    ).strip().lower()
    PASSWORD_MIN_LENGTH = _as_int(
        _LOCAL_SETTINGS.get("PASSWORD_MIN_LENGTH", os.environ.get("PASSWORD_MIN_LENGTH")), 8
    )
    PASSWORD_MAX_LENGTH = 128

    OTP_LENGTH = 6
    OTP_TTL_MINUTES = _as_int(
        _LOCAL_SETTINGS.get("OTP_TTL_MINUTES", os.environ.get("OTP_TTL_MINUTES")), 5
    )
    OTP_MAX_ATTEMPTS = _as_int(
        _LOCAL_SETTINGS.get("OTP_MAX_ATTEMPTS", os.environ.get("OTP_MAX_ATTEMPTS")), 5
    )
    OTP_RESEND_COOLDOWN_SECONDS = _as_int(
        _LOCAL_SETTINGS.get(
            "OTP_RESEND_COOLDOWN_SECONDS", os.environ.get("OTP_RESEND_COOLDOWN_SECONDS")
        ),
        60,
    )
    OTP_MAX_SENDS_PER_WINDOW = _as_int(
        _LOCAL_SETTINGS.get(
            "OTP_MAX_SENDS_PER_WINDOW", os.environ.get("OTP_MAX_SENDS_PER_WINDOW")
        ),
        5,
    )
    OTP_SEND_WINDOW_MINUTES = _as_int(
        _LOCAL_SETTINGS.get(
            "OTP_SEND_WINDOW_MINUTES", os.environ.get("OTP_SEND_WINDOW_MINUTES")
        ),
        60,
    )

    # -------------------------------------------------------- email (SMTP)
    # Configure these to deliver real verification emails. When they are left
    # empty in demo mode, messages are written to instance/mail_outbox instead
    # of being sent. A real deployment must set DEMO_AUTH_MODE=0 and configure
    # SMTP; the application refuses to pretend an email was delivered.
    SMTP_HOST = _LOCAL_SETTINGS.get("SMTP_HOST", os.environ.get("SMTP_HOST", ""))
    SMTP_PORT = _as_int(
        _LOCAL_SETTINGS.get("SMTP_PORT", os.environ.get("SMTP_PORT")), 587
    )
    SMTP_USERNAME = _LOCAL_SETTINGS.get(
        "SMTP_USERNAME", os.environ.get("SMTP_USERNAME", "")
    )
    SMTP_PASSWORD = _LOCAL_SETTINGS.get(
        "SMTP_PASSWORD", os.environ.get("SMTP_PASSWORD", "")
    )
    SMTP_USE_TLS = _as_bool(
        _LOCAL_SETTINGS.get("SMTP_USE_TLS", os.environ.get("SMTP_USE_TLS")), True
    )
    SMTP_USE_SSL = _as_bool(
        _LOCAL_SETTINGS.get("SMTP_USE_SSL", os.environ.get("SMTP_USE_SSL")), False
    )
    SMTP_TIMEOUT = _as_int(
        _LOCAL_SETTINGS.get("SMTP_TIMEOUT", os.environ.get("SMTP_TIMEOUT")), 15
    )
    MAIL_FROM = _LOCAL_SETTINGS.get(
        "MAIL_FROM",
        os.environ.get("MAIL_FROM", "no-reply@plmun.edu.ph"),
    )
    MAIL_FROM_NAME = _LOCAL_SETTINGS.get(
        "MAIL_FROM_NAME", os.environ.get("MAIL_FROM_NAME", "PLMUN Voting System")
    )
    MAIL_SUPPRESS_SEND = _as_bool(
        _LOCAL_SETTINGS.get(
            "MAIL_SUPPRESS_SEND", os.environ.get("MAIL_SUPPRESS_SEND")
        ),
        default=DEMO_AUTH_MODE and not (SMTP_HOST or "").strip(),
    )
    MAIL_OUTBOX_DIR = os.path.join(BASE_DIR, "instance", "mail_outbox")

    # Decision-support settings. A candidate needs evidence covering at least
    # this share of the voter's chosen importance before a score is shown.
    MIN_EVIDENCE_COVERAGE = float(os.environ.get("MIN_EVIDENCE_COVERAGE", "0.5"))

    # Optional LLM second opinion for the evidence-source checker. The offline
    # rule checker always runs; the model is only used when a key is present.
    # Set AI_SOURCE_REVIEW=0 to disable the model while keeping the rules.
    # Values are read from instance/local_settings.json first, then the
    # environment, so a local key never has to live in this tracked file.
    AI_SOURCE_REVIEW = _LOCAL_SETTINGS.get(
        "AI_SOURCE_REVIEW", os.environ.get("AI_SOURCE_REVIEW", "auto")
    )
    LLM_API_KEY = (
        _LOCAL_SETTINGS.get("LLM_API_KEY")
        or os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY", "")
    )
    LLM_BASE_URL = _LOCAL_SETTINGS.get(
        "LLM_BASE_URL", os.environ.get("LLM_BASE_URL", "")
    )
    LLM_MODEL = _LOCAL_SETTINGS.get(
        "LLM_MODEL", os.environ.get("LLM_MODEL", "")
    )
    LLM_TIMEOUT = float(_LOCAL_SETTINGS.get(
        "LLM_TIMEOUT", os.environ.get("LLM_TIMEOUT", "12")
    ))
    LLM_MAX_TOKENS = int(_LOCAL_SETTINGS.get(
        "LLM_MAX_TOKENS", os.environ.get("LLM_MAX_TOKENS", "700")
    ))

    # ------------------------------------------------------- session cookie
    # The session is a signed (not encrypted) Flask cookie. These flags keep it
    # out of JavaScript, off cross-site requests, and out of plain-text HTTP.
    SESSION_COOKIE_NAME = (
        _LOCAL_SETTINGS.get("SESSION_COOKIE_NAME")
        or os.environ.get("SESSION_COOKIE_NAME")
        or "plmun_session"
    )
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_PATH = "/"
    # Enable this when the site is served over HTTPS so the session cookie is
    # never sent over a plain-text connection.
    SESSION_COOKIE_SECURE = _as_bool(
        _LOCAL_SETTINGS.get("SESSION_COOKIE_SECURE",
                            os.environ.get("SESSION_COOKIE_SECURE")),
        default=False,
    )
    # Idle timeout: the cookie is re-issued on every request, so a session dies
    # after this many minutes without activity (useful on shared/kiosk PCs).
    SESSION_LIFETIME_MINUTES = max(1, _as_int(
        _LOCAL_SETTINGS.get(
            "SESSION_LIFETIME_MINUTES", os.environ.get("SESSION_LIFETIME_MINUTES")
        ),
        30,
    ))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_LIFETIME_MINUTES)
    SESSION_REFRESH_EACH_REQUEST = True
    # "Remember me" keeps a student signed in for this many days instead of the
    # short idle timeout above. Set REMEMBER_ME_DAYS=0 to turn the option off.
    REMEMBER_ME_DAYS = max(0, _as_int(
        _LOCAL_SETTINGS.get("REMEMBER_ME_DAYS", os.environ.get("REMEMBER_ME_DAYS")),
        30,
    ))

    DISCLAIMER = (
        "This is a demonstration voting and decision-support system. Ballots are "
        "stored with a one-way voter key so each student can vote once per "
        "position, without storing the student number alongside the ballot. "
        "Recommendation compatibility scores are non-binding decision support: "
        "they are not votes and do not affect the election tally."
    )
