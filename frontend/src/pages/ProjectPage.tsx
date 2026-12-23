import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, fmtCredits, type ContinuePayload, type GeneratedReport, type Health, type Prepared, type ProjectDetail, type Question, type Recheck } from "../api";
import { ConfirmScreen, ErrorBox, PropertyTable, ReportView, RunBanner } from "../components";
import { subscribeProjectStream } from "../stream";

function QuestionCard({ projectId, q, onDone }: { projectId: string; q: Question; onDone: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const send = async () => {
    setBusy(true); setErr(null);
    try { await api.answer(projectId, q.question_id, text); setText(""); onDone(); }
    catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className="question">
      <div className="muted small">Aristotle asks (verbatim):</div>
      <pre className="verbatim">{q.content}</pre>
      {q.suggestions.length > 0 && (
        <div className="small muted">Aristotle's suggested options (for reference; type your own answer):
          <ul>{q.suggestions.map((s, i) => <li key={i}><code>{s}</code></li>)}</ul>
        </div>
      )}
      <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="Your answer, sent exactly as typed" />
      <button disabled={!text.trim() || busy} onClick={send}>{busy ? "Sending…" : "Send my answer"}</button>
      <ErrorBox error={err} />
    </div>
  );
}

export default function ProjectPage({ health }: { health: Health | null }) {
  const { id = "" } = useParams();
  const [d, setD] = useState<ProjectDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [live, setLive] = useState<string>("");
  const [follow, setFollow] = useState("");
  const [cap, setCap] = useState<number>(health?.default_cap_credits ?? 300);
  const [capOn, setCapOn] = useState(true);
  const [prepared, setPrepared] = useState<{ p: ContinuePayload; prep: Prepared } | null>(null);
  const [busy, setBusy] = useState(false);
  const [recheck, setRecheck] = useState<Recheck | null>(null);
  const [projReport, setProjReport] = useState<(GeneratedReport & { project_id: string }) | null>(null);

  const load = useCallback(() => {
    api.project(id).then((x) => { setD(x); setErr(null); }).catch((e) => setErr(e.message));
  }, [id]);
  useEffect(load, [load]);
  useEffect(() => { if (health) setCap(health.default_cap_credits); }, [health]);

  // Live status: authenticated SSE from our backend (see stream.ts for why
  // this is fetch-based, not EventSource), with a polling fallback.
  useEffect(() => {
    if (!d?.run.running) return;
    let poll: number | undefined;
    const startPoll = () => { if (!poll) poll = window.setInterval(load, 5000); };
    const unsubscribe = subscribeProjectStream(id, {
      onStatus: (s) => {
        setLive(`${s.run.status} · ${s.pending_questions} pending question(s)${s.cap_watch ? ` · spent ${fmtCredits(s.cap_watch.spent_credits)}/${fmtCredits(s.cap_watch.cap_credits)} (${s.cap_watch.state})` : ""}`);
        load();
      },
      onDone: () => load(),
      onFallback: startPoll,
    });
    return () => { unsubscribe(); if (poll) window.clearInterval(poll); };
  }, [d?.run.running, id, load]);

  const propose = async (kind: "fix" | "resume") => {
    try {
      const r = await api.fixPrompt(id);
      setFollow(kind === "fix" ? r.fix_prompt : r.resume_prompt);
    } catch (e) { setErr((e as Error).message); }
  };
  const prepare = async () => {
    const p: ContinuePayload = { project_id: id, prompt: follow, cap_credits: cap, cancel_at_cap: capOn, questions: true };
    try { setPrepared({ p, prep: await api.prepareContinue(p) }); } catch (e) { setErr((e as Error).message); }
  };
  const confirm = async () => {
    if (!prepared) return;
    setBusy(true);
    try { await api.continueRun(prepared.p, prepared.prep.confirmation_token); setPrepared(null); setFollow(""); load(); }
    catch (e) { setErr((e as Error).message); setPrepared(null); }
    finally { setBusy(false); }
  };
  const cancel = async () => {
    if (!window.confirm("Cancel the running task?")) return;
    try { await api.cancel(id); load(); } catch (e) { setErr((e as Error).message); }
  };

  if (!d) return <section><ErrorBox error={err} />{!err && <p className="muted">Loading…</p>}</section>;
  return (
    <section>
      <h2>{d.project.name ?? d.project.project_id}</h2>
      <p className="small muted"><code>{d.project.project_id}</code>{!d.simulated && <> · <a href={d.project.web_url} target="_blank" rel="noreferrer">open in Aristotle</a></>}</p>
      <ErrorBox error={err} />
      {d.simulated && <div className="banner warn"><b>Simulated run.</b> Nothing here was verified. This server is in demo mode, and the statuses below are sample data.</div>}
      <RunBanner run={d.run} />
      {live && <p className="small">Live: {live}</p>}
      {d.run.running && <button className="danger" onClick={cancel}>Cancel run</button>}
      {d.cap_watch && (
        <p className="small">Cap watcher: {d.cap_watch.state}, spent {fmtCredits(d.cap_watch.spent_credits)} of {fmtCredits(d.cap_watch.cap_credits)} credits, cancel-at-cap {d.cap_watch.cancel_at_cap ? "on" : "off"}.</p>
      )}

      {d.questions.length > 0 && (
        <>
          <h3>Questions from Aristotle ({d.questions.length})</h3>
          {d.questions.map((q) => <QuestionCard key={q.question_id} projectId={id} q={q} onDone={load} />)}
        </>
      )}

      <h3>Properties</h3>
      <p className="small">Overall: <b>{d.summary.overall}</b></p>
      <PropertyTable props={d.properties} />

      <h3>Counterexamples &amp; evidence</h3>
      {d.counterexamples.length === 0 ? <p className="muted">None.</p> : d.counterexamples.map((c) => (
        <div className="cex" key={c.name}>
          <b><code>{c.name}</code></b> {c.status} {c.evidence && `(${c.evidence})`}
          {c.why && <pre className="verbatim">{c.why}</pre>}
          {c.artifacts.length > 0 && <ul className="small">{c.artifacts.map((a) => <li key={a}><code>{a}</code></li>)}</ul>}
        </div>
      ))}

      <h3>Independent re-check</h3>
      <p className="small muted">Re-checks the Lean artifacts on this server, when Lean is installed there (hole scan, Lean kernel, axiom audit).
        It can confirm or flag a PROVED property — it never upgrades a non-PROVED one.</p>
      <button disabled={busy} onClick={async () => { setBusy(true); try { setRecheck(await api.reverify(id)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }}>
        Re-check
      </button>
      {(recheck ?? d.recheck) && (
        <div className="small">
          <p>Status: <b>{(recheck ?? d.recheck)!.status}</b> — {(recheck ?? d.recheck)!.detail}</p>
          <p>Kernel: {(recheck ?? d.recheck)!.kernel_check.available ? ((recheck ?? d.recheck)!.kernel_check.ok ? "accepted" : "FAILED") : "unavailable"} ·
             Axiom audit: {(recheck ?? d.recheck)!.axiom_audit.available ? "done" : "unavailable"}</p>
          <ul>{(recheck ?? d.recheck)!.per_property.map((p) => <li key={p.name}><code>{p.name}</code>: {p.harmonic_status} → recheck {p.recheck}</li>)}</ul>
        </div>
      )}

      <h3>Report</h3>
      <p className="small muted">Assembles this run's record, the property table exactly as returned, and any
        local re-verification into a downloadable report. Report generation is a metered stage (ACU).</p>
      <button disabled={busy} onClick={async () => { setBusy(true); try { setProjReport(await api.projectReport(id)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }}>
        Generate report
      </button>
      {projReport && <ReportView report={projReport} filename={`anton-report-${id}.md`} />}

      <h3>Artifacts</h3>
      {d.artifacts.length === 0 ? <p className="muted">None listed.</p> : <ul className="small">{d.artifacts.map((a) => <li key={a}><code>{a}</code></li>)}</ul>}

      <h3>Tasks</h3>
      <table>
        <thead><tr><th>Task</th><th>Status</th><th>Summary</th></tr></thead>
        <tbody>{d.tasks.map((t) => (
          <tr key={t.task_id}><td><code className="small">{t.task_id}</code></td><td>{t.status}{t.budget_failure_reason ? ` (${t.budget_failure_reason})` : ""}</td><td className="small"><pre className="verbatim">{t.output_summary ?? ""}</pre></td></tr>
        ))}</tbody>
      </table>

      {!d.run.running && (
        <>
          <h3>Follow-up run (billed; needs your confirmation)</h3>
          <p className="small muted">Proposals are text only. Nothing runs until you confirm. Fix proposals default to "propose, don't apply".</p>
          <div className="row">
            <button onClick={() => propose("fix")}>Propose fix prompt</button>
            <button onClick={() => propose("resume")}>Propose resume prompt</button>
          </div>
          <textarea rows={4} value={follow} onChange={(e) => setFollow(e.target.value)} placeholder="Follow-up prompt" />
          <div className="row">
            <label>Credit cap <input type="number" min={1} max={health?.max_cap_credits} value={cap} onChange={(e) => setCap(Number(e.target.value))} /></label>
            <label><input type="checkbox" checked={capOn} onChange={(e) => setCapOn(e.target.checked)} /> cancel at cap</label>
            <button disabled={!follow.trim() || !!health?.halted} onClick={prepare}>Review…</button>
          </div>
          {prepared && <ConfirmScreen summary={prepared.prep.summary} busy={busy} onConfirm={confirm} onCancel={() => setPrepared(null)} />}
        </>
      )}
    </section>
  );
}
