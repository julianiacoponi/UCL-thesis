# UCL thesis template (Overleaf + GitHub)

A blank UCL PhD thesis in LaTeX (A4, UCL margins, title page, declaration form, abstract and impact
statement with their word limits, live word count) that you write in **Overleaf**, linked to a
**GitHub** repository that, every time you push from Overleaf, automatically:

- compiles the thesis and posts a **build report** (pages, word count, undefined references and
  citations, overfull boxes, first error) as a comment;
- makes a **latexdiff PDF** of the whole thesis: deletions red and struck through, additions blue
  and underlined, against the last reviewed version and against your previous push;
- makes a **review slide show**: one HTML page, one slide per changed passage or figure, where you
  (or your supervisor, sitting next to you) accept, reject or annotate each change.

You never need to type a git command. Everything below is clicking in Overleaf and GitHub.

| Path | Content |
|---|---|
| `main.tex` | Preamble, your name, title, supervisors (top of the "Replacement fields" section), and the list of chapters |
| `Title/title.tex` | Title page and the UCL Doctoral Candidate Thesis Declaration Form |
| `Abstract/abstract.tex` | Abstract (300 words), impact statement (500 words), dedication, acknowledgements |
| `Abstract/notation.tex`, `Abstract/acronym.tex` | Tables of notation; glossary entries |
| `Chapters/1.tex` ... `6.tex` | Introduction, background, research chapters 1 to 3, conclusions |
| `Appendices/A.tex`, `B.tex` | Appendices |
| `Figures/`, `Scripts/` | Figures (one folder per chapter); optionally the code that makes them |
| `bibliography.bib` | All references, in one file |
| `.github/` | The automation. Leave it alone (and don't delete it in Overleaf) |

**See an example first:** [pull request #1 in the template](https://github.com/julianiacoponi/UCL-thesis/pull/1) is a worked example (two commits of
made-up supervisor corrections to Chapters 1 and 2) with the comment the automation posts. Copies of
what it links to, which don't expire:
[the latexdiff PDF](docs/example/latexdiff-example.pdf),
[the latexdiff of just the latest commit](docs/example/latexdiff-example-latest-commit.pdf), and
[the review slide show](docs/example/review-slides-example.html) (click **Download raw file**, then
open it in your browser).

---

## One-time setup (about 15 minutes)

> [!CAUTION]
> **Three steps that break things if you skip them:**
> 1. Copy the repository with **Use this template**, never **Fork**.
> 2. In your copy: **Settings → Actions → General → tick "Allow GitHub Actions to create and approve pull requests" → Save.** Without this you get no pull request, so no diff and no slides.
> 3. In Overleaf: **gear icon → Compiler → LuaLaTeX.** Without this nothing compiles ("WRONG COMPILER").

### 1. Accounts

1. **GitHub**: make an account at <https://github.com> (any email). Optional but useful: apply for
   the free [GitHub Student Developer Pack](https://education.github.com/pack) with your UCL email,
   which gives you more build minutes for private repositories.
2. **Overleaf**: UCL pays for Overleaf premium (which you need for GitHub sync). Sign in through
   <https://www.overleaf.com/edu/ucl> with your UCL single sign-on.
3. **Link them**: in Overleaf, click your account (top right) → **Account Settings** → under
   *Integrations*, **GitHub** → **Link** and allow access.

### 2. Make your own copy of this repository

1. On this repository's GitHub page, click the green **Use this template** button →
   **Create a new repository**. (Use this, not *Fork*: a fork of a public repository has to stay
   public, and its pull requests point back at the original.)
2. *Repository name*: e.g. `my-thesis`. Choose **Private** (recommended). Leave *Include all
   branches* unticked. Click **Create repository**.

   <details><summary><b>Show me</b> (animation)</summary>

   ![Copying the template on GitHub](docs/setup/1_template.gif)

   </details>

3. In **your new** repository: **Settings** (top bar) → **Actions** (left) → **General** → scroll to
   *Workflow permissions* → tick **Allow GitHub Actions to create and approve pull requests** →
   **Save**. This is the only setting you need to change.

   <details><summary><b>Show me</b> (animation)</summary>

   ![The one GitHub setting](docs/setup/2_setting.gif)

   </details>

### 3. Open it in Overleaf

1. On the Overleaf project list: **New project** → under *Import*, **GitHub repo** → find your new
   repository → **Import to Overleaf**.

   <details><summary><b>Show me</b> (animation)</summary>

   ![Importing into Overleaf](docs/setup/3_overleaf.gif)

   </details>

2. In the project: the **gear icon** (bottom of the left bar) → **Compiler** → set **Compiler** to
   **LuaLaTeX** and check **Main document** is `main.tex`. Until you do, the compile stops with
   "WRONG COMPILER": the thesis does not compile with the default pdfLaTeX. (In the older Overleaf
   editor the same settings are under **Menu**, top left.)

   <details><summary><b>Show me</b> (animation)</summary>

   ![Setting the compiler to LuaLaTeX](docs/setup/4_compiler.gif)

   </details>

3. Click **Recompile**. You should get a 22-page skeleton with placeholder text.
4. In `main.tex`, find *Replacement fields* and put in your name, supervisors, title and department.
   In `Title/title.tex`, fill in the declaration form when you get to it.

---

## Day to day

**Write in Overleaf as usual.** Nothing reaches GitHub until you push.

**When you want a diff or a review** (end of the day, after a chapter draft, before a supervisor
meeting): in Overleaf, the **Integrations** icon in the left bar → **GitHub** → **Push Overleaf
changes to GitHub** (older editor: **Menu** → **GitHub**). Write a short description of what you
changed (it becomes the commit message, e.g. "Chapter 3 methods first draft") and click **Sync**.

<details><summary><b>Show me</b> (animation)</summary>

![Pushing from Overleaf to GitHub](docs/setup/5_push.gif)

</details>

> [!IMPORTANT]
> The first push after each review round opens a new pull request, and GitHub holds its build until
> you click **Approve workflows to run** on it. No report appears until you do.

**What happens next, on GitHub** (in your repository → **Pull requests** tab):

- The first push opens a pull request called *Review: changes since the last review*. It collects
  everything pushed from Overleaf since the last review, and stays open across many pushes.
- After each push, a build runs (a yellow dot beside the latest commit; a green tick when done,
  after 5 to 15 minutes). The pull request then gets a comment, updated on every push, with:
  - the build report, and the word count;
  - **Download the latexdiff PDF**: the whole thesis with your changes marked, against the last
    review and against your previous push;
  - **Review the changes**: the slide show. Download it and open the `.html` file in your
    browser. Press `?` for the keys: `A` accept, `R` reject, `V` revise (with a note), `N` note,
    `Enter` accept and go to the next slide. **Finish review** makes a summary you can paste as a
    comment on the pull request, which labels it *review: accepted* or *review: changes requested*.
- *The first push of each round* opens the pull request, and GitHub holds its build until you click
  **Approve workflows to run** near the top of the pull request. Later pushes build by themselves.

<details><summary><b>Show me</b> (animation)</summary>

![The review pull request, build report and merge](docs/setup/6_review.gif)

</details>

**When a round of review is finished** (e.g. you sent the PDF to your supervisor): on the pull
request click **Merge pull request** → **Confirm merge**. This moves the bookmark called `reviewed`
to the current text. Your next push from Overleaf opens a fresh pull request, so the next latexdiff
only shows what changed after that point. (Merging changes nothing in Overleaf, and nothing to pull.)

**Snapshot a version** (optional): on GitHub, **Releases** (right sidebar) → **Draft a new release**
→ *Choose a tag*: type e.g. `v1-to-supervisor` and create it → **Publish release**. The compiled
PDF is attached to that release a few minutes later.

### Good habits

> [!CAUTION]
> Never delete or edit the `.github` folder, rename the `main` branch, or rename the chapter files
> `Chapters/1.tex` ... `6.tex`: the automation and the word count depend on them.

- **One sentence per line** in the `.tex` files. The latexdiff and the slides then mark changes
  sentence by sentence instead of whole paragraphs.
- If Overleaf says there are changes on GitHub (e.g. someone edited a file on github.com), click
  **Pull GitHub changes into Overleaf** before pushing.
- While drafting a long thesis, if Overleaf's compile times out, uncomment the `\includeonly` line in
  `main.tex` and list only the chapters you are working on.

### Limits worth knowing

- Private repositories get a monthly allowance of free GitHub Actions minutes (more with the Student
  Developer Pack); each push costs roughly 10 to 30 minutes of it as the thesis grows, since the thesis
  is compiled several times. Public repositories have no limit. Your usage is under your GitHub
  account → **Settings** → **Billing and licensing**.
- Old build files (PDFs, slide shows) are deleted automatically after 7 days, and a daily clean-up
  keeps only the newest of each pull request, so you stay under the storage allowance.

### If something goes wrong

- **No comment appears on the pull request**: in the repository, open the **Actions** tab. A red
  cross on *build* means the thesis didn't compile on GitHub: click it → *pdf* → *Show the log if the
  compile failed*. Usually it fails in Overleaf too.
- **"Allow GitHub Actions to create pull requests" error** in the *open review PR* workflow: step 2.3
  above was skipped.
- **The latexdiff failed but the thesis built**: the comment says so, with the error. latexdiff
  occasionally chokes on unusual LaTeX; the build report and slide show of the other view still work.

How the slide show and its review summary work in detail: `.github/review/README.md`.

---

## Building outside Overleaf (optional)

LuaLaTeX only (`fontspec`). Locally: `latexmk main.tex` (settings in `latexmkrc`, which also writes
the live word count).

## UCL requirements built in

A4; binding-edge margin 40 mm, other margins at least 20 mm; 12 pt; abstract at most 300 words;
impact statement at most 500 words; declaration after the title page. Check the current UCL Doctoral
School guidance before submitting, as it changes from time to time.

---

## For the maintainer of this template

The template repository itself needs **Settings** → **General** → tick **Template repository**.
The workflows `open review PR` and `prune artifacts` skip themselves in a template repository, so
pushes here don't create a `reviewed` branch or pull requests.
