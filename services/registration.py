"""Registration validation and one-way OTP helpers.

Raw OTP codes only exist in memory long enough to be emailed. The database
stores a slow hash (Werkzeug scrypt), never the six-digit code itself.
"""
import math
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash

from services import college_access

STUDENT_ID_RE = re.compile(r"^\d{8}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)+$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def normalize_email(value):
    """Trim and lower-case an address so duplicates cannot hide in casing."""
    return (value or "").strip().lower()


def normalize_student_id(value):
    """Student IDs are stored and compared in upper case."""
    return (value or "").strip().upper()


def institutional_domain():
    return current_app.config.get("INSTITUTIONAL_EMAIL_DOMAIN", "plmun.edu.ph").lower()


def is_institutional_email(email):
    """Strict domain check: the part after @ must be exactly the PLMUN domain."""
    email = normalize_email(email)
    if not email or len(email) > 254 or CONTROL_CHARS_RE.search(email):
        return False
    if not EMAIL_RE.match(email):
        return False
    if email.count("@") != 1:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or domain != institutional_domain():
        return False
    # Block addresses such as someone@plmun.edu.ph.evil.example or
    # someone@sub.plmun.edu.ph, which are not the official student domain.
    return domain == institutional_domain()


def validate_registration(form):
    """Return ``(clean_data, errors)`` for the registration form."""
    full_name = re.sub(r"\s+", " ", (form.get("full_name") or form.get("name") or "").strip())
    student_id = normalize_student_id(
        form.get("student_id")
        or form.get("student_number")
        or form.get("student_id_number")
    )
    email = normalize_email(form.get("email") or form.get("institutional_email"))
    password = form.get("password") or ""
    confirm_password = form.get("confirm_password") or form.get("confirm") or ""

    errors = {}
    data = {"full_name": full_name, "student_id": student_id, "email": email}

    # The course is derived from the verified institutional address only. No
    # browser-supplied course or college value is ever accepted. An address that
    # claims an unmapped course (e.g. student_xyz@ or <name>_bsxyz@) is rejected
    # in every mode; it must never fall through to the demo course. BSBA is a
    # mapped CAS course and is accepted under that college's schedule.
    course_code = college_access.course_code_from_email(email)
    data["course_code"] = course_code
    data["legacy_email_demo"] = False
    if email and is_institutional_email(email):
        unmapped = college_access.unmapped_course_claim(email)
        if unmapped:
            errors["email"] = (
                "That course identifier is not recognised: " + unmapped + "."
            )
        elif course_code is None:
            if current_app.config.get("DEMO_AUTH_MODE", False):
                # Historical demo accounts used personal-style institutional
                # addresses with no course claim. They keep the configured demo
                # course; addresses that DO claim a course are never guessed.
                course_code = college_access.normalize_code(
                    current_app.config.get("DEMO_STUDENT_COURSE", "BSIT")
                )
                data["course_code"] = course_code
                data["legacy_email_demo"] = True
            else:
                errors["email"] = (
                    "Your institutional email must include a recognised course "
                    "identifier, for example student_bsit@" + institutional_domain() + "."
                )

    if not full_name:
        errors["full_name"] = "Enter your full name."
    elif len(full_name) < 2:
        errors["full_name"] = "Your full name must be at least 2 characters."
    elif len(full_name) > 120:
        errors["full_name"] = "Your full name must be 120 characters or fewer."
    elif CONTROL_CHARS_RE.search(full_name):
        errors["full_name"] = "Your full name contains invalid characters."

    if not student_id:
        errors["student_id"] = "Enter your Student ID Number."
    elif not STUDENT_ID_RE.match(student_id):
        errors["student_id"] = "Enter exactly 8 digits for your Student ID Number."

    if not email:
        errors["email"] = "Enter your institutional email address."
    elif not is_institutional_email(email):
        errors["email"] = (
            f"Only official @{institutional_domain()} email addresses are allowed. "
            "Gmail, Yahoo, Outlook and other personal addresses cannot be used."
        )

    min_length = int(current_app.config.get("PASSWORD_MIN_LENGTH", 8))
    max_length = int(current_app.config.get("PASSWORD_MAX_LENGTH", 128))
    if not password:
        errors["password"] = "Enter a password."
    elif len(password) < min_length:
        errors["password"] = f"Your password must be at least {min_length} characters."
    elif len(password) > max_length:
        errors["password"] = f"Your password must be {max_length} characters or fewer."

    if not confirm_password:
        errors["confirm_password"] = "Re-enter your password to confirm it."
    elif password != confirm_password:
        errors["confirm_password"] = "The passwords do not match."

    return data, errors


def generate_otp():
    """Cryptographically random 6-digit code (leading zeroes preserved)."""
    length = int(current_app.config.get("OTP_LENGTH", 6))
    upper = 10 ** length
    return f"{secrets.randbelow(upper):0{length}d}"


def hash_otp(code):
    return generate_password_hash(str(code), method="scrypt")


def check_otp(stored_hash, code):
    if not stored_hash or not code:
        return False
    try:
        return check_password_hash(stored_hash, str(code))
    except (ValueError, TypeError):
        return False


def utc_now():
    return datetime.now(timezone.utc)


def as_utc(value):
    """Parse a stored ISO timestamp, treating naive values as UTC."""
    if not value:
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def otp_expiry(now=None):
    now = now or utc_now()
    minutes = int(current_app.config.get("OTP_TTL_MINUTES", 5))
    return now + timedelta(minutes=minutes)


def otp_is_expired(expires_at, now=None):
    moment = as_utc(expires_at)
    if moment is None:
        return True
    return (now or utc_now()) >= moment


def seconds_until(value, now=None):
    moment = as_utc(value)
    if moment is None:
        return 0
    return max(0, math.ceil(((moment - (now or utc_now())).total_seconds())))


def mask_email(email):
    """Show enough of the address to recognise it without printing it in full."""
    email = normalize_email(email)
    if "@" not in email:
        return email
    local, domain = email.rsplit("@", 1)
    if len(local) <= 2:
        visible = local[:1] + "*"
    else:
        visible = local[0] + "*" * min(len(local) - 2, 6) + local[-1]
    return f"{visible}@{domain}"
