#!/usr/bin/env python3
"""Summarise a LaTeX build into Markdown for a pull-request comment.

Reads main.log, main.blg and wordcount.txt from the working directory (any may
be missing) and prints Markdown on stdout. Pure standard library, so it runs on
a bare GitHub runner. The first line is a fixed HTML marker that the workflow
uses to find and update its own earlier comment instead of adding a new one.
"""
import datetime
import os
import pathlib
import re

MARKER = "<!-- latex-build-report -->"
HIST_START, HIST_END = "<!-- slide-history -->", "<!-- /slide-history -->"


def read(name):
    p = pathlib.Path(name)
    return p.read_text(errors="replace") if name and p.is_file() else ""


def bullet_list(items, limit=40):
    items = list(items)
    shown = "\n".join(f"- `{i}`" for i in items[:limit])
    extra = f"\n- ... and {len(items) - limit} more" if len(items) > limit else ""
    return shown + extra


log, blg, words = read("main.log"), read("main.blg"), read("wordcount.txt")
result = os.environ.get("RESULT", "unknown")
sha = os.environ.get("SHA", "")[:7]

cites = sorted(set(re.findall(r"Citation `([^']+)' on page \S+ undefined", log)))
refs = sorted(set(re.findall(r"Reference `([^']+)' on page \S+ undefined", log)))
multi = sorted(set(re.findall(r"Label `([^']+)' multiply defined", log)))
glyphs = sorted(set(re.findall(r"Missing character: There is no (.+?) in font ([^!]+)!", log)))
def overfull_boxes(text):
    """(width, first line, last line, file, content) for every overfull hbox.

    TeX logs '(file' when it opens a file and ')' when it closes it, so a stack
    of open parentheses tells which file was being read at each warning. Every
    '(' is pushed (None if it is not a file name) so that parentheses in
    ordinary log text stay balanced. The line after each warning is the box
    content, which pins down the offending text.
    """
    boxes, stack = [], []
    log_lines = text.splitlines()
    head = re.compile(r"Overfull \\hbox \(([\d.]+)pt too wide\)[^\n]*?lines? (\d+)(?:--(\d+))?")
    for i, line in enumerate(log_lines):
        m = head.search(line)
        if m:
            src = next((f for f in reversed(stack) if f), "?")
            content = log_lines[i + 1] if i + 1 < len(log_lines) else ""
            content = re.sub(r"\\[A-Z]+\d*/\S+", "", content)  # drop font switches like \TU/LiberationSerif(0)/m/n/12
            content = content.replace("`", "'").replace("[]", "").strip()[:90]
            boxes.append((float(m.group(1)), m.group(2), m.group(3) or m.group(2), src, content))
            continue
        for t in re.finditer(r"\(([^\s()]*)|\)", line):
            if t.group(0) == ")":
                if stack:
                    stack.pop()
            else:
                name = t.group(1)
                is_file = "/" in name or re.search(r"\.(tex|aux|toc|lof|lot|bbl|gls|acr|tdo|out|cls|sty|cfg|def|fd|clo|ldf)$", name)
                stack.append(name.removeprefix("./") if is_file else None)
    return boxes


overfull = overfull_boxes(log)
pages = re.search(r"Output written on \S+ \((\d+) pages?", log)
biber = [l.strip() for l in blg.splitlines() if re.search(r"\b(WARN|ERROR)\b", l)]

# First hard error: -file-line-error style "file.tex:12: message", or a TeX "!" line.
err_block = ""
lines = log.splitlines()
for i, l in enumerate(lines):
    if re.match(r"^\S+\.(tex|sty|cls|bbl):\d+: ", l) or l.startswith("! "):
        err_block = "\n".join(lines[i:i + 12])
        break

status = {"success": "compiled", "failure": "FAILED", "cancelled": "cancelled"}.get(result, result)
out = [MARKER, f"### LaTeX build report — {status} at `{sha}`", ""]
summary = [
    ("Pages", pages.group(1) if pages else "n/a"),
    ("Undefined citations", len(cites)),
    ("Undefined references", len(refs)),
    ("Multiply defined labels", len(multi)),
    ("Missing glyphs", len(glyphs)),
    ("Overfull hboxes", len(overfull)),
    ("Biber warnings/errors", len(biber)),
]
out += ["| Check | Result |", "| --- | --- |"] + [f"| {k} | {v} |" for k, v in summary] + [""]
if err_block:
    out += ["**First error**", "```", err_block, "```", ""]
if cites:
    out += ["**Undefined citations** (key missing from `bibliography.bib`, or biber did not run)", bullet_list(cites), ""]
if refs:
    out += ["**Undefined references**", bullet_list(refs), ""]
if multi:
    out += ["**Multiply defined labels**", bullet_list(multi), ""]
if glyphs:
    out += ["**Missing glyphs** (character not in the font; it will be blank in the PDF)",
            bullet_list(f"{g} in {f.strip()}" for g, f in glyphs), ""]
def where(o):
    w, a, b, f, _ = o
    f = f if f.count("/") <= 2 else f.rsplit("/", 1)[-1]  # system files: basename only
    return f"{w:.1f}pt at {f}:{a}" + (f"-{b}" if b != a else "")


if overfull:
    worst = sorted(overfull, key=lambda o: -o[0])[:8]
    out += ["**Widest overfull hboxes** (file and line from the log's file nesting)",
            bullet_list(where(o) for o in worst), ""]
    big = sorted((o for o in overfull if o[0] >= 1.0), key=lambda o: (o[3], int(o[1]), -o[0]))
    if big:
        out += [f"<details><summary>All overfull hboxes of 1pt or more ({len(big)}), by file and line</summary>", "",
                "\n".join(f"- {where(o)}" + (f": `{o[4]}`" if o[4] else "") for o in big[:150]), "", "</details>", ""]
if biber:
    out += ["**Biber**", bullet_list(biber, limit=20), ""]

# --- Review slide show (from the slides job) and the history of earlier ones -----------------------
base_ref = os.environ.get("BASE_REF", "base")
run_url = os.environ.get("RUN_URL", "")
run_link = f" ([run log]({run_url}))" if run_url else ""
slides_url = os.environ.get("SLIDES_URL", "")
counts = dict(kv.split("=", 1) for kv in os.environ.get("SLIDES_COUNTS", "").split() if "=" in kv)
out += ["#### Review the changes", ""]
if slides_url:
    what = " and ".join(t for t in (
        f"{counts['main']} changes vs `{base_ref}`" if "main" in counts else "",
        f"{counts['prev']} in the latest commit" if "prev" in counts else "") if t) or "the changes"
    out += [f"🖼️ **[Open the review slide show]({slides_url})** (Ctrl/⌘-click: new tab) — {what}, one slide each (figures before and after), "
            "sorted by the reasons in `.github/review/notes.yml`. Accept, revise (accept with a note on what to rework) or reject each change and leave notes; "
            "**Finish review** then makes a summary to paste here as a comment, which is how your choices reach the "
            "next commit. (An HTML file: download it and open it in a browser.)", ""]
else:
    result = os.environ.get("SLIDES_RESULT", "")
    out += [f"🖼️ No review slide show this time ({'no latexdiff PDF' if result in ('', 'skipped') else 'the slides job did not finish: ' + result})"
            f"{run_link}.", ""]


def slide_history():
    """Lines of the history list: the current push first, then those carried over from the old comment."""
    old = read(os.environ.get("PREVIOUS_COMMENT", ""))
    lines = []
    if HIST_START in old and HIST_END in old:
        block = old.split(HIST_START, 1)[1].split(HIST_END, 1)[0]
        lines = [l for l in block.splitlines() if re.match(r"- <!-- sha:[0-9a-f]+ -->", l)]
    full = os.environ.get("SHA", "")
    links = [f"[{name}]({url})" for name, url in (("review slide show", slides_url),
                                                   (f"latexdiff vs `{base_ref}`", os.environ.get("DIFF_URL", "")),
                                                   ("latexdiff vs previous commit", os.environ.get("PREV_URL", ""))) if url]
    if full and links:
        when = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        new = f"- <!-- sha:{full[:7]} --> `{full[:7]}` · {when} · " + " · ".join(links)
        same = [l for l in lines if l.startswith(f"- <!-- sha:{full[:7]} -->")]
        if same and not slides_url:      # a re-run without a slide show keeps the earlier entry of this commit
            new = same[0]
        lines = [new] + [l for l in lines if l not in same]
    return lines[:60]


history = slide_history()
if history:
    out += [f"<details><summary>Review slide shows of earlier commits ({len(history)})</summary>", "",
            HIST_START, *history, HIST_END, "",
            "Newest first. These are workflow artifacts: slide shows are kept for 7 days, and the latexdiff PDFs of "
            "superseded commits are pruned daily, so older links may have expired.",
            "</details>", ""]

# --- Diff against the base branch (from the diff job) ----------------------
diff_url = os.environ.get("DIFF_URL", "")
diff_status = dict(kv.split("=", 1) for kv in os.environ.get("DIFF_STATUS", "").split() if "=" in kv)
out += [f"#### Changes vs `{base_ref}`", ""]
if diff_url:
    out += [f"📄 **[Download the latexdiff PDF]({diff_url})** — the whole thesis with deletions in "
            "red strikethrough and additions in blue underline.", ""]
else:
    why = {
        "failed": "latexdiff could not process the sources",
        "compile-failed": "the latexdiff output did not compile",
    }.get(diff_status.get("latexdiff", ""), "the diff job did not finish: " + os.environ.get("DIFF_RESULT", "unknown"))
    out += [f"📄 No latexdiff PDF this time: {why}{run_link}.", ""]
    err = read("diff-out/latexdiff-error.txt")
    if err:
        out += ["<details><summary>Error that stopped the latexdiff compile (click to expand)</summary>", "",
                "```", err.strip()[:3000], "```", "",
                "If the text in the error is <em>deleted</em> text (inside <code>\\DIFdel</code>), the problem is in "
                f"<code>{base_ref}</code>, not in this PR: latexdiff cannot mark up LaTeX that is broken in the base "
                "(an unbalanced brace there leaves the deletion's argument open). The diff will work again once the base compiles. "
                "The generated <code>main-diff.tex</code> and its log are in the run's <code>thesis-diff-*</code> artifact.",
                "</details>", ""]

# --- Diff of the latest commit against the previous commit of the PR (from the diff_prev job) ----------
prev_sha = os.environ.get("PREV_SHA", "")
prev_url = os.environ.get("PREV_URL", "")
if prev_sha:
    out += [f"#### Changes in the latest commit (vs `{prev_sha[:7]}`)", ""]
    if prev_url:
        out += [f"📄 **[Download the latexdiff PDF of the latest commit]({prev_url})** — only what changed since "
                f"`{prev_sha[:7]}`, in the same colours.", ""]
    else:
        prev_status = dict(kv.split("=", 1) for kv in os.environ.get("PREV_STATUS", "").split() if "=" in kv)
        why = {
            "failed": "latexdiff could not process the sources",
            "compile-failed": "the latexdiff output did not compile",
        }.get(prev_status.get("latexdiff", ""), "the job did not finish: " + os.environ.get("PREV_RESULT", "unknown"))
        out += [f"📄 No commit-to-commit latexdiff this time: {why}{run_link}.", ""]
else:
    out += ["#### Changes in the latest commit", "", "This PR has a single commit, so its diff against "
            f"`{base_ref}` above is also the diff of the latest commit.", ""]

base_txt, head_txt = read("diff-out/base.txt"), read("main.txt")
if base_txt and head_txt:
    try:
        import text_diff  # same directory as this script
        # GitHub rejects comments over 65536 characters; leave room for the rest.
        budget = max(5000, 60000 - len("\n".join(out)) - len(words))
        out += [text_diff.markdown(base_txt, head_txt, max_chars=budget), ""]
    except Exception as e:  # never lose the rest of the report over the diff
        out += [f"Text diff failed: `{type(e).__name__}: {e}`", ""]
else:
    missing = " and ".join(n for n, t in (("base", base_txt), ("PR", head_txt)) if not t)
    out += [f"No text diff: missing the {missing} PDF text{run_link}.", ""]

if words.strip():
    out += ["<details><summary>Word count (texcount)</summary>", "", "```", words.strip()[-3000:], "```", "", "</details>"]
print("\n".join(out))
