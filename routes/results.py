"""Election tallies: live or final results per position."""
from flask import Blueprint, flash, redirect, render_template, session, url_for

from database import models
from database.database import get_db
from routes.auth import login_required

bp = Blueprint("results", __name__)


@bp.route("/results")
@login_required
def results():
    db = get_db()
    role = session.get("role")
    is_open = models.election_open(db)
    voted = False
    if role != "admin":
        voter_key = session.get("voter_key")
        voted = bool(voter_key and models.has_voted(db, voter_key))
        # While voting is open, only students who have already voted can see tallies.
        if is_open and not voted:
            flash("Results become available after you vote, or once voting closes.", "info")
            return redirect(url_for("candidates.dashboard"))

    tally = models.get_results(db)
    return render_template(
        "results.html",
        tally=tally,
        is_open=is_open,
        voted=voted,
        is_admin=role == "admin",
    )
