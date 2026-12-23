import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useInitStatus, useUser } from "@dynamic-labs-sdk/react-hooks";
import { SessionBar } from "./auth";
import { Logo } from "./components/Anton";
import Dashboard from "./pages/Dashboard";
import Landing from "./pages/Landing";
import NewProject from "./pages/NewProject";
import Paper from "./pages/Paper";
import Pricing from "./pages/Pricing";
import ProjectPage from "./pages/ProjectPage";
import Research from "./pages/Research";
import RunPage from "./pages/RunPage";

const LINKS = [
  ["Crust", "https://crust.trade"], ["Studio", "https://studio.crust.trade"], ["Launchpad", "https://launch.crust.trade"],
  ["Percolator", "https://percolator.crust.trade"], ["Benchmarks", "https://benchmarks.crust.trade"], ["GitHub", "https://github.com/Solizardking/Crust"],
  ["X", "https://x.com/crustlanguage"], ["Discord", "https://discord.gg/GHHR4vXNk"],
] as const;

export default function App() {
  const { pathname } = useLocation();
  const { data: initStatus } = useInitStatus();
  const { data: user } = useUser();
  const signedIn = initStatus === "finished" && !!user;
  const front = !["/paper", "/research"].includes(pathname) && !signedIn;
  return (
    <div className={front ? "app front" : "app"}>
      <header>
        <Link to="/" className="brand" aria-label="Anton, home"><Logo /></Link>
        <nav aria-label="Main">
          {signedIn && <><NavLink to="/" end>Projects</NavLink><NavLink to="/new">New project</NavLink><NavLink to="/pricing">Pricing</NavLink></>}
          <NavLink to="/research">Research</NavLink><NavLink to="/paper">Paper</NavLink>
        </nav>
        {signedIn && <SessionBar />}
      </header>
      <main>
        <Routes>
          <Route path="/paper" element={<Paper />} />
          <Route path="/research" element={<Research />} />
          {signedIn ? (
            <>
              <Route path="/" element={<Dashboard />} />
              <Route path="/new" element={<NewProject />} />
              <Route path="/projects/:id" element={<ProjectPage />} />
              <Route path="/runs/:id" element={<RunPage />} />
              <Route path="/pricing" element={<Pricing />} />
              <Route path="*" element={<p>Page not found. <Link to="/">Go to your projects</Link></p>} />
            </>
          ) : (
            <Route path="*" element={<Landing ready={initStatus === "finished"} />} />
          )}
        </Routes>
      </main>
      <footer className="muted small">
        <nav className="links" aria-label="Crust">
          {LINKS.map(([name, url]) => <a key={url} href={url} target="_blank" rel="noreferrer">{name}</a>)}
        </nav>
        Only PROVED is a pass. A proof covers the Lean text it was written for, and it is not an audit.
        Part of the Clawd Compute family ($CLAWD). Nothing here is financial advice or a promise of returns.
      </footer>
    </div>
  );
}
