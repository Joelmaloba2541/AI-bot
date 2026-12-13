const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

function formatErrors(body) {
  if (!body || typeof body !== "object") return "";
  const parts = [];
  for (const [key, value] of Object.entries(body)) {
    if (Array.isArray(value)) parts.push(`${key}: ${value.join(" ")}`);
    else if (typeof value === "string") parts.push(value);
  }
  return parts.join(" ");
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = { detail: text };
    }
  }

  if (!response.ok) {
    const detail =
      body?.detail ||
      formatErrors(body) ||
      `Request failed with status ${response.status}`;
    const error = new Error(detail);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}

export const listTargets = () => request("/api/targets/");

export const getStats = () => request("/api/stats/");

export const getHealth = () => request("/api/health/");

export const bulkCreate = (text) =>
  request("/api/targets/bulk/", {
    method: "POST",
    body: JSON.stringify({ text }),
  });

export const updateTarget = (id, patch) =>
  request(`/api/targets/${id}/`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });

export const deleteTarget = (id) =>
  request(`/api/targets/${id}/`, { method: "DELETE" });

export const pingTarget = (id) =>
  request(`/api/targets/${id}/ping/`, { method: "POST" });

export const pingAll = () => request("/api/targets/ping-all/", { method: "POST" });

export const getLogs = (id, limit = 50) =>
  request(`/api/targets/${id}/logs/?limit=${limit}`);
