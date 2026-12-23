import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Bundle, type Evidence, type EvidenceRow } from "../api";
import { Badge, when } from "../components";

function Row({ row }: { row: EvidenceRow }) {
  const proved = row.obligations.filter((o) => o.verdict === "proved").length;
  return (
    <>
      <p><b>{proved} of {row.obligations.length} proved</b> <span className="muted small mono">{row.source.path}</span></p>
      <details>
        <summary>Every check</summary>
        <ul className="checks">
          {row.obligations.map((o) => <li key={o.id}><Badge status={o.verdict.toUpperCase().replace("_", " ")} /> <span className="mono small">{o.id}</span>{o.reason && <span className="muted small"> {o.reason}</span>}</li>)}
        </ul>
      </details>
      <details>
        <summary>What it rests on</summary>
        <ul className="small">{row.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
        <p className="muted small hash">
          {Object.entries(row.tool).map(([k, v]) => `${k} ${v}`).join(", ")}<br />source {row.source.sha256}
          {row.artifact && <><br />program {row.artifact.sha256}, {row.artifact.bytes.toLocaleString()} bytes</>}
        </p>
      </details>
    </>
  );
}

/** Crust's checks of the program beside Anton's proofs about the model. Never add them up: neither one vouches for the other. */
export function EvidencePanel({ project }: { project: Bundle }) {
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let on = true;
    api.evidence(project.id).then((e) => { if (on) { setEvidence(e); setError(false); } }).catch(() => { if (on) setError(true); });
    return () => { on = false; };
  }, [project]);
  if (!evidence) return error ? <div className="banner warn">The evidence could not be loaded. Reload the page to try again.</div> : null;
  const { programs, model } = evidence;
  return (
    <>
      <h2>Evidence</h2>
      <p className="muted">Two separate facts. A proof about the model does not vouch for the program, so there is no overall verdict, and neither one is an audit.</p>
      <div className="sides">
        <div className="card">
          <h3>The compiled program</h3>
          {programs.map(({ path, check }) => check ? (
            <div key={path}>
              <p className="muted small">Checked by Crust, and recorded when Anton copied the example from {check.repo} at <span className="mono">{check.commit.slice(0, 7)}</span>. Anton did not run this check, and it says nothing about what is deployed.</p>
              <Row row={check.row} />
            </div>
          ) : <p key={path}><Badge status="NOT RUN" /> There is no Crust result for this exact <code>{path}</code>.</p>)}
        </div>
        <div className="card">
          <h3>The Lean model</h3>
          {model.missing ? <p><Badge status="NOT RUN" /> {model.missing}</p> : (
            <>
              <p className="muted small">From Anton, in <Link to={`/runs/${model.run_id}`}>this run</Link>{model.at ? `, finished ${when(model.at)}` : ""}. A person wrote the model, and a person has to judge if it matches the program.</p>
              {model.rows.map((r) => <Row key={r.source.path} row={r} />)}
            </>
          )}
        </div>
      </div>
    </>
  );
}
