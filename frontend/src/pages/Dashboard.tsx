import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtCredits, type Balance, type Health, type ProjectRow } from "../api";
import { ErrorBox, StatusBadge } from "../components";

export default function Dashboard({ health }: { health: Health | null }) {
  const [projects, setProjects] = useState<ProjectRow[] | null>(null);
  const [balance, setBalance] = useState<Balance | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    api.projects().then((r) => setProjects(r.projects)).catch((e) => setErr(e.message));
    api.balance().then(setBalance).catch((e) => setErr(`Balance: ${e.message}`));
  };
  useEffect(load, []);

  return (
    <section>
      <div className="cards">
        <div className="card">
          <div className="muted small">Credit balance{balance?.mock ? " (mock)" : ""}</div>
          <div className="big">{balance ? fmtCredits(balance.credits) : "…"}</div>
          <div className="muted small">Read-only. Adding credits is not possible from this app.</div>
        </div>
        <div className="card">
          <div className="muted small">Backend</div>
          <div>{health ? `${health.mode} mode · v${health.version}` : "…"}</div>
          <div className="muted small">
            API key on server: {health ? (health.api_key_configured ? "configured" : "not configured") : "…"} ·
            cargo {health?.cargo ? "yes" : "no"} · gitleaks {health?.gitleaks ? "yes" : "no (regex scan)"}
          </div>
        </div>
        <div className="card">
          <Link to="/new" className="button">+ New verification run</Link>
          <button onClick={load}>Refresh</button>
        </div>
      </div>
      <ErrorBox error={err} />
      <h2>Projects</h2>
      {!projects ? <p className="muted">Loading…</p> : (
        <table>
          <thead><tr><th>Name</th><th>Project</th><th>Latest run (as returned)</th><th>Meaning</th><th>Updated</th></tr></thead>
          <tbody>
            {projects.map((p) => (
              <tr key={p.project_id}>
                <td><Link to={`/projects/${encodeURIComponent(p.project_id)}`}>{p.name ?? "(unnamed)"}</Link></td>
                <td><code className="small">{p.project_id}</code></td>
                <td><StatusBadge status={p.latest_run_status ?? "NONE"} kind={p.run.has_verdict ? "run-complete" : p.run.running ? "in_progress" : "unresolved"} /></td>
                <td className="small">{p.run.label}</td>
                <td className="small">{p.last_updated ? new Date(p.last_updated).toLocaleString() : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
