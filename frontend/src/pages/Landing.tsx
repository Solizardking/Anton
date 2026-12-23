import { Link } from "react-router-dom";
import { Login } from "../auth";

const STEPS = [
  ["Bring your code", "Upload Solana, EVM, Rust, C, Verilog or Lean. A secret scan runs before anything can leave."],
  ["Agree on the rules", "Anton drafts the properties your code must keep. You edit them and approve them."],
  ["Prove what can be proved", "Our own Lean prover works on every open lemma. The Lean checker decides, not the model."],
  ["Read an honest report", "Proved, refuted and unresolved are kept apart. Out of budget is never a pass."],
];

export default function Landing({ ready }: { ready: boolean }) {
  return (
    <>
      <section className="hero">
        <div>
          <p className="eyebrow">Formal verification agent</p>
          <h1>Prove your code keeps its <span>promises</span></h1>
          <p className="lead">
            Anton turns the rules your program must follow into theorems, tries to prove them, and tells you
            plainly which ones it could not.
          </p>
          <p><Link to="/paper">Read the paper</Link></p>
        </div>
        <Login ready={ready} />
      </section>
      <section>
        <h2>How it works</h2>
        <ol className="how">
          {STEPS.map(([title, text]) => <li key={title}><h3>{title}</h3><p>{text}</p></li>)}
        </ol>
      </section>
      <section className="limits">
        <h2>What a proof does not tell you</h2>
        <p>
          A proof covers the property as written, in the model it was written for. It does not cover code outside
          that model, a wrong rule, or a deployed program that differs from the source. It is not an audit.
        </p>
      </section>
    </>
  );
}
