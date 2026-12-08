import { useEffect, useState } from "react";
import { Link, Route, Routes } from "react-router-dom";
import { useInitStatus, useUser } from "@dynamic-labs-sdk/react-hooks";
import { api, type Health } from "./api";
import { Login, SessionBar } from "./auth";
import Dashboard from "./pages/Dashboard";
import ProjectPage from "./pages/ProjectPage";
import NewRun from "./pages/NewRun";
import Pricing from "./pages/Pricing";
import Paper from "./pages/Paper";

export default function App() {
  const { data: initStatus } = useInitStatus();
  const { data: user } = useUser();
  const [health, setHealth] = useState<Health | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.health().then(setHealth).catch((e) => setErr(String(e.message ?? e))); }, []);

  if (initStatus !== "finished") {
    return <div className="app"><p className="muted">Loading…</p></div>;
  }
  if (!user) {
    return (
      <div className="app">
        <header>
          <span className="brand">Son of Anton</span>
          {health && (
            <span className={`mode mode-${health.mode}`}>
              {health.mode === "mock" ? "MOCK MODE — no Aristotle calls" : "LIVE — real Aristotle"}
            </span>
          )}
        </header>
        {err && <div className="banner err">Backend unreachable: {err}</div>}
        <main><Login /></main>
      </div>
    );
  }

  return (
    <div className="app">
      <header>
        <Link to="/" className="brand">Son of Anton</Link>
        <nav><Link to="/">Dashboard</Link><Link to="/new">New run</Link><Link to="/pricing">Pricing</Link><Link to="/paper">The Paper</Link></nav>
        {health && (
          <span className={`mode mode-${health.mode}`}>
            {health.mode === "mock" ? "MOCK MODE — no Aristotle calls" : "LIVE — real Aristotle"}
          </span>
        )}
        <SessionBar />
      </header>
      {err && <div className="banner err">Backend unreachable: {err}</div>}
      {health?.halted && <div className="banner err">Aristotle returned 402. Billed actions are halted until the server restarts. No purchase was attempted.</div>}
      <main>
        <Routes>
          <Route path="/" element={<Dashboard health={health} />} />
          <Route path="/projects/:id" element={<ProjectPage health={health} />} />
          <Route path="/new" element={<NewRun health={health} />} />
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/paper" element={<Paper />} />
        </Routes>
      </main>
      <footer className="muted small">
        Our own prover runs first; only PROVED is a pass, on any lane. Aristotle-lane verdicts are shown exactly as returned; OUT_OF_BUDGET and COMPLETE_WITH_ERRORS runs have no verdict.
        Part of the Clawd Compute family ($CLAWD). Nothing here is financial advice or a promise of returns.
      </footer>
    </div>
  );
}
