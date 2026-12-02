"""Unit tests for the transparent compatibility-scoring engine."""
import pytest

from recommendation.scoring import rank_candidates, recommend, score_candidate, validate_preferences


def _candidate(name="Test Candidate", evaluations=None, policies=None):
    return {
        "id": 1,
        "name": name,
        "position": "Mayor",
        "evaluations": evaluations or {},
        "policies": policies or {},
    }


def _ev(score, verified=True):
    return {"score": score, "verified": verified, "explanation": "sample",
            "evidence_source": "sample source"}


def _pol(position, verified=True):
    return {"position": position, "verified": verified, "title": "sample policy",
            "source": "sample source"}


def _prefs(criteria=None, policies=None, include_unverified=False):
    return {
        "criteria_weights": criteria or {},
        "policies": policies or {},
        "include_unverified": include_unverified,
    }


def test_weighted_average_of_two_qualifications():
    candidate = _candidate(evaluations={"Integrity": _ev(9), "Competence": _ev(6)})
    result = score_candidate(candidate, _prefs({"Integrity": 10, "Competence": 5}))
    assert result["compatibility"] == pytest.approx(80.0)
    assert result["insufficient_evidence"] is False
    assert result["coverage"] == pytest.approx(1.0)


def test_qualification_and_policy_combined():
    candidate = _candidate(
        evaluations={"Competence": _ev(8)},
        policies={"Transparency": _pol(3)},
    )
    preferences = _prefs(
        {"Competence": 10},
        {"Transparency": {"preference": 5, "weight": 10}},
    )
    result = score_candidate(candidate, preferences)
    assert result["compatibility"] == pytest.approx(65.0)
    assert result["criteria"]["percent"] == pytest.approx(80.0)
    assert result["policy"]["percent"] == pytest.approx(50.0)


def test_ranks_share_positions_on_ties():
    results = [
        {"name": "A", "compatibility": 80.0},
        {"name": "B", "compatibility": 80.0},
        {"name": "C", "compatibility": 70.0},
    ]
    ranked = rank_candidates(results)
    assert [row["rank"] for row in ranked] == [1, 1, 3]
    assert ranked[0]["tied"] is True
    assert ranked[2]["tied"] is False


def test_missing_evidence_is_excluded_not_zero():
    candidate = _candidate(evaluations={"Integrity": _ev(9)})
    result = score_candidate(candidate, _prefs({"Integrity": 10, "Competence": 10}))
    assert result["compatibility"] == pytest.approx(90.0)
    assert result["coverage"] == pytest.approx(0.5)
    assert result["missing"] == [
        {"name": "Competence", "type": "criterion", "reason": "Not Available"}
    ]


def test_unverified_evidence_excluded_unless_opted_in():
    candidate = _candidate(evaluations={"Integrity": _ev(9, verified=False)})
    preferences = _prefs({"Integrity": 10})
    result = score_candidate(candidate, preferences)
    assert result["compatibility"] is None
    assert result["insufficient_evidence"] is True
    assert result["missing"][0]["reason"] == "Unverified"

    included = score_candidate(candidate, _prefs({"Integrity": 10}, include_unverified=True))
    assert included["compatibility"] == pytest.approx(90.0)


def test_low_coverage_produces_no_score():
    candidate = _candidate(evaluations={"Integrity": _ev(9)})
    result = score_candidate(
        candidate,
        _prefs({"Integrity": 10, "Competence": 10, "Leadership Ability": 10}),
    )
    assert result["coverage"] < 0.5
    assert result["compatibility"] is None
    assert result["insufficient_evidence"] is True
    assert "Insufficient evidence" in result["explanation"]["summary"]


def test_explanation_has_required_sections():
    candidate = _candidate(evaluations={"Integrity": _ev(9)})
    result = score_candidate(candidate, _prefs({"Integrity": 10}))
    explanation = result["explanation"]
    for key in ("summary", "strengths", "weaknesses", "missing",
                "disclaimer", "how_calculated"):
        assert explanation[key]


def test_recommend_groups_candidates_by_position():
    candidates = [
        _candidate("A", {"Integrity": _ev(9)}),
        {**_candidate("B", {"Integrity": _ev(5)}), "id": 2},
        {**_candidate("C", {"Integrity": _ev(7)}), "position": "Councilor", "id": 3},
    ]
    grouped = recommend(candidates, _prefs({"Integrity": 10}))
    assert list(grouped) == ["Mayor", "Councilor"]
    assert [row["name"] for row in grouped["Mayor"]] == ["A", "B"]


# --------------------------------------------------------- input validation
def test_validate_preferences_normalises_values():
    cleaned = validate_preferences({
        "criteria_weights": {"Integrity": 10},
        "policies": {"Transparency": {"preference": 4, "weight": 7}},
    })
    assert cleaned["criteria_weights"] == {"Integrity": 10}
    assert cleaned["policies"]["Transparency"] == {"preference": 4, "weight": 7}
    assert cleaned["include_unverified"] is False


@pytest.mark.parametrize("raw", [
    None,
    [],
    "answers",
])
def test_validate_rejects_non_objects(raw):
    with pytest.raises(ValueError):
        validate_preferences(raw)


@pytest.mark.parametrize("value", [True, False, "5", 5.0, 0, 11, None])
def test_validate_rejects_bad_criteria_weights(value):
    with pytest.raises(ValueError):
        validate_preferences({"criteria_weights": {"Integrity": value}})


@pytest.mark.parametrize("value", [True, "5", 5.0, 0, 6])
def test_validate_rejects_bad_policy_preferences(value):
    with pytest.raises(ValueError):
        validate_preferences({
            "policies": {"Transparency": {"preference": value, "weight": 5}}
        })


def test_validate_rejects_unknown_names():
    with pytest.raises(ValueError):
        validate_preferences({"criteria_weights": {"Fame": 5}},
                             criteria_names={"Integrity"})
    with pytest.raises(ValueError):
        validate_preferences({"policies": {"Space": {"preference": 3, "weight": 5}}},
                             policy_names={"Transparency"})


def test_validate_rejects_empty_answers():
    with pytest.raises(ValueError):
        validate_preferences({"criteria_weights": {}, "policies": {}})
    with pytest.raises(ValueError):
        validate_preferences({
            "policies": {"Transparency": {"preference": None, "weight": 5}}
        })


def test_validate_rejects_list_instead_of_object_fields():
    with pytest.raises(ValueError):
        validate_preferences({"criteria_weights": []})
    with pytest.raises(ValueError):
        validate_preferences({"policies": []})


def test_validate_rejects_bad_policy_entry():
    with pytest.raises(ValueError):
        validate_preferences({"policies": {"Transparency": 5}})
