"""Student registration, email OTP verification and resend handling."""
import sqlite3

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import generate_password_hash

from database import models
from database.database import get_db
from services import college_access, mailer, rate_limit
from services import registration as reg

bp = Blueprint("registration", __name__)

REGISTER_IP_LIMIT, REGISTER_IP_WINDOW = 20, 600
VERIFY_IP_LIMIT, VERIFY_IP_WINDOW = 30, 900
RESEND_IP_LIMIT, RESEND_IP_WINDOW = 20, 900


def _client_key(prefix):
    # Include the app instance so tests with fresh apps do not share buckets.
    return f"{prefix}:{id(current_app._get_current_object())}:{request.remote_addr or 'unknown'}"


def _pending_user(db):
    user_id = session.get("pending_registration_id")
    if not user_id:
        return None
    user = models.get_user(db, user_id)
    if not user or user.get("role") != "student":
        session.pop("pending_registration_id", None)
        return None
    return user


def _otp_from_form(form):
    single = (
        form.get("otp")
        or form.get("code")
        or form.get("verification_code")
        or ""
    ).strip()
    digits = form.getlist("otp") if hasattr(form, "getlist") else []
    if len(digits) > 1:
        single = "".join(digits)
    return "".join(ch for ch in single if ch.isdigit())


def _render_register(data=None, errors=None):
    return render_template(
        "register.html",
        form_data=data or {},
        errors=errors or {},
        email_domain=current_app.config["INSTITUTIONAL_EMAIL_DOMAIN"],
        course_identifiers=[c["code"].lower() for c in college_access.COURSES],
        min_password_length=current_app.config.get("PASSWORD_MIN_LENGTH", 8),
        otp_ttl_minutes=current_app.config.get("OTP_TTL_MINUTES", 5),
    )


def _render_verify(user, extra=None):
    now = reg.utc_now()
    cooldown = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
    resend_in = 0
    if user.get("otp_last_sent_at"):
        sent = reg.as_utc(user["otp_last_sent_at"])
        if sent:
            resend_in = max(0, cooldown - int((now - sent).total_seconds()))
    expires_in = reg.seconds_until(user.get("otp_expires_at"), now) if user.get("otp_hash") else 0
    attempts = int(user.get("otp_attempts") or 0)
    max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))
    context = {
        "email": reg.mask_email(user.get("email", "")),
        "resend_in": resend_in,
        "expires_in": expires_in,
        "attempts_remaining": max(0, max_attempts - attempts),
        "has_active_code": bool(user.get("otp_hash")),
        "otp_ttl_minutes": current_app.config.get("OTP_TTL_MINUTES", 5),
    }
    context.update(extra or {})
    return render_template("verify_email.html", **context)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("role"):
        return redirect(
            url_for("admin.dashboard") if session["role"] == "admin"
            else url_for("candidates.dashboard")
        )

    if request.method == "POST":
        if not rate_limit.allow(
            _client_key("register"), REGISTER_IP_LIMIT, REGISTER_IP_WINDOW
        ):
            flash("Too many registration attempts. Please wait a few minutes.", "error")
            return _render_register(), 429

        data, errors = reg.validate_registration(request.form)
        db = get_db()

        course = college_access.get_course(db, data.get("course_code")) if not errors else None
        if not errors and course is None:
            errors["email"] = "That course identifier is not recognised."

        if not errors:
            if models.get_user_by_student_id(db, data["student_id"]):
                errors["student_id"] = (
                    "This Student ID Number is already registered. "
                    "Each student may only have one account."
                )
            if models.get_user_by_email(db, data["email"]):
                errors["email"] = (
                    "This institutional email address is already registered. "
                    "Each email may only have one account."
                )

        if errors:
            return _render_register(data, errors)

        password = request.form.get("password", "")
        now = reg.utc_now()
        expires = reg.otp_expiry(now)
        code = reg.generate_otp()

        try:
            user_id = models.create_student(
                db,
                student_id=data["student_id"],
                full_name=data["full_name"],
                email=data["email"],
                password_hash=generate_password_hash(password, method="scrypt"),
                otp_hash=reg.hash_otp(code),
                otp_expires_at=expires.isoformat(timespec="seconds"),
                otp_last_sent_at=now.isoformat(timespec="seconds"),
                otp_window_started_at=now.isoformat(timespec="seconds"),
                created_at=now.isoformat(timespec="seconds"),
                course_id=course["id"],
            )
        except sqlite3.IntegrityError:
            # The database constraints are the last line of defence against a
            # concurrent duplicate registration.
            db.rollback()
            if models.get_user_by_student_id(db, data["student_id"]):
                errors["student_id"] = (
                    "This Student ID Number is already registered. "
                    "Each student may only have one account."
                )
            if models.get_user_by_email(db, data["email"]):
                errors["email"] = (
                    "This institutional email address is already registered. "
                    "Each email may only have one account."
                )
            if not errors:
                errors["email"] = "An account with those details already exists."
            return _render_register(data, errors)

        session["pending_registration_id"] = user_id

        try:
            mailer.send_verification_email(
                data["email"], data["full_name"], code,
                current_app.config.get("OTP_TTL_MINUTES", 5),
            )
        except mailer.MailDeliveryError as exc:
            flash(
                "Your account was created, but we could not send the verification "
                f"email. {exc}",
                "error",
            )
        else:
            flash(
                f"Account created. We sent a 6-digit code to {reg.mask_email(data['email'])}. "
                f"It expires in {current_app.config.get('OTP_TTL_MINUTES', 5)} minutes.",
                "success",
            )
        return redirect(url_for("registration.verify_email"))

    return _render_register()


@bp.route("/verify-otp", methods=["GET", "POST"])
@bp.route("/verify-email", methods=["GET", "POST"])
def verify_email():
    db = get_db()
    user = _pending_user(db)
    if not user:
        flash(
            "No registration is waiting for verification. Log in with your "
            "student credentials to resume.",
            "info",
        )
        return redirect(url_for("auth.login"))

    if user.get("email_verified"):
        session.pop("pending_registration_id", None)
        flash("That email address is already verified. You can log in.", "success")
        return redirect(url_for("auth.login"))

    if request.method == "GET":
        return _render_verify(user)

    if not rate_limit.allow(
        _client_key("otp-verify"), VERIFY_IP_LIMIT, VERIFY_IP_WINDOW
    ):
        flash("Too many verification attempts. Please wait a few minutes.", "error")
        return _render_verify(user), 429

    code = _otp_from_form(request.form)
    if len(code) != int(current_app.config.get("OTP_LENGTH", 6)):
        flash("Enter the complete 6-digit verification code.", "error")
        return redirect(url_for("registration.verify_email"))

    if not user.get("otp_hash"):
        flash("There is no active verification code. Request a new one.", "error")
        return redirect(url_for("registration.verify_email"))

    max_attempts = int(current_app.config.get("OTP_MAX_ATTEMPTS", 5))
    attempts = int(user.get("otp_attempts") or 0)
    if attempts >= max_attempts:
        flash(
            "Too many incorrect attempts for this code. Request a new "
            "verification code to continue.",
            "error",
        )
        return redirect(url_for("registration.verify_email"))

    if reg.otp_is_expired(user.get("otp_expires_at")):
        flash(
            "That verification code has expired. Request a new code and try again.",
            "error",
        )
        return redirect(url_for("registration.verify_email"))

    if not reg.check_otp(user.get("otp_hash"), code):
        attempts = models.increment_otp_attempts(db, user["id"])
        remaining = max(0, max_attempts - attempts)
        if remaining <= 0:
            flash(
                "Too many incorrect attempts for this code. Request a new "
                "verification code to continue.",
                "error",
            )
        else:
            suffix = "attempt" if remaining == 1 else "attempts"
            flash(
                f"Incorrect verification code. {remaining} {suffix} remaining "
                "before this code is locked.",
                "error",
            )
        return redirect(url_for("registration.verify_email"))

    models.mark_email_verified(db, user["id"])
    session.pop("pending_registration_id", None)
    session.pop("pending_student_id", None)
    flash(
        "Your institutional email is verified. Your account is active — "
        "you can now log in.",
        "success",
    )
    return redirect(url_for("auth.login"))


@bp.route("/resend-otp", methods=["POST"])
@bp.route("/resend-verification", methods=["POST"])
@bp.route("/verify-email/resend", methods=["POST"])
def resend_verification():
    db = get_db()
    user = _pending_user(db)
    if not user:
        flash("No registration is waiting for verification.", "info")
        return redirect(url_for("auth.login"))

    if user.get("email_verified"):
        session.pop("pending_registration_id", None)
        flash("That email address is already verified. You can log in.", "success")
        return redirect(url_for("auth.login"))

    if not rate_limit.allow(
        _client_key("otp-resend"), RESEND_IP_LIMIT, RESEND_IP_WINDOW
    ):
        flash("Too many code requests. Please wait a few minutes.", "error")
        return redirect(url_for("registration.verify_email"))

    now = reg.utc_now()
    cooldown = int(current_app.config.get("OTP_RESEND_COOLDOWN_SECONDS", 60))
    last_sent = reg.as_utc(user.get("otp_last_sent_at"))
    if last_sent:
        elapsed = (now - last_sent).total_seconds()
        if elapsed < cooldown:
            wait = max(1, int(cooldown - elapsed) + 1)
            flash(f"Please wait {wait} seconds before requesting another code.", "error")
            return redirect(url_for("registration.verify_email"))

    window_started = reg.as_utc(user.get("otp_window_started_at"))
    window_seconds = int(current_app.config.get("OTP_SEND_WINDOW_MINUTES", 60)) * 60
    send_count = int(user.get("otp_send_count") or 0)
    if not window_started or (now - window_started).total_seconds() >= window_seconds:
        send_count = 0
        window_started = now
    max_sends = int(current_app.config.get("OTP_MAX_SENDS_PER_WINDOW", 5))
    if send_count >= max_sends:
        flash(
            "You have requested too many verification codes in the last hour. "
            "Please try again later.",
            "error",
        )
        return redirect(url_for("registration.verify_email"))

    code = reg.generate_otp()
    expires = reg.otp_expiry(now)
    models.update_user_otp(
        db,
        user["id"],
        otp_hash=reg.hash_otp(code),
        otp_expires_at=expires.isoformat(timespec="seconds"),
        otp_last_sent_at=now.isoformat(timespec="seconds"),
        otp_send_count=send_count + 1,
        otp_window_started_at=window_started.isoformat(timespec="seconds"),
    )

    try:
        mailer.send_verification_email(
            user["email"], user.get("full_name", ""), code,
            current_app.config.get("OTP_TTL_MINUTES", 5),
        )
    except mailer.MailDeliveryError as exc:
        flash(f"The new code could not be emailed. {exc}", "error")
    else:
        flash(
            f"A new 6-digit code was sent to {reg.mask_email(user['email'])}. "
            f"It expires in {current_app.config.get('OTP_TTL_MINUTES', 5)} minutes.",
            "success",
        )
    return redirect(url_for("registration.verify_email"))
