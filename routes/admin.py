"""Administrator dashboard: candidates, election settings and vote administration."""
import os
import uuid
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename

from database import models
from database.database import get_db, transaction
from services import college_access
from nlp.evidence_scorer import suggest_score
from nlp.llm_source_review import verify_source_hybrid
from nlp.policy_classifier import describe, suggestion_payload
from recommendation.criteria_guidance import guidance_for
from routes.auth import admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")

IMAGE_SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")  # PNG, JPEG, WEBP(RIFF)


# ------------------------------------------------------------------ helpers
def _clean(value, limit=2000):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def _save_image(file_storage):
    """Validate and store an uploaded profile image. Returns filename or None."""
    if not file_storage or not file_storage.filename:
        return None
    name = secure_filename(file_storage.filename)
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise ValueError("Image must be a PNG, JPG or WEBP file.")
    head = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    if not head.startswith(IMAGE_SIGNATURES):
        raise ValueError("That file does not look like a real image.")
    filename = f"{uuid.uuid4().hex}.{ext}"
    file_storage.save(os.path.join(current_app.config["UPLOAD_FOLDER"], filename))
    return filename


def _candidate_form_values():
    return {
        "name": _clean(request.form.get("name"), 120),
        "position": _clean(request.form.get("position"), 80),
        "party": _clean(request.form.get("party"), 120),
        "biography": _clean(request.form.get("biography")),
        "education": _clean(request.form.get("education"), 300),
        "qualifications": _clean(request.form.get("qualifications")),
    }


def _get_candidate_or_404(db, cid):
    cand = models.get_candidate(db, cid)
    if not cand:
        abort(404)
    return cand


def _confirm_admin_password(db):
    """Verify the logged-in administrator's password for a sensitive action."""
    password = request.form.get("password", "")
    admin = models.get_user(db, session.get("admin_id")) if session.get("admin_id") else None
    if admin is None:
        # Fallback for sessions created before the admin id was tracked.
        admin = models.get_user_by_student_id(db, current_app.config["DEMO_ADMIN_NUMBER"])
    return bool(admin and password and check_password_hash(admin["password_hash"], password))


# ---------------------------------------------------------------- dashboard
@bp.route("")
@admin_required
def dashboard():
    db = get_db()
    stats = {
        "candidates": db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0],
        "positions": len(models.list_positions(db)),
        "ballots": models.count_ballots(db),
        "votes": models.count_votes(db),
        "criteria": len(models.list_criteria(db)),
        "evaluations": db.execute("SELECT COUNT(*) FROM candidate_evaluations").fetchone()[0],
        "platforms": db.execute("SELECT COUNT(*) FROM candidate_platforms").fetchone()[0],
    }
    stats.update(models.get_voting_statistics(db))
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        info=models.get_election_info(db),
        is_open=models.election_open(db),
        active_schedule=college_access.get_active_schedule(db),
    )


def _results_filters():
    """Read the dashboard query string once for both the page and JSON feed."""
    return {
        "position": (request.args.get("position") or "").strip() or None,
        "candidate_id": request.args.get("candidate", type=int),
        "party": (request.args.get("party") or "").strip() or None,
        "vote_status": (request.args.get("status") or "all").strip(),
        "sort": (request.args.get("sort") or "votes_desc").strip(),
    }


@bp.route("/results")
@admin_required
def results_dashboard():
    """Administrator-only results overview with live, aggregated tallies."""
    data = models.get_voting_dashboard(get_db(), **_results_filters())
    return render_template("admin/results_dashboard.html", data=data)


@bp.route("/results/data")
@admin_required
def results_data():
    """JSON feed for the dashboard filters and automatic refresh."""
    response = jsonify(models.get_voting_dashboard(get_db(), **_results_filters()))
    # Results must never be cached: every request reflects the live tally.
    response.headers["Cache-Control"] = "no-store"
    return response


# --------------------------------------------------------------- candidates
@bp.route("/candidates")
@admin_required
def manage_candidates():
    db = get_db()
    return render_template(
        "admin/manage_candidates.html",
        candidates=models.list_candidates(db),
        vote_counts=models.candidate_vote_counts(db),
    )


@bp.route("/candidates/new", methods=["GET", "POST"])
@bp.route("/candidates/<int:cid>/edit", methods=["GET", "POST"])
@admin_required
def edit_candidate(cid=None):
    db = get_db()
    cand = _get_candidate_or_404(db, cid) if cid else {}
    if request.method == "POST":
        vals = _candidate_form_values()
        errors = []
        if not vals["name"]:
            errors.append("Name is required.")
        if vals["position"] not in models.list_positions(db):
            errors.append("Choose a valid position.")
        image = None
        if not errors:
            try:
                image = _save_image(request.files.get("image"))
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for e in errors:
                flash(e, "error")
            cand = {**cand, **vals}
        else:
            try:
                if cid:
                    models.update_candidate(db, cid, **vals, image=image)
                    flash("Candidate updated.", "success")
                else:
                    models.create_candidate(db, **vals, image=image)
                    flash("Candidate added to the ballot.", "success")
            except ValueError as exc:
                flash(str(exc), "error")
                return render_template("admin/candidate_form.html", cand={**cand, **vals},
                                       positions=models.list_positions(db))
            return redirect(url_for("admin.manage_candidates"))
    return render_template("admin/candidate_form.html", cand=cand, positions=models.list_positions(db))


@bp.route("/candidates/<int:cid>/delete", methods=["GET", "POST"])
@admin_required
def delete_candidate(cid):
    db = get_db()
    cand = _get_candidate_or_404(db, cid)
    if request.method == "POST":
        if request.form.get("confirm_name", "").strip() != cand["name"]:
            flash("The name you typed does not match. Nothing was deleted.", "error")
        else:
            try:
                models.delete_candidate(db, cid)
            except ValueError as exc:
                flash(str(exc), "error")
            else:
                flash(f"{cand['name']} was removed from the ballot.", "success")
                return redirect(url_for("admin.manage_candidates"))
    return render_template("admin/confirm_delete.html", cand=cand)


# ------------------------------------------------------------------ election
def _college_from_form():
    """Return a validated college code, None when absent, or '' when invalid."""
    raw = (request.form.get("college_code") or "").strip()
    if not raw:
        return None
    if not college_access.valid_college_code(raw):
        return ""
    return college_access.normalize_code(raw)


def _schedule_id_from_form():
    raw = (request.form.get("schedule_id") or "").strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@bp.route("/election", methods=["GET", "POST"])
@admin_required
def election():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "info":
            closes_raw = (request.form.get("voting_closes_at") or "").strip()
            closes = models.parse_closing_time(closes_raw)
            college_code = _college_from_form()
            if college_code == "":
                flash("Choose one of the three supported colleges.", "error")
            elif closes_raw and closes is None:
                flash("That voting close date could not be read. Use the date and time picker.", "error")
            else:
                # Save the whole settings form as one unit: either every field
                # is updated or none of them is. An absent college value (older
                # bookmarks/tests) leaves the current assignment untouched.
                with transaction(db, immediate=True):
                    for key in ("title", "university", "voting_period"):
                        models.set_election_info(db, key, _clean(request.form.get(key), 200))
                    models.set_election_info(
                        db, "voting_closes_at",
                        closes.strftime("%Y-%m-%dT%H:%M") if closes else "",
                    )
                    if college_code:
                        active = college_access.get_active_schedule(db)
                        if active:
                            college_access.update_schedule(db, active["id"], college_code)
                flash("Election information updated.", "success")
        elif action == "status":
            status = request.form.get("voting_status")
            if status not in ("open", "closed"):
                flash("Choose a valid voting status.", "error")
            elif status == "closed":
                if not _confirm_admin_password(db):
                    flash("Incorrect administrator password. Voting was not closed.", "error")
                else:
                    models.set_election_info(db, "voting_status", "closed")
                    flash("Voting is now closed. Final tallies are published to students.", "success")
            else:
                with transaction(db, immediate=True):
                    models.set_election_info(db, "voting_status", "open")
                    cleared = models.clear_past_closing_time(db)
                if cleared:
                    flash("Voting is now open. The previous close date had already passed, "
                          "so it was cleared.", "success")
                else:
                    flash("Voting is now open.", "success")
        elif action == "position":
            name = _clean(request.form.get("position_name"), 80)
            if not name:
                flash("Position name is required.", "error")
            elif models.add_position(db, name):
                flash(f"Position “{name}” added.", "success")
            else:
                flash("That position already exists.", "error")
        elif action == "schedule_create":
            college_code = _college_from_form()
            if not college_code:
                flash("Choose one of the three supported colleges for the new schedule.", "error")
            else:
                try:
                    college_access.create_schedule(
                        db, _clean(request.form.get("schedule_name"), 120), college_code
                    )
                except ValueError as exc:
                    flash(str(exc), "error")
                else:
                    flash(
                        "Schedule created. Use “Make active” to apply its college "
                        "restriction.", "success",
                    )
        elif action == "schedule_update":
            college_code = _college_from_form()
            schedule_id = _schedule_id_from_form()
            if not college_code or not schedule_id:
                flash("Choose a schedule and one of the three supported colleges.", "error")
            else:
                try:
                    college_access.update_schedule(
                        db, schedule_id, college_code,
                        name=_clean(request.form.get("schedule_name"), 120) or None,
                    )
                except ValueError as exc:
                    flash(str(exc), "error")
                else:
                    flash("Schedule college updated. Students from other colleges are now denied.", "success")
        elif action == "schedule_activate":
            schedule_id = _schedule_id_from_form()
            try:
                college_access.set_active_schedule(db, schedule_id)
            except ValueError as exc:
                flash(str(exc), "error")
            else:
                flash("Active schedule changed. The new college restriction is enforced immediately.", "success")
        elif action == "schedule_delete":
            schedule_id = _schedule_id_from_form()
            if not schedule_id:
                flash("Choose a valid schedule to delete.", "error")
            else:
                try:
                    college_access.delete_schedule(db, schedule_id)
                except ValueError as exc:
                    flash(str(exc), "error")
                else:
                    flash("Schedule deleted. Ballots and election details were not affected.", "success")
        elif action == "reset_votes":
            if request.form.get("confirm", "").strip().upper() != "RESET":
                flash("Type RESET to confirm clearing all ballots.", "error")
            else:
                models.reset_votes(db)
                flash("All ballots and votes have been cleared.", "success")
        return redirect(url_for("admin.election"))
    info = models.get_election_info(db)
    closes_iso = (info.get("voting_closes_at") or "").strip()
    closes_at = models.parse_closing_time(closes_iso)
    closes_display = (
        f"{closes_at:%B} {closes_at.day}, {closes_at.year} at {closes_at:%I:%M %p}"
        if closes_at else ""
    )
    if closes_at is None:
        schedule_state = "manual"
    elif closes_at <= datetime.now():
        schedule_state = "passed"
    elif closes_at - datetime.now() <= timedelta(hours=1):
        schedule_state = "soon"
    else:
        schedule_state = "upcoming"
    colleges = college_access.list_colleges(db)
    return render_template(
        "admin/election.html",
        info=info,
        positions=models.list_positions(db),
        is_open=models.election_open(db),
        closes_display=closes_display,
        closes_iso=closes_iso,
        closes_remaining=models.countdown_text(closes_iso),
        schedule_state=schedule_state,
        ballots=models.count_ballots(db),
        votes=models.count_votes(db),
        colleges=colleges,
        schedules=college_access.list_schedules(db),
        active_schedule=college_access.get_active_schedule(db),
    )


# ------------------------------------------------- decision-support evidence
def _render_recommendation_page(db, cid, edit_platform_id=None):
    cand = _get_candidate_or_404(db, cid)
    criteria = models.list_criteria(db)
    for criterion in criteria:
        criterion["guidance"] = guidance_for(criterion["name"], criterion.get("description", ""))
    evaluations = {row["criteria_id"]: row for row in models.get_evaluations(db, cid)}
    platforms = models.get_platforms(db, cid)
    evidence_stats = {
        "criteria": len(criteria),
        "scored": sum(1 for row in evaluations.values() if row.get("score") is not None),
        "verified": sum(
            1 for row in evaluations.values() if row.get("verification_status") == "verified"
        ),
        "platforms": len(platforms),
        "verified_platforms": sum(
            1 for platform in platforms if platform.get("verification_status") == "verified"
        ),
    }
    return render_template(
        "admin/candidate_recommendation.html",
        cand=cand,
        criteria=criteria,
        evaluations=evaluations,
        policy_categories=models.list_policy_categories(db),
        platforms=platforms,
        evidence_stats=evidence_stats,
        edit_platform=models.get_platform(db, edit_platform_id) if edit_platform_id else None,
    )


@bp.route("/candidates/<int:cid>/recommendation")
@bp.route("/candidates/<int:cid>/evaluations", methods=["GET"])
@admin_required
def candidate_recommendation(cid):
    db = get_db()
    edit_id = request.args.get("platform", type=int)
    return _render_recommendation_page(db, cid, edit_id)


@bp.route("/candidates/<int:cid>/evaluations", methods=["POST"])
@admin_required
def save_evaluations(cid):
    db = get_db()
    _get_candidate_or_404(db, cid)
    errors = []
    rows = []
    for criterion in models.list_criteria(db):
        crid = criterion["id"]
        field_names = (
            f"score__{crid}", f"score_{crid}",
            f"explanation__{crid}", f"explanation_{crid}",
            f"source__{crid}", f"source_{crid}",
            f"status__{crid}", f"status_{crid}",
        )
        if not any(name in request.form for name in field_names):
            continue
        raw_score = (request.form.get(f"score__{crid}") or request.form.get(f"score_{crid}") or "").strip()
        explanation = _clean(request.form.get(f"explanation__{crid}") or request.form.get(f"explanation_{crid}"), 2000)
        source = _clean(request.form.get(f"source__{crid}") or request.form.get(f"source_{crid}"), 500)
        status = (request.form.get(f"status__{crid}") or request.form.get(f"status_{crid}") or "unverified").strip()
        score = None
        if raw_score:
            try:
                score = int(raw_score)
            except ValueError:
                errors.append(f"{criterion['name']}: score must be a whole number from 1 to 10.")
            else:
                if not 1 <= score <= 10:
                    errors.append(f"{criterion['name']}: score must be a whole number from 1 to 10.")
        if status not in ("verified", "unverified"):
            errors.append(f"{criterion['name']}: choose a valid evidence status.")
            status = "unverified"
        rows.append((criterion, score, explanation, source, status))

    if errors:
        for error in errors:
            flash(error, "error")
        return redirect(url_for("admin.candidate_recommendation", cid=cid))

    # One batch, one transaction: a failure while saving any criterion rolls
    # the whole evidence sheet back instead of leaving it half-updated.
    with transaction(db, immediate=True):
        for criterion, score, explanation, source, status in rows:
            if score is None and not explanation and not source:
                models.delete_evaluation(db, cid, criterion["id"])
            else:
                models.upsert_evaluation(db, cid, criterion["id"], score, explanation, source, status)
    flash("Qualification evaluations saved.", "success")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))


def _platform_values():
    category_raw = (request.form.get("policy_category_id") or "").strip()
    category_id = None
    if category_raw:
        try:
            category_id = int(category_raw)
        except ValueError:
            raise ValueError("Choose a valid policy category.")
    title = _clean(request.form.get("title"), 160)
    description = _clean(request.form.get("description"), 2000)
    position_raw = (request.form.get("position_value") or "").strip()
    position_value = None
    if position_raw:
        try:
            position_value = int(position_raw)
        except ValueError:
            raise ValueError("Policy position must be a whole number from 1 to 5.")
        if not 1 <= position_value <= 5:
            raise ValueError("Policy position must be a whole number from 1 to 5.")
    source = _clean(request.form.get("source"), 500)
    status = (request.form.get("verification_status") or "unverified").strip()
    if status not in ("verified", "unverified"):
        raise ValueError("Choose a valid verification status.")
    return {
        "category_id": category_id,
        "title": title,
        "description": description,
        "position_value": position_value,
        "source": source,
        "status": status,
    }


def _validate_platform(db, values):
    if not values["title"]:
        raise ValueError("A platform title is required.")
    categories = {row["id"] for row in models.list_policy_categories(db)}
    if values["category_id"] is not None and values["category_id"] not in categories:
        raise ValueError("Choose a valid policy category.")


@bp.route("/candidates/<int:cid>/platforms", methods=["POST"])
@admin_required
def add_platform(cid):
    db = get_db()
    _get_candidate_or_404(db, cid)
    try:
        values = _platform_values()
        _validate_platform(db, values)
    except ValueError as exc:
        flash(str(exc), "error")
    else:
        models.create_platform(db, cid, **values)
        flash("Policy platform added.", "success")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))


@bp.route("/platforms/<int:pid>/edit", methods=["GET", "POST"])
@bp.route("/candidates/<int:cid>/platforms/<int:pid>", methods=["POST"])
@admin_required
def edit_platform(pid, cid=None):
    db = get_db()
    platform = models.get_platform(db, pid)
    if not platform:
        abort(404)
    if cid is not None and platform["candidate_id"] != cid:
        abort(404)
    cid = platform["candidate_id"]

    if request.method == "POST":
        try:
            values = _platform_values()
            _validate_platform(db, values)
        except ValueError as exc:
            flash(str(exc), "error")
        else:
            models.update_platform(db, pid, **values)
            flash("Policy platform updated.", "success")
            return redirect(url_for("admin.candidate_recommendation", cid=cid))
    return _render_recommendation_page(db, cid, edit_platform_id=pid)


@bp.route("/platforms/<int:pid>/delete", methods=["POST"])
@bp.route("/candidates/<int:cid>/platforms/<int:pid>/delete", methods=["POST"])
@admin_required
def delete_platform(pid, cid=None):
    db = get_db()
    platform = models.get_platform(db, pid)
    if not platform:
        abort(404)
    if cid is not None and platform["candidate_id"] != cid:
        abort(404)
    cid = platform["candidate_id"]
    models.delete_platform(db, pid)
    flash("Policy platform removed.", "success")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))


@bp.route("/candidates/<int:cid>/suggestions", methods=["POST"])
@bp.route("/candidates/<int:cid>/suggest", methods=["POST"])
@admin_required
def policy_suggestions(cid):
    db = get_db()
    _get_candidate_or_404(db, cid)
    payload = request.get_json(silent=True) or {}
    statement = _clean(payload.get("statement") or request.form.get("statement"), 4000)
    result = suggestion_payload(statement)
    wants_json = bool(request.is_json or request.accept_mimetypes.best == "application/json")
    if wants_json:
        return jsonify({"ok": True, "statement": statement, **result})
    flash(describe(statement), "info")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))


@bp.route("/candidates/<int:cid>/score-evidence", methods=["POST"])
@admin_required
def score_evidence_endpoint(cid):
    """Suggest a 1-10 criterion score from the explanation and evidence source."""
    db = get_db()
    _get_candidate_or_404(db, cid)
    payload = request.get_json(silent=True) or {}
    criterion = _clean(payload.get("criterion") or request.form.get("criterion"), 120)
    explanation = _clean(payload.get("explanation") or request.form.get("explanation"), 2000)
    source = _clean(payload.get("source") or request.form.get("source"), 500)
    result = suggest_score(criterion, explanation, source)
    wants_json = bool(request.is_json or request.accept_mimetypes.best == "application/json")
    if wants_json:
        return jsonify({"ok": True, "criterion": criterion, **result})
    flash(f"Suggested score: {result['score']}/10 ({result['label']}).", "info")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))


@bp.route("/candidates/<int:cid>/verify-source", methods=["POST"])
@admin_required
def verify_source_endpoint(cid):
    """Run the transparent source-verification assistant on one reference."""
    db = get_db()
    _get_candidate_or_404(db, cid)
    payload = request.get_json(silent=True) or {}
    source = _clean(payload.get("source") or request.form.get("source"), 500)
    claim = _clean(payload.get("claim") or request.form.get("claim"), 2000)
    result = verify_source_hybrid(source, claim, current_app.config)
    wants_json = bool(request.is_json or request.accept_mimetypes.best == "application/json")
    if wants_json:
        return jsonify({"ok": True, "source": source, "claim": claim, **result})
    mode = "AI + rules" if result.get("ai_used") else "offline rules"
    flash(f"Source check ({mode}): {result['verdict']} (score {result['score']}/100).", "info")
    return redirect(url_for("admin.candidate_recommendation", cid=cid))
