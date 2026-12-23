import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Bundle, type CrustCatalog, type Preset } from "../api";
import { ErrorBox, useAction } from "../components";

const SOURCES = [
  ["vault", "Trading vault", "A Rust spend vault for a trading agent, with 11 rules and a Lean model that is ready to check."],
  ["upload", "Your own code", "Rust, Solidity, C, Verilog or Lean. Anton scans it for secrets before anything is sent on."],
  ["crust", "Crust example", "A Solana program from the Crust repository, with the rules its author declared."],
  ["preset", "Son of Anton", "The Son of Anton Anchor program, with 10 rules written for it. It has no Lean model yet."],
  ["template", "Rules only", "Start from a list of common rules, and add code or Lean later."],
] as const;
const LAMPORTS = 1_000_000_000;

export default function NewProject() {
  const go = useNavigate();
  const { busy, error, act } = useAction();
  const [source, setSource] = useState<(typeof SOURCES)[number][0]>("vault");
  const [preset, setPreset] = useState<Preset | null>(null);
  const [name, setName] = useState("");
  const [target, setTarget] = useState("solana");
  const [files, setFiles] = useState<File[]>([]);
  const [caps, setCaps] = useState({ trade: "0.5", daily: "2", loss: "1" });
  const [extra, setExtra] = useState("");
  const [crust, setCrust] = useState<CrustCatalog | null>(null);
  const [example, setExample] = useState("agent_budget");
  useEffect(() => { api.crust().then(setCrust).catch(() => undefined); }, []);
  useEffect(() => { api.preset().then(setPreset).catch(() => undefined); }, []);

  const lamports = (sol: string) => Math.round(Number(sol) * LAMPORTS);
  const create = (e: FormEvent) => {
    e.preventDefault();
    void act("create", async () => {
      let b: Bundle;
      if (source === "vault") {
        b = await api.vault({
          name: name || "risk_vault", max_trade_lamports: lamports(caps.trade), max_daily_lamports: lamports(caps.daily),
          max_daily_loss_lamports: lamports(caps.loss), extra_requirements: extra.split("\n").filter((l) => l.trim()),
        });
      } else if (source === "upload") {
        if (!files.length) throw new Error("Choose a folder or some files first.");
        const fd = new FormData();
        fd.append("name", name || files[0].webkitRelativePath.split("/")[0] || files[0].name);
        for (const f of files) fd.append("files", f, f.webkitRelativePath || f.name);
        b = await api.upload(fd);
      } else if (source === "crust") b = await api.useCrust(example);
      else b = source === "preset" ? await api.usePreset() : await api.template(target, name);
      go(`/projects/${b.id}`);
    });
  };

  const picked = crust?.examples.find((e) => e.id === example);
  return (
    <section>
      <h1>New project</h1>
      <form onSubmit={create}>
        <fieldset className="choices">
          <legend>Start from</legend>
          {SOURCES.map(([key, title, text]) => (
            <label key={key} className={`card choice${source === key ? " on" : ""}`}>
              <span><input type="radio" name="source" checked={source === key} onChange={() => setSource(key)} /> <b>{title}</b></span>
              <span className="muted small">{text}</span>
            </label>
          ))}
        </fieldset>
        <div className="form">
          {source === "vault" && (
            <>
              <label>Crate name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="risk_vault" pattern="[a-z_][a-z0-9_]*" title="Small letters, numbers and underscores" /></label>
              <div className="trio">
                {([["trade", "Most per trade"], ["daily", "Most per day"], ["loss", "Daily loss limit"]] as const).map(([k, label]) => (
                  <label key={k}>{label} (SOL)
                    <input type="number" min="0.000000001" max="1000000" step="any" required value={caps[k]} onChange={(e) => setCaps({ ...caps, [k]: e.target.value })} />
                  </label>
                ))}
              </div>
              <label>Your own rules, one per line (optional)
                <textarea rows={3} value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="The agent can never change the owner." />
                <span className="muted small">These have no theorem yet, so they stay unresolved until you write one.</span>
              </label>
            </>
          )}
          {source === "upload" && (
            <>
              <label>Project name<input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Taken from the folder" /></label>
              <label>Folder<input type="file" multiple ref={(el) => el?.setAttribute("webkitdirectory", "")} onChange={(e) => setFiles(Array.from(e.target.files ?? []))} /></label>
              <label>Or single files<input type="file" multiple onChange={(e) => setFiles(Array.from(e.target.files ?? []))} /></label>
              {files.length > 0 && <p className="small">{files.length} {files.length === 1 ? "file" : "files"} chosen.</p>}
            </>
          )}
          {source === "crust" && crust && picked && (
            <>
              <label>Program
                <select value={example} onChange={(e) => setExample(e.target.value)}>{crust.examples.map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}</select>
              </label>
              <div className="card">
                <p><b>{picked.about}</b></p>
                <p>It declares {picked.rules.length} rules. {picked.has_model ? "It comes with a Lean model and two rules about that model, ready to check." : "It has no Lean model yet, so there is nothing for Anton to prove until you add one."}</p>
                <p className="muted small">An unaudited example from {crust.repo} at <span className="mono">{crust.commit.slice(0, 7)}</span>, read with Crust {crust.compiler.version}.</p>
              </div>
            </>
          )}
          {source === "preset" && preset && (
            <div className="card">
              <p className="muted small mono">{preset.target.repo} at {preset.target.commit}, {preset.target.lines} lines, {preset.target.framework}</p>
              <p><b>{preset.assessment}</b></p>
              <ul>{preset.findings.map((f) => <li key={f}>{f}</li>)}</ul>
            </div>
          )}
          {source === "template" && (
            <>
              <label>Project name<input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></label>
              <label>Kind of program
                <select value={target} onChange={(e) => setTarget(e.target.value)}>
                  <option value="solana">Solana vault</option><option value="evm">ERC20 token</option>
                  <option value="rust">Rust library</option><option value="lean">Lean lemmas</option>
                </select>
              </label>
            </>
          )}
          <ErrorBox error={error} />
          <div className="row"><button className="primary" disabled={!!busy}>{busy ? "Creating…" : "Create project"}</button></div>
        </div>
      </form>
    </section>
  );
}
