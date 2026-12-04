import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Bundle, type Health, type Prepared, type SubmitPayload } from "../api";
import { ConfirmScreen, ErrorBox } from "../components";

type Step = "source" | "spec" | "scan" | "settings" | "confirm";
const STEPS: Step[] = ["source", "spec", "scan", "settings", "confirm"];

export default function NewRun({ health }: { health: Health | null }) {
  const nav = useNavigate();
  const [step, setStep] = useState<Step>("source");
  const [mode, setMode] = useState<"vault" | "upload">("vault");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [bundle, setBundle] = useState<Bundle | null>(null);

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
  // settings
  const [name, setName] = useState("");
  const [scope, setScope] = useState("supplied_code_only");
  const [cap, setCap] = useState<number>(health?.default_cap_credits ?? 300);
  const [capOn, setCapOn] = useState(true);
  const [questions, setQuestions] = useState(true);
  const [prepared, setPrepared] = useState<{ p: SubmitPayload; prep: Prepared } | null>(null);

  const run = async (f: () => Promise<void>) => {
    setBusy(true); setErr(null);
    try { await f(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const adopt = (b: Bundle) => {
    setBundle(b); setSpec(b.spec ?? ""); setPrompt(b.prompt ?? "");
    setName(name || `clawd/${b.name}`);
  };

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
  const rescan = () => run(async () => { if (bundle) { await api.scan(bundle.id); setBundle(await api.bundle(bundle.id)); } });
  const payload = (): SubmitPayload => ({ bundle_id: bundle!.id, name, prompt: null, scope, cap_credits: cap, cancel_at_cap: capOn, questions });
  const prepare = () => run(async () => { const p = payload(); setPrepared({ p, prep: await api.prepareSubmit(p) }); setStep("confirm"); });
  const confirm = () => run(async () => {
    if (!prepared) return;
    const r = await api.submit(prepared.p, prepared.prep.confirmation_token);
    nav(`/projects/${encodeURIComponent(r.project_id)}`);
  });

  const scan = bundle?.scan;
  return (
    <section>
      <h2>New verification run</h2>
      <ol className="steps">{STEPS.map((s) => <li key={s} className={s === step ? "active" : ""}>{s}</li>)}</ol>
      <ErrorBox error={err} />

      {step === "source" && (
        <div>
          <div className="row">
            <label><input type="radio" checked={mode === "vault"} onChange={() => setMode("vault")} /> Generate the risk_vault Rust core</label>
            <label><input type="radio" checked={mode === "upload"} onChange={() => setMode("upload")} /> Upload a C / Rust / Verilog folder</label>
          </div>
          {mode === "vault" ? (
            <div className="form">
              <label>Crate name <input value={crate} onChange={(e) => setCrate(e.target.value)} /></label>
              <label>Max per trade (lamports) <input type="number" value={maxTrade} onChange={(e) => setMaxTrade(Number(e.target.value))} /></label>
              <label>Max per day (lamports) <input type="number" value={maxDaily} onChange={(e) => setMaxDaily(Number(e.target.value))} /></label>
              <label>Daily loss that trips the breaker (lamports) <input type="number" value={maxLoss} onChange={(e) => setMaxLoss(Number(e.target.value))} /></label>
              <label>Extra requirements (one per line, plain English)<textarea rows={3} value={extra} onChange={(e) => setExtra(e.target.value)} /></label>
              <label><input type="checkbox" checked={runCargo} onChange={(e) => setRunCargo(e.target.checked)} /> run the local cargo build + test gate (if cargo is installed)</label>
              <button disabled={busy} onClick={generate}>{busy ? "Generating…" : "Generate"}</button>
            </div>
          ) : (
            <div className="form">
              <label>Bundle name <input value={uploadName} onChange={(e) => setUploadName(e.target.value)} /></label>
              <label>Folder
                <input type="file" multiple
                  ref={(el) => { if (el) { el.setAttribute("webkitdirectory", ""); el.setAttribute("directory", ""); } }}
                  onChange={(e) => setFiles(e.target.files)} />
              </label>
              <p className="small muted">Files stay on this machine until you confirm a run. Include SPEC.md (numbered requirements) and, for RTL, a .f filelist.</p>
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
          <p className="small">Bundle <code>{bundle.id}</code> · {bundle.kind} · {bundle.files.length} files</p>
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
            <div className="banner ok">Clean ({scan.engines.join(" + ")}). Uploading still discloses this code to Harmonic.</div>
          ) : (
            <div className="banner err">
              Submit is blocked: {scan.findings.length} finding(s){scan.error ? `; ${scan.error}` : ""}. Remove the secrets from your files and load them again.
              <ul className="small">{scan.findings.map((f, i) => <li key={i}>{f.rule} in <code>{f.file}</code>{f.line ? `:${f.line}` : ""} ({f.engine})</li>)}</ul>
            </div>
          )}
          <div className="row"><button onClick={() => setStep("spec")}>Back</button><button onClick={rescan} disabled={busy}>Rescan</button>
            <button disabled={!scan?.clean} onClick={() => setStep("settings")}>Next</button></div>
        </div>
      )}

      {step === "settings" && bundle && (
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
          <div className="row"><button onClick={() => setStep("scan")}>Back</button>
            <button disabled={busy || !name.trim() || !!health?.halted} onClick={prepare}>Review…</button></div>
        </div>
      )}

      {step === "confirm" && prepared && (
        <ConfirmScreen summary={prepared.prep.summary} busy={busy} onConfirm={confirm}
          onCancel={() => { setPrepared(null); setStep("settings"); }} />
      )}
    </section>
  );
}
