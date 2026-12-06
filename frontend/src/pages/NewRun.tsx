import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  api, type Bundle, type GeneratedReport, type Health, type Prepared, type PresetMeta,
  type PricingEstimate, type ProverFirstReport, type ProverStatus, type SubmitPayload,
} from "../api";
import { ConfirmScreen, ErrorBox, EstimateTable, ReportView } from "../components";

type Step = "source" | "spec" | "scan" | "estimate" | "run" | "results";
const STEPS: Step[] = ["source", "spec", "scan", "estimate", "run", "results"];
type SourceMode = "preset" | "template" | "vault" | "upload";

const TARGET_FOR_KIND: Record<string, string> = { lean: "lean", rust: "solana", c: "rust", verilog: "rust", unknown: "rust" };

export default function NewRun({ health }: { health: Health | null }) {
  const nav = useNavigate();
  const [step, setStep] = useState<Step>("source");
  const [mode, setMode] = useState<SourceMode>("preset");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [preset, setPreset] = useState<PresetMeta | null>(null);

  // template intake
  const [tplTarget, setTplTarget] = useState("solana");
  // risk_vault params
  const [crate, setCrate] = useState("risk_vault");
  const [maxTrade, setMaxTrade] = useState(500_000_000);
  const [maxDaily, setMaxDaily] = useState(2_000_000_000);
  const [maxLoss, setMaxLoss] = useState(1_000_000_000);
  const [extra, setExtra] = useState("");
  const [runCargo, setRunCargo] = useState(true);
  // upload
  const [files, setFiles] = useState<FileList | null>(null);
  const [uploadName, setUploadName] = useState("upload");
  // spec / prompt edits
  const [spec, setSpec] = useState("");
  const [prompt, setPrompt] = useState("");
  const [draftTarget, setDraftTarget] = useState("solana");
  // estimate
  const [estTarget, setEstTarget] = useState("solana");
  const [estSize, setEstSize] = useState("small");
  const [estClosed, setEstClosed] = useState(0);
  const [estimate, setEstimate] = useState<PricingEstimate | null>(null);
  const [perProperty, setPerProperty] = useState<Record<string, { acu_low: number; acu_high: number; usd_low: number; usd_high: number }> | null>(null);
  const [savings, setSavings] = useState<{ acus_avoided: { acu_low: number; acu_high: number }; net_proof_search_acu: { acu_low: number; acu_high: number }; metered_total_cap_acu: number } | null>(null);
  // run
  const [prover, setProver] = useState<ProverStatus | null>(null);
  const [proverReport, setProverReport] = useState<ProverFirstReport | null>(null);
  const [name, setName] = useState("");
  const [scope, setScope] = useState("supplied_code_only");
  const [cap, setCap] = useState<number>(health?.default_cap_credits ?? 300);
  const [capOn, setCapOn] = useState(true);
  const [questions, setQuestions] = useState(true);
  const [budgets, setBudgets] = useState("");
  const [prepared, setPrepared] = useState<{ p: SubmitPayload; prep: Prepared } | null>(null);
  // results
  const [report, setReport] = useState<(GeneratedReport & { bundle_id: string }) | null>(null);

  useEffect(() => { api.preset().then(setPreset).catch(() => setPreset(null)); }, []);
  useEffect(() => { api.prover().then(setProver).catch(() => setProver(null)); }, []);

  const run = async (f: () => Promise<void>) => {
    setBusy(true); setErr(null);
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const adopt = (b: Bundle) => {
    setBundle(b); setSpec(b.spec ?? ""); setPrompt(b.prompt ?? "");
    setName((prev) => prev || `clawd/${b.name}`);
    setDraftTarget(TARGET_FOR_KIND[b.kind] ?? "rust");
    setEstTarget(b.preset ? "solana" : (TARGET_FOR_KIND[b.kind] ?? "rust"));
    if (b.prover_first) { setProverReport(b.prover_first); setEstClosed(b.prover_first.closed.length); }
    if (b.report) setReport({ ...b.report, bundle_id: b.id });
  };

  const loadPreset = () => run(async () => { adopt(await api.presetBundle()); setStep("spec"); });
  const loadTemplate = () => run(async () => { adopt(await api.templateBundle(tplTarget)); setStep("spec"); });
  const generate = () => run(async () => {
    const b = await api.codegen({
      name: crate, max_trade_lamports: maxTrade, max_daily_lamports: maxDaily, max_daily_loss_lamports: maxLoss,
      extra_requirements: extra.split("\n").map((s) => s.trim()).filter(Boolean), run_cargo: runCargo,
    });
    adopt(b); setStep("spec");
  });
  const upload = () => run(async () => {
    if (!files?.length) throw new Error("choose a folder or files first");
    const fd = new FormData();
    fd.append("name", uploadName);
    for (const f of Array.from(files)) fd.append("files", f, (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name);
    adopt(await api.upload(fd)); setStep("spec");
  });
  const saveSpec = () => run(async () => {
    if (!bundle) return;
    let b = bundle;
    if (spec !== (b.spec ?? "")) b = await api.putSpec(b.id, spec);
    if (prompt !== (b.prompt ?? "")) b = await api.putPrompt(b.id, prompt);
    setBundle(b); setStep("scan");
  });
  const draft = () => run(async () => {
    if (!bundle) return;
    const d = await api.draftSpec(bundle.id, draftTarget);
    const b = await api.bundle(bundle.id);
    adopt(b);
    setErr(null);
    window.alert(`Draft spec written from the ${d.template} template (${d.properties.length} properties). It is NOT approved — review it, save, then approve.`);
  });
  const approveSpec = () => run(async () => {
    if (!bundle) return;
    await api.approveSpec(bundle.id);
    setBundle(await api.bundle(bundle.id));
  });
  const rescan = () => run(async () => { if (bundle) { await api.scan(bundle.id); setBundle(await api.bundle(bundle.id)); } });
  const showEstimate = () => run(async () => {
    if (!bundle) return;
    const props = bundle.spec_approval?.properties ?? [];
    const r = await api.pricingEstimate({
      target_chain: estTarget, property_count: props.length, project_size: estSize,
      property_names: props, prover_closed: estClosed,
    });
    setEstimate(r.estimate); setPerProperty(r.per_property_budgets ?? null);
    setSavings(r.prover_first_savings ?? null);
  });
  const runProver = () => run(async () => {
    if (!bundle) return;
    const rep = await api.proverFirst(bundle.id);
    setProverReport(rep); setEstClosed(rep.closed.length);
    setBundle(await api.bundle(bundle.id));
  });
  const genReport = () => run(async () => { if (bundle) setReport(await api.bundleReport(bundle.id)); });

  const payload = (): SubmitPayload => {
    const pb: Record<string, number> = {};
    for (const line of budgets.split("\n")) {
      const m = line.split("=").map((s) => s.trim());
      if (m[0] && m[1] && !Number.isNaN(Number(m[1]))) pb[m[0]] = Number(m[1]);
    }
    return { bundle_id: bundle!.id, name, prompt: null, scope, cap_credits: cap, cancel_at_cap: capOn, questions,
             ...(Object.keys(pb).length ? { property_budgets: pb } : {}) };
  };
  const prepare = () => run(async () => { const p = payload(); setPrepared({ p, prep: await api.prepareSubmit(p) }); });
  const confirm = () => run(async () => {
    if (!prepared) return;
    const r = await api.submit(prepared.p, prepared.prep.confirmation_token);
    nav(`/projects/${encodeURIComponent(r.project_id)}`);
  });

  const scan = bundle?.scan;
  const properties = bundle?.spec_approval?.properties ?? [];
  const remaining = proverReport?.remaining ?? [];
  return (
    <section>
      <h2>New verification run — Son of Anton</h2>
      <p className="small muted">Default lane: <b>our own prover first</b> (DeepSeek-Prover-V2-7B + Lean kernel).
        The Aristotle/Harmonic lane is optional, separately gated, and only for what our prover leaves open.</p>
      <ol className="steps">{STEPS.map((s) => <li key={s} className={s === step ? "active" : ""}>{s}</li>)}</ol>
      <ErrorBox error={err} />

      {step === "source" && (
        <div>
          <div className="row">
            <label><input type="radio" checked={mode === "preset"} onChange={() => setMode("preset")} /> Son of Anton program (preset)</label>
            <label><input type="radio" checked={mode === "template"} onChange={() => setMode("template")} /> Start from a template</label>
            <label><input type="radio" checked={mode === "vault"} onChange={() => setMode("vault")} /> Generate the risk_vault Rust core</label>
            <label><input type="radio" checked={mode === "upload"} onChange={() => setMode("upload")} /> Upload a folder</label>
          </div>

          {mode === "preset" && (
            <div className="form">
              {preset ? (
                <>
                  <div className="banner warn"><b>{preset.assessment_label}</b></div>
                  <p className="small">
                    Target: <code>{preset.target.repo}</code> @ {preset.target.commit} — {preset.target.file}{" "}
                    ({preset.target.lines} lines, {preset.target.framework}, {preset.target.instructions} instructions, {preset.target.state}).
                  </p>
                  <ul className="small">{preset.headline.map((h, i) => <li key={i}>{h}</li>)}</ul>
                  <p className="small">Properties ({preset.properties.length}): {preset.properties.join(", ")}.
                    Excluded: {preset.excluded_properties.map((e) => `${e.id} ${e.name} (${e.why})`).join("; ")}.</p>
                  <p className="small">Estimate: {preset.estimate_acu.low}–{preset.estimate_acu.high} ACU
                    (${preset.estimate_acu.usd_low}–${preset.estimate_acu.usd_high}). {preset.estimate_acu.note}.</p>
                  <button disabled={busy} onClick={loadPreset}>{busy ? "Loading…" : "Load the Son of Anton preset"}</button>
                </>
              ) : <p className="muted">Preset metadata unavailable from the backend right now.</p>}
            </div>
          )}

          {mode === "template" && (
            <div className="form">
              <label>Template target
                <select value={tplTarget} onChange={(e) => setTplTarget(e.target.value)}>
                  <option value="solana">Solana vault (10 properties)</option>
                  <option value="evm">EVM — sample ERC20 (10 properties)</option>
                  <option value="rust">Rust core (5 properties)</option>
                  <option value="lean">Lean lemmas (3 properties)</option>
                </select>
              </label>
              <p className="small muted">Creates a spec-first starter bundle: the template's DRAFT spec, a prompt, and a
                TARGET.md stating plainly that no target source code is included yet. Add real source by uploading it as a new bundle.</p>
              <button disabled={busy} onClick={loadTemplate}>{busy ? "Creating…" : "Create starter bundle"}</button>
            </div>
          )}

          {mode === "vault" && (
            <div className="form">
              <label>Crate name <input value={crate} onChange={(e) => setCrate(e.target.value)} /></label>
              <label>Max per trade (lamports) <input type="number" value={maxTrade} onChange={(e) => setMaxTrade(Number(e.target.value))} /></label>
              <label>Max per day (lamports) <input type="number" value={maxDaily} onChange={(e) => setMaxDaily(Number(e.target.value))} /></label>
              <label>Daily loss that trips the breaker (lamports) <input type="number" value={maxLoss} onChange={(e) => setMaxLoss(Number(e.target.value))} /></label>
              <label>Extra requirements (one per line, plain English)<textarea rows={3} value={extra} onChange={(e) => setExtra(e.target.value)} /></label>
              <label><input type="checkbox" checked={runCargo} onChange={(e) => setRunCargo(e.target.checked)} /> run the local cargo build + test gate (if cargo is installed)</label>
              <button disabled={busy} onClick={generate}>{busy ? "Generating…" : "Generate"}</button>
            </div>
          )}

          {mode === "upload" && (
            <div className="form">
              <label>Bundle name <input value={uploadName} onChange={(e) => setUploadName(e.target.value)} /></label>
              <label>Folder
                <input type="file" multiple
                  ref={(el) => { if (el) { el.setAttribute("webkitdirectory", ""); el.setAttribute("directory", ""); } }}
                  onChange={(e) => setFiles(e.target.files)} />
              </label>
              <p className="small muted">C / Rust / Verilog / Lean. Files stay on this machine until you confirm a run.
                Include SPEC.md (numbered requirements) and, for RTL, a .f filelist — or draft a spec in the next step.</p>
              <button disabled={busy} onClick={upload}>{busy ? "Uploading…" : "Load folder"}</button>
            </div>
          )}
        </div>
      )}

      {step === "spec" && bundle && (
        <div>
          {bundle.cargo && (
            <div className={`banner ${bundle.cargo.ok === false ? "err" : bundle.cargo.ok ? "ok" : "info"}`}>
              cargo gate: {bundle.cargo.ran ? (bundle.cargo.ok ? "passed" : "FAILED — fix the crate before spending credits") : bundle.cargo.log}
              {bundle.cargo.ran && <details><summary>log</summary><pre>{bundle.cargo.log}</pre></details>}
            </div>
          )}
          {bundle.preset && <div className="banner warn"><b>{bundle.preset.assessment_label}.</b> {bundle.preset.headline[0]}</div>}
          <p className="small">Bundle <code>{bundle.id}</code> · {bundle.kind} · {bundle.files.length} files</p>
          <div className="row">
            <label>Draft from template
              <select value={draftTarget} onChange={(e) => setDraftTarget(e.target.value)}>
                <option value="solana">solana</option><option value="evm">evm</option>
                <option value="rust">rust</option><option value="lean">lean</option>
              </select>
            </label>
            <button disabled={busy} onClick={draft}>Generate draft spec</button>
            <span className="small muted">Deterministic template draft — never auto-approved.</span>
          </div>
          {bundle.spec_approval && (
            <div className={`banner ${bundle.spec_approval.approved ? "ok" : "info"}`}>
              Spec approval: {bundle.spec_approval.approved
                ? <>approved by {bundle.spec_approval.approval?.approver} (hash <code>{bundle.spec_approval.spec_hash?.slice(0, 12)}…</code>)</>
                : <>{bundle.spec_approval.reason}. Aristotle-lane submit is blocked until the current SPEC.md is approved.</>}
              {!bundle.spec_approval.approved && <button disabled={busy} onClick={approveSpec}>Approve this spec</button>}
              <div className="small">Parsed properties ({properties.length}): {properties.join(", ") || "none parsed"}</div>
            </div>
          )}
          <label>SPEC.md (edit the numbered requirements)<textarea rows={18} value={spec} onChange={(e) => setSpec(e.target.value)} /></label>
          <label>PROMPT.txt<textarea rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label>
          {bundle.manifest && <details><summary>aristotle.toml (parsed)</summary><pre>{JSON.stringify(bundle.manifest, null, 2)}</pre></details>}
          <details><summary>Files</summary><ul className="small">{bundle.files.map((f) => <li key={f.path}><code>{f.path}</code> ({f.bytes} B)</li>)}</ul></details>
          <div className="row"><button onClick={() => setStep("source")}>Back</button><button disabled={busy} onClick={saveSpec}>Save and scan</button></div>
        </div>
      )}

      {step === "scan" && bundle && (
        <div>
          <h3>Secret scan</h3>
          {!scan ? <p>Not scanned.</p> : scan.clean ? (
            <div className="banner ok">Clean ({scan.engines.join(" + ")}). Nothing leaves this machine unless you
              later confirm the optional Aristotle lane — uploading there discloses this code to Harmonic.</div>
          ) : (
            <div className="banner err">
              Submit is blocked: {scan.findings.length} finding(s){scan.error ? `; ${scan.error}` : ""}. Remove the secrets from your files and load them again.
              <ul className="small">{scan.findings.map((f, i) => <li key={i}>{f.rule} in <code>{f.file}</code>{f.line ? `:${f.line}` : ""} ({f.engine})</li>)}</ul>
            </div>
          )}
          <div className="row"><button onClick={() => setStep("spec")}>Back</button><button onClick={rescan} disabled={busy}>Rescan</button>
            <button disabled={!scan?.clean} onClick={() => setStep("estimate")}>Next: estimate</button></div>
        </div>
      )}

      {step === "estimate" && bundle && (
        <div>
          <h3>ACU estimate</h3>
          <div className="form">
            <label>Target
              <select value={estTarget} onChange={(e) => setEstTarget(e.target.value)}>
                <option value="solana">solana</option><option value="evm">evm</option>
                <option value="rust">rust</option><option value="lean">lean</option>
              </select>
            </label>
            <label>Project size
              <select value={estSize} onChange={(e) => setEstSize(e.target.value)}>
                <option value="small">small</option><option value="medium">medium</option><option value="large">large</option>
              </select>
            </label>
            <label>Properties our prover already closed <input type="number" min={0} value={estClosed} onChange={(e) => setEstClosed(Number(e.target.value))} /></label>
            <p className="small muted">Property count comes from the parsed spec: {properties.length}. Estimates are ranges, not quotes; the metered total is capped at the estimate you approve.</p>
            <button disabled={busy} onClick={showEstimate}>{busy ? "Estimating…" : "Estimate (ACU)"}</button>
          </div>
          {estimate && <EstimateTable est={estimate} />}
          {savings && estClosed > 0 && (
            <div className="banner ok">Prover-first savings: {savings.acus_avoided.acu_low}–{savings.acus_avoided.acu_high} ACU avoided;
              net proof search {savings.net_proof_search_acu.acu_low}–{savings.net_proof_search_acu.acu_high} ACU;
              metered total cap {savings.metered_total_cap_acu} ACU.</div>
          )}
          {perProperty && (
            <details><summary>Per-property proof-search budgets (ACU)</summary>
              <table><thead><tr><th>Property</th><th>ACU</th><th>USD</th></tr></thead>
                <tbody>{Object.entries(perProperty).map(([n, b]) => <tr key={n}><td><code>{n}</code></td><td>{b.acu_low}–{b.acu_high}</td><td>${b.usd_low}–${b.usd_high}</td></tr>)}</tbody>
              </table>
            </details>
          )}
          <div className="row"><button onClick={() => setStep("scan")}>Back</button>
            <button onClick={() => setStep("run")}>Next: run</button></div>
        </div>
      )}

      {step === "run" && bundle && (
        <div>
          <h3>Run — our prover first</h3>
          <p className="small">
            Prover status: {prover
              ? prover.backend
                ? <>backend <b>{prover.backend}</b> · model {prover.model}{prover.backend === "gateway" && <> · gateway key {prover.key_configured ? "configured" : "NOT configured — the call will fail with the gateway's real error, shown here"}</>}</>
                : "not configured (set LEAN_PROVER_URL + key, or LEAN_PROVER_LOCAL_URL for the local lean-prover CLI / Rust prover lane). Prover-first will report that honestly — nothing is faked."
              : "unknown (backend status call failed)"}
          </p>
          <button disabled={busy} onClick={runProver}>{busy ? "Proving…" : "Run our prover first"}</button>
          {proverReport && (
            <div>
              {proverReport.files.length === 0 ? (
                <p className="small">Our prover ran: this bundle has no Lean files with sorry/admit holes, so there was
                  nothing for it to close. Remaining properties go to the gated Aristotle lane below, or stay unresolved — your choice.</p>
              ) : (
                <table>
                  <thead><tr><th>File</th><th>Holes before</th><th>Closed</th><th>Remaining</th><th>Verdict</th></tr></thead>
                  <tbody>{proverReport.files.map((f) => (
                    <tr key={f.file}><td><code>{f.file}</code></td><td>{f.holes_before.join(", ") || "—"}</td>
                      <td>{f.closed.join(", ") || "—"}</td><td>{f.remaining.join(", ") || "—"}</td><td>{f.verdict ?? ""}</td></tr>
                  ))}</tbody>
                </table>
              )}
              <p className="small">Closed by our prover: {proverReport.closed.length} · remaining: {remaining.length}
                {remaining.length > 0 && <> ({remaining.map((r) => r.lemma).join(", ")})</>}.
                Only proofs our own verifier accepted were written into the bundle.</p>
            </div>
          )}

          <h3>Optional: Aristotle / Harmonic lane</h3>
          <p className="small muted">
            Secondary and separately gated: spec approval + secret scan + one-time confirmation, exactly as before.
            {bundle.kind === "lean" && " For Lean bundles the backend requires prover-first on the current bundle before this lane can be prepared."}
            {" "}In mock mode nothing reaches Harmonic.
          </p>
          {!prepared ? (
            <div className="form">
              <label>Project name <input value={name} onChange={(e) => setName(e.target.value)} /></label>
              <label>Scope
                <select value={scope} onChange={(e) => setScope(e.target.value)}>
                  <option value="supplied_code_only">Supplied code only (faster and cheaper)</option>
                  <option value="code_and_wiring">Supplied code + report on WIRING.md</option>
                </select>
              </label>
              <p className="small muted">{health?.scopes?.[scope]}</p>
              <label>Credit cap <input type="number" min={1} max={health?.max_cap_credits} value={cap} onChange={(e) => setCap(Number(e.target.value))} /></label>
              <label><input type="checkbox" checked={capOn} onChange={(e) => setCapOn(e.target.checked)} /> Cancel the run when it reaches the cap (recommended)</label>
              <label><input type="checkbox" checked={questions} onChange={(e) => setQuestions(e.target.checked)} /> Let Aristotle ask me questions (I answer them on the project page)</label>
              <label>Per-property budgets (optional, one <code>property_name = credits</code> per line; sum must not exceed the cap)
                <textarea rows={3} value={budgets} onChange={(e) => setBudgets(e.target.value)} placeholder={"no_panic_checked_arithmetic = 50"} /></label>
              <div className="row"><button onClick={() => setStep("estimate")}>Back</button>
                <button disabled={busy || !name.trim() || !!health?.halted} onClick={prepare}>Review Aristotle run…</button>
                <button onClick={() => setStep("results")}>Skip — finish with our prover</button></div>
            </div>
          ) : (
            <ConfirmScreen summary={prepared.prep.summary} busy={busy} onConfirm={confirm}
              onCancel={() => setPrepared(null)} />
          )}
        </div>
      )}

      {step === "results" && bundle && (
        <div>
          <h3>Results — own-prover lane</h3>
          {proverReport ? (
            <p className="small">Prover-first on this bundle: closed {proverReport.closed.length}
              ({proverReport.closed.map((c) => c.lemma).join(", ") || "none"}); remaining {proverReport.remaining.length}
              ({proverReport.remaining.map((r) => r.lemma).join(", ") || "none"}).
              Anything remaining is <b>unresolved</b> until a proof closes it — never a pass by default.</p>
          ) : <p className="muted">Prover-first has not run on this bundle yet — run it from the Run step.</p>}
          <p className="small">Spec: {bundle.spec_approval?.approved ? "approved and current" : "not approved"} ·
            Scan: {scan?.clean ? "clean" : "not clean"} · Properties: {properties.length}</p>
          <button disabled={busy} onClick={genReport}>{busy ? "Generating…" : "Generate report (metered: report generation)"}</button>
          {report && <ReportView report={report} filename={`son-of-anton-report-${bundle.id}.md`} />}
          <div className="row"><button onClick={() => setStep("run")}>Back</button></div>
        </div>
      )}
    </section>
  );
}
