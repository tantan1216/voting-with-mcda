"""Voter-facing pages: dashboard, candidate list and candidate profile."""
from flask import Blueprint, abort, current_app, render_template, session

from database import models
from database.database import get_db
from recommendation.scoring import score_candidate
from routes.auth import login_required

bp = Blueprint("candidates", __name__)


def _first_name(full_name):
    """Return the first word of a full name with a capital first letter."""
    parts = (full_name or "").strip().split()
    return parts[0].capitalize() if parts else ""


@bp.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    voter_key = session.get("voter_key")
    student = None
    if session.get("student_id"):
        student = models.get_user_by_student_id(db, session["student_id"])
    full_name = (student or {}).get("full_name") or session.get("full_name") or ""
    first_name = _first_name(full_name) or "Student"
    has_voted = bool(voter_key and models.has_voted(db, voter_key))
    ballot = models.get_ballot(db, voter_key) if has_voted else None
    groups = [
        {"id": p["id"], "name": p["name"], "candidates": models.list_candidates(db, p["name"])}
        for p in models.list_position_rows(db)
    ]
    is_open = models.election_open(db)
    can_view_results = session.get("role") == "admin" or has_voted or not is_open
    positions_count = len(groups)
    total_candidates = sum(len(group["candidates"]) for group in groups)
    selected_count = len(ballot["selections"]) if ballot else 0
    ballot_progress = round(selected_count / positions_count * 100) if positions_count else 0
    return render_template(
        "dashboard.html",
        first_name=first_name,
        groups=groups,
        has_voted=has_voted,
        ballot=ballot,
        is_open=is_open,
        can_view_results=can_view_results,
        positions_count=positions_count,
        total_candidates=total_candidates,
        selected_count=selected_count,
        ballot_progress=ballot_progress,
        has_preferences=bool(session.get("recommendation_preferences")),
    )


@bp.route("/candidates")
@login_required
def candidates():
    db = get_db()
    groups = [
        {"name": p, "candidates": models.list_candidates(db, p)}
        for p in models.list_positions(db)
    ]
    voter_key = session.get("voter_key")
    return render_template(
        "candidates.html",
        groups=groups,
        is_open=models.election_open(db),
        has_voted=bool(voter_key and models.has_voted(db, voter_key)),
    )


@bp.route("/candidates/<int:candidate_id>")
@login_required
def profile(candidate_id):
    db = get_db()
    cand = models.get_candidate(db, candidate_id)
    if not cand:
        abort(404)
    voter_key = session.get("voter_key")
    match = None
    preferences = session.get("recommendation_preferences")
    if preferences:
        record = models.candidate_engine_record(db, candidate_id)
        match = score_candidate(
            record, preferences,
            current_app.config.get("MIN_EVIDENCE_COVERAGE", 0.5),
        )
    return render_template(
        "candidate_profile.html",
        cand=cand,
        is_open=models.election_open(db),
        has_voted=bool(voter_key and models.has_voted(db, voter_key)),
        evaluations=models.get_evaluations(db, candidate_id),
        platforms=models.get_platforms(db, candidate_id),
        match=match,
        has_preferences=bool(preferences),
    )
