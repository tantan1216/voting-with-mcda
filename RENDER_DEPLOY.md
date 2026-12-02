# Deploying to Render

These files are all that is needed to run the app on Render. No application
source was changed.

| File | Purpose |
|---|---|
| `requirements.txt` | Root requirements file Render installs by default (includes `gunicorn`) |
| `wsgi.py` | Production entry point: `gunicorn wsgi:app` |
| `render.yaml` | Optional Render Blueprint with build/start commands and env vars |

## 1. Push to GitHub

The project is currently not a Git repository.

```powershell
cd "C:\Users\ttian\OneDrive\Desktop\capstone finals"
git init
git add .
git status        # confirm .venv/, instance/, __pycache__/ are NOT staged
git commit -m "Initial commit"
gh repo create plmun-voting --private --source=. --remote=origin --push
```

If you want the demo candidate portraits in the deployed site (they are ignored
by `.gitignore`), add them explicitly:

```powershell
git add -f static/images/candidates/*.jpg
git commit -m "Add demo candidate portraits"
git push
```

## 2. Create the Render service

### Option A: Blueprint (uses `render.yaml`)

1. Render Dashboard -> **New** -> **Blueprint**.
2. Connect the GitHub repo and apply the blueprint.
3. Render creates the web service from `render.yaml`.

### Option B: Manual web service

1. Render Dashboard -> **New** -> **Web Service**.
2. Connect the GitHub repo.
3. Use these settings:

| Setting | Value |
|---|---|
| Runtime | Python |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn wsgi:app --bind 0.0.0.0:$PORT --worker-class gthread --workers 1 --threads 4 --timeout 120` |
| Health Check Path | `/login` |
| Instance Type | Free (demo) |

Set `PYTHON_VERSION=3.12.7` as an environment variable.

## 3. Environment variables

The blueprint sets these automatically. For a manual service, add them under
**Environment**:

| Key | Value | Notes |
|---|---|---|
| `SECRET_KEY` | random 64-char hex | Signs cookies and derives voter keys. Set once and never rotate it. |
| `SESSION_COOKIE_SECURE` | `1` | Render serves HTTPS. |
| `PYTHON_VERSION` | `3.12.7` | Avoids Python version drift. |

Generate a secret locally:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Changing `SECRET_KEY` later invalidates sessions and breaks the one-vote-per-
student voter-key check for already-cast ballots.

## 4. Persistence

Render's filesystem is ephemeral. On the free plan the SQLite database
(`instance/election.db`) and uploaded photos reset on every deploy or restart.
The app recreates and reseeds the database automatically, so the demo still
works, but votes/accounts are lost.

To keep data, use a paid instance and add a disk:

1. Add a disk mounted at `/var/data` (1 GB is plenty).
2. Add `DATABASE_PATH=/var/data/election.db`.

In `render.yaml` that looks like:

```yaml
    plan: starter
    disk:
      name: election-data
      mountPath: /var/data
      sizeGB: 1
    envVars:
      # ...existing entries...
      - key: DATABASE_PATH
        value: /var/data/election.db
```

Uploaded candidate photos still live under `static/` and remain ephemeral.

## 5. Email verification

By default no real email is sent. `DEMO_AUTH_MODE` is hardcoded to `True` and
`SMTP_HOST` is empty, so verification messages are written to
`instance/mail_outbox/` on Render's ephemeral disk.

To send real email, set `SMTP_HOST` and the related variables (`SMTP_PORT`,
`SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `MAIL_FROM`). Render blocks
outbound port 25, so use 587 (STARTTLS) or 465 (SSL). Registration only accepts
addresses on `INSTITUTIONAL_EMAIL_DOMAIN` (default `plmun.edu.ph`).

For the demo, the shared logins work without email:

| Role | Login |
|---|---|
| Student | any student number, e.g. `2026-00123` / `demo123` |
| Administrator | `ADMIN-001` / `admin-demo-123` |

## 6. Verify the deploy

1. Open the Render URL; `/` redirects to `/login`.
2. Log in with the administrator and a demo student.
3. Cast a test vote and check `/results`.
4. If the service returns 502, re-check the Start Command and `$PORT`.
5. If it returns 500, check the Render logs; usually `SECRET_KEY` or a missing
   writable folder.
