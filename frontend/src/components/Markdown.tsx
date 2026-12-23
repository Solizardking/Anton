import React from "react";

// Minimal, safe markdown renderer for the project's own documents (the Paper).
// It builds React elements only — no dangerouslySetInnerHTML, no raw HTML from
// the source is ever injected. Supports the subset the paper uses: headings,
// paragraphs (with hard breaks), bold/italic/inline code/links, nested ordered
// and unordered lists (incl. [x]/[ ] checkboxes), tables, fenced code blocks,
// blockquotes, and horizontal rules.

const INLINE_RE = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*|\[[^\]]+\]\([^)\s]+\))/g;

// The paper marks how real each part is. The icon repeats the word, so colour is never the only sign.
const LABELS: Record<string, string> = { LIVE: "●", TEST: "◐", MODEL: "∎", DESIGN: "○" };

// The same anchors GitHub makes, so links inside a document work in both places.
export const slug = (heading: string) => heading.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, "").trim().replace(/\s/g, "-");

export function contents(source: string): string[] {
  let code = false;
  return source.split(/\r?\n/).flatMap((line) => {
    if (line.trimStart().startsWith("```")) code = !code;
    return !code && line.startsWith("## ") ? [line.slice(3).trim()] : [];
  });
}

export function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const parts = text.split(INLINE_RE);
  return parts.map((part, i) => {
    const key = `${keyPrefix}-${i}`;
    if (!part) return null;
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return <code key={key}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      const label = part.slice(2, -2).replace(/\.$/, "");
      if (label in LABELS) return <span key={key} className={`label label-${label.toLowerCase()}`}>{LABELS[label]} {label}</span>;
      return <strong key={key}>{renderInline(part.slice(2, -2), key)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length >= 2) {
      return <em key={key}>{renderInline(part.slice(1, -1), key)}</em>;
    }
    const link = part.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/);
    if (link) {
      const here = link[2].startsWith("#");
      return (
        <a key={key} href={link[2]} target={here ? undefined : "_blank"} rel={here ? undefined : "noreferrer"}>
          {renderInline(link[1], key)}
        </a>
      );
    }
    return <React.Fragment key={key}>{part}</React.Fragment>;
  });
}

export function Inline({ text }: { text: string }) {
  return <>{renderInline(text, "il")}</>;
}

type ListItem = { ordered: boolean; text: string; children: ListItem[] };

const LIST_RE = /^(\s*)([-*]|\d+\.)\s+(.*)$/;

function buildListTree(flat: { indent: number; ordered: boolean; text: string }[]): ListItem[] {
  const root: ListItem[] = [];
  const stack: { indent: number; items: ListItem[] }[] = [{ indent: -1, items: root }];
  for (const f of flat) {
    const item: ListItem = { ordered: f.ordered, text: f.text, children: [] };
    while (stack.length > 1 && f.indent <= stack[stack.length - 1].indent) stack.pop();
    stack[stack.length - 1].items.push(item);
    stack.push({ indent: f.indent, items: item.children });
  }
  return root;
}

function renderList(items: ListItem[], keyPrefix: string): React.ReactNode {
  if (items.length === 0) return null;
  const Tag = items[0].ordered ? "ol" : "ul";
  return (
    <Tag key={keyPrefix}>
      {items.map((item, i) => {
        let text = item.text;
        let box: string | null = null;
        if (text.startsWith("[x] ")) { box = "☑ "; text = text.slice(4); }
        else if (text.startsWith("[ ] ")) { box = "☐ "; text = text.slice(4); }
        return (
          <li key={`${keyPrefix}-${i}`}>
            {box}
            {renderInline(text, `${keyPrefix}-${i}`)}
            {item.children.length > 0 && renderList(item.children, `${keyPrefix}-${i}-sub`)}
          </li>
        );
      })}
    </Tag>
  );
}

function isTableSeparator(line: string): boolean {
  return /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.includes("-");
}

function splitRow(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

export default function Markdown({ source }: { source: string }) {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let i = 0;
  let k = 0;
  const key = () => `md-${k++}`;

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === "") { i++; continue; }

    // fenced code block
    if (line.trimStart().startsWith("```")) {
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith("```")) { buf.push(lines[i]); i++; }
      i++; // closing fence
      blocks.push(<pre key={key()}>{buf.join("\n")}</pre>);
      continue;
    }

    // heading
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      const level = h[1].length;
      const text = renderInline(h[2], key());
      if (level === 1) blocks.push(<h1 key={key()}>{text}</h1>);
      else if (level === 2) blocks.push(<h2 key={key()} id={slug(h[2])}>{text}</h2>);
      else if (level === 3) blocks.push(<h3 key={key()} id={slug(h[2])}>{text}</h3>);
      else blocks.push(<h4 key={key()}>{text}</h4>);
      i++;
      continue;
    }

    // horizontal rule
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { blocks.push(<hr key={key()} />); i++; continue; }

    // blockquote
    if (line.trimStart().startsWith(">")) {
      const buf: string[] = [];
      while (i < lines.length && lines[i].trimStart().startsWith(">")) {
        buf.push(lines[i].trimStart().replace(/^>\s?/, ""));
        i++;
      }
      blocks.push(
        <blockquote key={key()}>
          <p>{renderInline(buf.join(" "), key())}</p>
        </blockquote>,
      );
      continue;
    }

    // table
    if (line.trim().startsWith("|") && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const head = splitRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(splitRow(lines[i])); i++; }
      blocks.push(
        <table key={key()}>
          <thead>
            <tr>{head.map((c, j) => <th key={j}>{renderInline(c, `${key()}-h${j}`)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={r}>{row.map((c, j) => <td key={j}>{renderInline(c, `${key()}-r${r}c${j}`)}</td>)}</tr>
            ))}
          </tbody>
        </table>,
      );
      continue;
    }

    // list
    if (LIST_RE.test(line)) {
      const flat: { indent: number; ordered: boolean; text: string }[] = [];
      while (i < lines.length) {
        const m = lines[i].match(LIST_RE);
        if (!m) break;
        flat.push({ indent: m[1].length, ordered: /\d/.test(m[2][0]), text: m[3] });
        i++;
      }
      blocks.push(<React.Fragment key={key()}>{renderList(buildListTree(flat), key())}</React.Fragment>);
      continue;
    }

    // paragraph: collect until a blank line or another block starts
    const buf: string[] = [line];
    i++;
    while (i < lines.length) {
      const next = lines[i];
      if (next.trim() === "") break;
      if (next.trimStart().startsWith("```") || /^#{1,6}\s/.test(next) || LIST_RE.test(next) ||
          next.trimStart().startsWith(">") || next.trimStart().startsWith("|") ||
          /^\s*(-{3,}|\*{3,})\s*$/.test(next)) break;
      buf.push(next);
      i++;
    }
    // Join soft-wrapped lines with a space; a line ending in 2+ spaces is a hard break.
    const segments: string[] = [];
    let current = "";
    for (const raw of buf) {
      const hard = / {2,}$/.test(raw);
      current += (current ? " " : "") + raw.trim();
      if (hard) { segments.push(current); current = ""; }
    }
    if (current) segments.push(current);
    blocks.push(
      <p key={key()}>
        {segments.map((seg, s) => (
          <React.Fragment key={s}>
            {s > 0 && <br />}
            {renderInline(seg, `${key()}-s${s}`)}
          </React.Fragment>
        ))}
      </p>,
    );
  }

  return <div className="paper-body">{blocks}</div>;
}
