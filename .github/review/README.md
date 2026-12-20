# Review slide show and review notes

Every pull-request build makes one HTML file, `review-<sha7>.html`, linked from the build-report
comment ("Review the changes"). It holds two views, switched at the top:

- **vs `reviewed`** (the base branch): the whole PR, i.e. everything since the last review;
- **vs previous commit**: only the latest push (latexdiff of the previous PR commit against it).

Each slide is one changed passage (blue added, red removed; a passage that runs over a page break is
one slide with both crops), or one figure file that changed, shown before and after (side by side,
slider, toggle, or **difference**: black where nothing changed and the changed pixels bright, with the
changed region framed; images of different sizes are overlaid top-left, as rendered or scaled to the
same width or height). Each slide says where it is: chapter › section › subsection › subsubsection, and
"Figure 5.13" / "Table 2.1" when the change is in a caption or a table. The slides are sorted into
reasons, from `notes.yml` in this folder (below).

The author accepts (`A`), revises or rejects (`R`) each slide, and can leave a note (`N`) on any of them
(the note box grows with its text, up to about a third of the window, then scrolls). **Revise** has two
modes, chosen with the arrow beside the button; both need a note saying what to do:

- **Accept but revise** (`v`): keep the change, but rework it as the note says;
- **Reject and revise** (`w`): drop this version of the change and redo it as the note says.

`V` gives the mode last chosen (at first *accept but revise*), `Shift`+`V` the other one (which then becomes
the one `V` gives); the button and **Revise all** show which.
`Enter` accepts the slide and moves to the next one, also from inside the note (`Shift`+`Enter` there is
a new line); on a slide already decided it only moves on. `↑`/`↓` (or `←`/`→`, `K`/`J`) go to the
previous / next slide in the order of the list; `Alt`+`↑`/`↓` does so from inside the note. `?` lists
all keys. The list colours the decisions: green ✓ accepted, amber ↻ accept but revise, orange ↺ reject
and revise, red ✗ rejected (with filters for each). Choices are saved in the browser (localStorage, per
head commit and view). When the last slide of a view gets its decision, a prompt in the middle of the page
says so and offers **Finish review** (or the other view, if it still has slides to review; `Esc` or
**Keep reviewing** closes it). **Finish review** collects the decisions and **Confirm** makes a summary to
paste as a PR comment (it refuses while a slide is marked revise, of either mode, without a note). It comes
in two formats, switched above the text; **Copy summary** copies whichever is shown:

- **Plain text** (the default): the rejected slides, the slides rejected to be redone (reject and
  revise), the slides accepted with revisions and the other notes, each in a section of its own (with slide
  id, location, page, reason and note), without markdown, ending with one line that holds the decisions:

  ```
  slide-review decisions v1: pr=84 sha=<head sha> main=aaar.avw… prev=aa notes=M017,M019,M020
  ```

  `pr=` and `sha=` say which PR and commit were reviewed; then one `<view id>=` per view in the summary
  (`main`, `prev`) with one letter per slide; `notes=` lists the slides with a note (`-` for none). Keep
  that line as it is when pasting.
- **For GitHub comment**: the same as Markdown, starting with `<!-- slide-review -->` and ending with a
  folded JSON block:

  ```json
  {"v":1,"pr":84,"sha":"<head sha>","views":{"main":{"base":"<sha>","head":"<sha>","n":92,
   "d":"aaar.avw…","notes":{"M017":"keep the old wording","M019":"shorten the second sentence",…}}}}
  ```

In both, `d` / the letters have one letter per slide, in slide order: `a` accepted, `v` accepted with
revisions (accept but revise), `w` rejected and to be redone (reject and revise), `r` rejected, `.` not
reviewed (summaries made before `w` existed simply have none). The summary only covers the views in which
something was decided or noted. That comment is how the review reaches the next commit: whoever writes the
next commit reads it, reverts the rejected changes, drops and redoes the `w` ones as their notes say,
reworks the `v` ones as their notes say, and acts on every other note. The `review` workflow (`.github/workflows/review.yml`) reads either format (a comment
holding `<!-- slide-review -->` or `slide-review decisions v1:`; the JSON block wins if both are there,
and of several decision lines the last counts) and labels the PR: **review: accepted** when every slide
of every view in the summary is accepted, with no notes, and the summary is of the PR's current head
(ready to merge); **review: changes requested** otherwise (any `v`, `w` or `r`, a note, or a slide left
unreviewed). A summary of an older commit or of another PR changes nothing. A new push removes
**review: accepted**. Only comments by the repository owner count.

The page embeds the whole PDF it reviews: for each view, `diff_slides.py` stores the view's latexdiff PDF
base64 in the page (PyMuPDF: unused objects dropped, streams deflated), with the size of each page and the
list of the pages that hold a slide. It takes the first of these that is within `--embed-pdf-mb` (default
15 MB before base64, i.e. about 20 MB in the page):

1. the whole PDF, lossless, then with its images downsampled to 200, 150 or 110 dpi (the 214-page
   "vs main" PDF of PR #84: 22.8 MB lossless, 8.7 MB at 200 dpi, so it is embedded whole at 200 dpi;
   a "vs previous commit" PDF is usually small enough lossless);
2. the whole PDF with the images of the pages that hold no slide at 50, then 25 dpi (those of the other
   pages at 110 dpi): every page is there with its text, only the figures of unchanged pages are blurry;
3. as a last resort only the pages that hold a slide (downsampled as in 1).

A view for which none fits is not embedded; the build log gives the size of each attempt and what was
embedded.

**Open in PDF ↗** opens the embedded PDF of the view in a new tab (a `blob:` URL; nothing is downloaded)
at the slide's page (`#page=N&view=FitH,<top>`: Chrome, Edge and Firefox also scroll to the change). With
the whole PDF embedded, the viewer's page numbers are the thesis's; only a cut-down PDF (case 3) is numbered
1, 2, 3… by the viewer, and the tooltip of the button gives the thesis page. **PDF beside** (`P`) shows the
same PDF in a panel next to the slide (the slide and its crops stay), rendered with pdf.js from
cdn.jsdelivr.net, only the pages near the visible ones (so a 200-page PDF stays responsive). It scrolls to
each slide's change as you move to it and frames it in yellow; otherwise it stays wherever you scroll it.
**Return to diff** (`G`) scrolls back to the change; when the window is resized the panel keeps the place you
scrolled to. The panel labels pages with their thesis page numbers (in blue for the pages with changes) and,
for a cut-down PDF, notes the pages left out between them ("pp. 12–17: no changes"). Only for a view whose
PDF was too large to embed, the panel falls back to the full PDF: from next to the page when the
page is served over http(s), otherwise it asks once for the downloaded `thesis-diff-<sha7>.pdf` (or takes
it dropped on the page; both views' PDFs at once are matched by file name), and **Open in PDF** links the
PDF artifact (GitHub may download it instead of showing it).

Pieces: `.github/scripts/diff_slides.py` (builds the page), `.github/scripts/review_template.html` (the
page itself), the `slides` job of `.github/workflows/build.yml`.

## `notes.yml`: why each change was made

CI has no language model, so the reasons come from this file, written by whoever makes the commit (you,
or an AI assistant editing the thesis), **in the same commit as the changes it describes**. It is
optional (with no entries every slide is filed under **Other / unclassified**) and cumulative: add
entries, do not rewrite or delete old ones.

```yaml
entries:
  - id: dec17-ch2-phase-noise           # unique, stable; used for bookkeeping only
    commit: "Dec 17 review: phase noise" # which commit the entry belongs to (see below)
    reason: Author review requests       # top level of the reason tree
    subreason: Chapter 2 phase noise     # second level (optional); "A > B" nests deeper, in either field
    summary: >-                          # optional: one or two sentences on why, shown on the slide
      The heating rate is now given in full because the supervisor asked how it scales with phi.
    match:                               # which slides this entry explains: ANY rule may match
      - text: [phase-noise heating rate, nonetheless called laser phase noise]
      - added: "3,700 phonons per second"
        section: "2.4"
      - figure: theory/theory_light_spectra.pdf
      - label: "FIG: Theory light spectra"
```

### Which commits an entry belongs to

`commit:` is matched against the commits of each view (`base..head`):

- a commit **subject**, or its start (case-insensitive): `"Dec 17 review: phase noise"`. Use this
  when writing the entry, since the sha is not known before committing;
- a sha prefix of at least 7 characters (`cfa2ace`), for entries written after the fact;
- left out (or `next` / `pending`): the entry belongs to whichever view first sees it, i.e. it
  counts when the entry is new since the view's base commit (it is not in `notes.yml` at `base`).

So the "vs previous commit" view uses only the entries of the latest commit, and "vs main" uses the
entries of every commit of the PR. Entries of other commits are ignored.

### Match rules

A rule is a mapping; **all** of its keys must hold (AND). An entry matches a slide if **any** of its rules
does (OR). Every key also takes a list, which matches if any item does. A bare string as a rule is
short for `text:`.

| key | matches when |
| --- | --- |
| `text` | the snippet occurs in the slide's added or removed text, or in the full lines that contain a change |
| `added` / `deleted` | the snippet occurs in the added (blue) / removed (red) text only |
| `file` | the slide is in the chapter of that source file (`Chapters/2.tex`, `Appendices/oeis.tex`) |
| `chapter` | the chapter or appendix number: `2`, `B` |
| `section` | the slide is in that section or below it: `"2.4"`, `"4.8.2"`, `D` |
| `float` | the slide's figure/table: `"Figure 5.13"`, `"Table 2.1"`; wildcards allowed: `"Figure 3.*"` |
| `figure` | a figure file (path under `Figures/`, extension optional): its before/after slide, and the text slides of its caption |
| `label` | a `\label`: a figure or table label matches its caption's slides, a section label the slides in that section |
| `kind` | `text` (a changed passage) or `figure` (a figure-file slide) |
| `pages` | a page or range in the latexdiff PDF: `"54"`, `"54-55"` (fragile: pages move) |

Snippets are compared ignoring case, spaces, punctuation and line breaks (`"2,000"` matches `2000`),
against text extracted from the PDF. Prefer plain words over mathematics (maths extracts poorly), and a
snippet from one contiguous change: a snippet that runs from added text into unchanged text only
matches through `text`, which also sees the unchanged words of the changed lines.

A slide matched by several entries shows all of their reasons and counts under each. A slide matched by
none is filed under **Other / unclassified**. The build log prints, per view, the entries that matched
nothing, which usually means a snippet with a typo or mathematics in it.

### Good practice

- One entry per reason, not per slide: a style sweep ("thousands with commas") is one entry whose
  `added:` lists the new numbers.
- Write a `summary` for anything that is not obvious from the slide: what was asked, and why this
  change answers it.
- Reasons are free text, but reuse the existing top levels so the tree stays short: `Author review
  requests`, `Style`, `Captions`, `Figures`, `Front matter`, `Corrections`.

## Trying it locally

```sh
git worktree add --detach /tmp/head HEAD
(cd /tmp/head && OUT=/tmp/diff bash "$OLDPWD/.github/scripts/pdf_diff.sh" origin/main)
python3 .github/scripts/diff_slides.py --out /tmp/review.html --repo . --pr 84 --sha "$(git rev-parse HEAD)" \
  --view "id=main,label=vs main,pdf=/tmp/diff/thesis-diff.pdf,base=origin/main,head=HEAD,aux=/tmp/diff/main-diff.aux,base_pdf=/tmp/diff/base.pdf,base_aux=/tmp/diff/base.aux"
git worktree remove /tmp/head
```

Needs a recent PyMuPDF (one with `Document.rewrite_images`, to downsample an embedded PDF) and PyYAML (`pip install pymupdf pyyaml`);
`--embed-pdf-mb 0` leaves the PDFs out of the page. With `--out x.json` the script writes the slide
data instead of the page, which is handy for checking which entries matched which slides.
