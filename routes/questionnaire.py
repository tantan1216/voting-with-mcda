"""Questionnaire page for the optional decision-support tool."""
from flask import Blueprint, render_template, session

from database import models
from database.database import get_db
from routes.auth import login_required

bp = Blueprint("questionnaire", __name__)


@bp.route("/questionnaire")
@login_required
def questionnaire():
    db = get_db()
    saved = session.get("recommendation_preferences") or {}
    return render_template(
        "questionnaire.html",
        criteria=models.list_criteria(db),
        policy_categories=models.list_policy_categories(db),
        saved=saved,
    )
