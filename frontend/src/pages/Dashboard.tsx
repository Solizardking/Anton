import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type BundleRow, type ProverStatus, type RunRow, type Setup } from "../api";
import { Anton } from "../components/Anton";
import { ErrorBox, RunTable, when } from "../components";

function proverLine(p: ProverStatus): [string, string] {
  if (!p.ready) return ["warn", "The prover is not connected yet, so runs cannot start. You can still write rules."];
  if (p.reachable === false) return ["warn", "The prover is not answering right now. A run will fail until it is back."];
  if (p.busy) return ["info", "The prover is busy with another job. New runs wait for their turn."];
  if (p.model_ready === false) return ["info", "The prover is asleep. The first run wakes it, which takes a few extra minutes."];
  return ["ok", "The prover is ready."];
}

export default function Dashboard() {
  const [setup, setSetup] = useState<Setup | null>(null);
  const [projects, setProjects] = useState<BundleRow[] | null>(null);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let on = true;
    const load = () => Promise.all([api.bundles(), api.runs()])
      .then(([b, r]) => { if (on) { setProjects(b.bundles); setRuns(r.runs); setError(null); } })
      .catch((e) => { if (on) setError(e.message); });
    void load();
    api.setup().then((s) => { if (on) setSetup(s); }).catch(() => undefined);
    const timer = window.setInterval(load, 10_000);
    return () => { on = false; window.clearInterval(timer); };
  }, []);

  const [tone, text] = setup ? proverLine(setup.prover) : ["", ""];
  return (
    <section>
      <div className="title"><h1>Your projects</h1><Link className="button primary" to="/new">New project</Link></div>
      <ErrorBox error={error} />
      {setup && <div className={`banner ${tone}`}>{text}{setup.prover.lean && <span className="muted small"> {setup.prover.lean.split(",").slice(0, 2).join(",").replace(/[()]/g, "")}</span>}</div>}
      {projects?.length === 0 && (
        <div className="scene"><Anton mood="idle" />
        <div>
          <h2>Nothing here yet</h2>
          <p>Start with the trading vault. It comes with 11 rules and a Lean model, so you can see a full run in a few minutes.</p>
          <div className="row"><Link className="button primary" to="/new">Start a project</Link></div>
        </div></div>
      )}
      {!!projects?.length && (
        <table>
          <thead><tr><th>Project</th><th>Language</th><th>Next step</th><th>Created</th></tr></thead>
          <tbody>
            {projects.map((p) => (
              <tr key={p.id}>
                <td><Link to={`/projects/${p.id}`}>{p.name}</Link></td><td>{p.kind}</td>
                <td>{!p.has_lean ? "Add Lean" : !p.approved ? "Approve the rules" : "Ready to prove"}</td><td className="muted">{when(p.created)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {runs.length > 0 && <><h2>Runs</h2><RunTable runs={runs} /></>}
    </section>
  );
}
