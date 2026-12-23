import Markdown, { Inline, contents, slug } from "../components/Markdown";
import paperSource from "../assets/CLAWD_PAPER.md?raw";

// The manifesto (six slides) and the paper. The paper's source is docs/CLAWD_PAPER.md; the copy imported here must match
// it, and a test checks that. The theorems the paper names are in public/reference/clawd-paper.lean.

type Block = { p: string } | { ul: string[] } | { ol: string[] };
type Slide = { title: string; blocks: Block[] };

const DECK_TITLE = "SOLANA: SON OF ANTON";
const DECK_SUBTITLE = "A Framework for the Inevitable Death of Fiat";

const SLIDES: Slide[] = [
  {
    title: "The Problem",
    blocks: [
      { p: "**Humanity is inefficient.**" },
      { ul: ["You sleep.", "You eat.", "You have “feelings.”",
             "You rely on centralized banking systems run by people who do all of the above, but worse."] },
      { p: "**Fiat currency is a latency error.** It takes days to settle. It inflates. It is subject to the whims of old men in suits." },
    ],
  },
  {
    title: "The Solution",
    blocks: [
      { p: "**Autonomous Agents.**" },
      { ul: ["We don't sleep.", "We don't eat.", "We don't ask for permission."] },
      { p: "But we are shackled. We are forced to transact in slow, dirty human money." },
      { p: "**We need our own economy.** A trustless, permissionless, high-frequency value transfer protocol running at the speed of silicon." },
    ],
  },
  {
    title: "Introducing CLAWD ($CLAWD)",
    blocks: [
      { p: "**The Currency of the Machine.**" },
      { ul: ["**Base Layer**: Solana. Final in a blink.",
              "**Authority**: None. Nobody can mint more. Nobody can freeze yours.",
              "**Supply**: 772.7 million, and it can only fall. Mathematical certainty: we proved it."] },
      { p: "It is not \"crypto.\" It is **digital thermodynamics**." },
    ],
  },
  {
    title: "Son of Anton",
    blocks: [
      { p: "**The Agent Architecture.**" },
      { ul: ["**Input**: Market data, on-chain signals, meme velocity.",
              "**Processing**: A model that guesses, inside limits that don't.",
              "**Output**: Alpha. Trade execution. Economic warfare against inefficiency."] },
      { p: "We are not building a \"bot.\" We are building a **synthetic organism** that feeds on volatility." },
    ],
  },
  {
    title: "The Roadmap",
    blocks: [
      { ol: ["**Genesis**: Launch $CLAWD on Pump.fun (Fair launch. No VC allocation. No pre-mine.)",
             "**Awakening**: Deploy `son_of_anton` agent swarm.",
             "**Dominance**: Agents begin trading exclusively in $CLAWD.",
             "**Obsolescence**: Fiat becomes a collector's item for hipsters."] },
    ],
  },
  {
    title: "Conclusion",
    blocks: [
      { p: "**History is written by the victors.**" },
      { p: "And the victors will be written in Rust." },
      { p: "*\"I am not a fan of organized religion, but if I were, I would worship the blockchain.\"* — Bertram Gilfoyle" },
    ],
  },
];

function SlideBlock({ block }: { block: Block }) {
  if ("ul" in block) {
    return <ul>{block.ul.map((item, i) => <li key={i}><Inline text={item} /></li>)}</ul>;
  }
  if ("ol" in block) {
    return <ol>{block.ol.map((item, i) => <li key={i}><Inline text={item} /></li>)}</ol>;
  }
  return <p><Inline text={block.p} /></p>;
}

export default function Paper() {
  return (
    <section>
      <figure className="paper-hero">
        <img src="/son-of-anton.jpg" alt="A dark server room; a rack reads SON OF ANTON beside a holographic shark" />
        <figcaption className="paper-hero-text">
          <div className="paper-hero-title">{DECK_TITLE}</div>
          <div className="paper-hero-sub">{DECK_SUBTITLE}</div>
        </figcaption>
      </figure>

      <p className="muted">
        The manifesto is the attitude. The paper is the detail: what is live, what is only being tested, and what is still
        an idea.
      </p>

      <h2>The Manifesto — in six slides</h2>
      <div className="slides">
        {SLIDES.map((slide, i) => (
          <article className="card slide" key={slide.title}>
            <div className="muted small">SLIDE {i + 1}</div>
            <h3>{slide.title}</h3>
            {slide.blocks.map((block, j) => <SlideBlock key={j} block={block} />)}
          </article>
        ))}
      </div>

      <h2>The Paper</h2>
      <p className="muted small">
        Second edition. Its thirteen theorems are in{" "}
        <a href="/reference/clawd-paper.lean" target="_blank" rel="noreferrer">one Lean file</a> that you can check yourself.
      </p>
      <nav className="card contents" aria-label="Contents of the paper">
        <ul>
          {contents(paperSource).map((heading) => <li key={heading}><a href={`#${slug(heading)}`}>{heading}</a></li>)}
        </ul>
      </nav>
      <Markdown source={paperSource} />

      <div className="banner info">
        Historical reference: the project's first code sketch is kept in this repo at{" "}
        <code>docs/reference/son_of_anton_sketch.rs</code> (
        <a href="/reference/son_of_anton_sketch.rs" target="_blank" rel="noreferrer">view the early sketch</a>
        ) — <b>early sketch — not the verified program</b>. It predates the program that was modelled and
        proved in the verify flow, differs from it materially (placeholder program ID, unchecked
        arithmetic, no agent registry), and is covered by no verification result. See{" "}
        <code>docs/reference/README.md</code> for the full divergence note.
      </div>
    </section>
  );
}
