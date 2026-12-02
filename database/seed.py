"""Seed the database with CLEARLY LABELLED FICTIONAL demonstration data.

Run:  python -m database.seed          (adds data only if the database is empty)
      python -m database.seed --reset  (wipes and re-seeds)

No ballots are seeded: a fresh election starts with zero votes.
"""
import os
import sqlite3
import sys
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

from config import Config
from database.models import init_schema

CRITERIA = [
    ("Integrity", "Honesty and consistency between words and actions.",
     "1-3: documented conduct concerns | 4-6: no concerns, limited record | 7-8: consistent, verifiable honesty | 9-10: exemplary, independently documented"),
    ("Competence", "Skills and knowledge relevant to the position.",
     "1-3: little relevant skill shown | 4-6: some relevant experience | 7-8: strong relevant record | 9-10: outstanding, verified achievements"),
    ("Leadership Ability", "Ability to organise, motivate and guide a team.",
     "1-3: no leadership shown | 4-6: led small activities | 7-8: led sizeable projects | 9-10: led major initiatives with results"),
    ("Public Service Record", "Past service to the student body or community.",
     "1-3: none documented | 4-6: occasional service | 7-8: sustained service | 9-10: extensive, verified service"),
    ("Accountability", "Willingness to report, explain and accept responsibility.",
     "1-3: avoids reporting | 4-6: reports on request | 7-8: regular public reporting | 9-10: proactive, transparent reporting"),
    ("Communication Skills", "Clarity in listening and speaking to students.",
     "1-3: unclear communication | 4-6: adequate | 7-8: clear and responsive | 9-10: highly effective, documented outreach"),
    ("Policy and Vision", "Clarity and feasibility of the candidate's plan.",
     "1-3: vague or unrealistic | 4-6: partial plan | 7-8: clear, feasible plan | 9-10: detailed, costed, feasible plan"),
]

POLICY_CATEGORIES = [
    ("Student Welfare", "Health, counselling, financial aid and student support services."),
    ("Education and Academic Support", "Tutoring, learning resources, academic policies."),
    ("Campus Facilities", "Buildings, classrooms, internet, libraries and common spaces."),
    ("Student Representation", "Student voice in university decision-making."),
    ("Transparency", "Open reporting of student funds and decisions."),
    ("Environmental Sustainability", "Waste reduction, energy use, green initiatives."),
    ("Student Activities", "Clubs, events, sports and cultural programmes."),
]

POSITIONS = ["Mayor", "Vice Mayor", "Councilor"]

# Portraits supplied for the demo candidates (files live in static/images/candidates/).
# Assigned by candidate in the order the candidates are shown on the site.
CANDIDATE_IMAGES = {
    "Juan Dela Cruz": "male_candidate_1.jpg",
    "Maria Santos": "female_candidate_1.jpg",
    "Rafael Reyes": "male_candidate_2.jpg",
    "Ana Villanueva": "female_candidate_2.jpg",
    "Carlo Mendoza": "male_candidate_3.jpg",
    "Lea Garcia": "female_candidate_3.jpg",
    "Paolo Bautista": "male_candidate_4.jpg",
}

CANDIDATES = [
    {
        "name": "Juan Dela Cruz", "position": "Mayor", "party": "Bagong PLMun",
        "biography": "Third-year Public Administration student and former class representative.",
        "education": "BS Public Administration (3rd year)",
        "qualifications": "Class representative (2 terms); Organised campus clean-up drive; Financial literacy workshop speaker",
        "eval": {
            "Integrity": (9, "Publicly shared his term expense report both terms.", "Demo: Class report 2025 (fictional)", "verified"),
            "Competence": (8, "Managed a P50,000 events budget without deficit.", "Demo: Events office record (fictional)", "verified"),
            "Leadership Ability": (9, "Led a 40-member volunteer drive.", "Demo: Volunteer roster (fictional)", "verified"),
            "Public Service Record": (8, "Two terms as class representative.", "Demo: Registrar note (fictional)", "verified"),
            "Accountability": (9, "Posted monthly updates to classmates.", "Demo: Class page archive (fictional)", "verified"),
            "Communication Skills": (7, "Regular open forums; limited written outreach.", "Demo: Forum minutes (fictional)", "verified"),
            "Policy and Vision": (8, "Clear, phased plan with timelines.", "Demo: Platform document (fictional)", "verified"),
        },
        "policies": [
            ("Transparency", "Publish student fund reports", "Quarterly public reports of all student council funds.", 5, "Demo: Platform p.2 (fictional)", "verified"),
            ("Campus Facilities", "Improve study spaces", "Extend library hours and add charging stations.", 4, "Demo: Platform p.3 (fictional)", "verified"),
            ("Student Welfare", "Counselling access", "Partner with guidance office for walk-in hours.", 4, "Demo: Platform p.4 (fictional)", "verified"),
            ("Student Representation", "Student seats in committees", "Request seats on two academic committees.", 4, "Demo: Platform p.5 (fictional)", "verified"),
            ("Environmental Sustainability", "Recycling stations", "Pilot recycling stations in two buildings.", 3, "Demo: Platform p.6 (fictional)", "verified"),
        ],
    },
    {
        "name": "Maria Santos", "position": "Mayor", "party": "Student Green Alliance",
        "biography": "Fourth-year Education student, peer tutor and campus sustainability volunteer.",
        "education": "BS Secondary Education (4th year)",
        "qualifications": "Peer tutoring coordinator; Sustainability club officer; Dean's lister",
        "eval": {
            "Integrity": (8, "No conduct concerns; clear record.", "Demo: Student affairs note (fictional)", "verified"),
            "Competence": (8, "Coordinated 25 peer tutors across 3 departments.", "Demo: Tutoring programme report (fictional)", "verified"),
            "Leadership Ability": (7, "Led club projects; no campus-wide role yet.", "Demo: Club records (fictional)", "verified"),
            "Public Service Record": (9, "Three years of volunteer tutoring and clean-ups.", "Demo: Volunteer log (fictional)", "verified"),
            "Accountability": (7, "Reports at club general assemblies.", "Demo: Club minutes (fictional)", "verified"),
            "Communication Skills": (9, "Hosts student podcast and open Q&As.", "Demo: Podcast archive (fictional)", "verified"),
        },
        "policies": [
            ("Education and Academic Support", "Free peer tutoring", "Expand peer tutoring to every department.", 5, "Demo: Platform p.1 (fictional)", "verified"),
            ("Environmental Sustainability", "Campus green plan", "Adopt a campus-wide waste reduction plan.", 5, "Demo: Platform p.2 (fictional)", "verified"),
            ("Student Welfare", "Mental health awareness", "Peer-support training for student leaders.", 4, "Demo: Platform p.3 (fictional)", "verified"),
            ("Student Activities", "More student events", "Monthly cross-department events.", 3, "Demo: Platform p.4 (fictional)", "unverified"),
        ],
    },
    {
        "name": "Rafael Reyes", "position": "Mayor", "party": "Team Lakas",
        "biography": "Second-year Engineering student and varsity team captain.",
        "education": "BS Civil Engineering (2nd year)",
        "qualifications": "Varsity team captain; Led facilities survey of 600 students; Robotics club member",
        "eval": {
            "Integrity": (7, "No concerns; shorter record.", "Demo: Coach reference (fictional)", "unverified"),
            "Competence": (8, "Ran a facilities survey with 600 responses.", "Demo: Survey report (fictional)", "verified"),
            "Leadership Ability": (8, "Team captain for two seasons.", "Demo: Athletics office (fictional)", "verified"),
            "Public Service Record": (5, "Occasional volunteering at sports clinics.", "Demo: Clinic roster (fictional)", "verified"),
            "Accountability": (6, "Shares survey results on request.", "Demo: Survey report (fictional)", "verified"),
            "Communication Skills": (7, "Clear in team settings.", "Demo: Coach reference (fictional)", "unverified"),
            "Policy and Vision": (7, "Facility-focused plan with partial costing.", "Demo: Platform document (fictional)", "verified"),
        },
        "policies": [
            ("Campus Facilities", "Upgrade classrooms and Wi-Fi", "Fund Wi-Fi upgrades and classroom repairs.", 5, "Demo: Platform p.1 (fictional)", "verified"),
            ("Student Activities", "Sports and clubs funding", "Increase club and sports grants.", 5, "Demo: Platform p.2 (fictional)", "verified"),
            ("Transparency", "Publish survey results", "Share survey data publicly.", 3, "Demo: Platform p.3 (fictional)", "verified"),
        ],
    },
    {
        "name": "Ana Villanueva", "position": "Vice Mayor", "party": "Bagong PLMun",
        "biography": "Third-year Communication student and student newspaper editor.",
        "education": "BA Communication (3rd year)",
        "qualifications": "Student newspaper editor; Organised debate series; Media literacy trainer",
        "eval": {
            "Integrity": (8, "Corrections policy enforced at the paper.", "Demo: Newspaper policy (fictional)", "verified"),
            "Competence": (7, "Managed a 15-person editorial team.", "Demo: Masthead (fictional)", "verified"),
            "Leadership Ability": (8, "Editor-in-chief for two semesters.", "Demo: Masthead (fictional)", "verified"),
            "Public Service Record": (6, "Free media-literacy workshops.", "Demo: Workshop flyers (fictional)", "verified"),
            "Accountability": (9, "Publishes yearly editorial financial summary.", "Demo: Annual summary (fictional)", "verified"),
            "Communication Skills": (10, "Award-winning student writer and speaker.", "Demo: Awards list (fictional)", "verified"),
            "Policy and Vision": (7, "Clear but ambitious plan.", "Demo: Platform document (fictional)", "verified"),
        },
        "policies": [
            ("Transparency", "Open council meetings", "Livestream and archive council meetings.", 5, "Demo: Platform p.1 (fictional)", "verified"),
            ("Student Representation", "Student feedback portal", "Create a feedback portal with monthly responses.", 5, "Demo: Platform p.2 (fictional)", "verified"),
            ("Student Activities", "Debate and arts events", "Quarterly arts and debate events.", 4, "Demo: Platform p.3 (fictional)", "verified"),
        ],
    },
    {
        "name": "Carlo Mendoza", "position": "Vice Mayor", "party": "Student Green Alliance",
        "biography": "Fourth-year Nursing student and health-awareness volunteer.",
        "education": "BS Nursing (4th year)",
        "qualifications": "Health-awareness volunteer; First-aid trainer; Hospital outreach organiser",
        "eval": {
            "Integrity": (8, "Clear record.", "Demo: Nursing dept note (fictional)", "verified"),
            "Competence": (8, "Certified first-aid trainer.", "Demo: Certificate (fictional)", "verified"),
            "Leadership Ability": (7, "Led outreach teams of 12.", "Demo: Outreach roster (fictional)", "verified"),
            "Public Service Record": (10, "Four years of health outreach.", "Demo: Outreach logs (fictional)", "verified"),
            "Accountability": (7, "Reports outcomes after each outreach.", "Demo: Outreach reports (fictional)", "verified"),
            "Communication Skills": (7, "Effective in small groups.", "Demo: Peer feedback (fictional)", "unverified"),
        },
        "policies": [
            ("Student Welfare", "Health and wellness week", "Annual health check and counselling week.", 5, "Demo: Platform p.1 (fictional)", "verified"),
            ("Education and Academic Support", "Study support groups", "Faculty-student study groups.", 3, "Demo: Platform p.2 (fictional)", "verified"),
        ],
    },
    {
        "name": "Lea Garcia", "position": "Councilor", "party": "Team Lakas",
        "biography": "Second-year Information Technology student and library volunteer.",
        "education": "BS Information Technology (2nd year)",
        "qualifications": "Library volunteer; Built the department help-desk tracker; Hackathon participant",
        "eval": {
            "Integrity": (8, "Clear record.", "Demo: Library supervisor note (fictional)", "verified"),
            "Competence": (8, "Delivered a working help-desk tracker.", "Demo: Project repo (fictional)", "verified"),
            "Leadership Ability": (6, "Led a 5-person project team.", "Demo: Project repo (fictional)", "verified"),
            "Public Service Record": (7, "Two years library volunteering.", "Demo: Library log (fictional)", "verified"),
            "Accountability": (8, "Public change log for the tracker.", "Demo: Project repo (fictional)", "verified"),
            "Communication Skills": (6, "Writes clear documentation.", "Demo: Docs (fictional)", "verified"),
            "Policy and Vision": (7, "Digital services focus.", "Demo: Platform document (fictional)", "verified"),
        },
        "policies": [
            ("Campus Facilities", "Library and computer labs", "Longer library hours; refresh lab computers.", 4, "Demo: Platform p.1 (fictional)", "verified"),
            ("Education and Academic Support", "Digital learning resources", "Shared online study resource hub.", 5, "Demo: Platform p.2 (fictional)", "verified"),
            ("Transparency", "Public project tracker", "Track council requests publicly.", 4, "Demo: Platform p.3 (fictional)", "verified"),
        ],
    },
    {
        "name": "Paolo Bautista", "position": "Councilor", "party": "Independent",
        "biography": "First-year Business student and student-activities volunteer.",
        "education": "BS Business Administration (1st year)",
        "qualifications": "Orientation week volunteer; Events committee member",
        "eval": {
            "Integrity": (6, "Short record; no concerns.", "Demo: Orientation office (fictional)", "unverified"),
            "Communication Skills": (7, "Emcee at orientation events.", "Demo: Event programme (fictional)", "verified"),
        },
        "policies": [
            ("Student Activities", "Freshman welcome programme", "Expanded welcome events.", 5, "Demo: Platform p.1 (fictional)", "verified"),
        ],
    },
]


def seed(db_path=None, reset=False, demo_mode=None, default_schedule_college=None,
         demo_course_code=None):
    db_path = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    if reset and os.path.exists(db_path):
        os.remove(db_path)

    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    init_schema(
        db,
        demo_mode=Config.DEMO_AUTH_MODE if demo_mode is None else demo_mode,
        default_schedule_college=(
            getattr(Config, "DEFAULT_SCHEDULE_COLLEGE", "CITCS")
            if default_schedule_college is None else default_schedule_college
        ),
        demo_course_code=(
            getattr(Config, "DEMO_STUDENT_COURSE", "BSIT")
            if demo_course_code is None else demo_course_code
        ),
    )

    if db.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] > 0:
        db.close()
        return False

    for i, name in enumerate(POSITIONS, start=1):
        db.execute("INSERT OR IGNORE INTO positions (name, sort_order) VALUES (?,?)", (name, i))
    for name, desc, rubric in CRITERIA:
        db.execute("INSERT INTO criteria (name, description, rubric) VALUES (?,?,?)", (name, desc, rubric))
    for name, desc in POLICY_CATEGORIES:
        db.execute("INSERT INTO policy_categories (name, description) VALUES (?,?)", (name, desc))

    crit_ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM criteria")}
    cat_ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM policy_categories")}

    for c in CANDIDATES:
        cur = db.execute(
            "INSERT INTO candidates (name, position, party, biography, education, qualifications, image, is_demo)"
            " VALUES (?,?,?,?,?,?,?,1)",
            (c["name"], c["position"], c["party"], c["biography"], c["education"],
             c["qualifications"], CANDIDATE_IMAGES.get(c["name"])),
        )
        cid = cur.lastrowid
        for crit, (score, expl, src, status) in c["eval"].items():
            db.execute(
                "INSERT INTO candidate_evaluations (candidate_id, criteria_id, score, explanation,"
                " evidence_source, verification_status) VALUES (?,?,?,?,?,?)",
                (cid, crit_ids[crit], score, expl, src, status),
            )
        for cat, title, desc, pos, src, status in c["policies"]:
            db.execute(
                "INSERT INTO candidate_platforms (candidate_id, policy_category_id, title, description,"
                " position_value, source, verification_status, date_recorded) VALUES (?,?,?,?,?,?,?,?)",
                (cid, cat_ids[cat], title, desc, pos, src, status, "2026-10-15"),
            )

    # Demo admin account (password is hashed, never stored in plain text).
    db.execute(
        "INSERT OR IGNORE INTO users (student_id, full_name, password_hash, role, email_verified, created_at)"
        " VALUES (?,?,?,'admin',1,?)",
        (Config.DEMO_ADMIN_NUMBER, "Election Administrator",
         generate_password_hash(Config.DEMO_ADMIN_PASSWORD),
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )

    info = {
        "title": Config.ELECTION_TITLE,
        "university": Config.UNIVERSITY_NAME,
        "voting_period": "Demo dates: Nov 10 - Nov 14, 2026",
        "voting_status": "open",
        "note": "DEMO DATA (fictional)",
    }
    for k, v in info.items():
        db.execute("INSERT OR REPLACE INTO election_info (key, value) VALUES (?,?)", (k, v))

    db.commit()
    db.close()
    return True


if __name__ == "__main__":
    created = seed(reset="--reset" in sys.argv)
    print("Database seeded with demo data." if created else "Database already has data (use --reset to rebuild).")
