export function timeAgo(iso) {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "never";
  const seconds = Math.max(0, (Date.now() - then) / 1000);

  if (seconds < 5) return "just now";
  if (seconds < 60) return `${Math.round(seconds)}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

export function formatWhen(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString();
}

export function hostOf(url) {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

export function pathOf(url) {
  try {
    const parsed = new URL(url);
    return parsed.pathname === "/" ? "" : parsed.pathname + parsed.search;
  } catch {
    return "";
  }
}

export function formatLatency(ms) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function statusOf(target) {
  if (!target.is_active) return { key: "paused", label: "Paused" };
  if (target.last_ok === true) return { key: "up", label: "Awake" };
  if (target.last_ok === false) return { key: "down", label: "Down" };
  return { key: "unknown", label: "Not checked" };
}

export function intervalOptions(current) {
  const values = new Set([5, 10, 14, 20, 30, 60, Number(current) || 10]);
  return [...values].sort((a, b) => a - b);
}
