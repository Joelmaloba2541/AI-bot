import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import AddTargets from "./components/AddTargets";
import LogsModal from "./components/LogsModal";
import StatsBar from "./components/StatsBar";
import TargetCard from "./components/TargetCard";
import Toast from "./components/Toast";

const POLL_MS = 15000;

export default function App() {
  const [targets, setTargets] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [toast, setToast] = useState(null);
  const [busyIds, setBusyIds] = useState(() => new Set());
  const [pingingAll, setPingingAll] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [logsTarget, setLogsTarget] = useState(null);
  const [logs, setLogs] = useState(null);
  const [logsLoading, setLogsLoading] = useState(false);
  const timers = useRef([]);

  const showToast = useCallback((message, tone = "info") => {
    setToast({ message, tone, id: Date.now() });
  }, []);

  const closeToast = useCallback(() => setToast(null), []);

  const later = useCallback((fn, ms) => {
    const timer = setTimeout(fn, ms);
    timers.current.push(timer);
    return timer;
  }, []);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const load = useCallback(async ({ silent = false } = {}) => {
    try {
      const [targetList, statsData] = await Promise.all([
        api.listTargets(),
        api.getStats(),
      ]);
      setTargets(targetList);
      setStats(statsData);
      setLoadError("");
    } catch (error) {
      if (!silent) setLoadError(error.message);
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const poll = setInterval(() => load({ silent: true }), POLL_MS);
    return () => clearInterval(poll);
  }, [load]);

  const setBusy = useCallback((id, busy) => {
    setBusyIds((previous) => {
      const next = new Set(previous);
      if (busy) next.add(id);
      else next.delete(id);
      return next;
    });
  }, []);

  async function handleBulkAdd(text) {
    const result = await api.bulkCreate(text);
    const created = result?.created_count ?? 0;
    const skipped = result?.skipped?.length ?? 0;

    if (created > 0) {
      showToast(
        `Added ${created} app${created === 1 ? "" : "s"}${skipped ? ` · ${skipped} skipped` : ""}. First ping is on its way.`,
        "success"
      );
      await load({ silent: true });
      later(async () => {
        try {
          await api.pingAll();
          await load({ silent: true });
        } catch {
          /* the scheduler will pick these up shortly */
        }
      }, 800);
    } else if (skipped > 0) {
      showToast("Nothing new added — those links were skipped.", "warn");
    } else {
      showToast("No links found in that text.", "warn");
    }

    return result;
  }

  async function handlePing(target) {
    setBusy(target.id, true);
    try {
      await api.pingTarget(target.id);
      await load({ silent: true });
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      setBusy(target.id, false);
    }
  }

  async function handleToggle(target) {
    try {
      await api.updateTarget(target.id, { is_active: !target.is_active });
      showToast(
        target.is_active
          ? "Paused — this app will no longer be pinged."
          : "Resumed — pings will continue on schedule."
      );
      await load({ silent: true });
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function handleDelete(target) {
    const label = target.name || target.url;
    if (!window.confirm(`Stop monitoring "${label}"? This cannot be undone.`)) return;
    try {
      await api.deleteTarget(target.id);
      if (logsTarget?.id === target.id) {
        setLogsTarget(null);
        setLogs(null);
      }
      showToast("App removed from the watch list.");
      await load({ silent: true });
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function handleIntervalChange(target, value) {
    try {
      await api.updateTarget(target.id, { interval_minutes: Number(value) });
      await load({ silent: true });
    } catch (error) {
      showToast(error.message, "error");
    }
  }

  async function handlePingAll() {
    setPingingAll(true);
    try {
      const result = await api.pingAll();
      if (result?.started === false) {
        showToast(result.reason || "A ping cycle is already running.", "warn");
      } else {
        showToast("Ping cycle started for every active app.");
        later(() => load({ silent: true }), 4000);
        later(() => load({ silent: true }), 10000);
      }
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      setPingingAll(false);
    }
  }

  async function handleRefresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  async function handleShowLogs(target) {
    setLogsTarget(target);
    setLogs(null);
    setLogsLoading(true);
    try {
      const data = await api.getLogs(target.id, 50);
      setLogs(data.logs);
      setLogsTarget(data.target);
    } catch (error) {
      showToast(error.message, "error");
      setLogsTarget(null);
    } finally {
      setLogsLoading(false);
    }
  }

  function handleCloseLogs() {
    setLogsTarget(null);
    setLogs(null);
  }

  const activeCount = targets.filter((target) => target.is_active).length;

  return (
    <div className="app">
      <div className="app__glow app__glow--one" aria-hidden="true" />
      <div className="app__glow app__glow--two" aria-hidden="true" />

      <header className="header">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">
            <span className="brand__pulse" />
          </span>
          <div>
            <h1>WakeKeeper</h1>
            <p>Keep your free Render apps awake, on your schedule.</p>
          </div>
        </div>

        <div className="header__actions">
          <button
            type="button"
            className="btn btn--ghost"
            onClick={handleRefresh}
            disabled={refreshing}
          >
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            type="button"
            className="btn btn--primary"
            onClick={handlePingAll}
            disabled={pingingAll || activeCount === 0}
          >
            {pingingAll ? "Starting…" : "Ping all now"}
          </button>
        </div>
      </header>

      <main className="main">
        <StatsBar stats={stats} />

        <AddTargets onSubmit={handleBulkAdd} />

        {loadError && (
          <div className="banner banner--error" role="alert">
            <p>Could not reach the bot API: {loadError}</p>
            <button type="button" className="btn btn--small" onClick={() => load()}>
              Retry
            </button>
          </div>
        )}

        <section className="watchlist">
          <div className="watchlist__head">
            <h2>Watch list</h2>
            <span className="watchlist__count">
              {targets.length === 0
                ? "No apps yet"
                : `${activeCount} of ${targets.length} active`}
            </span>
          </div>

          {loading ? (
            <div className="skeleton-grid" aria-label="Loading apps">
              {[0, 1, 2].map((item) => (
                <div key={item} className="skeleton" />
              ))}
            </div>
          ) : targets.length === 0 ? (
            <div className="empty">
              <div className="empty__rings" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <h3>Nothing on the watch list yet</h3>
              <p>Paste your Render app links above and WakeKeeper will start pinging them.</p>
            </div>
          ) : (
            <div className="card-grid">
              {targets.map((target) => (
                <TargetCard
                  key={target.id}
                  target={target}
                  busy={busyIds.has(target.id)}
                  onPing={handlePing}
                  onToggle={handleToggle}
                  onDelete={handleDelete}
                  onIntervalChange={handleIntervalChange}
                  onShowLogs={handleShowLogs}
                />
              ))}
            </div>
          )}
        </section>

        <footer className="footer">
          <p>
            WakeKeeper pings from this server. To stop <em>this bot</em> from sleeping, point an
            external cron (cron-job.org, UptimeRobot or GitHub Actions) at{" "}
            <code>/api/health/</code>. Setup guide: <code>docs/DEPLOYMENT.md</code>.
          </p>
          <p className="footer__meta">
            Free-tier reality check: a Render free web service can be awake ~730&nbsp;hours/month,
            which uses nearly all of a workspace&apos;s 750 free hours. See the docs for details.
          </p>
        </footer>
      </main>

      <LogsModal
        target={logsTarget}
        logs={logs}
        loading={logsLoading}
        onClose={handleCloseLogs}
      />
      <Toast toast={toast} onClose={closeToast} />
    </div>
  );
}
