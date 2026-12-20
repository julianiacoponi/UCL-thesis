#!/usr/bin/env python3
"""Sentence-level diff of two `pdftotext` dumps, as Markdown for a PR comment.

A line diff of raw pdftotext output is useless for a thesis: one added word
re-wraps the rest of the paragraph and every later page break moves. So each
PDF is first reduced to a stream of sentences -- page headers and page numbers
dropped, lines re-joined, end-of-line hyphenation undone -- and the two streams
are diffed with difflib. Every hunk is labelled with the PDF page it falls on
in the new document (old page for pure deletions), so it can be found in the
PDF or in the latexdiff output.

Pure standard library. Usage for local testing:
    python3 text_diff.py base.txt main.txt
"""
import collections
import difflib
import re
import sys

# A sentence ends at . ! or ? followed by whitespace and something that can
# start a sentence. Imperfect around "e.g. X" or "Fig. 3", which only means
# such a sentence is shown in two pieces.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"'“])")
# Footer page numbers: "iv", "41", or "41 of 202" (the thesis' fancyhdr footer).
PAGE_NUMBER = re.compile(r"(?:[ivxlcdm]+|\d+)(?: of \S+)?", re.IGNORECASE)
# An equation number on its own line, e.g. "(2.3.18)". These renumber whenever
# an equation is added above them, which is noise rather than a text change.
EQ_NUMBER = re.compile(r"\(\w+(?:\.\w+)*\)")
# The dotted leaders of a table of contents line, ". . . . ."
DOT_LEADER = re.compile(r"(?:\. ){4,}")
# Abbreviations after which a full stop does not end the sentence.
ABBREV = re.compile(r"(?:^|[\s(])(?:Eqs?|Figs?|Refs?|Secs?|Chs?|Tabs?|Apps?|No|Nos|Vol|"
                    r"e\.g|i\.e|cf|vs|al|approx|resp|Dr|Prof)\.$")


def _page_lines(text):
    """List of pages, each a list of stripped non-empty lines."""
    return [[l.strip() for l in page.splitlines() if l.strip()] for page in text.split("\f")]


def _furniture(pages):
    """Lines that are page furniture (running heads/feet) rather than prose.

    A running head is the first or last line of a page and repeats on several
    pages -- the chapter or section title of fancyhdr. Counting first/last
    lines over the whole document finds them without knowing the layout.
    """
    edge = collections.Counter()
    for lines in pages:
        for l in set(lines[:2] + lines[-2:]):
            edge[l] += 1
    return {l for l, n in edge.items() if n >= 2 and len(l) < 120}


def sentences(text):
    """[(page, sentence)] for a pdftotext dump (pages separated by form feeds)."""
    pages = _page_lines(text)
    furniture = _furniture(pages)
    out = []
    for pno, lines in enumerate(pages, 1):
        # Contents / list of figures / list of tables pages only echo headings
        # and captions with page numbers, which shift on every edit: skip them.
        if sum(1 for l in lines if DOT_LEADER.search(l)) >= 5:
            continue
        # Drop page numbers and running heads at the top and bottom of the page.
        while lines and (PAGE_NUMBER.fullmatch(lines[0]) or lines[0] in furniture):
            lines = lines[1:]
        while lines and (PAGE_NUMBER.fullmatch(lines[-1]) or lines[-1] in furniture):
            lines = lines[:-1]
        lines = [l for l in lines if not EQ_NUMBER.fullmatch(l)]
        body = "\n".join(lines)
        body = re.sub(r"(\w)-\n(?=[a-z])", r"\1", body)  # undo end-of-line hyphenation
        body = re.sub(r"\s+", " ", body).strip()
        out += [(pno, s) for s in SENTENCE_END.split(body) if s]
    # A sentence cut by a page break becomes two pieces whose split point moves
    # whenever the page break moves; merge any piece that does not end a
    # sentence with the one that follows it. Likewise re-join a split made
    # after an abbreviation such as "Eq." or "Fig." (LaTeX's ~ ties them to
    # the following number, so they never really end a sentence).
    merged = []
    for pno, s in out:
        if merged and (not re.search(r"[.!?:;)\]\"'”]$", merged[-1][1]) or ABBREV.search(merged[-1][1])):
            merged[-1] = (merged[-1][0], merged[-1][1] + " " + s)
        else:
            merged.append((pno, s))
    return merged


def diff(old_text, new_text):
    """List of hunks: (page label, [(sign, sentence)])."""
    old, new = sentences(old_text), sentences(new_text)
    sm = difflib.SequenceMatcher(None, [s for _, s in old], [s for _, s in new], autojunk=False)
    ops = [op for op in sm.get_opcodes() if op[0] != "equal"]
    # A sentence that is removed in one place and added unchanged in another
    # has only moved -- typically a footnote or float caption that followed its
    # page break. Cancel such pairs so that only real edits are left.
    removed = collections.Counter(s for _, i1, i2, _, _ in ops for _, s in old[i1:i2])
    added = collections.Counter(s for _, _, _, j1, j2 in ops for _, s in new[j1:j2])
    moved = removed & added
    drop_old, drop_new = moved.copy(), moved.copy()

    hunks = []
    for _, i1, i2, j1, j2 in ops:
        lines, pages = [], set()
        for _, s in old[i1:i2]:
            if drop_old[s]:
                drop_old[s] -= 1
            else:
                lines.append(("-", s))
        for p, s in new[j1:j2]:
            if drop_new[s]:
                drop_new[s] -= 1
            else:
                lines.append(("+", s))
                pages.add(p)
        if not lines:
            continue
        if pages:
            pages = sorted(pages)
            label = f"p. {pages[0]}" + (f"–{pages[-1]}" if pages[-1] != pages[0] else "")
        else:
            label = f"removed (was p. {old[i1][0]})"
        hunks.append((label, lines))
    return hunks


def markdown(old_text, new_text, max_chars=30000):
    """A collapsible Markdown section, or a one-liner when nothing changed."""
    hunks = diff(old_text, new_text)
    if not hunks:
        return "**Text diff vs base:** no change to the PDF text."
    removed = sum(1 for _, ls in hunks for sign, _ in ls if sign == "-")
    added = sum(1 for _, ls in hunks for sign, _ in ls if sign == "+")
    body, truncated = [], 0
    used = 0
    for n, (label, lines) in enumerate(hunks):
        block = [f"@@ {label} @@"] + [f"{sign} {s}" for sign, s in lines] + [""]
        size = sum(len(l) + 1 for l in block)
        if used + size > max_chars:
            truncated = len(hunks) - n
            break
        body += block
        used += size
    note = f"\n... {truncated} more hunks not shown; see the diff PDF." if truncated else ""
    # A code fence inside the text would end the block early.
    text = "\n".join(body).replace("```", "'''")
    return "\n".join([
        f"<details><summary>Text diff vs base: {len(hunks)} hunks, "
        f"{removed} sentences removed, {added} added (click to expand)</summary>",
        "",
        "```diff",
        text.rstrip() + note,
        "```",
        "",
        "</details>",
    ])


if __name__ == "__main__":
    a, b = (open(p, encoding="utf-8", errors="replace").read() for p in sys.argv[1:3])
    print(markdown(a, b))
