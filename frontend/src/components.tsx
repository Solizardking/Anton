import { useCallback, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Estimate, Property, RunRow } from "./api";

export function download(filename: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Runs one action at a time and keeps its error for display. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const act = useCallback(async (name: string, f: () => Promise<unknown>) => {
    setBusy(name); setError(null);
    try { await f(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }, []);
  return { busy, error, act, setError };
}

export function ErrorBox({ error }: { error: string | null }) {
  return error ? <div className="banner err" role="alert">{error}</div> : null;
}

const ICON: Record<string, string> = { PROVED: "✓", UNRESOLVED: "?", RUNNING: "●", QUEUED: "○", COMPLETE: "✓", FAILED: "!", CANCELED: "×" };
export function Badge({ status }: { status: string }) {
  return <span className={`badge badge-${status.toLowerCase()}`}><span aria-hidden="true">{ICON[status] ?? "•"}</span> {status}</span>;
}

export function when(t?: number | null): string {
  return t ? new Date(t * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

/** A finished run says how much it proved. Any other run says what happened to it. */
export function runResult(r: RunRow): ReactNode {
  if (r.run.has_verdict && r.kind === "prove" && r.summary) return r.summary.overall;
  if (r.run.has_verdict) return "draft written";
  return r.run.label;
}

export function RunTable({ runs, project = true }: { runs: RunRow[]; project?: boolean }) {
  return (
    <table>
      <thead><tr>{project && <th>Project</th>}<th>Run</th><th>Status</th><th>Result</th></tr></thead>
      <tbody>
        {runs.map((r) => (
          <tr key={r.id}>
            {project && <td><Link to={`/projects/${r.bundle_id}`}>{r.name}</Link></td>}
            <td><Link to={`/runs/${r.id}`}>{r.kind === "draft" ? "Lean draft" : "Proof run"}, {when(r.created_at)}</Link></td>
            <td><Badge status={r.status} /></td>
            <td>{runResult(r)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function PropertyTable({ props, texts }: { props: Property[]; texts: Record<string, string> }) {
  return (
    <table className="props">
      <thead><tr><th>Status</th><th>Rule</th><th>What Lean was asked</th></tr></thead>
      <tbody>
        {props.map((p) => (
          <tr key={`${p.file}:${p.name}`}>
            <td><Badge status={p.status} /></td>
            <td><code>{p.name}</code>{texts[p.name] && <div className="muted small">{texts[p.name]}</div>}</td>
            <td className="small">
              {p.why && <div>{p.why}</div>}
              {p.type && <details><summary>Theorem <code>{p.theorem}</code></summary><pre>{p.type}</pre></details>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const range = (low: number, high: number) => (low === high ? low.toLocaleString() : `${low.toLocaleString()} to ${high.toLocaleString()}`);
export function EstimateTable({ est }: { est: Estimate }) {
  const rows = [...Object.entries(est.stages), ["Total", est.total] as const];
  return (
    <table>
      <thead><tr><th>Stage</th><th>ACU</th><th>US dollars</th></tr></thead>
      <tbody>
        {rows.map(([stage, r]) => (
          <tr key={stage} className={stage === "Total" ? "total" : undefined}>
            <td>{stage[0].toUpperCase() + stage.slice(1).replace("_", " ")}</td><td>{range(r.acu_low, r.acu_high)}</td><td>{range(r.usd_low, r.usd_high)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
