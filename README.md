# WakeKeeper — Render keep-alive bot

WakeKeeper is a self-hosted bot for free [Render](https://render.com) web services. Paste your
`*.onrender.com` links into the React dashboard, and a Django scheduler pings each app before
Render's 15-minute idle timer expires, so the app stays awake.

> **Read this first:** Render's free plan is intentionally limited. Keeping services awake 24/7
> burns through the workspace's 750 free instance hours fast (~730 hours per always-on service per
> month), and the bot itself is also a free service that can fall asleep. WakeKeeper handles the
> second problem with an external cron, but **no bot can get around the hours limit**. See
> [Free-tier reality check](#free-tier-reality-check) before you rely on this.

---

## What you get

- **One-page React dashboard** — paste a list of links, watch status, latency, failure counts and
  ping history.
- **Django REST API** — targets, bulk import, manual ping, logs, stats, health.
- **In-process scheduler** — no Redis, no Celery, no worker dyno. One web service is enough.
- **Bulk paste** — newline-, comma- or space-separated URLs; duplicates and invalid links are
  skipped with a reason.
- **Per-app intervals** — default 10 minutes (safely under Render's 15-minute idle timeout).
- **Ping history** — last 200 checks per app, plus live latency and HTTP status.
- **Cron endpoint** — an external scheduler can wake the bot *and* force a ping of every app.
- **Single-service deployment** — the React build is served by Django via WhiteNoise, so there is
  no CORS setup and no second service to manage.
- **Deploy blueprint included** — `render.yaml` + `build.sh`.

## Tech stack

| Layer     | Choice                                                        |
| --------- | ------------------------------------------------------------- |
| Backend   | Django 6.1, Django REST Framework, Python 3.14                |
| Scheduler | Python `threading` + `ThreadPoolExecutor` (in-process)        |
| Frontend  | React 19 + Vite 7 (plain CSS, no UI framework)                |
| Static    | WhiteNoise                                                    |
| Database  | SQLite by default, PostgreSQL through `DATABASE_URL`          |
| Hosting   | Render free web service (single service)                      |

## How it works

```text
 ┌──────────────────────┐        HTTP/JSON        ┌───────────────────────────┐
 │ React dashboard      │ ◀─────────────────────▶ │ Django REST API           │
 │ (same origin)        │                         │ + in-process scheduler    │
 └──────────────────────┘                         └─────────────┬─────────────┘
                                                                │ GET every N minutes
                                                                ▼
                                                   https://your-app.onrender.com
                                                   (must be < 15 min to stay awake)

 external cron ──GET/POST /api/health/ or /api/cron/──▶ keeps WakeKeeper itself awake
```

1. You paste URLs; each becomes a `Target` with an interval (default 10 min).
2. Every 20 seconds the scheduler looks for targets whose interval has elapsed.
3. Due URLs are fetched in parallel (`GET`, redirects followed). Status code, latency and errors
   are stored, and the last check is shown in the dashboard.
4. A successful check is any `2xx`/`3xx`. Failures are recorded but the bot keeps retrying.
5. While the Django process is awake, the scheduler runs. If the whole Render service is asleep,
   nothing runs — that is why step 6 exists.
6. An **external** free cron (cron-job.org, UptimeRobot, GitHub Actions, …) calls the bot every
   ~10 minutes. That request wakes the bot; `/api/cron/` additionally triggers a full ping cycle,
   so targets are refreshed even if the in-process scheduler was asleep.

## Quick start

**Requirements:** Python 3.12+ (3.14 recommended), Node.js 22.12+.

### 1. Backend

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
python backend/manage.py migrate
python backend/manage.py runserver
```

The API is now at <http://127.0.0.1:8000/api/health/> and the scheduler is running.

### 2. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Vite proxies `/api` to Django, so no CORS configuration is needed.

### 3. Production-style preview (single service)

```bash
cd frontend
npm ci
npm run build
cd ..
python backend/manage.py collectstatic --noinput
python backend/manage.py runserver
```

Open <http://127.0.0.1:8000>. Django serves the built React app, its assets, and the API from the
same origin. This is exactly what runs on Render.

Optional Django admin:

```bash
python backend/manage.py createsuperuser
# visit /admin/
```

## Deploying to Render

The short version (full walkthrough, cron setup and troubleshooting in
**[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**):

1. Push this repository to GitHub/GitLab.
2. Render Dashboard → **New** → **Blueprint** → select the repo → **Apply**.
3. Wait for the build, open the service URL, paste your Render links.
4. Create a free external cron that requests
   `https://<your-service>.onrender.com/api/cron/` every 10 minutes, sending the `CRON_TOKEN`
   either as an `X-Cron-Token` header or as `?token=...` (percent-encode `+` as `%2B`). This both
   keeps the bot awake and refreshes every target.
5. Verify with `GET /api/health/` — `scheduler.running` should be `true` while the service is awake.

## Configuration

All settings come from environment variables (see [.env.example](.env.example)).

| Variable                     | Default                  | Description                                                                 |
| ---------------------------- | ------------------------ | --------------------------------------------------------------------------- |
| `SECRET_KEY`                 | dev-only value           | Django secret. **Required in production.**                                  |
| `DEBUG`                      | `1` locally, `0` on Render | Debug mode. Keep `0` in production.                                       |
| `ALLOWED_HOSTS`              | `localhost,127.0.0.1`    | Comma-separated hosts. Use `.onrender.com` on Render; add a custom domain too. |
| `CSRF_TRUSTED_ORIGINS`       | empty                    | Comma-separated origins (e.g. `https://app.example.com`) for admin login behind a custom domain. |
| `DATABASE_URL`               | SQLite                   | PostgreSQL URL. Set this to persist data across deploys/restarts.           |
| `CRON_TOKEN`                 | empty                    | Secret for `/api/cron/`. When unset, cron is allowed **only** in DEBUG mode. |
| `PING_TIMEOUT_SECONDS`       | `60`                     | Per-request timeout. Free Render apps can take ~60s to cold start.          |
| `SCHEDULER_INTERVAL_SECONDS` | `20`                     | How often the scheduler checks for due targets.                             |
| `SELF_PING_URL`              | empty                    | Optional public URL of this bot; pings its own `/api/health/` every ~9 min. |
| `SELF_PING_INTERVAL_SECONDS` | `540`                    | Self-ping interval (default 9 min).                                         |
| `DISABLE_SCHEDULER`          | empty                    | Set to `1` to stop the background thread (tests/scripts).                   |

Frontend build-time variable (optional): `VITE_API_BASE_URL` — only needed if you serve the UI
from a different origin than the API. The default is same-origin.

## API

Base URL: `http://127.0.0.1:8000` locally, `https://<service>.onrender.com` on Render.
Full reference with curl examples: **[docs/API.md](docs/API.md)**.

| Method | Path                        | Purpose                              |
| ------ | --------------------------- | ------------------------------------ |
| GET    | `/api/health/`              | Liveness + scheduler status          |
| GET    | `/api/stats/`               | Counts for the dashboard             |
| GET    | `/api/targets/`             | List apps                            |
| POST   | `/api/targets/`             | Add one app                          |
| POST   | `/api/targets/bulk/`        | Add many from pasted text            |
| POST   | `/api/targets/ping-all/`    | Trigger a full cycle                 |
| PATCH  | `/api/targets/<id>/`        | Edit name/interval/active            |
| DELETE | `/api/targets/<id>/`        | Stop monitoring                      |
| POST   | `/api/targets/<id>/ping/`   | Ping one app right now               |
| GET    | `/api/targets/<id>/logs/`   | Ping history (max 200)               |
| POST/GET | `/api/cron/`              | External scheduler trigger (token)   |

## Project structure

```text
.
├── build.sh                     # Render build: Python deps → React build → collectstatic
├── render.yaml                  # Render Blueprint (one free web service)
├── .github/workflows/keepalive.yml
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── config/                  # settings, root URLs, WSGI/ASGI, SPA view
│   └── monitor/                 # models, API, services, scheduler, tests, migrations
├── frontend/
│   ├── index.html
│   ├── vite.config.js
│   └── src/                     # React app, components, styles
├── docs/
│   ├── DEPLOYMENT.md            # Render deployment + keeping the bot awake
│   ├── API.md                   # endpoint reference
│   └── ARCHITECTURE.md          # design, concurrency, data model
└── LICENSE
```

## Tests

```bash
python backend/manage.py test monitor
```

16 tests cover URL normalization, private-host/SSRF rejection, bulk import, duplicate handling,
interval clamping, manual ping, stats, health and cron authentication.

Optional lint/format (not installed by default):

```bash
pip install ruff
ruff check backend
```

## Free-tier reality check

These are Render's limits, not WakeKeeper's:

- A free web service **spins down after 15 minutes without inbound traffic** and takes about a
  minute to wake.
- Each workspace gets **750 free instance hours per month**, and a service that stays awake uses
  about **730 hours**. Spun-down services use zero hours.
- If the hours run out, Render suspends **all free web services in that workspace** until next
  month.
- Free services have an **ephemeral filesystem**: the SQLite file (your target list) is lost on
  deploy, restart or spin-down. Set `DATABASE_URL` to keep data.
- Free **Render Postgres expires 30 days after creation**. An external free database (for example
  Neon) avoids that.
- Render may suspend a free service that initiates an uncommonly high volume of outbound traffic.

**What this means:** a single always-on service consumes nearly the entire monthly free allowance.
You can realistically keep **one** free web service awake per workspace. Keeping several apps
awake 24/7 (plus this bot) is not possible within the free allowance. If your apps and the bot share
a workspace, consider:

- keeping only the app that matters awake,
- running the pinger outside Render (e.g. a GitHub Actions cron or another host) so the bot does not
  consume a Render instance hour, and/or
- upgrading the services you need always-on to a paid instance.

WakeKeeper is honest about this because a bot cannot create hours that Render does not provide.

## Security notes

- The dashboard API has **no login**; anyone with the URL can add, pause or delete targets. Keep the
  URL private, or put the service behind authentication if you need to share it.
- `/api/cron/` is protected by `CRON_TOKEN`. In production (DEBUG off), requests are rejected if no
  token is configured.
- Outbound checks use plain `requests` GETs with a clear user agent. Only monitor apps you own or
  have permission to poll. In production, private/loopback/single-label hosts are rejected to reduce
  SSRF risk through the public API.
- Never commit real secrets; Render's blueprint generates `SECRET_KEY` and `CRON_TOKEN` for you.

## Documentation

- **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** — deploy on Render, keep the bot awake, persist data,
  custom domains, troubleshooting.
- **[docs/API.md](docs/API.md)** — every endpoint with request/response examples.
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — how the scheduler, pinging and storage work.

## License

[MIT](LICENSE)
