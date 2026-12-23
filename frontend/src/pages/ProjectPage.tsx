import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type Bundle, type RunRow, type Setup } from "../api";
import { ErrorBox, RunTable, useAction, when } from "../components";
import { EvidencePanel } from "../components/EvidencePanel";
import { CrustRules } from "../components/CrustRules";

const MODEL = "proofs/Model.lean";

export default function ProjectPage() {
  const { id = "" } = useParams();
  const go = useNavigate();
  const { busy, error, act } = useAction();
  const [b, setB] = useState<Bundle | null>(null);
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [spec, setSpec] = useState("");
  const [path, setPath] = useState("");
  const [lean, setLean] = useState({ saved: "", text: "" });

  const adopt = (next: Bundle) => { setB(next); setSpec(next.spec ?? ""); setPath((p) => (next.lean_files.includes(p) ? p : next.lean_files[0] ?? "")); };
  useEffect(() => {
    void act("load", async () => { adopt(await api.bundle(id)); setRuns((await api.runs(id)).runs); });
    api.setup().then(setSetup).catch(() => undefined);
  }, [id, act]);
  useEffect(() => {
    let on = true;
    setLean({ saved: "", text: "" });
    if (path) api.file(id, path).then((f) => { if (on) setLean({ saved: f.text, text: f.text }); }).catch(() => undefined);
    return () => { on = false; };
  }, [id, path]);

  if (!b) return <section><ErrorBox error={error} />{!error && <p className="muted">Loading…</p>}</section>;
  const specChanged = spec !== (b.spec ?? ""), leanChanged = lean.text !== lean.saved;
  const { approval } = b, clean = !!b.scan?.clean, hasLean = b.lean_files.length > 0;
  const active = runs.find((r) => r.run.active);
  const code = b.files.filter((f) => !f.path.endsWith(".lean") && !f.path.endsWith(".md"));
  const blocked = !clean ? "Remove the secrets that were found first."
    : specChanged || leanChanged ? "Save your changes first."
    : !hasLean ? "Add a Lean file first."
    : approval.spec_present && !approval.approved ? "Approve the rules first."
    : active ? "A run is in progress."
    : setup && !setup.prover.ready ? "The prover is not connected yet." : null;
  const draft = (replace: boolean) => act("draft", async () => go(`/runs/${(await api.draftLean(id, replace)).id}`));

  return (
    <section>
      <div className="title"><h1>{b.name}</h1>
        <button disabled={!!busy} onClick={() => {
          if (window.confirm(`Delete ${b.name} and its files? Its run reports stay.`)) void act("delete", async () => { await api.deleteBundle(id); go("/"); });
        }}>Delete</button>
      </div>
      <ErrorBox error={error} />
      {!clean && (
        <div className="banner err">
          <b>Nothing will be sent anywhere.</b> {b.scan?.error ?? "These look like secrets. Remove them from your files and upload the project again."}
          <ul>{b.scan?.findings.map((f, i) => <li key={i}>{f.rule} in <code>{f.file}{f.line ? `:${f.line}` : ""}</code></li>)}</ul>
        </div>
      )}
      {b.cargo?.ok === false && <div className="banner err">The crate does not build or fails its tests.<details><summary>Cargo output</summary><pre>{b.cargo.log}</pre></details></div>}

      {b.crust.map((p) => <CrustRules key={p.path} program={p} />)}

      <h2><i>1</i> The rules</h2>
      <p className="muted">What your program must always do. Each rule has a name, and the theorem with that name has to prove it.</p>
      {approval.rules.length > 0 && !specChanged && (
        <ol className="rules">{approval.rules.map((r) => <li key={r.name}><code>{r.name}</code> <span>{r.text}</span></li>)}</ol>
      )}
      {b.spec === null && <div className="row"><button disabled={!!busy} onClick={() => act("spec", async () => adopt(await api.draftSpec(id)))}>Start from a list of common rules</button></div>}
      <details open={b.spec !== null && !approval.rules.length}>
        <summary>Edit SPEC.md</summary>
        <textarea aria-label="SPEC.md" rows={16} value={spec} onChange={(e) => setSpec(e.target.value)} placeholder="- **R-1 `rule_name`**: what must always hold" />
        <div className="row"><button disabled={!specChanged || !!busy} onClick={() => act("spec", async () => adopt(await api.putSpec(id, spec)))}>Save the rules</button></div>
      </details>

      <h2><i>2</i> The Lean</h2>
      {!hasLean && (
        <>
          <p className="muted">Anton proves Lean theorems, so other code needs a Lean model of what it does. A model can draft one from your code and rules.
            You read it and fix it before anything is proved.</p>
          <div className="row">
            <button className="primary" disabled={!!busy || !clean || specChanged || !approval.rules.length || !code.length || !setup?.drafting || !!active} onClick={() => draft(false)}>
              {busy === "draft" ? "Starting…" : "Draft a Lean model"}</button>
            <button disabled={!!busy} onClick={() => act("lean", async () => adopt(await api.putLean(id, MODEL, "-- One theorem per rule, with the rule's name.\n")))}>Write it myself</button>
          </div>
          <p className="muted small">
            {setup && !setup.drafting ? "Drafting is not connected yet." : !code.length ? "There is no code in this project to model." : !approval.rules.length ? "Write the rules first."
              : "Drafting sends your code and rules to the language model behind Anton."}
          </p>
        </>
      )}
      {hasLean && (
        <>
          <p className="muted">Check that each theorem says what its rule says. If a statement is wrong, a proof of it is worth nothing.</p>
          {b.lean_files.length > 1
            ? <label className="pick">File <select value={path} disabled={leanChanged} onChange={(e) => setPath(e.target.value)}>{b.lean_files.map((f) => <option key={f}>{f}</option>)}</select></label>
            : <p className="mono small">{path}</p>}
          <textarea aria-label={path} className="code" rows={24} spellCheck={false} value={lean.text} onChange={(e) => setLean({ ...lean, text: e.target.value })} />
          <div className="row">
            <button disabled={!leanChanged || !!busy} onClick={() => act("lean", async () => { adopt(await api.putLean(id, path, lean.text)); setLean({ saved: lean.text, text: lean.text }); })}>Save the Lean</button>
            {path === MODEL && setup?.drafting && code.length > 0 && !leanChanged && <button disabled={!!busy || !!active} onClick={() => { if (window.confirm("Replace this file with a new draft?")) void draft(true); }}>Draft it again</button>}
          </div>
        </>
      )}

      <h2><i>3</i> Approve and prove</h2>
      {approval.spec_present && (approval.approved && !specChanged && !leanChanged ? (
        <div className="banner ok">Approved {when(approval.at)}. Any edit to the rules or the Lean ends the approval.</div>
      ) : (
        <>
          <p className="muted">By approving, you say that these rules are the right ones and that the Lean says the same thing.</p>
          <div className="row"><button disabled={!!busy || specChanged || leanChanged || !approval.rules.length || !hasLean} onClick={() => act("approve", async () => adopt(await api.approve(id, approval.hash)))}>
            I have read them, approve</button></div>
        </>
      ))}
      <div className="row">
        <button className="primary" disabled={!!blocked || !!busy} onClick={() => act("start", async () => go(`/runs/${(await api.start(id)).id}`))}>{busy === "start" ? "Starting…" : "Prove it"}</button>
        {blocked && <span className="muted">{blocked}</span>}
        {active && <Link to={`/runs/${active.id}`}>Follow it</Link>}
      </div>
      <p className="muted small">Your Lean files go to our own prover. It fills in open proofs, and the Lean kernel checks the result. You can close the page while it works.</p>

      {b.crust.length > 0 && <EvidencePanel project={b} />}

      {runs.length > 0 && <><h2>Runs</h2><RunTable runs={runs} project={false} /></>}
      <details><summary>All files ({b.files.length})</summary><ul className="small mono">{b.files.map((f) => <li key={f.path}>{f.path}</li>)}</ul></details>
    </section>
  );
}
