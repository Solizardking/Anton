import type { CrustProgram } from "../api";

/** The rules a Crust program declares. No status on purpose: Anton did not check the program. */
export function CrustRules({ program: { path, declared } }: { program: CrustProgram }) {
  if (!declared) {
    return <div className="banner info"><code>{path}</code> is not one of the Crust examples that Anton knows, so its declared rules are not shown. Use Crust to read and prove them.</div>;
  }
  return (
    <div className="card">
      <h2 className="flush">What the Crust program declares</h2>
      <p className="muted">These are in <code>{path}</code>, and they are about the program. Anton has not checked them. Crust's own result is under Evidence, and the rules in step 1 are about the Lean model.</p>
      <table>
        <thead><tr><th>Where</th><th>Rule</th></tr></thead>
        <tbody>{declared.rules.map((r) => <tr key={r.line}><td><code>{r.where}</code></td><td><code>{r.kind} {r.text}</code></td></tr>)}</tbody>
      </table>
      <p className="muted small">
        Read with Crust {declared.compiler.version}, compiler <span className="mono" title={declared.compiler.sha256}>{declared.compiler.sha256.slice(0, 12)}</span>,
        from {declared.repo} at <span className="mono" title={declared.commit}>{declared.commit.slice(0, 7)}</span>.
      </p>
    </div>
  );
}
