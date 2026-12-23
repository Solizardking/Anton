import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes } from "react-router-dom";
import { useInitStatus, useUser } from "@dynamic-labs-sdk/react-hooks";
import { api, type Health } from "./api";
import { SessionBar } from "./auth";
import Dashboard from "./pages/Dashboard";
import ProjectPage from "./pages/ProjectPage";
import NewRun from "./pages/NewRun";
import Pricing from "./pages/Pricing";
import Landing from "./pages/Landing";
import Paper from "./pages/Paper";

export default function App() {
  const { data: initStatus } = useInitStatus();
  const { data: user } = useUser();
  const [health, setHealth] = useState<Health | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.health().then(setHealth).catch((e) => setErr(String(e.message ?? e))); }, []);

  const signedIn = initStatus === "finished" && !!user;
  const mode = health && (
    <span className={`mode mode-${health.mode}`} title={health.mode === "mock" ? "Results are sample data. Nothing is verified by the Aristotle lane." : undefined}>
      {health.mode === "mock" ? "Demo: simulated results" : "Live"}
    </span>
  );
  return (
    <div className="app">
      <header>
        <Link to="/" className="brand">Anton</Link>
        <nav aria-label="Main">
          {signedIn && <><NavLink to="/" end>Dashboard</NavLink><NavLink to="/new">New run</NavLink><NavLink to="/pricing">Pricing</NavLink></>}
          <NavLink to="/paper">Paper</NavLink>
        </nav>
        {mode}
        {signedIn && <SessionBar />}
      </header>
      {err && <div className="banner err">Backend unreachable: {err}</div>}
      {health?.halted && <div className="banner err">Aristotle returned 402. Billed actions are halted until the server restarts. No purchase was attempted.</div>}
      <main>
        <Routes>
          <Route path="/paper" element={<Paper />} />
          {signedIn ? (
            <>
              <Route path="/" element={<Dashboard health={health} />} />
              <Route path="/projects/:id" element={<ProjectPage health={health} />} />
              <Route path="/new" element={<NewRun health={health} />} />
              <Route path="/pricing" element={<Pricing />} />
              <Route path="*" element={<p>Page not found. <Link to="/">Go to the dashboard</Link></p>} />
            </>
          ) : (
            <Route path="*" element={<Landing ready={initStatus === "finished"} />} />
          )}
        </Routes>
      </main>
      <footer className="muted small">
        Only PROVED is a pass. A run that ran out of budget or ended with errors has no verdict.
        Part of the Clawd Compute family ($CLAWD). Nothing here is financial advice or a promise of returns.
      </footer>
    </div>
  );
}
