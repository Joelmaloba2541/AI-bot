# WakeKeeper API reference

Base URL:

- Local: `http://127.0.0.1:8000`
- Render: `https://<service-name>.onrender.com`

All requests and responses use JSON (`Content-Type: application/json`) unless noted. Timestamps are
ISO 8601 in UTC.

## Authentication

- Dashboard endpoints (`/api/targets/...`, `/api/stats/`, `/api/health/`) have **no authentication**
  by design. Anyone who can reach them can manage targets. Do not share the dashboard URL publicly.
- `/api/cron/` requires the `CRON_TOKEN` environment variable:
  - Header: `X-Cron-Token: <token>`
  - or query string: `?token=<token>`
  - Render generates a base64 token that can contain `+`. In a URL, `+` means a space, so
    percent-encode it (`+` → `%2B`) or use the header instead.
- If `CRON_TOKEN` is unset, cron requests are allowed **only** when `DEBUG=1` (local development)
  and rejected with `403` in production.

## Conventions

| Topic              | Behavior                                                                 |
| ------------------ | ------------------------------------------------------------------------ |
| URL normalization  | Missing scheme becomes `https://`; surrounding quotes/brackets stripped; max 500 chars. |
| Duplicate URLs     | Rejected/skipped; URLs are unique.                                        |
| Ping interval      | Clamped to **5–60 minutes** (default `10`).                               |
| Success            | Any HTTP `2xx` or `3xx` after redirects.                                  |
| Timeout            | `PING_TIMEOUT_SECONDS` (default 60s): 10s connect, remaining time for the response. |
| Retries            | None. The scheduler tries again on the next interval.                     |
| History            | The newest 200 pings per target are kept; older rows are pruned.          |
| Concurrency        | Ping cycles fetch up to 4 targets in parallel, then write results once.   |

### Target object

```json
{
  "id": 1,
  "name": "My Api",
  "url": "https://my-api.onrender.com",
  "interval_minutes": 10,
  "is_active": true,
  "last_checked_at": "2026-12-13T10:01:27.050897Z",
  "last_ok": true,
  "last_status_code": 200,
  "last_latency_ms": 604,
  "last_error": "",
  "consecutive_failures": 0,
  "created_at": "2026-12-13T09:40:12.421001Z",
  "is_due": false
}
```

`is_due` is computed: active, and either never checked or the interval has elapsed.

### Error format

Field validation (HTTP 400):

```json
{ "url": ["Enter a valid http(s) URL."] }
```

General errors:

```json
{ "detail": "Invalid or missing cron token." }
```

---

## Endpoints

### `GET /api/health/`

Cheap liveness endpoint for external crons and uptime monitors. Also reports scheduler state.

```bash
curl https://wakekeeper.onrender.com/api/health/
```

```json
{
  "status": "ok",
  "service": "wakekeeper",
  "version": "1.0.0",
  "database": true,
  "targets": 3,
  "scheduler": {
    "running": true,
    "started_at": "2026-12-13T09:38:38.184203+00:00",
    "last_cycle_at": "2026-12-13T10:00:18.731490+00:00",
    "last_cycle_pinged": 3,
    "last_self_ping_at": null,
    "self_ping_enabled": false,
    "server_time": "2026-12-13T10:01:27.050897+00:00"
  }
}
```

Returns `503` with `"status": "degraded"` if the database is unreachable.

> A request to this endpoint wakes a sleeping Render free instance. External monitors should allow
> up to ~60 seconds for the first response.

---

### `GET /api/stats/`

Dashboard counters plus scheduler state.

```bash
curl https://wakekeeper.onrender.com/api/stats/
```

```json
{
  "total": 3,
  "active": 2,
  "paused": 1,
  "up": 2,
  "down": 0,
  "unknown": 0,
  "scheduler": { "running": true, "last_cycle_at": "...", "...": "..." }
}
```

`up` and `down` count **active** targets with a known last result; `unknown` counts active targets
that have not been checked yet.

---

### `GET /api/targets/`

Returns all targets, ordered by name then URL.

```bash
curl https://wakekeeper.onrender.com/api/targets/
```

```json
[
  { "id": 1, "name": "My Api", "url": "https://my-api.onrender.com", "...": "..." }
]
```

### `POST /api/targets/`

Create one target. `name` is optional and derived from the hostname when omitted.

```bash
curl -X POST https://wakekeeper.onrender.com/api/targets/ \
  -H "Content-Type: application/json" \
  -d '{"url":"https://my-api.onrender.com","name":"My API","interval_minutes":10}'
```

`201 Created` with the target object. Duplicate URLs and invalid URLs return `400`.

### `POST /api/targets/bulk/`

Create many targets from pasted text and/or a URL list. Newline-, comma-, semicolon- and
whitespace-separated inputs are accepted. Up to 200 candidates per request.

```bash
curl -X POST https://wakekeeper.onrender.com/api/targets/bulk/ \
  -H "Content-Type: application/json" \
  -d '{"text":"https://one.onrender.com\nhttps://two.onrender.com, three.onrender.com"}'
```

You can also send an explicit array:

```json
{ "urls": ["https://one.onrender.com", "https://two.onrender.com"] }
```

Response (`201` if anything was created, otherwise `200`):

```json
{
  "created": [ { "id": 4, "name": "One", "url": "https://one.onrender.com", "...": "..." } ],
  "skipped": [
    { "url": "https://one.onrender.com", "reason": "Duplicate in this request" },
    { "url": "not-a-url", "reason": "Not a valid http(s) URL" }
  ],
  "created_count": 1
}
```

Skip reasons include: `Not a valid http(s) URL`, `Duplicate in this request`,
`Already being monitored`.

---

### `PATCH /api/targets/<id>/`

Update `name`, `url`, `interval_minutes` or `is_active`. Partial updates are supported.

```bash
curl -X PATCH https://wakekeeper.onrender.com/api/targets/1/ \
  -H "Content-Type: application/json" \
  -d '{"interval_minutes":14}'
```

Pausing a target (`"is_active": false`) stops all pings but keeps its history.

### `DELETE /api/targets/<id>/`

Removes the target and its ping history. Returns `204 No Content`.

```bash
curl -X DELETE https://wakekeeper.onrender.com/api/targets/1/
```

### `POST /api/targets/<id>/ping/`

Checks one target immediately and **waits** for the result (up to `PING_TIMEOUT_SECONDS`). Useful
when waking an app on demand; the dashboard shows a loading state meanwhile.

```bash
curl -X POST https://wakekeeper.onrender.com/api/targets/1/ping/
```

```json
{
  "result": { "ok": true, "status_code": 200, "latency_ms": 604, "error": "" },
  "target": { "id": 1, "last_ok": true, "last_status_code": 200, "...": "..." }
}
```

Failure example (still HTTP `200` for the API call; the *ping* failed):

```json
{
  "result": { "ok": false, "status_code": null, "latency_ms": 60010, "error": "ReadTimeout: ..." },
  "target": { "last_ok": false, "consecutive_failures": 1, "...": "..." }
}
```

### `POST /api/targets/ping-all/`

Starts a background cycle for **every active target**, regardless of interval. Returns immediately.

```bash
curl -X POST https://wakekeeper.onrender.com/api/targets/ping-all/
```

```json
{ "started": true, "message": "Ping cycle started. Results appear in a few seconds." }
```

If a cycle is already running:

```json
{ "started": false, "reason": "A ping cycle is already running." }
```

Always `202 Accepted`.

### `GET /api/targets/<id>/logs/?limit=50`

Newest ping history first. `limit` defaults to 50 and is capped at 200.

```bash
curl "https://wakekeeper.onrender.com/api/targets/1/logs/?limit=10"
```

```json
{
  "target": { "id": 1, "name": "My Api", "...": "..." },
  "logs": [
    {
      "id": 42,
      "created_at": "2026-12-13T10:01:27.050897Z",
      "ok": true,
      "status_code": 200,
      "latency_ms": 604,
      "error": ""
    }
  ]
}
```

---

### `GET|POST /api/cron/`

Designed for external schedulers. Wakes the service and forces a ping cycle for all active targets.
Both methods are accepted so you can use whichever your cron service supports.

```bash
curl -X POST "https://wakekeeper.onrender.com/api/cron/?token=$CRON_TOKEN"
```

```bash
curl -X GET "https://wakekeeper.onrender.com/api/cron/" \
  -H "X-Cron-Token: $CRON_TOKEN"
```

- `202 Accepted` — `{ "started": true, "message": "Ping cycle started..." }`
- `202 Accepted` — `{ "started": false, "reason": "A ping cycle is already running." }`
- `403 Forbidden` — wrong/missing token (or no `CRON_TOKEN` configured in production)

This endpoint is idempotent enough to call every 5–10 minutes; it never queues duplicate cycles.

---

## Quick recipes

**Add every Render app from a text file** (bash):

```bash
jq -Rs '{text: .}' urls.txt | curl -X POST "$BASE/api/targets/bulk/" \
  -H "Content-Type: application/json" -d @-
```

**Pause everything** (bash + jq):

```bash
curl -s "$BASE/api/targets/" | jq -r '.[] | select(.is_active) | .id' | while read -r id; do
  curl -s -X PATCH "$BASE/api/targets/$id/" -H "Content-Type: application/json" \
    -d '{"is_active": false}' > /dev/null
done
```

**Wake one app from a script:**

```bash
curl -X POST "$BASE/api/targets/7/ping/"
```

**Check that cron is protected:**

```bash
curl -i "$BASE/api/cron/"   # expect 403 in production
```
