import { useState } from "react";
import type { ConfirmSummary, Property, RunView } from "./api";
import { fmtCredits } from "./api";

export function StatusBadge({ status, kind }: { status: string; kind?: string }) {
  // The text is the status exactly as Aristotle returned it; the colour is only a hint.
  return <span className={`badge badge-${kind ?? "unknown"}`}>{status}</span>;
}

export function RunBanner({ run }: { run: RunView }) {
  const cls = run.has_verdict ? "banner ok" : run.running ? "banner info" : "banner warn";
  return (
    <div className={cls}>
      Run status: <b>{run.status}</b> ({run.label})
      {!run.has_verdict && !run.running && " — this run has no final verdict; property rows are shown as returned."}
    </div>
  );
}

export function PropertyTable({ props }: { props: Property[] }) {
  if (!props.length) return <p className="muted">No properties yet.</p>;
  return (
    <table>
      <thead><tr><th>Status (as returned)</th><th>Property</th><th>Evidence</th><th>Source</th><th>Note</th></tr></thead>
      <tbody>
        {props.map((p) => (
          <tr key={p.name}>
            <td><StatusBadge status={p.status} kind={p.kind} />{!p.final && <span className="muted small"> not final</span>}</td>
            <td><code>{p.name}</code></td>
            <td>{p.evidence ?? ""}</td>
            <td className="small">{p.source ?? ""}</td>
            <td className="small">{p.why ?? ""}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ErrorBox({ error }: { error: string | null }) {
  return error ? <div className="banner err">{error}</div> : null;
}

export function ConfirmScreen({ summary, onConfirm, onCancel, busy }: {
  summary: ConfirmSummary; onConfirm: () => void; onCancel: () => void; busy: boolean;
}) {
  const [ack, setAck] = useState(false);
  return (
    <div className="confirm">
      <h3>Confirm: {summary.action}</h3>
      {summary.mode === "mock" && <div className="banner info">Mock mode: nothing is sent to Aristotle and no credits are used.</div>}
      <dl>
        <dt>Project</dt><dd>{summary.project_name ?? summary.project_id}</dd>
        {summary.project_id && (<><dt>Project id</dt><dd><code>{summary.project_id}</code></dd></>)}
        <dt>Scope</dt><dd>{summary.scope}{summary.scope_text ? ` — ${summary.scope_text}` : ""}</dd>
        <dt>Credit cap</dt><dd>{fmtCredits(summary.cap_credits)} credits, cancel-at-cap {summary.cancel_at_cap ? "ON" : "OFF"}</dd>
        <dt>Estimated max spend</dt><dd>{summary.estimated_max_spend_credits === null ? "uncapped" : `${fmtCredits(summary.estimated_max_spend_credits)} credits`}{summary.estimate_note ? ` (${summary.estimate_note})` : ""}</dd>
        <dt>Balance now / after cap</dt><dd>{fmtCredits(summary.balance_credits)} / {fmtCredits(summary.balance_after_cap_credits)}</dd>
        <dt>Aristotle may ask questions</dt><dd>{summary.questions ? "yes (you answer them here)" : "no"}</dd>
        {summary.file_count !== undefined && (<><dt>Files uploaded ({summary.kind})</dt><dd>{summary.file_count} files, hash <code>{summary.bundle_hash?.slice(0, 12)}</code></dd></>)}
      </dl>
      {summary.files && (
        <details><summary>File list</summary><ul className="small">{summary.files.map((f) => <li key={f.path}><code>{f.path}</code> ({f.bytes} B)</li>)}</ul></details>
      )}
      <details open><summary>Prompt sent</summary><pre>{summary.prompt}</pre></details>
      <label className="ack"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I have checked the project, scope, cap and files above and approve this one run.</label>
      <div className="row">
        <button className="danger" disabled={!ack || busy} onClick={onConfirm}>{busy ? "Sending…" : "Confirm and run"}</button>
        <button onClick={onCancel} disabled={busy}>Back</button>
      </div>
    </div>
  );
}
