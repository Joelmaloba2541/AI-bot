# Architecture

WakeKeeper is deliberately small: one Django process serves the API, the React build and a
background scheduler. There is no Celery, Redis, cron daemon or worker service to deploy.

## Components

```text
┌──────────────────────────── one Render web service (Gunicorn, 1 worker, 4 threads) ─┐
│                                                                                     │
│  HTTP requests ──▶ Django + DRF ──▶ SQLite/Postgres                                 │
│       │                  ▲                                                           │
│       │                  │ ORM writes                                                 │
│       ▼                  │                                                           │
│  React build (static)    │                                                           │
│                          │                                                           │
│  scheduler thread ───────┘                                                           │
│       │                                                                              │
│       └── ThreadPoolExecutor (4) ──GET──▶ monitored URLs                              │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

| Module                        | Responsibility                                              |
| ----------------------------- | ----------------------------------------------------------- |
| `backend/config/settings.py`  | Env-driven configuration, static files, database, logging.  |
| `backend/config/urls.py`      | `/api/`, `/admin/`, everything else → SPA.                   |
| `backend/config/views.py`     | Serves `frontend/dist/index.html` for client-side routes.    |
| `backend/monitor/models.py`   | `Target` and `PingLog`.                                     |
| `backend/monitor/services.py` | URL normalization, HTTP fetch, result persistence, pruning.  |
| `backend/monitor/scheduler.py`| Scheduler thread, ping cycles, self-ping, status state.      |
| `backend/monitor/views.py`    | JSON API endpoints.                                         |
| `frontend/src/App.jsx`        | Dashboard state, polling, actions.                          |
| `frontend/src/components/`    | Add form, target cards, stats, log modal, toast.             |

## Data model

### `Target`

| Field                 | Purpose                                                         |
| --------------------- | --------------------------------------------------------------- |
| `name`                | Display name; derived from the hostname when omitted.           |
| `url`                 | Unique, normalized `http(s)` URL.                               |
| `interval_minutes`    | How often to check; validated to 5–60, default 10.              |
| `is_active`           | Pausing keeps history and stops checks.                         |
| `last_checked_at`     | When the last check finished.                                   |
| `last_ok`             | `true`/`false`/`null` (never checked).                          |
| `last_status_code`    | HTTP status of the last response, if any.                       |
| `last_latency_ms`     | Wall-clock time of the last request, including cold starts.     |
| `last_error`          | Truncated exception or `HTTP <code>` message.                   |
| `consecutive_failures`| Reset on success, incremented on failure.                       |
| `created_at`          | Creation timestamp.                                             |

### `PingLog`

One row per attempt: `target`, `created_at`, `ok`, `status_code`, `latency_ms`, `error`. Indexed by
`(target, -created_at)` and pruned to the newest **200 rows per target** after each write so the
database stays small on a free instance.

## Ping cycle

```text
every SCHEDULER_INTERVAL_SECONDS (20s)
  └─ acquire non-blocking cycle lock (skip if a cycle is running)
      ├─ select active targets whose interval has elapsed (or all, for forced cycles)
      ├─ fetch up to 4 URLs in parallel via ThreadPoolExecutor
      │    each fetch: GET, follow redirects, 10s connect / remaining read timeout
      ├─ for each result, re-read the Target row and write the outcome + PingLog
      └─ release lock, record last_cycle_at / last_cycle_pinged
```

Design choices:

- **Parallel HTTP, serial writes.** Network waits dominate, so fetches run concurrently. Database
  writes happen in one thread afterwards, which avoids SQLite write contention.
- **Non-blocking lock.** A manual "Ping all" cannot start a second overlapping cycle. Both manual
  and cron triggers start a daemon thread and return `202` immediately.
- **Re-read before writing.** A target edited or deleted during the HTTP phase is handled safely
  (`Target.objects.filter(pk__in=results)` only updates rows that still exist).
- **Generous timeout.** Render free services can take ~60 seconds to cold start. A timed-out ping
  still wakes the target; the next interval usually records a success.
- **No retries.** Retrying immediately would add load without improving the 15-minute idle window.

## Scheduler lifecycle

`MonitorConfig.ready()` starts one daemon thread per process unless:

- `DISABLE_SCHEDULER=1`,
- the command is a management command (`migrate`, `collectstatic`, `test`, …),
- or `runserver` is running in autoreload parent mode (`RUN_MAIN` is not `true`).

The scheduler writes human-readable status into a module-level `STATE` dict, exposed through
`/api/health/` and `/api/stats/`. This lets the dashboard show “Bot online / last cycle” without
extra database tables.

### One worker, many threads

Gunicorn runs with `--workers 1 --threads 4`. One worker means one scheduler. Threads let the bot
serve health checks and the dashboard while pings are in flight. Scaling to multiple workers would
create duplicate schedulers and duplicate pings; the project intentionally does not do that.

The start command also clears Render's predefined `GUNICORN_CMD_ARGS`, which contains `--preload`.
With preloading, Django starts the scheduler in Gunicorn's master process; the worker that serves
`/api/health/` then reports the inherited thread as stopped, so the dashboard shows the bot as
offline even though pings continue. Running without preload keeps one authoritative scheduler in
the worker.

### SQLite and concurrency

SQLite is the zero-config default. The app enables **WAL mode** on every new connection and uses a
20-second busy timeout, so the scheduler thread and request threads can read/write without
`database is locked` errors. For production use, point `DATABASE_URL` at PostgreSQL; the ORM code is
database-agnostic and `psycopg` is included in the requirements.

## Keeping the bot itself alive

A Render free service spins down after 15 minutes without inbound traffic. An in-process scheduler
cannot prevent that once the process is asleep, so WakeKeeper expects an external request:

- `/api/health/` — cheap, unauthenticated liveness check. It wakes the service.
- `/api/cron/` — token-protected and additionally forces a ping cycle.

Two layers are supported:

1. **External cron** (cron-job.org, UptimeRobot, GitHub Actions) every ~10 minutes. This is the
   reliable mechanism and is documented in [DEPLOYMENT.md](DEPLOYMENT.md#6-keep-the-bot-itself-awake-critical).
2. **Self-ping** (`SELF_PING_URL`), an optional thread that requests the bot's own public health
   endpoint every 9 minutes while the process is awake. Best-effort only.

Outbound requests do not count as inbound traffic, which is why pinging your apps does not keep the
bot awake by itself.

## Frontend architecture

- Vite dev server proxies `/api` to Django, so development has no CORS setup.
- The production build uses `base: "/static/"` and is emitted to `frontend/dist`.
- Django collects those files into `staticfiles/` and WhiteNoise serves them. `index.html` is served
  by a catch-all SPA view, enabling deep links such as `/dashboard`.
- The dashboard polls `/api/targets/` and `/api/stats/` every 15 seconds. Actions update state and
  refresh immediately; toasts surface API errors.
- No global state library, router or UI framework: React state + `fetch` keeps the build small and
  auditable.

## Static files in production

`build.sh` builds the UI before `collectstatic`. `STATICFILES_DIRS` includes `frontend/dist` only
when it exists, so local backend-only development still works. WhiteNoise serves from
`backend/staticfiles/`; Vite already content-hashes filenames, and the SPA `index.html` is sent with
`Cache-Control: no-cache`, so new deploys are picked up immediately.

## Security model

- The dashboard API is unauthenticated for simplicity: treat the service URL as a secret.
- `/api/cron/` uses a constant-time comparison against `CRON_TOKEN`; if the token is unset in
  production, requests are rejected.
- Only `http`/`https` URLs are accepted. In production, private, loopback, link-local and
  single-label hosts are rejected to reduce SSRF risk through the public API.
- Ping responses are not read into the database; only status code, latency and a short error string
  are stored.
- Django admin is optional; add a custom domain to `CSRF_TRUSTED_ORIGINS` when using it.

## Failure modes and recovery

| Event                      | Effect                                        | Recovery                                      |
| -------------------------- | --------------------------------------------- | --------------------------------------------- |
| Render spins the bot down  | No pings until an inbound request             | External cron wakes it (~1 min cold start).   |
| Target app cold-starts     | First ping may time out                       | Next interval records success.                |
| Bot restarts/redeploys     | Scheduler restarts; SQLite data lost if used  | Use `DATABASE_URL` for durable storage.        |
| Cron token rotated         | `/api/cron/` returns `403`                    | Update the cron service with the new token.   |
| Render instance hours end  | All free services suspended                   | Wait for monthly reset or upgrade the plan.   |
| Database unreachable       | `/api/health/` returns `503`, pings fail      | Fix `DATABASE_URL`; redeploy.                 |

## Extensibility

- **More history:** raise `MAX_LOGS_PER_TARGET` in `services.py`.
- **Other platforms:** the bot pings any HTTP URL, not just Render.
- **Auth:** add DRF authentication/permission classes in `settings.REST_FRAMEWORK` and a login view.
- **Distributed scheduling:** replace the in-process scheduler with Celery beat and a queue if you
  outgrow one instance; the service layer (`fetch_target`, `apply_ping_result`) is reusable.
- **Alerts:** add a webhook or email step in `apply_ping_result` when `consecutive_failures` crosses
  a threshold.
