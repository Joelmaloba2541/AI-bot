import { useMemo, useState } from "react";

const EXAMPLE = `https://my-api.onrender.com
https://my-storefront.onrender.com
https://another-app.onrender.com/health`;

export default function AddTargets({ onSubmit }) {
  const [text, setText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  const linkCount = useMemo(
    () => text.split(/[\s,;]+/).filter(Boolean).length,
    [text]
  );

  async function handleSubmit(event) {
    event.preventDefault();
    if (!text.trim() || submitting) return;

    setSubmitting(true);
    setError("");
    setResult(null);
    try {
      const response = await onSubmit(text);
      setResult(response);
      if (response?.created_count > 0) setText("");
    } catch (err) {
      setError(err.message || "Could not add those links.");
    } finally {
      setSubmitting(false);
    }
  }

  const skipped = result?.skipped || [];

  return (
    <form className="panel add-panel" onSubmit={handleSubmit}>
      <div className="panel__head">
        <div>
          <h2>Add apps to keep awake</h2>
          <p>Paste Render links — one per line, or comma separated.</p>
        </div>
        <span className="link-count">
          {linkCount} link{linkCount === 1 ? "" : "s"}
        </span>
      </div>

      <textarea
        className="add-panel__input"
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={5}
        spellCheck={false}
        placeholder={EXAMPLE}
        aria-label="Render app links"
      />

      <div className="add-panel__foot">
        <p className="hint">
          <span className="hint__dot" /> New apps get their first ping right away. Keep the
          interval under 14&nbsp;min so Render never idles.
        </p>
        <button type="submit" className="btn btn--primary" disabled={!text.trim() || submitting}>
          {submitting ? "Adding…" : "Add apps"}
        </button>
      </div>

      {error && <p className="inline-error">{error}</p>}

      {skipped.length > 0 && (
        <ul className="skipped-list">
          {skipped.slice(0, 6).map((item, index) => (
            <li key={`${item.url}-${index}`}>
              <code>{item.url}</code>
              <span>{item.reason}</span>
            </li>
          ))}
          {skipped.length > 6 && <li className="skipped-list__more">+{skipped.length - 6} more skipped</li>}
        </ul>
      )}
    </form>
  );
}
