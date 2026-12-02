"""Plain-language guidance for the administrator evidence page.

Each criterion explains what it measures, why it matters, and which documents
are useful for verification. Keeping this here (instead of the database) means
the guidance travels with the code and works for the seeded criteria without a
schema migration.
"""

CRITERIA_GUIDANCE = {
    "Integrity": {
        "purpose": "Whether the candidate is honest, keeps commitments, and acts consistently with the rules.",
        "why": (
            "Student leaders are trusted with information, decisions, and sometimes funds. "
            "Integrity gaps are hard to repair and can undermine every other promise, so voters "
            "need verifiable signals rather than campaign claims."
        ),
        "documents": [
            "Certificate of good standing or clearance from the Office of Student Affairs or discipline office (dated, with a reference number).",
            "Signed conflict-of-interest or anti-corruption pledge, if your institution requires one.",
            "Audited or liquidated financial report for a previous organization or project.",
            "Meeting minutes showing how a mistake or complaint was disclosed and resolved.",
            "Reference letter from an adviser, professor, or office that has supervised the candidate.",
        ],
    },
    "Competence": {
        "purpose": "The skills, knowledge, and practical experience needed to do the position's work.",
        "why": (
            "A candidate can be well-meaning but still unable to run projects, manage a budget, or "
            "understand policy. Evidence of completed work is a stronger signal than confidence alone."
        ),
        "documents": [
            "Transcript, GWA, or academic honours relevant to the position.",
            "Certificates from trainings, seminars, or certifications related to the role.",
            "Portfolio or project report showing what was delivered, when, and by whom.",
            "Performance evaluation or reference from an employer, adviser, or organization head.",
            "Evidence of budget or event management (liquidation report, receipts, event post-mortem).",
        ],
    },
    "Leadership Ability": {
        "purpose": "The ability to organize people, build a team, and turn a plan into action.",
        "why": (
            "The position requires coordinating volunteers, offices, and deadlines. Leadership evidence "
            "shows the candidate can work with others, not just speak for them."
        ),
        "documents": [
            "Appointment letter or organization chart showing the leadership role and dates.",
            "Project charter, work plan, or committee assignment list.",
            "Team roster with roles and the candidate named as lead.",
            "Event or project completion report with results and attendance.",
            "Adviser or teammate reference describing how the candidate led.",
        ],
    },
    "Public Service Record": {
        "purpose": "Past service to students or the community, and how consistent that service has been.",
        "why": (
            "A track record shows whether the candidate has already chosen to serve when there was no "
            "election to win. It also shows which causes and communities they understand."
        ),
        "documents": [
            "Signed volunteer log or certificate with hours, dates, and the organization.",
            "Outreach, tutoring, or clean-up reports with beneficiary details.",
            "Organization service record or committee membership with dates.",
            "Letters from partner offices, barangays, or beneficiary groups.",
            "Photos are supporting context only; pair them with an official record.",
        ],
    },
    "Accountability": {
        "purpose": "Whether the candidate reports what they do, explains decisions, and owns mistakes.",
        "why": (
            "Students need to know where money and decisions go. A candidate who reports regularly and "
            "openly is easier to trust and easier to correct when something goes wrong."
        ),
        "documents": [
            "Liquidation or financial report for a previous project, with receipts or a summary.",
            "Public updates, newsletters, or social media posts that report results (dated).",
            "Minutes showing the candidate answered questions or disclosed a decision.",
            "Audit, evaluation, or feedback report and the candidate's written response.",
            "A written commitment to publish regular reports if elected (treat as a promise, not proof).",
        ],
    },
    "Communication Skills": {
        "purpose": "How clearly the candidate listens, explains ideas, and responds to students.",
        "why": (
            "A leader has to explain decisions, run consultations, and represent students to offices. "
            "Poor communication makes even good plans hard to carry out."
        ),
        "documents": [
            "Minutes or recordings of forums, debates, or consultations the candidate led.",
            "Published articles, speeches, or podcast/video links with dates.",
            "Feedback forms or evaluations from peers, students, or advisers.",
            "Certificates or awards in debate, writing, hosting, or public speaking.",
            "Samples of written communication such as memos, proposals, or documentation.",
        ],
    },
    "Policy and Vision": {
        "purpose": "Whether the candidate has a clear, realistic plan for the position.",
        "why": (
            "Voters need to compare concrete plans, not slogans. A plan with timelines and costs is "
            "easier to scrutinize and easier to hold the candidate to later."
        ),
        "documents": [
            "Platform or position paper with goals, timeline, budget, and responsible offices.",
            "Feasibility note or consultation minutes with the office that would implement it.",
            "Endorsement or resolution from a student organization, if applicable.",
            "Monitoring or evaluation plan showing how progress will be reported.",
            "Cost estimates or supplier quotations for proposed projects.",
        ],
    },
}

_GENERIC_GUIDANCE = {
    "purpose": "What this criterion measures for the position.",
    "why": (
        "This criterion helps voters compare candidates on a relevant part of the role. "
        "Only include a score when there is a document a reviewer could check."
    ),
    "documents": [
        "Official record, certificate, report, or signed reference that names the candidate and is dated.",
        "A public URL or file reference that another reviewer can open.",
        "A short explanation linking the document to the score.",
    ],
}


def guidance_for(name, description=""):
    """Return guidance for a criterion, with a safe fallback for custom names."""
    base = CRITERIA_GUIDANCE.get(name)
    if base:
        return base
    return {
        "purpose": description or _GENERIC_GUIDANCE["purpose"],
        "why": _GENERIC_GUIDANCE["why"],
        "documents": list(_GENERIC_GUIDANCE["documents"]),
    }
