import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtCredits, type Balance, type Health, type PricingInfo, type ProjectRow, type ProverStatus, type RunRecord } from "../api";
import { ErrorBox, StatusBadge } from "../components";

const HOW = ["Survey", "Draft spec", "Approve spec", "Prove (our prover first)", "Re-verify locally", "Report"];

export default function Dashboard({ health }: { health: Health | null }) {
  const [projects, setProjects] = useState<ProjectRow[] | null>(null);
  const [balance, setBalance] = useState<Balance | null>(null);
  const [prover, setProver] = useState<ProverStatus | null>(null);
  const [proverErr, setProverErr] = useState<string | null>(null);
  const [pricing, setPricing] = useState<PricingInfo | null>(null);
  const [records, setRecords] = useState<RunRecord[] | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    api.projects().then((r) => setProjects(r.projects)).catch((e) => setErr(e.message));
    api.balance().then(setBalance).catch((e) => setErr(`Balance: ${e.message}`));
    api.prover().then(setProver).catch((e) => { setProver(null); setProverErr(e.message); });
    api.pricing().then(setPricing).catch(() => setPricing(null));
    api.records().then((r) => setRecords(r.records)).catch(() => setRecords(null));
  };
  useEffect(load, []);

  const surfaces = prover?.surfaces ?? health?.prover_surfaces ?? {};
  return (
    <section>
      <figure className="dash-hero">
        <img src="/son-of-anton.jpg" alt="A dark server room; a rack reads SON OF ANTON beside a holographic shark" />
        <figcaption>
          <span>The project's paper and manifesto live on <Link to="/paper">The Paper</Link> page.</span>
        </figcaption>
      </figure>
      <h2>Son of Anton — formal verification</h2>
      <p>
        Son of Anton formally verifies <b>Solana</b> programs, <b>EVM</b> contracts, <b>Rust</b> code and{" "}
        <b>Lean</b> lemmas. The proving side is Lean: our own DeepSeek-Prover-V2-7B prover runs first,
        the Lean kernel re-checks every result locally, and the Aristotle/Harmonic lane is an optional,
        separately-gated escalation for what our prover cannot close — never the default.
      </p>
      <ol className="steps">{HOW.map((s, i) => <li key={s}>{i + 1}. {s}</li>)}</ol>
      {health?.mode === "mock" && (
        <div className="banner info">Mock mode: the Aristotle lane is an in-memory mock — nothing reaches
          Harmonic and no credits move. Our own prover lane is {prover?.backend ? `configured (${prover.backend})` : "not configured"}.</div>
      )}
      <div className="cards">
        <div className="card">
          <div className="muted small">Our prover (default lane)</div>
          <div>{prover ? (prover.backend ? `${prover.backend} backend · ${prover.model}` : "not configured") : "…"}</div>
          <div className="muted small">
            {proverErr ? `Status unavailable: ${proverErr}` :
              prover?.backend === "gateway" ? `Gateway key ${prover.key_configured ? "configured" : "NOT configured — prover calls will fail with the gateway's real error"}` :
              prover?.backend === "local" ? "Local lean-prover CLI lane (Rust prover)" :
              "Set LEAN_PROVER_URL (+ key) or LEAN_PROVER_LOCAL_URL to enable it. Until then prover-first honestly reports it is unconfigured."}
          </div>
          <div className="small">
            {Object.entries(surfaces).map(([k, url]) => (
              <div key={k}>{k}: <a href={url} target="_blank" rel="noreferrer">{url}</a></div>
            ))}
          </div>
        </div>
        <div className="card">
          <div className="muted small">Backend / Aristotle lane (optional)</div>
          <div>{health ? `${health.mode} mode · v${health.version}` : "…"}</div>
          <div className="muted small">
            API key on server: {health ? (health.api_key_configured ? "configured" : "not configured") : "…"} ·
            cargo {health?.cargo ? "yes" : "no"} · gitleaks {health?.gitleaks ? "yes" : "no (regex scan)"}
          </div>
          <div className="muted small">Harmonic credit balance{balance?.mock ? " (mock)" : ""}: {balance ? fmtCredits(balance.credits) : "…"} — read-only; adding credits is not possible from this app.</div>
        </div>
        <div className="card">
          <div className="muted small">Pricing (ACU)</div>
          <div>{pricing ? `1 ACU = $${pricing.acu_usd}` : "…"}</div>
          <div className="muted small">
            {pricing && <>Spec drafting, small project: {pricing.anchors.spec_drafting_small_project_acu[0]}–{pricing.anchors.spec_drafting_small_project_acu[1]} ACU ·
              proving 10 ERC20 properties: {pricing.anchors.erc20_10_properties_proof_search_acu[0]}–{pricing.anchors.erc20_10_properties_proof_search_acu[1]} ACU. </>}
            Settled on Solana (SVM) via x402 in USDC. <Link to="/pricing">Full pricing</Link>
          </div>
          <Link to="/new" className="button">+ New verification run</Link>
          <button onClick={load}>Refresh status</button>
        </div>
      </div>
      <ErrorBox error={err} />
      <h2>Projects (Aristotle lane)</h2>
      {!projects ? <p className="muted">Loading…</p> : projects.length === 0 ? (
        <p className="muted">No projects yet. Projects appear here when the optional Aristotle lane is used; own-prover runs live in the run history below and in the verify flow.</p>
      ) : (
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
      <h2>Run history</h2>
      {!records ? <p className="muted">Loading…</p> : records.length === 0 ? (
        <p className="muted">No billed run records yet for your account.</p>
      ) : (
        <table>
          <thead><tr><th>When</th><th>Action</th><th>Name</th><th>Status</th><th>Cap</th><th>Project</th></tr></thead>
          <tbody>
            {records.map((r) => (
              <tr key={r.record_id}>
                <td className="small">{r.created_at ? new Date(r.created_at * 1000).toLocaleString() : ""}</td>
                <td>{r.action ?? ""}</td>
                <td>{r.name ?? ""}</td>
                <td>{r.status ?? ""}</td>
                <td>{r.cap_credits !== undefined ? fmtCredits(r.cap_credits) : ""}</td>
                <td>{r.project_id ? <Link to={`/projects/${encodeURIComponent(r.project_id)}`}><code className="small">{r.project_id}</code></Link> : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
