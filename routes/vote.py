"""Ballot casting and the voter's receipt."""
import sqlite3

from flask import (Blueprint, flash, redirect, render_template, request, session, url_for)

from database import models
from database.database import get_db
from routes.auth import login_required

bp = Blueprint("vote", __name__)


def ballot_groups(db):
    """Positions with their candidates, in the administrator's chosen order."""
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "candidates": models.list_candidates(db, p["name"]),
        }
        for p in models.list_position_rows(db)
    ]


def _student_voter_key(role):
    if role == "admin":
        flash("Administrator accounts cannot cast ballots.", "error")
        return None
    key = session.get("voter_key")
    if not key:
        session.clear()
        flash("Please log in again to vote.", "info")
    return key


@bp.route("/vote", methods=["GET", "POST"])
@login_required
def vote():
    db = get_db()
    voter_key = _student_voter_key(session.get("role"))
    if not voter_key:
        return redirect(url_for("auth.login"))

    if models.has_voted(db, voter_key):
        flash("Your ballot has already been recorded. Each student may vote once.", "info")
        return redirect(url_for("vote.receipt"))

    if not models.election_open(db):
        flash("Voting is currently closed.", "info")
        return redirect(url_for("candidates.dashboard"))

    groups = ballot_groups(db)
    if not any(g["candidates"] for g in groups):
        flash("There are no candidates on the ballot yet.", "info")
        return redirect(url_for("candidates.dashboard"))

    if request.method == "POST":
        selections, errors = {}, []
        for group in groups:
            raw = request.form.get(f"position_{group['id']}", "").strip()
            if not raw:
                continue  # leaving a position blank is an abstention
            try:
                candidate_id = int(raw)
            except ValueError:
                errors.append(f"{group['name']}: invalid selection.")
                continue
            valid_ids = {c["id"] for c in group["candidates"]}
            if candidate_id not in valid_ids:
                errors.append(f"{group['name']}: that candidate is not on the ballot.")
                continue
            selections[group["name"]] = candidate_id

        if not selections and not errors:
            errors.append("Select at least one candidate before submitting your ballot.")

        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("vote.html", groups=groups, selected=selections,
                                   has_voted=False)

        try:
            models.cast_ballot(db, voter_key, selections)
        except sqlite3.IntegrityError:
            flash("Your ballot was already recorded. Each student may vote once.", "info")
            return redirect(url_for("vote.receipt"))
        except ValueError as exc:
            flash(str(exc), "error")
            return render_template("vote.html", groups=groups, selected=selections,
                                   has_voted=False)

        flash("Your ballot has been recorded. Thank you for voting.", "success")
        return redirect(url_for("vote.receipt"))

    return render_template("vote.html", groups=groups, selected={}, has_voted=False)


@bp.route("/vote/receipt")
@login_required
def receipt():
    if session.get("role") == "admin":
        return redirect(url_for("results.results"))
    voter_key = session.get("voter_key")
    if not voter_key:
        return redirect(url_for("auth.login"))
    ballot = models.get_ballot(get_db(), voter_key)
    if not ballot:
        flash("You have not cast a ballot yet.", "info")
        return redirect(url_for("vote.vote"))
    return render_template("receipt.html", ballot=ballot)
