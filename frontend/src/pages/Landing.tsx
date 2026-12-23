import { Link } from "react-router-dom";
import { Login } from "../auth";
import { Anton } from "../components/Anton";

const STEPS = [
  ["Bring your code", "Rust, Solidity, C, Verilog or Lean. A scan for secrets runs before anything is sent on."],
  ["Agree on the rules", "Write down what must always hold. Anton can start the list and draft the Lean. You approve both."],
  ["Prove what can be proved", "Our own prover works on every open theorem. The Lean kernel decides, not the model."],
  ["Read an honest report", "Each rule is proved or unresolved, with the reason. A run that failed has no verdict."],
];

export default function Landing({ ready }: { ready: boolean }) {
  return (
    <>
      <section className="hero">
        <div>
          <h1>Prove your code keeps its promises</h1>
          <p className="lead">
            Anton turns the rules your program must follow into theorems, tries to prove them, and tells you
            plainly which ones he could not.
          </p>
          <Login ready={ready} />
          <p>New here? <Link to="/paper">Read the paper</Link>.</p>
        </div>
        <Anton mood="proved" label="Anton: a tall black server rack with two green eyes and a white shark tail" />
      </section>
      <section className="steps">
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
