import {
  formatLatency,
  hostOf,
  intervalOptions,
  pathOf,
  statusOf,
  timeAgo,
} from "../utils";

export default function TargetCard({
  target,
  busy,
  onPing,
  onToggle,
  onDelete,
  onIntervalChange,
  onShowLogs,
}) {
  const status = statusOf(target);
  const host = hostOf(target.url);
  const path = pathOf(target.url);

  return (
    <article className={`card card--${status.key}`}>
      <div className="card__top">
        <div className="card__identity">
          <span className={`status-dot status-dot--${status.key}`} aria-hidden="true" />
          <div>
            <h3 title={target.name}>{target.name || host}</h3>
            <a href={target.url} target="_blank" rel="noreferrer" title={target.url}>
              {host}
              <span className="card__path">{path}</span>
            </a>
          </div>
        </div>
        <span className={`badge badge--${status.key}`}>{status.label}</span>
      </div>

      <dl className="card__metrics">
        <div>
          <dt>Last ping</dt>
          <dd>{timeAgo(target.last_checked_at)}</dd>
        </div>
        <div>
          <dt>Latency</dt>
          <dd>{formatLatency(target.last_latency_ms)}</dd>
        </div>
        <div>
          <dt>HTTP</dt>
          <dd>{target.last_status_code ?? "—"}</dd>
        </div>
        <div>
          <dt>Failures</dt>
          <dd className={target.consecutive_failures > 0 ? "text-danger" : ""}>
            {target.consecutive_failures}
          </dd>
        </div>
      </dl>

      {target.last_error && (
        <p className="card__error" title={target.last_error}>
          {target.last_error}
        </p>
      )}

      <div className="card__controls">
        <label className="interval">
          <span>Every</span>
          <select
            value={target.interval_minutes}
            onChange={(event) => onIntervalChange(target, event.target.value)}
            disabled={busy}
            aria-label="Ping interval"
          >
            {intervalOptions(target.interval_minutes).map((minutes) => (
              <option key={minutes} value={minutes}>
                {minutes} min
              </option>
            ))}
          </select>
        </label>

        <div className="card__actions">
          <button
            type="button"
            className="btn btn--small"
            onClick={() => onPing(target)}
            disabled={busy}
          >
            {busy ? "Pinging…" : "Ping now"}
          </button>
          <button type="button" className="btn btn--small btn--ghost" onClick={() => onShowLogs(target)}>
            Logs
          </button>
          <button type="button" className="btn btn--small btn--ghost" onClick={() => onToggle(target)}>
            {target.is_active ? "Pause" : "Resume"}
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => onDelete(target)}
            aria-label={`Remove ${host}`}
            title="Remove"
          >
            ×
          </button>
        </div>
      </div>
    </article>
  );
}
