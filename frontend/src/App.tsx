import { useEffect, useState } from "react";
import { Link, Route, Routes } from "react-router-dom";
import { api, type Health } from "./api";
import Dashboard from "./pages/Dashboard";
import ProjectPage from "./pages/ProjectPage";
import NewRun from "./pages/NewRun";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.health().then(setHealth).catch((e) => setErr(String(e.message ?? e))); }, []);
  return (
    <div className="app">
      <header>
        <Link to="/" className="brand">Aristotle agent</Link>
        <nav><Link to="/">Dashboard</Link><Link to="/new">New run</Link></nav>
        {health && (
          <span className={`mode mode-${health.mode}`}>
            {health.mode === "mock" ? "MOCK MODE — no Aristotle calls" : "LIVE — real Aristotle"}
          </span>
        )}
      </header>
      {err && <div className="banner err">Backend unreachable: {err}</div>}
      {health?.halted && <div className="banner err">Aristotle returned 402. Billed actions are halted until the server restarts. No purchase was attempted.</div>}
      <main>
        <Routes>
          <Route path="/" element={<Dashboard health={health} />} />
          <Route path="/projects/:id" element={<ProjectPage health={health} />} />
          <Route path="/new" element={<NewRun health={health} />} />
        </Routes>
      </main>
      <footer className="muted small">
        Verdicts are shown exactly as Aristotle returns them. OUT_OF_BUDGET and COMPLETE_WITH_ERRORS runs have no verdict.
        Part of the Clawd Compute family ($CLAWD). Nothing here is financial advice or a promise of returns.
      </footer>
    </div>
  );
}
