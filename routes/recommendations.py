"""Decision-support routes: questionnaire calculation, match results and breakdowns.

These routes are intentionally separate from ``routes/results.py``. ``/results``
always shows the election tally; ``/recommendations`` shows the optional
compatibility ranking based on the student's questionnaire answers.
"""
import re
from datetime import datetime, timezone

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, session, url_for)

from database import models
from database.database import get_db
from recommendation.scoring import recommend, score_candidate, validate_preferences
from routes.auth import login_required

bp = Blueprint("recommendations", __name__, url_prefix="/recommendations")


# ----------------------------------------------------------------- helpers
def _names(db):
    return (
        {row["name"] for row in models.list_criteria(db)},
        {row["name"] for row in models.list_policy_categories(db)},
    )


def _form_answers(form):
    """Turn the no-JavaScript form fields into the questionnaire answer shape."""
    criteria = {}
    policies = {}
    for key in form:
        if key.startswith("criteria_weight__"):
            name = key[len("criteria_weight__"):]
            criteria[name] = form.get(key)
        elif key.startswith("policy_preference__"):
            name = key[len("policy_preference__"):]
            policies.setdefault(name, {})["preference"] = form.get(key)
        elif key.startswith("policy_weight__"):
            name = key[len("policy_weight__"):]
            policies.setdefault(name, {})["weight"] = form.get(key)

    for entry in policies.values():
        if not isinstance(entry, dict):
            continue
        weight = entry.get("weight", 5)
        if weight in (None, ""):
            weight = 5
        entry["weight"] = weight
        entry["preference"] = entry.get("preference")
        if entry["preference"] in ("", None):
            entry["preference"] = None

    return {
        "criteria_weights": criteria,
        "policies": policies,
        "include_unverified": bool(form.get("include_unverified")),
    }


def _parse_form_value(value):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return value  # let validate_preferences produce the friendly error


def _normalise_raw_answers(raw):
    if not isinstance(raw, dict):
        return raw
    criteria = raw.get("criteria_weights")
    if isinstance(criteria, dict):
        raw["criteria_weights"] = {name: _parse_form_value(value) for name, value in criteria.items()}
    policies = raw.get("policies")
    if isinstance(policies, dict):
        for entry in policies.values():
            if isinstance(entry, dict):
                entry["preference"] = _parse_form_value(entry.get("preference"))
                entry["weight"] = _parse_form_value(entry.get("weight", 5))
                if entry["weight"] is None:
                    entry["weight"] = 5
    return raw


def _request_answers():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = _form_answers(request.form)
    return _normalise_raw_answers(payload)


def _saved_preferences():
    return session.get("recommendation_preferences")


def _score_groups(db, preferences):
    """Score every candidate and return position groups in the admin's order."""
    scores = recommend(
        models.all_engine_records(db),
        preferences,
        current_app.config.get("MIN_EVIDENCE_COVERAGE", 0.5),
    )
    groups = []
    for position in models.list_position_rows(db):
        if position["name"] in scores:
            groups.append({
                "id": position["id"],
                "name": position["name"],
                "candidates": scores[position["name"]],
            })
    return groups


def _all_scored(db, preferences):
    return [row for group in _score_groups(db, preferences) for row in group["candidates"]]


def _selected_ids():
    values = []
    for key in ("candidate_ids", "candidates", "ids"):
        values.extend(request.values.getlist(key))
    payload = request.get_json(silent=True) or {}
    if isinstance(payload, dict):
        raw_json_ids = payload.get("candidate_ids") or payload.get("ids") or []
        if isinstance(raw_json_ids, (str, int)):
            raw_json_ids = [raw_json_ids]
        values.extend(raw_json_ids)
    for value in values:
        for part in re.split(r"[,\s]+", str(value)):
            if part.isdigit():
                yield int(part)


# ------------------------------------------------------------------- pages
@bp.route("")
@login_required
def results():
    preferences = _saved_preferences()
    if not preferences:
        flash("Answer the questionnaire first to see your candidate match.", "info")
        return redirect(url_for("questionnaire.questionnaire"))

    db = get_db()
    return render_template(
        "match_results.html",
        groups=_score_groups(db, preferences),
        preferences=preferences,
    )


@bp.route("/breakdown/<int:candidate_id>")
@login_required
def breakdown(candidate_id):
    preferences = _saved_preferences()
    if not preferences:
        flash("Answer the questionnaire first to see a score breakdown.", "info")
        return redirect(url_for("questionnaire.questionnaire"))

    db = get_db()
    candidate = models.get_candidate(db, candidate_id)
    if not candidate:
        abort(404)
    record = models.candidate_engine_record(db, candidate_id)
    result = score_candidate(
        record, preferences,
        current_app.config.get("MIN_EVIDENCE_COVERAGE", 0.5),
    )
    return render_template("breakdown.html", candidate=candidate, result=result,
                           preferences=preferences)


@bp.route("/compare", methods=["GET", "POST"])
@bp.route("/comparison", methods=["GET", "POST"])
@login_required
def comparison():
    preferences = _saved_preferences()
    if not preferences:
        flash("Answer the questionnaire first to compare candidates.", "info")
        return redirect(url_for("questionnaire.questionnaire"))

    db = get_db()
    scored = _all_scored(db, preferences)
    by_id = {row["candidate_id"]: row for row in scored}
    selected = []
    for candidate_id in _selected_ids():
        if candidate_id in by_id and candidate_id not in selected:
            selected.append(candidate_id)

    if not selected:
        # A useful default: the best-evidenced candidates overall.
        selected = [row["candidate_id"] for row in scored
                    if row.get("compatibility") is not None][:3]
    if not selected:
        selected = [row["candidate_id"] for row in scored][:3]

    chosen = [by_id[candidate_id] for candidate_id in selected if candidate_id in by_id][:6]

    topics = []
    seen = set()
    for row in chosen:
        for item in row.get("items", []):
            key = (item.get("type"), item.get("name"))
            if key not in seen:
                seen.add(key)
                topics.append({"type": item.get("type"), "name": item.get("name")})

    topic_values = {
        row["candidate_id"]: {item["name"]: item for item in row.get("items", [])}
        for row in chosen
    }
    return render_template(
        "comparison.html",
        candidates=chosen,
        topics=topics,
        topic_values=topic_values,
        preferences=preferences,
    )


# --------------------------------------------------------------------- API
@bp.route("/calculate", methods=["POST"])
@login_required
def calculate():
    raw = _request_answers()
    db = get_db()
    criteria_names, policy_names = _names(db)
    wants_json = bool(request.is_json or request.accept_mimetypes.best == "application/json")
    try:
        preferences = validate_preferences(raw, criteria_names, policy_names)
    except ValueError as exc:
        if wants_json:
            return jsonify({"ok": False, "error": str(exc)}), 400
        flash(str(exc), "error")
        return redirect(url_for("questionnaire.questionnaire"))

    session["recommendation_preferences"] = preferences
    session["recommendation_created"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    groups = _score_groups(db, preferences)

    if wants_json:
        return jsonify({
            "ok": True,
            "redirect": url_for("recommendations.results"),
            "results": {group["name"]: group["candidates"] for group in groups},
        })
    return redirect(url_for("recommendations.results"))


@bp.route("/clear", methods=["POST"])
@login_required
def clear():
    session.pop("recommendation_preferences", None)
    session.pop("recommendation_created", None)
    flash("Your saved questionnaire answers were cleared.", "info")
    return redirect(url_for("questionnaire.questionnaire"))
