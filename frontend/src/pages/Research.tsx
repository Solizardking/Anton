import data from "../assets/research.json";
import { Badge } from "../components";

// Made by scripts/research.py. Programs and models are never added up: a proof about one does not vouch for the other.
type Program = (typeof data.programs)[number];
type LeanFile = (typeof data.lean_files)[number];

const FILES = new Map(data.lean_files.map((f) => [f.id, f]));
const DAY = new Date(`${data.checked_on}T12:00:00Z`).toLocaleDateString(undefined, { dateStyle: "long" });
const commit = data.crust.commit;
const sum = (files: LeanFile[], key: "theorems" | "proved") => files.reduce((n, f) => n + f[key], 0);
const modelsOf = (p: Program) => p.models.map((id) => FILES.get(id)!);
const whole = (p: Program) => !!p.compiled && p.compiled.proved === p.compiled.total;
const holdsBytes = (p: Program) => modelsOf(p).some((f) => f.bytes_of && f.bytes_of === p.compiled?.sha256 && f.proved === f.theorems);

/** What nobody has shown yet about one program. An empty list would still not be an audit. */
function gaps(p: Program): string[] {
  const c = p.compiled, models = modelsOf(p);
  return [
    !c ? "No proof about the compiled program" : !whole(p) && `${c.total - c.proved} of ${c.total} ${c.of} have no proof`,
    c && !c.repeated && "The result is copied from Crust and was not repeated for this page",
    !models.length ? "No Lean model" : models.some((f) => f.proved < f.theorems) && "Some of its Lean was not checked for this page",
    models.length > 0 && !holdsBytes(p) && "No link from the model to the program that this page could check",
    p.project === "Anton" && "Others cannot repeat it, because Anton's source is private",
  ].filter((x): x is string => !!x);
}

function Source({ project, path }: { project: string; path: string }) {
  return project === "Crust" ? <a className="mono small" href={`https://github.com/${data.crust.repo}/blob/${commit}/${path}`} target="_blank" rel="noreferrer">{path}</a>
    : <span className="mono small">{path}</span>;
}

function Compiled({ c }: { c: Program["compiled"] }) {
  if (!c) return <Badge status="NOT RUN" />;
  if (c.of === "specification") return <><Badge status={c.proved ? "PROVED" : "UNRESOLVED"} /> <span className="small">against its written specification</span></>;
  return <><Badge status={c.proved === c.total ? "PROVED" : "UNRESOLVED"} /> <span className="small">{c.proved} of {c.total} {c.of}</span></>;
}

function Files({ project }: { project: string }) {
  const files = data.lean_files.filter((f) => f.project === project);
  return (
    <details>
      <summary>{project}: {sum(files, "proved")} of {sum(files, "theorems")} theorems checked, in {files.length} files</summary>
      <table>
        <thead><tr><th>File</th><th>Checked</th><th>Why not</th></tr></thead>
        <tbody>{files.map((f) => (
          <tr key={f.id}><td><Source project={project} path={f.path} /></td><td>{f.proved} of {f.theorems}</td><td className="muted small">{f.reasons.join(". ")}</td></tr>
        ))}</tbody>
      </table>
    </details>
  );
}

export default function Research() {
  const programs = data.programs, files = data.lean_files;
  const bytes = programs.filter(whole), skipped = files.filter((f) => f.proved < f.theorems);
  const missing: [string, string][] = [
    ["An independent review", "None is recorded for any program here. Every proof was made and checked with tools from these two projects, Lean and Z3."],
    ["What is really deployed", `${programs.filter((p) => p.on_devnet).length} of these programs are on Solana's test network, according to Crust. This page did not compare the bytes there with the ones that were proved.`],
    ["A link from model to program", `${programs.filter((p) => p.models.length && !holdsBytes(p)).length} of the ${programs.filter((p) => p.models.length).length} programs with a Lean model have none that this page could check. For the rest, a Lean file holds the exact bytes of the program.`],
    ["Lean that was not checked here", `${sum(skipped, "theorems") - sum(skipped, "proved")} theorems in ${skipped.length} files. This page's checker takes one file at a time and refuses files that can change what Lean's text means. That is a limit of the checker, and no sign that a theorem is wrong.`],
    ["Anton's source", "It is private, so nobody outside can repeat its results yet."],
  ];
  return (
    <section>
      <h1>Research</h1>
      <p className="lead">What is proved in Crust and Anton, who can repeat it, and what is still missing.</p>
      <p className="muted small">Checked on {DAY} with Lean {data.lean} and Crust at <a href={`https://github.com/${data.crust.repo}/tree/${commit}`} target="_blank" rel="noreferrer">{commit.slice(0, 7)}</a>. It does not update by itself.</p>

      <div className="stats">
        <div className="card"><p className="n">{bytes.length} of {programs.length}</p><p>programs have every listed check proved about their <b>compiled bytes</b></p></div>
        <div className="card"><p className="n">{programs.filter((p) => p.models.length).length} of {programs.length}</p><p>programs have a <b>Lean model</b></p></div>
        <div className="card"><p className="n">{sum(files, "proved")} of {sum(files, "theorems")}</p><p>Lean <b>theorems</b> were checked again for this page</p></div>
      </div>
      <div className="banner info">These numbers are about different things, so there is no total. A proof about a model does not vouch for a program. None of this is an audit.</div>

      <h2>Program by program</h2>
      <table className="coverage">
        <thead><tr><th>Program</th><th>Compiled program</th><th>Lean model</th><th>Still missing</th></tr></thead>
        <tbody>{programs.map((p) => (
          <tr key={p.id}>
            <td><b>{p.title}</b>{p.on_devnet && <span className="muted small"> on devnet</span>}<br /><span className="muted small">{p.about}</span><br /><Source project={p.project} path={p.source} /></td>
            <td data-label="Compiled program"><Compiled c={p.compiled} /></td>
            <td data-label="Lean model">{modelsOf(p).map((f) => <div key={f.id}><span className="small">{f.proved} of {f.theorems} theorems checked here</span><br /><Source project={f.project} path={f.path} /></div>)}
              {!p.models.length && <span className="muted">None</span>}</td>
            <td className="small" data-label="Still missing">{gaps(p).length ? <ul>{gaps(p).map((g) => <li key={g}>{g}</li>)}</ul> : "Only what is missing for all of them, below"}</td>
          </tr>
        ))}</tbody>
      </table>

      <h2>Missing for all of them</h2>
      <dl className="missing">{missing.map(([what, why]) => <div key={what}><dt><b>{what}</b></dt><dd className="muted">{why}</dd></div>)}</dl>

      <h2>Every Lean file</h2>
      <p className="muted">Most of Crust's Lean files are about formulas or designs, and belong to no program above.</p>
      <Files project="Crust" />
      <Files project="Anton" />

      <h2>Repeat it yourself</h2>
      <p className="muted">Crust is public. You need Python, Z3 and Lean {data.lean}, and no key or wallet. Lean can run code in a file while it checks it, so use a container.</p>
      <pre>{`git clone https://github.com/${data.crust.repo} && cd Crust
git checkout ${commit}
python3 -m pip install z3-solver==5.5.0

# The six devnet programs
python3 -m verify.programs
# One example with its rules
./crust program examples/programs/escrow.crust --out-dir build
# One Lean file
lean native/DraftAmm.lean`}</pre>
    </section>
  );
}
