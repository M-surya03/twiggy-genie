import { summarizeToolCalls } from "./utils.js";

export default function ToolActivityLine({ calls }) {
  if (!Array.isArray(calls) || calls.length === 0) {
    return null;
  }
  const summary = summarizeToolCalls(calls);
  const isRunning = calls.some((c) => c.status === "running");

  return (
    <details className="tool-line">
      <summary className="tool-line-summary">
        {isRunning && <span className="skeleton-dot" aria-hidden="true" />}
        <span>{summary}</span>
      </summary>
      <div className="tool-line-details">
        {calls.map((call) => (
          <div className="tool-entry" key={call.call_id}>
            <div className="tool-entry-header">
              <span className="tool-entry-name">{call.name}</span>
              <span className={`tool-entry-status status-${call.status}`}>
                {call.status}
              </span>
            </div>
            <details className="tool-args-toggle">
              <summary>Show arguments</summary>
              <pre>{JSON.stringify(call.arguments ?? {}, null, 2)}</pre>
            </details>
          </div>
        ))}
      </div>
    </details>
  );
}
