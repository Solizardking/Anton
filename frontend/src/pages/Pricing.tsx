import { useEffect, useState } from "react";
import { api, type PricingEstimate, type PricingInfo } from "../api";
import { ErrorBox, EstimateTable } from "../components";

export default function Pricing() {
  const [info, setInfo] = useState<PricingInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [target, setTarget] = useState("evm");
  const [count, setCount] = useState(10);
  const [size, setSize] = useState("small");
  const [closed, setClosed] = useState(0);
  const [est, setEst] = useState<PricingEstimate | null>(null);
  const [savings, setSavings] = useState<{ acus_avoided: { acu_low: number; acu_high: number }; net_proof_search_acu: { acu_low: number; acu_high: number }; metered_total_cap_acu: number; rule: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.pricing().then(setInfo).catch((e) => setErr(e.message)); }, []);

  const runEstimate = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.pricingEstimate({ target_chain: target, property_count: count, project_size: size, prover_closed: closed });
      setEst(r.estimate); setSavings(r.prover_first_savings ?? null);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  useEffect(() => { runEstimate(); /* initial estimate */ }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section>
      <h2>Pricing — ACU metering</h2>
      <ErrorBox error={err} />
      {!info ? <p className="muted">Loading…</p> : (
        <>
          <p>
            Work is metered in <b>ACUs</b> across three stages — spec drafting, proof search, and report
            generation. <b>1 ACU = ${info.acu_usd.toFixed(2)} USD</b>, flat. Anchors: developing specs for a small
            project runs <b>{info.anchors.spec_drafting_small_project_acu[0]}–{info.anchors.spec_drafting_small_project_acu[1]} ACUs
            (${info.anchors.spec_drafting_small_project_acu[0] * info.acu_usd}–${info.anchors.spec_drafting_small_project_acu[1] * info.acu_usd})</b>;
            proving 10 safety properties on a sample ERC20 runs{" "}
            <b>{info.anchors.erc20_10_properties_proof_search_acu[0]}–{info.anchors.erc20_10_properties_proof_search_acu[1]} ACUs
            (${info.anchors.erc20_10_properties_proof_search_acu[0] * info.acu_usd}–${info.anchors.erc20_10_properties_proof_search_acu[1] * info.acu_usd})</b>.
            Medium/large figures are extrapolations of these anchors and are labelled estimates, not measured prices.
          </p>
          <h3>Targets</h3>
          <table>
            <thead><tr><th>Target</th><th>Template</th><th>Properties</th></tr></thead>
            <tbody>
              {Object.entries(info.templates).map(([t, tpl]) => (
                <tr key={t}><td>{t}</td><td>{tpl.name}</td><td className="small">{tpl.properties.join(", ")}</td></tr>
              ))}
            </tbody>
          </table>
          <h3>Estimator</h3>
          <div className="form">
            <label>Target
              <select value={target} onChange={(e) => setTarget(e.target.value)}>
                {info.targets.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </label>
            <label>Properties <input type="number" min={0} value={count} onChange={(e) => setCount(Number(e.target.value))} /></label>
            <label>Project size
              <select value={size} onChange={(e) => setSize(e.target.value)}>
                <option value="small">small</option><option value="medium">medium</option><option value="large">large</option>
              </select>
            </label>
            <label>Properties our own prover already closed (prover-first savings)
              <input type="number" min={0} value={closed} onChange={(e) => setClosed(Number(e.target.value))} /></label>
            <button disabled={busy} onClick={runEstimate}>{busy ? "Estimating…" : "Estimate"}</button>
          </div>
          {est && <EstimateTable est={est} />}
          {savings && closed > 0 && (
            <div className="banner ok">
              Prover-first savings: our prover closed {closed} — {savings.acus_avoided.acu_low}–{savings.acus_avoided.acu_high} ACUs
              avoided at the external proof-search rate; net proof search {savings.net_proof_search_acu.acu_low}–{savings.net_proof_search_acu.acu_high} ACU.
              Metered total is capped at {savings.metered_total_cap_acu} ACU (the pre-approved estimate cap).
            </div>
          )}
          <p className="small muted">{info.rule}.</p>
          <h3>Settlement — SVM (Solana)</h3>
          <p>
            Charges settle on <b>Solana (SVM)</b> via <b>{info.settlement.rail}</b> in{" "}
            <b>{info.settlement.currency}</b>. The ACU is a <i>metering unit only</i> — it is not a token,
            has no mint, and is never issued on-chain. In this build settlement is metering and records
            only: no wallet signs anything and no funds move. Because our own prover runs first and only
            the remainder is ever escalated, the realised total lands at or under the estimate you approved.
          </p>
        </>
      )}
    </section>
  );
}
