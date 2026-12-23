import { useEffect, useState } from "react";
import { api, type Estimate, type PricingInfo } from "../api";
import { ErrorBox, EstimateTable } from "../components";

export default function Pricing() {
  const [info, setInfo] = useState<PricingInfo | null>(null);
  const [est, setEst] = useState<Estimate | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ target: "evm", property_count: 10, project_size: "small", already_proved: 0 });
  useEffect(() => { api.pricing().then(setInfo).catch((e) => setError(e.message)); }, []);
  useEffect(() => {
    let on = true;
    const timer = window.setTimeout(() => api.estimate(form).then((e) => { if (on) { setEst(e); setError(null); } }).catch((e) => { if (on) setError(e.message); }), 200);
    return () => { on = false; window.clearTimeout(timer); };
  }, [form]);
  const count = (key: "property_count" | "already_proved") => (
    <input type="number" min={0} max={10000} value={form[key]} onChange={(e) => setForm({ ...form, [key]: Number(e.target.value) })} />
  );

  return (
    <section>
      <h1>What it will <span>cost</span></h1>
      <div className="banner info"><b>Anton does not charge anyone yet.</b> These are estimates for when it does.</div>
      <p className="lead">Work is counted in Anton Compute Units (ACU). One ACU is ${info?.acu_usd.toFixed(2) ?? "0.20"}. It is a unit of measure, not a token.</p>
      <ErrorBox error={error} />
      <div className="split">
        <div className="form">
          <label>Kind of program
            <select value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })}>
              <option value="evm">EVM</option><option value="solana">Solana</option><option value="rust">Rust</option><option value="lean">Lean</option>
            </select>
          </label>
          <label>Size
            <select value={form.project_size} onChange={(e) => setForm({ ...form, project_size: e.target.value })}>
              <option value="small">Small</option><option value="medium">Medium</option><option value="large">Large</option>
            </select>
          </label>
          <label>Rules to prove{count("property_count")}</label>
          <label>Already proved{count("already_proved")}</label>
        </div>
        <div>{est && <EstimateTable est={est} />}</div>
      </div>
      <p className="muted">The figures come from two reference points: writing the rules for a small project takes 25 to 50 ACU, and proving 10 rules on a
        sample ERC20 takes 500 to 1,000. Everything else is scaled from those, not measured.
        {info && ` The plan is to take payment in ${info.settlement.currency} through ${info.settlement.rail}.`}</p>
    </section>
  );
}
