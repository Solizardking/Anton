import Markdown, { Inline } from "../components/Markdown";
import paperSource from "../assets/CLAWD_PAPER.md?raw";

// The Paper page: the project's own manifesto + paper, reproduced exactly as
// the dev provided them. This is project literature — it carries no
// verification claim of any kind. The only formally verified item in this app
// is the Son of Anton accounting-machine model, stated with its claim ceiling
// in the verify flow; nothing on this page is part of that result.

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
      { ul: ["**Base Layer**: Solana (Proof of History = Time is absolute).",
              "**Consensus**: Trident (PoH + PoS + PoW for fair distribution).",
              "**Supply**: 21 Billion. Mathematical certainty."] },
      { p: "It is not \"crypto.\" It is **digital thermodynamics**." },
    ],
  },
  {
    title: "Son of Anton",
    blocks: [
      { p: "**The Agent Architecture.**" },
      { ul: ["**Input**: Market data, on-chain signals, meme velocity.",
              "**Processing**: Recursive neural networks (Anton's legacy).",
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
        This page is the project's own paper and manifesto, reproduced as provided. It is a statement of
        the project's intent — not a verification result, and nothing on it has been proved by this app.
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
        Source of record: <code>docs/CLAWD_PAPER.md</code> in this repository, reproduced verbatim below.
      </p>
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
