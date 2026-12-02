"""Plain-language explanations for decision-support scores.

The text deliberately avoids implying that a compatibility score is a vote or a
prediction of the election result. Missing or unverified evidence is always
reported openly instead of being treated as a zero score.
"""

DISCLAIMER = (
    "This compatibility score is decision support only. It is not a vote, a "
    "prediction, or an instruction telling you how to vote. Candidates are "
    "ranked only on the priorities you selected and on the evidence recorded "
    "in this demonstration database."
)

HOW_CALCULATED = (
    "Compatibility = the sum of (importance × match) for every usable answer, "
    "divided by the total importance of those usable answers. Qualification "
    "match = recorded score ÷ 10. Policy match = 1 − |your preference − "
    "candidate position| ÷ 4. Items with no recorded evidence are left out; "
    "unverified evidence is left out unless you explicitly include it."
)


def _nice_name(item):
    return item.get("name") or "This topic"


def _item_sentence(item, good):
    match = item.get("match")
    kind = "policy topic" if item.get("type") == "policy" else "qualification"
    if good:
        return (
            f"{_nice_name(item)} is a strength for this candidate "
            f"({match:.0f}% on this {kind})."
        )
    return (
        f"{_nice_name(item)} is a weaker area for this candidate "
        f"({match:.0f}% on this {kind})."
    )


def _missing_sentence(entry):
    kind = "policy topic" if entry.get("type") == "policy" else "qualification"
    reason = entry.get("reason") or "Not Available"
    if reason == "Unverified":
        return (
            f"{entry.get('name', 'A topic')} ({kind}) was excluded because its "
            "evidence is unverified."
        )
    return f"{entry.get('name', 'A topic')} ({kind}) has no recorded evidence and was left out."


def explain(result):
    """Build the explanation block attached to every scored candidate."""
    name = result.get("name") or "This candidate"
    items = result.get("items") or []
    missing = result.get("missing") or []
    compatibility = result.get("compatibility")
    insufficient = bool(result.get("insufficient_evidence")) or compatibility is None

    if insufficient:
        summary = (
            f"Insufficient evidence to calculate a reliable compatibility score "
            f"for {name}. Too many of the priorities you selected have no usable "
            "recorded evidence."
        )
    else:
        summary = (
            f"{name} matches {compatibility:.0f}% of the priorities you selected, "
            f"based on usable evidence covering "
            f"{result.get('coverage', 0) * 100:.0f}% of the importance you assigned."
        )

    usable = [item for item in items if item.get("match") is not None]
    strengths = [
        _item_sentence(item, True)
        for item in sorted(usable, key=lambda i: i.get("match", 0), reverse=True)
        if item.get("match", 0) >= 70
    ][:3]
    weaknesses = [
        _item_sentence(item, False)
        for item in sorted(usable, key=lambda i: i.get("match", 0))
        if item.get("match", 0) < 50
    ][:3]

    if not insufficient and not strengths:
        strengths = ["No area reached the strong-alignment threshold (70%) on the available evidence."]
    if not insufficient and not weaknesses:
        weaknesses = ["No area fell below the weak-alignment threshold (50%) on the available evidence."]

    if missing:
        missing_lines = [_missing_sentence(entry) for entry in missing]
    elif insufficient:
        missing_lines = ["No usable evidence was available for the selected priorities."]
    else:
        missing_lines = ["No evidence gaps for the selected priorities."]

    return {
        "summary": summary,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "missing": missing_lines,
        "disclaimer": DISCLAIMER,
        "how_calculated": HOW_CALCULATED,
    }
