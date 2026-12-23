"""Reading Lean source as text: open proofs, statements and theorem names. Nothing here runs Lean.

This is only used to decide what to send to the prover and how to label the answer. What counts as proved is decided
by the Lean kernel, in engine.py, never by these functions.
"""

from __future__ import annotations

import re

_DECL = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(theorem|lemma|example|def|instance)\b\s*([\w.'«»]*)", re.M)
_SORRY = re.compile(r"(?<![\w.'])(sorry|admit)(?![\w'])")
_SCOPED = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(?:theorem|lemma)\s+([\w.'«»]+)"
                     r"|^\s*(namespace|section|end)\b[ \t]*([\w.'«»]*)", re.M)
_IMPORT = re.compile(r"^\s*(?:public\s+|private\s+)?import\s+(?:all\s+)?([\w.«»]+)", re.M)
# Commands that run code while Lean checks a file, or that change what its text means.
_METAPROGRAM = re.compile(r"#eval|\b(?:run_cmd|run_tac|run_meta|by_elab|elab|elab_rules|macro|macro_rules|syntax|notation|"
                          r"infixl?|infixr|prefix|postfix|initialize|builtin_initialize|implemented_by|extern|unsafe|"
                          r"native_decide|ofReduceBool|skipKernelTC)\b|\bimport\s+Lean\b|\bopen\s+Lean\b")


def code_only(src: str) -> str:
    """The source with comments blanked. Block comments nest, as in Lean, and a comment marker inside a string
    is not a comment, so neither can hide a sorry. Strings stay: s!"{sorry}" is a real hole."""
    out, i, depth = [], 0, 0
    while i < len(src):
        two = src[i:i + 2]
        if two == "/-":
            depth, step = depth + 1, 2
        elif depth and two == "-/":
            depth, step = depth - 1, 2
        elif depth:
            step = 1
        elif two == "--":
            end = src.find("\n", i)
            step = (len(src) if end < 0 else end) - i
        elif src[i] == '"' and src[max(i - 1, 0):i + 2] != "'\"'":
            hashes = len(src[:i]) - len(src[:i].rstrip("#"))
            if src[:i - hashes].endswith("r"):  # raw string: r"..." or r#"..."#
                close = '"' + "#" * hashes
                end = src.find(close, i + 1)
                end = len(src) if end < 0 else end + len(close)
            else:
                end = i + 1
                while end < len(src) and src[end] != '"':
                    end += 2 if src[end] == "\\" else 1
                end += 1
            out.append(src[i:end])
            i = max(end, i + 1)
            continue
        else:
            out.append(src[i])
            i += 1
            continue
        out.append("".join("\n" if c == "\n" else " " for c in src[i:i + step]))
        i += step
    return "".join(out)


def statements(src: str) -> list[str]:
    """Every theorem and lemma up to its proof, spacing normalised."""
    code = code_only(src)
    decls = list(_DECL.finditer(code))
    out = []
    for i, m in enumerate(decls):
        if m.group(1) in {"theorem", "lemma"}:
            end = decls[i + 1].start() if i + 1 < len(decls) else len(code)
            out.append(" ".join(code[m.start():end].split(":=", 1)[0].split()))
    return out


def holes(src: str) -> list[str]:
    """Names of declarations whose body contains sorry/admit. Unnamed ones are 'example@N'."""
    code = code_only(src)
    decls = list(_DECL.finditer(code))
    out: list[str] = []
    for i, m in enumerate(decls):
        end = decls[i + 1].start() if i + 1 < len(decls) else len(code)
        if _SORRY.search(code[m.start():end]):
            out.append(m.group(2) or f"{m.group(1)}@{code.count(chr(10), 0, m.start()) + 1}")
    if not out and _SORRY.search(code):
        out.append("<file>")
    return out


def theorem_names(src: str) -> list[str]:
    """Full names of the theorems and lemmas, with their namespaces."""
    names: list[str] = []
    scopes: list[tuple[str, str]] = []
    for m in _SCOPED.finditer(code_only(src)):
        if m.group(1):
            full = ".".join([n for kind, n in scopes if kind == "namespace" and n] + [m.group(1)])
            if full not in names:
                names.append(full)
        elif m.group(2) == "end":
            if scopes:
                scopes.pop()
        else:
            scopes.append((m.group(2), m.group(3)))
    return names


def imports(src: str) -> list[str]:
    return _IMPORT.findall(code_only(src))


def project_for(src: str) -> str:
    """Which of the prover's Lean projects the file needs."""
    builtin = {"Init", "Std", "Lean"}
    return "mathlib" if any(m.split(".")[0] not in builtin for m in imports(src)) else "core"


def cautions(src: str) -> list[str]:
    """Words that mean a person should read the file before trusting what its theorem names suggest."""
    return sorted({" ".join(w.split()) for w in _METAPROGRAM.findall(code_only(src))})
