"""Small in-memory sample data for the recommendation engine tests and demos.

The three candidates below are fictional and use the same names as the demo
database. The sample voter profiles are deliberately different so that:

* voter A is matched most closely with Juan Dela Cruz,
* voter B is matched most closely with Maria Santos,
* voter C is matched most closely with Rafael Reyes.
"""


def _ev(score, explanation, source="Sample evidence (fictional)", verified=True):
    return {
        "score": score,
        "explanation": explanation,
        "evidence_source": source,
        "verified": verified,
    }


def _pol(position, title, source="Sample platform (fictional)", verified=True):
    return {
        "position": position,
        "title": title,
        "source": source,
        "verified": verified,
    }


SAMPLE_CANDIDATES = [
    {
        "id": 1,
        "name": "Juan Dela Cruz",
        "position": "Mayor",
        "evaluations": {
            "Integrity": _ev(9, "Published a term expense report."),
            "Competence": _ev(8, "Managed an events budget without a deficit."),
            "Leadership Ability": _ev(9, "Led a 40-member volunteer drive."),
            "Public Service Record": _ev(8, "Two terms as class representative."),
            "Accountability": _ev(9, "Posted monthly public updates."),
            "Communication Skills": _ev(7, "Held regular open forums."),
            "Policy and Vision": _ev(8, "Clear phased plan with timelines."),
        },
        "policies": {
            "Transparency": _pol(5, "Publish quarterly fund reports"),
            "Campus Facilities": _pol(4, "Extend library hours and add charging stations"),
            "Student Welfare": _pol(4, "Walk-in counselling hours"),
            "Student Representation": _pol(4, "Student seats on academic committees"),
            "Environmental Sustainability": _pol(3, "Pilot recycling stations"),
        },
    },
    {
        "id": 2,
        "name": "Maria Santos",
        "position": "Mayor",
        "evaluations": {
            "Integrity": _ev(8, "No conduct concerns; clear record."),
            "Competence": _ev(8, "Coordinated peer tutors across three departments."),
            "Leadership Ability": _ev(7, "Led club projects."),
            "Public Service Record": _ev(9, "Three years of volunteer tutoring."),
            "Accountability": _ev(7, "Reports at club assemblies."),
            "Communication Skills": _ev(9, "Hosts a student podcast and open Q&As."),
        },
        "policies": {
            "Education and Academic Support": _pol(5, "Free peer tutoring in every department"),
            "Environmental Sustainability": _pol(5, "Campus-wide waste reduction plan"),
            "Student Welfare": _pol(4, "Peer-support training for student leaders"),
            "Student Activities": _pol(3, "Monthly cross-department events"),
        },
    },
    {
        "id": 3,
        "name": "Rafael Reyes",
        "position": "Mayor",
        "evaluations": {
            "Integrity": _ev(7, "No concerns; shorter record.", verified=False),
            "Competence": _ev(8, "Ran a facilities survey with 600 responses."),
            "Leadership Ability": _ev(8, "Team captain for two seasons."),
            "Public Service Record": _ev(5, "Occasional volunteering at sports clinics."),
            "Accountability": _ev(6, "Shares survey results on request."),
            "Communication Skills": _ev(7, "Clear in team settings.", verified=False),
            "Policy and Vision": _ev(7, "Facility-focused plan with partial costing."),
        },
        "policies": {
            "Campus Facilities": _pol(5, "Upgrade classrooms and Wi-Fi"),
            "Student Activities": _pol(5, "Increase club and sports grants"),
            "Transparency": _pol(3, "Publish survey results"),
        },
    },
]


SAMPLE_PREFERENCES = {
    "A": {
        "criteria_weights": {
            "Integrity": 10,
            "Leadership Ability": 10,
            "Accountability": 9,
            "Public Service Record": 7,
            "Competence": 6,
        },
        "policies": {
            "Transparency": {"preference": 5, "weight": 10},
            "Campus Facilities": {"preference": 5, "weight": 8},
            "Student Representation": {"preference": 4, "weight": 6},
        },
        "include_unverified": False,
    },
    "B": {
        "criteria_weights": {
            "Public Service Record": 10,
            "Communication Skills": 10,
            "Competence": 8,
            "Leadership Ability": 5,
        },
        "policies": {
            "Education and Academic Support": {"preference": 5, "weight": 10},
            "Environmental Sustainability": {"preference": 5, "weight": 9},
            "Student Welfare": {"preference": 5, "weight": 8},
        },
        "include_unverified": False,
    },
    "C": {
        "criteria_weights": {
            "Competence": 10,
            "Leadership Ability": 9,
            "Policy and Vision": 5,
            "Public Service Record": 3,
            "Accountability": 2,
            "Integrity": 1,
            "Communication Skills": 1,
        },
        "policies": {
            "Campus Facilities": {"preference": 5, "weight": 10},
            "Student Activities": {"preference": 5, "weight": 9},
            "Transparency": {"preference": 2, "weight": 4},
        },
        "include_unverified": False,
    },
}

# Convenient aliases for callers that prefer descriptive names.
VOTER_A = SAMPLE_PREFERENCES["A"]
VOTER_B = SAMPLE_PREFERENCES["B"]
VOTER_C = SAMPLE_PREFERENCES["C"]

__all__ = [
    "SAMPLE_CANDIDATES",
    "SAMPLE_PREFERENCES",
    "VOTER_A",
    "VOTER_B",
    "VOTER_C",
    "_ev",
    "_pol",
]
