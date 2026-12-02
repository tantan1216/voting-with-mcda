# Student Election Voting System (prototype)

A Flask + SQLite **student election voting system** with an optional,
clearly separated **recommendation engine**:

- a ballot page where each student votes once per position,
- **student registration with institutional email verification** and one account
  per Student ID Number,
- anonymous ballot storage using a one-way voter key,
- live tallies while voting is open and final results after it closes,
- a decision-support questionnaire that ranks candidates by compatibility,
- evidence and policy-platform tools with transparent keyword-based NLP suggestions,
  plus an optional AI second opinion for evidence sources,
- an administrator portal for candidates, election settings and vote administration.

All candidates and data in this repository are **fictional demo data**.

> Recommendation compatibility scores are decision support only. They are not
> votes, not forecasts, and never change the election tally. Election results
> live at `/results`; personal matches live at `/recommendations`.

## Run it locally (VS Code)

```bash
# 1. open the folder in VS Code, then open the integrated terminal (Ctrl+`)
python -m venv .venv

# 2. activate it
#    Windows (PowerShell):  .venv\Scripts\Activate.ps1
#    macOS / Linux:         source .venv/bin/activate

# 3. install packages
pip install -r requirements.txt

# 4. start the app (the database is created and seeded automatically on first run)
python app.py
```

Open <http://127.0.0.1:5000>.

| Role | Login |
|---|---|
| Student (demo mode) | any student number such as `2026-00123`, password `demo123` |
| Student (registered) | the Student ID Number, institutional email and password used at registration (email must be verified) |
| Administrator | open **Administrator portal** on the login page: `ADMIN-001` / `admin-demo-123` |

Change these in `config.py` (and set a real `SECRET_KEY`) before any real use.

## Student registration and email verification

Open **Register** on the login page, or visit `/register`.

1. Full Name, Student ID Number, institutional email, password and confirmation
   are validated on both the client and the server.
2. Only addresses whose domain is exactly `plmun.edu.ph` are accepted. Personal
   providers (Gmail, Yahoo, Outlook, …) and look-alike domains such as
   `plmun.edu.ph.evil.example` are rejected. Emails are lower-cased and trimmed
   before duplicate checks; student IDs are upper-cased.
3. `users.student_id` and `users.email` are `UNIQUE` (case-insensitive indexes
   are also created), so one Student ID Number and one email can only ever
   belong to one account.
4. The account is created with `email_verified = 0`. A cryptographically random
   6-digit OTP is generated, **scrypt-hashed** and stored with a 5-minute expiry
   and an attempt counter. The raw code only exists long enough to be emailed.
5. The verification page accepts a six-digit code, resends after a cooldown, and
   locks a code after five wrong attempts. OTP requests are also rate-limited.
6. Successful verification sets `email_verified = 1`, clears every OTP field and
   activates the account. Unverified accounts are refused at login (they are
   redirected to the verification page, never given a student session).
7. Once verified, the student logs in with their registered credentials and the
   existing voting/recommendation flows work unchanged.

### Email delivery configuration

Real delivery uses SMTP (`smtplib`). Configure it with environment variables or
`instance/local_settings.json`:

| Variable | Default | Purpose |
|---|---|---|
| `SMTP_HOST` | — | Mail server host name |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | — | SMTP login (omit for an unauthenticated relay) |
| `SMTP_USE_TLS` | `1` | STARTTLS on port 587 |
| `SMTP_USE_SSL` | `0` | Implicit TLS (usually port 465) |
| `SMTP_TIMEOUT` | `15` | Connection timeout in seconds |
| `MAIL_FROM` | `no-reply@plmun.edu.ph` | Envelope sender |
| `MAIL_FROM_NAME` | `PLMUN Voting System` | Display name |
| `MAIL_SUPPRESS_SEND` | on in demo mode without SMTP | Write `.eml` files to `instance/mail_outbox` instead of sending |

In demo mode with no SMTP host, registration messages are written to the
git-ignored `instance/mail_outbox/` folder so the full flow can be demonstrated
without a mail server. Set `DEMO_AUTH_MODE = False` and configure SMTP for a real
deployment; the app then refuses to silently pretend an email was delivered.
Raw OTP values are never returned in an HTTP response, written to logs, or stored
in the database in plaintext. During automated tests the message is captured in
`app.extensions["mail_outbox"]` instead of being sent.

OTP behaviour can be tuned with `OTP_TTL_MINUTES` (default 5),
`OTP_MAX_ATTEMPTS` (5), `OTP_RESEND_COOLDOWN_SECONDS` (60),
`OTP_MAX_SENDS_PER_WINDOW` (5) and `OTP_SEND_WINDOW_MINUTES` (60).

Reset the demo data (rebuilds criteria, evaluations and platforms too):
`python -m database.seed --reset`

## Run the tests

```bash
pytest -q
```

## How voting works

```
Browser (HTML/CSS/JS) --HTTP--> Flask routes --SQL queries--> SQLite
                                      |
                                      +--> ballots (one per voter key)
                                      +--> votes   (one per position per ballot)
```

* **One ballot per student.** On login, the student number is converted into an
  HMAC-SHA256 *voter key*. Only that key is stored with the ballot; the student
  number itself is never written to the database.
* **One vote per position.** The `votes` table has `UNIQUE (ballot_id, position)`.
* **Abstentions.** Leaving a position blank records an abstention for that position.
* **Final ballots.** A submitted ballot cannot be edited. The receipt page shows a
  short voter reference and the recorded selections.
* **Results visibility.** While voting is open, students see tallies only after they
  have voted. Once an administrator closes voting, final results are visible to every
  logged-in student.
* **Delete protection.** A candidate with recorded votes cannot be deleted until all
  ballots are reset, so tallies cannot change retroactively.

## Data integrity (ACID) and session cookies

### Database transactions

Every write goes through `database.database.transaction()`:

* a ballot header and all of its vote rows are committed together or not at all;
* duplicate ballots are rejected by `ballots.voter_key UNIQUE` inside that same
  transaction, so two simultaneous requests cannot both succeed;
* an administrator's evidence sheet and the election settings form are each
  saved as one batch;
* each connection enables `foreign_keys`, WAL, `synchronous=FULL` and a
  5-second `busy_timeout`.

| Property | How it is provided |
|---|---|
| Atomicity | `transaction()` commits once; any exception rolls the whole block back |
| Consistency | CHECK/UNIQUE constraints, foreign keys, `ON DELETE RESTRICT` on voted candidates |
| Isolation | one connection per request, serialised writers, `BEGIN IMMEDIATE` for read-then-write |
| Durability | WAL + `synchronous=FULL`; `commit()` reaches disk before the response |

### Session cookie

Login uses Flask's signed session cookie (name `plmun_session`) with
`HttpOnly`, `SameSite=Lax`, `Path=/` and an idle timeout of
`SESSION_LIFETIME_MINUTES` (default 30). Set `SESSION_COOKIE_SECURE=1` when the
site runs over HTTPS. The cookie is signed, **not encrypted**, so it carries only
the role, the one-way voter key and display details — never the password.

The login form has a **Remember me** option. When it is ticked the cookie lasts
`REMEMBER_ME_DAYS` (default 30) instead of the short idle timeout; leave it
unticked on shared or kiosk computers. Set `REMEMBER_ME_DAYS=0` to hide the
long-lived behaviour entirely.

`SECRET_KEY`, `SESSION_COOKIE_NAME`, `SESSION_COOKIE_SECURE`,
`SESSION_LIFETIME_MINUTES` and `REMEMBER_ME_DAYS` can be set in the environment
or in `instance/local_settings.json`. When `DEMO_AUTH_MODE = False`, the
application refuses to start if `SECRET_KEY` is still the development default,
because a known key lets anyone forge an administrator session cookie.

## Recommendation engine (decision support)

The questionnaire asks two kinds of questions:

1. **Qualification priorities** — how important each criterion is (1–10).
2. **Policy topics** — the emphasis the student prefers (1–5) and how much that
   topic matters (1–10). “No preference” leaves a topic out entirely.

### Scoring

```
compatibility = Σ(importance × match) / Σ(importance)
qualification match = recorded score ÷ 10
policy match        = 1 − |student preference − candidate position| ÷ 4
```

* **Missing evidence is excluded, never scored as zero.** The engine reports how
  much of the student's chosen importance was actually covered.
* **Unverified evidence is excluded by default.** Students can opt in — the score
  is still labelled and the breakdown shows which items were used.
* **Minimum coverage.** A candidate needs evidence covering at least
  `MIN_EVIDENCE_COVERAGE` (default `0.5`, i.e. 50%) of the selected importance.
  Below that the page shows *Insufficient evidence* instead of a misleading score.
* **Ties** share the same rank (for example `[1, 1, 3]`).
* Every score comes with a plain-language explanation: summary, strengths, weaker
  areas, evidence left out, the formula used, and a non-binding disclaimer.

Scores are always grouped by position and kept on separate pages from election
results.

### Student pages

| Route | Purpose |
|---|---|
| `/questionnaire` | Priority questionnaire with sample profiles |
| `/recommendations` | Ranked compatibility matches (not election results) |
| `/recommendations/breakdown/<candidate_id>` | Per-item score breakdown and evidence |
| `/recommendations/compare` | Side-by-side candidate comparison |
| `POST /recommendations/calculate` | JSON or form calculation; stores answers in the session |
| `POST /recommendations/clear` | Removes the saved questionnaire answers |

Answers are stored only in the login session (`recommendation_preferences`), so
they disappear on logout. The JSON calculation endpoint expects the `X-CSRF-Token`
header (the form fallback uses the normal `csrf_token` field).

## Administrator features

* Add, edit and remove candidates (with validated image uploads).
* Add election positions.
* Open or close voting.
* View live/final results and the number of ballots and votes.
* Reset all ballots (requires typing `RESET`).
* Record **qualification evidence** per candidate: score, reason, source and
  verified/unverified status. Leaving all fields blank removes an evaluation.
* Record **policy platforms**: category, position (1–5), description, source and
  verification status.
* Use the **NLP policy suggestions** tool on a candidate statement. The transparent
  keyword classifier proposes policy categories and key words; nothing is saved
  automatically.
* Use **AI check** beside an evidence source. This always runs the offline rule
  checker and, when configured, adds a language-model second opinion.

### Optional AI second opinion for evidence sources

The source checker is safe to run with no network and no API key. It always uses
the offline rules in `nlp/source_verifier.py`; the AI review is an optional extra
that is merged with those rules.

Configure it with environment variables (or the matching keys in `config.py`):

| Variable | Default | Purpose |
|---|---|---|
| `AI_SOURCE_REVIEW` | `auto` | `auto` enables the review when a key exists; `0` disables it |
| `LLM_API_KEY` | — | API key (falls back to `OPENAI_API_KEY`) |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible chat-completions endpoint |
| `LLM_MODEL` | `gpt-4o-mini` | Model name |
| `LLM_TIMEOUT` | `12` | Request timeout in seconds |
| `LLM_MAX_TOKENS` | `700` | Response size limit |

```bash
# PowerShell example
$env:LLM_API_KEY = "sk-..."
$env:LLM_MODEL = "gpt-4o-mini"
python app.py
```

You can also keep the key out of `config.py` by creating an optional local file
that is already ignored by version control:

```json
// instance/local_settings.json
{
  "LLM_API_KEY": "sk-...",
  "LLM_MODEL": "gpt-4o-mini"
}
```

Restart the app after creating or editing that file. `instance/` is ignored by
`.gitignore`, so the key is not committed with the source.

Behaviour and guardrails:

* the AI **never fetches the web** and cannot prove that a document exists;
* placeholder/fictional, social-media and missing-source references are never
  promoted to *Verified* by the model;
* a claim the model judges unsupported caps the score at 40 and stays unverified;
* every failure (no key, timeout, bad JSON) falls back to the offline result, and
  the panel says which review ran;
* the panel shows the combined score, confidence, signals from both reviews, and
  a short list of fixes that would strengthen the source.

## Folder guide

| Path | Responsibility |
|---|---|
| `app.py` | Flask application factory, CSRF protection, security headers, blueprint registration |
| `config.py` | configuration, demo credentials, `MIN_EVIDENCE_COVERAGE` |
| `database/` | schema, queries, demo seed data (criteria, evaluations, platforms) |
| `recommendation/` | compatibility scoring, policy matching, explanations, sample data |
| `nlp/` | text cleaning, keyword extraction, rule-based classification, source verification and optional LLM review |
| `routes/auth.py` | login/logout, unverified-account gating and access decorators |
| `routes/registration.py` | registration, institutional email validation, OTP verify/resend |
| `services/registration.py` | validation, OTP generation/hashing, expiry helpers |
| `services/mailer.py` | SMTP delivery and local demo outbox |
| `services/rate_limit.py` | in-memory sliding-window limits for registration/OTP |
| `routes/vote.py` | ballot page, vote validation, receipt |
| `routes/results.py` | election results visibility rules and tallies |
| `routes/candidates.py` | dashboard, candidate list and profiles |
| `routes/questionnaire.py` | questionnaire page |
| `routes/recommendations.py` | calculation API, matches, breakdown, comparison, clear |
| `routes/admin.py` | administrator portal, evidence/platform/NLP tools |
| `templates/`, `static/` | green glassmorphism UI |
| `tests/` | end-to-end and engine unit tests |

## Notes on the NLP helper

`nlp/` intentionally uses a small, dependency-free, rule-based classifier rather
than a heavyweight model: each policy category has a keyword/phrase vocabulary,
suggestions are ranked by how many sentences mention the topic, and ties keep the
order in which the topics appear. This makes the suggestions predictable and easy
to explain during a demo. Helpers are also exported as friendly aliases
(`classify_policy`, `suggest_categories`, `get_keywords`, `normalise_text`, …).

The evidence-source checker follows the same principle. The rules always run and
produce the explainable base result. The optional LLM review uses only the Python
standard library (`urllib`), runs only when a key is configured, and is merged
conservatively; it is a second opinion, not an authority.

## Using real photos

Place `static/images/background.jpg` and `static/images/campus.jpg` (and replace
`logo.svg`/add `logo.png`). The bundled SVG illustrations are used automatically
until then. Candidate photos can be uploaded from the administrator portal.

## Known limitations (prototype)

* Demo authentication remains available when `DEMO_AUTH_MODE = True`: any
  student number with the shared demo password is accepted. Set it to `False`
  for a real deployment so only verified registered accounts can log in.
* Login and registration rate-limiting are in-memory and reset on restart;
  use a shared store (for example Redis) behind a multi-process deployment.
* There is no SMS verification, audit log, or external ballot receipt
  verification service.
* Questionnaire answers are session-only, and candidate evidence is fictional
  demonstration data.
* The optional AI source review needs an external API key and internet access. It
  is a second opinion only: neither the rules nor the model can prove that a
  document exists, and the administrator still makes the final verification call.
* Deleting `instance/election.db` and re-running the app rebuilds the demo election.
