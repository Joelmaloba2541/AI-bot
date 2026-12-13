# Deploying WakeKeeper on Render

This guide takes you from a local checkout to a running bot, and — most importantly — explains how
to stop the **bot itself** from falling asleep. Everything here uses Render's free plan and free
third-party cron services.

---

## 1. Before you deploy

- [ ] The repository is pushed to GitHub, GitLab or Bitbucket.
- [ ] `render.yaml`, `build.sh`, `backend/` and `frontend/` are all committed.
- [ ] You know which Render apps you want to keep awake, and that you have permission to poll them.
- [ ] You have read the [free-tier reality check](#9-free-instance-hours-planning). A free
      workspace realistically supports **one** always-on web service.

> **Time and disk:** the build installs Python packages, builds the React app and downloads Node if
> Render's Python image does not provide a recent one. The first build usually takes 2–4 minutes.

## 2. Deploy with the Blueprint (recommended)

1. Open the [Render Dashboard](https://dashboard.render.com) and click **New → Blueprint**.
2. Connect your Git provider and choose this repository.
3. Give the blueprint a name (for example `wakekeeper`) and click **Apply**.
4. Render creates one **free Python web service** named `wakekeeper` and starts the first deploy.

What `render.yaml` configures:

| Setting        | Value                                                     |
| -------------- | --------------------------------------------------------- |
| Runtime        | Python 3.14                                               |
| Build command  | `bash build.sh`                                           |
| Start command  | migrations + Gunicorn (1 worker, 4 threads)               |
| Health check   | `/api/health/`                                            |
| Plan / region  | Free / Oregon                                             |
| Env vars       | generated `SECRET_KEY`, generated `CRON_TOKEN`, `DEBUG=0` |

The build script:

```bash
pip install -r backend/requirements.txt        # Django, DRF, requests, WhiteNoise, gunicorn, psycopg
# installs Node 22 automatically if missing or too old
npm ci && npm run build                        # React → frontend/dist
python backend/manage.py collectstatic         # Django + WhiteNoise
```

At boot, the start command applies migrations and launches Gunicorn with **one worker** (important:
one scheduler per instance) and four threads. A background thread in that process runs the
scheduler.

### Rename or customize

`services[0].name` in `render.yaml` controls the URL (`https://<name>.onrender.com`). Rename it
before the first deploy or change the name later in the dashboard. If you edit the blueprint, push
the change and Render syncs it.

## 3. Manual deployment (no blueprint)

If you prefer the dashboard:

1. **New → Web Service** → connect the repository.
2. **Language:** Python 3.
3. **Build command:**

   ```bash
   bash build.sh
   ```

4. **Start command** (single line):

   ```bash
   python backend/manage.py migrate --noinput && env -u GUNICORN_CMD_ARGS gunicorn config.wsgi:application --chdir backend --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile -
   ```

5. **Health check path:** `/api/health/`.
6. **Instance type:** Free.
7. Add the environment variables from the table below, then **Create Web Service**.

> The start command must keep `--workers 1`. Every Gunicorn worker is a separate process with its
> own scheduler; multiple workers cause duplicate pings and SQLite write contention. Use
> `--threads` for concurrency instead.
>
> `env -u GUNICORN_CMD_ARGS` is also important. Render predefines `GUNICORN_CMD_ARGS` with
> `--preload`, which imports the app (and starts the scheduler) in Gunicorn's master process before
> forking. The master keeps pinging, but the web worker reports the scheduler as stopped, so the
> dashboard incorrectly shows **Bot offline**. Clearing the variable starts the scheduler in the
> worker that serves the API.

## 4. Environment variables

Set these in **Dashboard → your service → Environment**.

| Variable                     | Required | Value / notes                                                                 |
| ---------------------------- | -------- | ----------------------------------------------------------------------------- |
| `PYTHON_VERSION`             | no       | `3.14.10` (fully qualified, as Render requires).                              |
| `NODE_VERSION`               | no       | `22.12.0`; used only by `build.sh` if Node is missing/too old.                |
| `SECRET_KEY`                 | **yes**  | Long random value. Blueprint generates one.                                    |
| `CRON_TOKEN`                 | **yes**  | Long random value. Used by `/api/cron/`. Without it, cron is rejected in prod. |
| `DEBUG`                      | **yes**  | `0` in production.                                                             |
| `ALLOWED_HOSTS`              | **yes**  | `.onrender.com` (wildcard for Render domains). Add custom domains here too.    |
| `CSRF_TRUSTED_ORIGINS`       | no       | `https://app.example.com` for admin login on a custom domain.                 |
| `DATABASE_URL`               | no       | PostgreSQL URL. Strongly recommended — see [section 7](#7-persisting-your-watch-list). |
| `PING_TIMEOUT_SECONDS`       | no       | Default `60`. Increase if your apps are slow to cold start.                    |
| `SCHEDULER_INTERVAL_SECONDS` | no       | Default `20`.                                                                  |
| `SELF_PING_URL`              | no       | Public URL of this bot, e.g. `https://wakekeeper.onrender.com`.                |
| `SELF_PING_INTERVAL_SECONDS` | no       | Default `540` (9 minutes).                                                     |
| `DISABLE_SCHEDULER`          | no       | Do not set in production.                                                      |

Changing an environment variable restarts the service. Render's generated values can be revealed
in the dashboard (Environment → the value is hidden until you click edit/reveal).

## 5. First-run checklist

1. Open `https://<name>.onrender.com`. The first request may take ~1 minute if the service was
   asleep.
2. Paste a couple of Render app URLs into the textarea and click **Add apps**.
3. Click **Ping all now**; status badges turn green (`Awake`) after the first check.
4. Visit `https://<name>.onrender.com/api/health/`. You should see:

   ```json
   {
     "status": "ok",
     "service": "wakekeeper",
     "database": true,
     "targets": 2,
     "scheduler": { "running": true, "last_cycle_at": "...", ... }
   }
   ```

5. In Render's **Logs**, look for `Scheduler started` and `Ping cycle complete: N target(s)`.

Optional: create an admin user for `/admin/` by running locally against the production database
(free services have no Shell). Most users do not need the admin.

## 6. Keep the bot itself awake (critical)

### Why this is required

A Render free service sleeps after **15 minutes without inbound traffic**. WakeKeeper's scheduler is
an in-process thread, so when the service sleeps, **all pinging stops**. Outbound requests from the
bot do not count as inbound traffic. Something outside the service must wake it regularly.

Two endpoints are useful:

| Endpoint                          | Auth              | What it does                                                       |
| --------------------------------- | ----------------- | ------------------------------------------------------------------ |
| `/api/health/`                    | none              | Very cheap liveness check. Wakes the service; scheduler resumes.    |
| `/api/cron/`                      | `CRON_TOKEN`      | Wakes the service **and** forces an immediate ping of every target. |

Use `/api/cron/` if possible: one request both keeps the bot awake and guarantees the target list
was pinged, even if the in-process scheduler was asleep. Use `/api/health/` for uptime monitors.

> A request that wakes a sleeping Render service waits ~1 minute. Some cron services time out at
> 30s and show a failed run even though the request woke the service. Increase the cron timeout to
> 60–120s if the service allows it.

### Option A — cron-job.org (recommended, free)

1. Sign up at <https://cron-job.org>.
2. **Create cronjob**:
   - **Title:** WakeKeeper
   - **URL:** `https://<name>.onrender.com/api/cron/?token=<CRON_TOKEN>`
   - **Schedule:** every 10 minutes (`*/10 * * * *`) or every 5 minutes.
   - **Request method:** `GET` (or `POST`).
   - **Timeout:** as high as allowed (60s+ if available).
3. Enable the job and run a manual test. A `202` response means the ping cycle started. A `403`
   means the token is wrong.
4. Confirm the bot is protected: open the cron URL without the token — it must return `403`.

The token appears in the URL. That is acceptable for a random, generated token; rotate it by
changing `CRON_TOKEN` in Render if it leaks.

> Render's `generateValue` token is base64 and may contain `+`, which a URL treats as a space. If
> cron-job.org reports `403`, either add a custom header (`X-Cron-Token: <token>`) in the job's
> advanced settings or percent-encode the token in the URL (`+` → `%2B`).

### Option B — UptimeRobot (free, also alerts you)

1. Sign up at <https://uptimerobot.com>.
2. **Add New Monitor**:
   - **Type:** HTTPS
   - **Friendly name:** WakeKeeper
   - **URL:** `https://<name>.onrender.com/api/health/`
   - **Monitoring interval:** 5 minutes (free plans typically allow this)
3. Add an alert contact if you want downtime emails.

UptimeRobot only hits `/api/health/`. That is enough to keep the bot awake; the scheduler pings your
apps while the bot is awake. Add a separate cron to `/api/cron/` if you want guaranteed forced
cycles.

### Option C — GitHub Actions (included workflow)

The repository contains `.github/workflows/keepalive.yml`. It runs every 10 minutes and calls
`/api/cron/`.

1. In GitHub: **Settings → Secrets and variables → Actions → New repository secret**.
2. Add:
   - `KEEPALIVE_BASE_URL` = `https://<name>.onrender.com`
   - `KEEPALIVE_CRON_TOKEN` = the `CRON_TOKEN` value from Render
3. Open **Actions → WakeKeeper external cron → Run workflow** to test.

Caveats: GitHub can delay scheduled workflows by several minutes (or skip runs under load), and it
automatically disables schedules after 60 days of repository inactivity. It is a good free fallback,
not the most precise scheduler.

### Option D — self-ping (belt and suspenders)

Set `SELF_PING_URL=https://<name>.onrender.com` and redeploy. While the process is awake, it GETs its
own `/api/health/` every 9 minutes. This usually prevents a Render free service from ever reaching
its idle timeout, but it is best-effort: Render does not document self-requests as a supported
keep-alive method, and it cannot help if the process has already slept. Keep an external cron as
well.

### Do not rely on Render health checks

Render's own `healthCheckPath` checks happen while an instance exists; they are not an external
scheduler and do not guarantee the service never idles.

## 7. Persisting your watch list

By default WakeKeeper stores data in SQLite at `backend/db.sqlite3`. On Render's free plan the
filesystem is **ephemeral**: redeploys, restarts and spin-downs erase it, so your target list can
disappear. The scheduler and dashboard otherwise keep working.

### Recommended: external PostgreSQL (e.g. Neon free tier)

1. Create a free PostgreSQL project at <https://neon.tech> (or any managed Postgres).
2. Copy the connection string. It should look like:

   ```text
   postgresql://user:password@host/dbname?sslmode=require
   ```

3. In Render: **Environment → Add Environment Variable**:
   - `DATABASE_URL` = the connection string
4. Save. Render restarts the service; the start command runs migrations automatically.
5. Add a target, then trigger a manual redeploy and confirm the target is still there.

`psycopg` (PostgreSQL driver) is already in `backend/requirements.txt`.

### Render Postgres

Render offers a free Postgres instance, but it **expires 30 days after creation** (with a 14-day
grace period before deletion). Fine for a trial, not for a permanent watch list. A paid Render
Postgres avoids the expiry.

### Moving existing SQLite data

Free web services have no Shell or one-off jobs, so export locally and let the app recreate rows:

```bash
# with the production DATABASE_URL temporarily set locally
python backend/manage.py dumpdata monitor --indent 2 > backup.json
# after switching to Postgres locally:
python backend/manage.py loaddata backup.json
```

Take a backup before changing databases. Proxies and external DBs must be reachable from Render's
region.

## 8. Updating, rollbacks and monitoring

- **Deploy updates:** push to the connected branch; Render rebuilds and restarts automatically.
- **Migrations:** the start command runs `migrate --noinput` on every boot, so schema changes apply
  automatically.
- **Rollback:** Render keeps the two most recent previous deploys for free services (Dashboard →
  Deploys → Rollback). Database migrations are not rolled back; plan destructive schema changes
  carefully.
- **Logs:** Render Dashboard → Logs. Useful lines:
  - `Scheduler started (interval=20s...)`
  - `Ping cycle complete: N target(s) checked.`
  - `Self-ping enabled: ...`
- **Uptime:** point UptimeRobot at `/api/health/`; a `503` means the database is unreachable.

## 9. Free instance hours planning

Render grants **750 free instance hours per workspace per calendar month**. A service that never
spins down runs ~730 hours in a 31-day month. Spun-down services consume zero hours. If the quota is
exhausted, **all free web services in the workspace are suspended** until the next month.

Implications:

| Setup                                                     | Approx. hours/month | Fits in 750? |
| --------------------------------------------------------- | ------------------- | ------------ |
| WakeKeeper + external cron, one target app awake 24/7     | ~1,460              | No           |
| WakeKeeper awake, targets allowed to sleep                | ~730                | Yes          |
| Bot hosted elsewhere (e.g. GitHub Actions), one app awake | ~730                | Yes          |
| Two apps awake 24/7                                       | ~1,460              | No           |

Because the bot itself must be awake to ping, running it on Render consumes nearly the whole
allowance. Options:

1. **Keep one important app awake** and accept that others sleep.
2. **Host the pinger outside Render** (a GitHub Actions cron that curls your apps directly, or any
   always-on host) and use WakeKeeper only as a dashboard. Note that a dashboard hosted on Render
   will still sleep between visits unless something wakes it.
3. **Upgrade** the services that need 24/7 availability to paid instances; free instances can be
   upgraded individually.
4. **Accept sleeping apps**; use the dashboard to wake them on demand with **Ping all now**.

Also note Render may suspend a free service that initiates an uncommonly high volume of outbound
traffic. Pinging a handful of URLs every 5–10 minutes is light, but do not use free instances for
constant high-frequency polling.

## 10. Custom domain

1. Render Dashboard → your service → **Settings → Custom Domains** → add the domain and create the
   DNS records Render shows.
2. Add the domain to `ALLOWED_HOSTS`, e.g. `wakekeeper.onrender.com,cron.example.com`.
3. Add `CSRF_TRUSTED_ORIGINS=https://cron.example.com` if you use `/admin/` on that domain.
4. Update your external cron URL to the custom domain.

## 11. Troubleshooting

| Symptom | Likely cause | Fix |
| ------- | ------------ | --- |
| `502` or very slow first request | Free service cold start (~1 min) | Wait, then reload. This is normal. |
| Build fails at `npm ci` / Node | Node missing or too old | Keep `NODE_VERSION=22.12.0`; `build.sh` downloads Node automatically. Check the build log for network errors. |
| Build fails at `collectstatic` | Frontend build did not produce `frontend/dist` | Check the `npm run build` output; make sure `frontend/package.json` is committed. |
| Cron returns `403` | Missing/incorrect `CRON_TOKEN`, or token unset in production; or a base64 token containing `+` was pasted unescaped | Set `CRON_TOKEN` in Render, redeploy, and use the `X-Cron-Token` header or percent-encode `+` as `%2B`. |
| Dashboard says **Bot offline** | Scheduler thread not running | Check logs for `Scheduler started`; ensure you did not set `DISABLE_SCHEDULER`; keep Gunicorn `--workers 1`. |
| Apps still sleep | Interval ≥ 15 min, app paused, wrong URL, or bot was asleep | Use ≤ 10-minute intervals; check `last_checked_at` in the card; verify external cron. |
| `Ping failed` with timeout | Target was cold-starting | Normal on the first wake; the next ping should succeed. Increase `PING_TIMEOUT_SECONDS` if needed. |
| Target list disappears after deploy | SQLite on ephemeral disk | Set `DATABASE_URL` to PostgreSQL. |
| `/static/...` 404 in production | Static files not collected | Confirm `build.sh` ran `collectstatic`; `DEBUG` must be `0`. |
| Admin: `CSRF verification failed` | Custom domain not trusted | Add `https://your-domain` to `CSRF_TRUSTED_ORIGINS`. |
| Admin: `DisallowedHost` | Host missing from `ALLOWED_HOSTS` | Add the custom domain to `ALLOWED_HOSTS`. |
| `database is locked` | Multiple worker processes or heavy concurrent writes | Use one Gunicorn worker with threads; SQLite runs in WAL mode with a 20s timeout. |
| All free services suspended | Monthly 750-hour quota exhausted | Wait for the calendar month to reset or upgrade a service. |
| Health check shows `"database": false` | Bad/unreachable `DATABASE_URL` | Fix credentials/SSL and redeploy. |

## 12. Removing the app

Delete the Render service and cancel the external cron job. If you created a database, delete it
too. Nothing is installed on your own infrastructure.
