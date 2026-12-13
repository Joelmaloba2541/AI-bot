import { useEffect } from "react";
import { formatLatency, formatWhen, hostOf, statusOf } from "../utils";

export default function LogsModal({ target, logs, loading, onClose }) {
  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  if (!target) return null;
  const status = statusOf(target);

  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label="Ping history">
      <div className="modal__backdrop" onClick={onClose} />
      <div className="modal__panel">
        <header className="modal__head">
          <div>
            <span className={`badge badge--${status.key}`}>{status.label}</span>
            <h2>{target.name || hostOf(target.url)}</h2>
            <a href={target.url} target="_blank" rel="noreferrer">
              {target.url}
            </a>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>

        <div className="modal__body">
          {loading ? (
            <p className="modal__empty">Loading ping history…</p>
          ) : !logs || logs.length === 0 ? (
            <p className="modal__empty">No pings recorded yet.</p>
          ) : (
            <table className="log-table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Result</th>
                  <th>Code</th>
                  <th>Latency</th>
                  <th>Error</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td className="log-table__time">{formatWhen(log.created_at)}</td>
                    <td>
                      <span className={`log-pill log-pill--${log.ok ? "ok" : "fail"}`}>
                        {log.ok ? "OK" : "Fail"}
                      </span>
                    </td>
                    <td>{log.status_code ?? "—"}</td>
                    <td>{formatLatency(log.latency_ms)}</td>
                    <td className="log-table__error" title={log.error}>
                      {log.error || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
