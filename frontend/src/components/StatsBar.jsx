import { timeAgo } from "../utils";

export default function StatsBar({ stats }) {
  const scheduler = stats?.scheduler;
  const known = Boolean(stats);
  const online = Boolean(scheduler?.running);

  const items = [
    { label: "Monitored", value: stats?.total, tone: "neutral" },
    { label: "Awake", value: stats?.up, tone: "up" },
    { label: "Down", value: stats?.down, tone: "down" },
    { label: "Paused", value: stats?.paused, tone: "muted" },
  ];

  return (
    <section className="stats" aria-label="Bot overview">
      <div className="stats__grid">
        {items.map((item) => (
          <div key={item.label} className={`stat stat--${item.tone}`}>
            <span className="stat__value">{item.value ?? "—"}</span>
            <span className="stat__label">{item.label}</span>
          </div>
        ))}
      </div>

      <div className={`bot-state ${online ? "bot-state--online" : "bot-state--offline"}`}>
        <span className="bot-state__dot" aria-hidden="true" />
        <div>
          <strong>
            {!known ? "Checking bot…" : online ? "Bot online" : "Bot offline"}
          </strong>
          <span>
            {!known
              ? "Contacting the API"
              : scheduler?.last_cycle_at
                ? `Last cycle ${timeAgo(scheduler.last_cycle_at)}`
                : "Waiting for the first ping cycle"}
          </span>
        </div>
      </div>
    </section>
  );
}
