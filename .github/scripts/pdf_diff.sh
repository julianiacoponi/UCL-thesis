#!/usr/bin/env bash
# Build the material for the pull-request diff, comparing a base revision with
# the working tree:
#
#   $OUT/thesis-diff.pdf   latexdiff of the whole thesis (deletions red/struck,
#                          additions blue/underlined), compiled with LuaLaTeX
#   $OUT/base.txt          pdftotext of the base revision's PDF, which
#                          latex_report.py diffs against the PR's own main.txt
#   $OUT/status            one word per stage, e.g. "latexdiff=ok base=ok"
#   $OUT/base.pdf, base.aux   the base revision's PDF and labels, and
#   $OUT/main-diff.aux     the latexdiff build's labels: diff_slides.py uses
#                          them to number figures and to crop changed TikZ
#                          figures from the old and new PDFs
#
# Usage: .github/scripts/pdf_diff.sh [base-rev]   (default HEAD^1, which on a
# pull_request checkout -- the PR merge commit -- is the base branch tip).
#
# Every stage is best-effort: a latexdiff that chokes on some construct must
# never block a PR, so failures are recorded in $OUT/status, not exit codes.
set -uo pipefail

BASE_REV=${1:-HEAD^1}
OUT=${OUT:-diff-out}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
: > "$OUT/status"

BASE_DIR=$(mktemp -d)
git worktree add --detach "$BASE_DIR" "$BASE_REV" >/dev/null
trap 'git worktree remove --force "$BASE_DIR" 2>/dev/null' EXIT

# Same flags as the main build, but -f/no halt: get a PDF out if at all possible.
compile() { latexmk -lualatex -f -interaction=nonstopmode -file-line-error "$@"; }

# --- 1. The base revision's PDF, for the text diff --------------------------
echo "::group::Compile base ($BASE_REV)"
( cd "$BASE_DIR" && compile main.tex )
echo "::endgroup::"
if [ -s "$BASE_DIR/main.pdf" ] && pdftotext -enc UTF-8 "$BASE_DIR/main.pdf" "$OUT/base.txt"; then
  echo "base=ok" >> "$OUT/status"
  cp "$BASE_DIR/main.pdf" "$OUT/base.pdf"
  cat "$BASE_DIR"/main.aux "$BASE_DIR"/Chapters/*.aux "$BASE_DIR"/Appendices/*.aux > "$OUT/base.aux" 2>/dev/null
else
  echo "base=failed" >> "$OUT/status"
fi

# --- 2. latexdiff -----------------------------------------------------------
# Both revisions are diffed from scratch copies (worktrees), so the figure
# rewrite below never touches the real checkout.
HEAD_DIR=$(mktemp -d)
git worktree add --detach "$HEAD_DIR" HEAD >/dev/null
trap 'git worktree remove --force "$BASE_DIR" 2>/dev/null; git worktree remove --force "$HEAD_DIR" 2>/dev/null' EXIT

# --flatten would also inline every \input'd TikZ figure file and then mark up
# the TikZ code itself (e.g. the "=" of \setbox0=\hbox{...} becomes \DIFadd{=}),
# which breaks the compile. Hide those \input's from latexdiff behind an alias:
# the figures are then loaded unchanged, from the PR's version (or from the
# base worktree, via TEXINPUTS, for a figure the PR deleted).
for d in "$BASE_DIR" "$HEAD_DIR"; do
  find "$d/Chapters" "$d/Appendices" "$d/Abstract" "$d/Title" -name '*.tex' 2>/dev/null \
    -exec perl -pi -e 's/\\input\{Figures\//\\figinput{Figures\//g' {} +
done

# --flatten          inline the \include'd chapters, so the whole thesis is
#                    diffed as one file
# --math-markup=whole  a changed equation is shown whole (old struck, new
#                    underlined) instead of token-by-token, which is what
#                    usually breaks the compile
# --graphics-markup=none  do not try to frame/shrink changed figures
echo "::group::latexdiff"
if latexdiff --flatten --math-markup=whole --graphics-markup=none \
     --disable-citation-markup \
     "$BASE_DIR/main.tex" "$HEAD_DIR/main.tex" > "$HEAD_DIR/main-diff.tex" 2> "$OUT/latexdiff.err"; then
  cat "$OUT/latexdiff.err"
  echo "::endgroup::"
  # Define the alias right after \documentclass.
  perl -pi -e 'print "\\newcommand{\\figinput}{\\input}\n" if !$done && /\\documentclass/ && ($done = 1)' \
    "$HEAD_DIR/main-diff.tex"
  echo "::group::Compile latexdiff output"
  ( cd "$HEAD_DIR" && TEXINPUTS=".:$BASE_DIR:" compile main-diff.tex )
  echo "::endgroup::"
  # Keep the log and the generated source whether or not the compile worked:
  # without them a failed diff cannot be debugged.
  cp "$HEAD_DIR/main-diff.log" "$OUT/main-diff.log" 2>/dev/null
  cp "$HEAD_DIR/main-diff.tex" "$OUT/main-diff.tex" 2>/dev/null
  cp "$HEAD_DIR/main-diff.aux" "$OUT/main-diff.aux" 2>/dev/null
  if [ -s "$HEAD_DIR/main-diff.pdf" ]; then
    cp "$HEAD_DIR/main-diff.pdf" "$OUT/thesis-diff.pdf"
    echo "latexdiff=ok" >> "$OUT/status"
  else
    echo "latexdiff=compile-failed" >> "$OUT/status"
    # The error that stopped the run, for the PR comment.
    if [ -f "$OUT/main-diff.log" ]; then
      python3 "$(dirname "$0")/diff_error.py" "$OUT/main-diff.log" > "$OUT/latexdiff-error.txt" 2>/dev/null
      echo "::group::Error that stopped the latexdiff compile"; cat "$OUT/latexdiff-error.txt"; echo "::endgroup::"
    fi
  fi
else
  cat "$OUT/latexdiff.err"
  echo "::endgroup::"
  echo "latexdiff=failed" >> "$OUT/status"
fi

echo "--- status ---"; cat "$OUT/status"
exit 0
