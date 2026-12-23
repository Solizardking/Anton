import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Run } from "../api";
import { Badge, download, ErrorBox, PropertyTable, useAction, when } from "../components";
import { Anton, type Mood } from "../components/Anton";
import { followRun } from "../stream";

const NEXT: Record<string, string> = {
  run_again: "Run it again. The search does not always take the same path.",
  split_into_smaller_lemmas: "Split the open theorem into smaller lemmas.",
  check_the_statement: "Read the open statement again. It may not hold as written.",
  write_the_missing_theorem: "Write the theorem that is missing.",
};

/** The same facts as Verdict. Only a finished run with every rule proved is "proved". */
function mood(run: Run): Mood {
  if (run.run.active) return "working";
  if (run.status === "FAILED") return "failed";
  if (run.status !== "COMPLETE" || run.kind === "draft") return "idle";
  return run.summary?.all_proved ? "proved" : "unresolved";
}

function Verdict({ run }: { run: Run }) {
  if (run.run.active) return <div className="banner info" role="status">{run.status === "QUEUED" ? "Waiting for its turn." : "Working on it. You can close this page and come back."}</div>;
  if (run.status === "FAILED") return <div className="banner err">This run failed, so it has no verdict. {run.error}</div>;
  if (run.status === "CANCELED") return <div className="banner warn">This run was canceled, so it has no verdict.</div>;
  if (run.kind === "draft") return <div className="banner ok">The draft is in your project. Read it before you approve it.</div>;
  return <div className={`banner ${run.summary?.all_proved ? "ok" : "warn"}`}><b className="big">{run.summary?.overall}</b></div>;
}

export default function RunPage() {
  const { id = "" } = useParams();
  const { busy, error, act, setError } = useAction();
  const [run, setRun] = useState<Run | null>(null);
  useEffect(() => { setRun(null); return followRun(id, setRun, (m) => setError(`Could not load this run (${m}).`)); }, [id, setError]);
  if (!run) return <section><ErrorBox error={error} />{!error && <p className="muted">Loading…</p>}</section>;

  const texts = Object.fromEntries(run.rules.map((r) => [r.name, r.text]));
  const cautions = run.files?.filter((f) => f.cautions.length) ?? [];
  const reads = run.kind === "draft" ? "Lean draft" : "Proof run";
  return (
    <section>
      <p className="eyebrow"><Link to={`/projects/${run.bundle_id}`}>{run.name}</Link></p>
      <div className="title"><h1>{reads}</h1>
        {run.run.active && <button disabled={!!busy} onClick={() => act("cancel", () => api.cancel(id))}>{busy ? "Canceling…" : "Cancel"}</button>}
      </div>
      <p className="muted small"><Badge status={run.status} /> Started {when(run.started_at ?? run.created_at)}{run.finished_at ? `, finished ${when(run.finished_at)}` : ""}</p>
      <ErrorBox error={error} />
      <div className="scene"><Anton mood={mood(run)} /><Verdict run={run} /></div>

      {run.draft && (
        <>
          <p>{run.draft.builds === true ? "Lean accepts the file." : run.draft.builds === false ? "Lean does not accept the file yet." : "Lean has not checked the file."} Every proof in it is still open.</p>
          {[...run.draft.problems, ...run.draft.errors].length > 0 && <ul>{[...run.draft.problems, ...run.draft.errors].map((p, i) => <li key={i} className="mono small">{p}</li>)}</ul>}
          <Link className="button primary" to={`/projects/${run.bundle_id}`}>Read the draft</Link>
        </>
      )}
      {!!run.properties?.length && <><h2>Rules</h2><PropertyTable props={run.properties} texts={texts} /></>}
      {run.suggestion && <div className="card"><p className="eyebrow">Suggested next step</p><p>{NEXT[run.suggestion.choice] ?? run.suggestion.choice} <span className="muted">{run.suggestion.rationale}</span></p></div>}
      {run.files?.some((f) => f.note) && <ul className="small">{run.files.filter((f) => f.note).map((f) => <li key={f.file}><code>{f.file}</code>: {f.note}</li>)}</ul>}
      {cautions.length > 0 && (
        <div className="banner warn">Read these files yourself. They define syntax or run code while Lean checks them, so their text can mean something other than it seems:
          <ul>{cautions.map((f) => <li key={f.file}><code>{f.file}</code> uses {f.cautions.join(", ")}</li>)}</ul></div>
      )}
      {run.kind === "prove" && !run.run.active && (
        <div className="row">
          <button onClick={() => act("report", async () => download(`anton-${run.name}.md`.replace(/[^\w.-]+/g, "-"), (await api.report(id)).markdown))}>Download the report</button>
          <button onClick={() => act("proofs", async () => {
            const files = Object.entries((await api.proofs(id)).proofs);
            if (!files.length) throw new Error("This run did not change any file.");
            for (const [path, text] of files) download(path.split("/").pop()!, text);
          })}>Download the new proofs</button>
        </div>
      )}
      {run.log.length > 0 && <><h2>What happened</h2><ol className="log" aria-live="polite">{run.log.map((l, i) => <li key={i}><time>{new Date(l.t * 1000).toLocaleTimeString()}</time> {l.text}</li>)}</ol></>}
    </section>
  );
}
