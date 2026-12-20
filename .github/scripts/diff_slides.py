"""Turn latexdiff PDFs into one self-contained HTML review tool.

latexdiff marks added text in blue and deleted text in red. For each "view" (for example the PR against
its base branch, and the latest commit against the previous one) this script

  * finds every span of those colours with PyMuPDF and groups nearby spans into changed passages,
    joining a passage that runs over a page break into one slide with both crops stacked;
  * locates each slide in the thesis: chapter > section > subsection (from the PDF outline) >
    subsubsection (bold headings whose titles appear in the sources), and "Figure 5.13" / "Table 2.1"
    when the change is in a caption, a table or a figure;
  * adds a before/after slide for every figure file that changed between the two revisions
    (PDF and PNG/JPEG files are rendered from git; TikZ .tex figures are cropped from the old and new
    PDFs), labelled with the figure number from the LaTeX .aux files;
  * classifies each slide by the reasons in .github/review/notes.yml (see .github/review/README.md);

  * embeds, base64, each view's whole diff PDF (images downsampled if needed to stay under
    --embed-pdf-mb; if that is not enough, the figures of the pages without slides at low resolution;
    as a last resort only the pages with slides), for the "PDF beside" panel and the "Open in PDF"
    button: the reviewer never has to download the separate PDF artifact;

and writes a single HTML file in which the author can accept, revise (accept but revise, or reject and revise;
both with a required note) or reject each change, leave a note, and finally produce a review summary to paste
as a PR comment.

Usage:
  python3 diff_slides.py --out review.html --repo . --pr 84 --sha <head sha> \
      --view 'id=main,label=vs main,pdf=thesis-diff.pdf,base=<rev>,head=<rev>,aux=main-diff.aux,base_pdf=base.pdf,base_aux=base.aux' \
      --view 'id=prev,label=vs previous commit,pdf=...,base=<prev>,head=<sha>' \
      --aux build/  (head .aux files or directories holding them, for figure numbers)

Every key of a view but id and pdf is optional. Needs PyMuPDF (pip install pymupdf) and, for the
notes file, PyYAML.
"""
import argparse
import base64
import datetime
import fnmatch
import html
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata

import pymupdf

ADD, DEL = 0x0000FF, 0xFF0000          # latexdiff's \DIFadd (blue) and \DIFdel (red)
GAP = 36                               # pt: spans closer than this vertically share a slide
PAD = 26                               # pt: context above and below each region
ZOOM = 1.8                             # render scale (130 dpi)
JPEG_Q = 68
FIG_PX = 1100                          # long edge of rendered figure files, px
MAX_SLIDES = 600
CAPTION = re.compile(r'^\s*(Figure|Table)\s+([A-Z]?\d*\.?\d+(?:\.\d+)?)\s*:')
TEXT_EXT = ('.tex',)
IMG_EXT = ('.pdf', '.png', '.jpg', '.jpeg')


# ----------------------------------------------------------------------------------------------- utils
def norm(s):
    """Whitespace- and punctuation-insensitive form used for matching notes against extracted text."""
    s = unicodedata.normalize('NFKC', s or '').lower()
    return re.sub(r'[\W_]+', '', s)


def git(repo, *args, binary=False):
    try:
        out = subprocess.run(['git', '-C', repo, *args], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return out.stdout if binary else out.stdout.decode('utf-8', 'replace')


def jpeg(pix):
    return base64.b64encode(pix.tobytes('jpeg', jpg_quality=JPEG_Q)).decode()


def latex_plain(s):
    """Rough plain text of a LaTeX heading, enough to compare with the PDF."""
    s = re.sub(r'\\texorpdfstring\{([^{}]*)\}\{([^{}]*)\}', r'\2', s)
    s = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?', ' ', s)
    s = re.sub(r'\$[^$]*\$', ' ', s)
    return s.replace('{', '').replace('}', '').replace('~', ' ')


# --------------------------------------------------------------------------------------------- labels
def read_aux(paths):
    """{label: number} from \\newlabel lines of .aux files (files or directories, searched recursively)."""
    labels = {}
    files = []
    for p in paths or []:
        p = pathlib.Path(p)
        if p.is_dir():
            files += sorted(p.rglob('*.aux'))
        elif p.is_file():
            files.append(p)
    for f in files:
        for m in re.finditer(r'\\newlabel\{([^{}]+)\}\{\{([^{}]*)\}', f.read_text(errors='replace')):
            if not m.group(1).endswith('@cref'):
                labels.setdefault(m.group(1), m.group(2))
    return labels


def source_files(repo, rev):
    """{path: text} of the chapters and appendices at a revision (or the working tree if rev is None)."""
    out = {}
    if rev:
        names = (git(repo, 'ls-tree', '-r', '--name-only', rev, '--', 'Chapters', 'Appendices', 'Abstract') or '').split()
        for n in names:
            if n.endswith('.tex'):
                t = git(repo, 'show', f'{rev}:{n}')
                if t is not None:
                    out[n] = t
    else:
        for d in ('Chapters', 'Appendices', 'Abstract'):
            for f in sorted(pathlib.Path(repo, d).glob('*.tex')):
                out[f'{d}/{f.name}'] = f.read_text(errors='replace')
    return out


def strip_comments(t):
    return re.sub(r'(?<!\\)%.*', '', t)


def floats_in(sources):
    """[(kind, labels, body, file)] for every figure/table environment of the sources."""
    found = []
    env = re.compile(r'\\begin\{((?:sideways)?(figure|table)\*?)\}(.*?)\\end\{\1\}', re.S)
    for name, text in sources.items():
        for m in env.finditer(strip_comments(text)):
            body = m.group(3)
            labels = re.findall(r'\\label\{([^{}]+)\}', body)
            found.append((m.group(2), labels, body, name))
    return found


def figure_refs(body):
    """Normalised file stems referenced by a float body: 'arrays/self_repair', 'schematics/x', ..."""
    refs = set()
    for g in re.findall(r'\{([^{}\s]+)\}', body):
        g = g.removeprefix('./').removeprefix('Figures/')
        stem = re.sub(r'\.(pdf|png|jpe?g|tex)$', '', g)
        refs.add(stem)
        refs.add('schematics/' + stem)
    return refs


def chapter_titles(sources):
    """{file: plain chapter title} from the first \\chapter of each source file."""
    out = {}
    for name, text in sources.items():
        m = re.search(r'\\chapter\*?(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}', strip_comments(text))
        if m:
            out[name] = latex_plain(m.group(1))
        m2 = re.search(r'\\chapter\*?\[([^\]]*)\]', strip_comments(text))
        if m2:
            out[name + '#short'] = latex_plain(m2.group(1))
    return out


def subsub_titles(sources):
    titles = set()
    for text in sources.values():
        for m in re.finditer(r'\\subsubsection\*?(?:\[[^\]]*\])?\{((?:[^{}]|\{[^{}]*\})*)\}', strip_comments(text)):
            t = norm(latex_plain(m.group(1)))
            if len(t) > 3:
                titles.add(t)
    return titles


# -------------------------------------------------------------------------------------------- outline
def outline(doc, subsubs):
    """Sorted [(page0, y, level, num, title)] from the PDF bookmarks plus detected subsubsections."""
    marks = []
    for lvl, title, page, dest in doc.get_toc(simple=False):
        if page < 1:
            continue
        p = doc[page - 1]
        to = dest.get('to') if isinstance(dest, dict) else None
        y = p.rect.height - to.y if to is not None else 0
        nd = dest.get('nameddest', '') if isinstance(dest, dict) else ''
        num = ''
        m = re.match(r'(chapter|appendix|section|subsection|subsubsection|part)\.(.+)$', nd or '')
        if m:
            num = m.group(2)
        marks.append((page - 1, max(0.0, y - 2), lvl, num, title.strip()))
    if subsubs:
        for p in doc:
            for b in p.get_text('dict')['blocks']:
                for ln in b.get('lines', []):
                    sp = [s for s in ln['spans'] if s['text'].strip()]
                    if not sp or not all('Bold' in s['font'] or s['flags'] & 16 for s in sp):
                        continue
                    t = norm(''.join(s['text'] for s in sp))
                    if t in subsubs:
                        marks.append((p.number, ln['bbox'][1] - 2, 4, '', ''.join(s['text'] for s in sp).strip()))
    marks.sort(key=lambda m: (m[0], m[1], m[2]))
    return marks


def location(marks, page, y):
    """[(level, num, title)] of the headings in force at (page, y): chapter, section, ..."""
    stack = []
    for pg, my, lvl, num, title in marks:
        if (pg, my) > (page, y):
            break
        stack = [s for s in stack if s[0] < lvl] + [(lvl, num, title)]
    return stack


def loc_text(loc):
    parts = []
    for lvl, num, title in loc:
        if lvl == 1 and num:
            parts.append(('Appendix ' if num.isalpha() else 'Chapter ') + f'{num}: {title}')
        elif num:
            parts.append(f'{num} {title}')
        else:
            parts.append(title)
    return parts


# ------------------------------------------------------------------------------------- page analysis
class PageInfo:
    """Captions, tables and images of one page, for saying where a change sits."""

    def __init__(self, page):
        self.page = page
        H = page.rect.height
        self.blocks = [b for b in page.get_text('blocks') if b[6] == 0]
        self.captions = []          # (kind, num, y0, y1)
        blocks = sorted(self.blocks, key=lambda b: b[1])
        for i, b in enumerate(blocks):
            m = CAPTION.match(b[4].replace('\n', ' '))
            if not m:
                continue
            y1 = b[3]
            for nb in blocks[i + 1:]:            # the caption continues in the blocks just below it
                if nb[1] <= y1 + 7 and not CAPTION.match(nb[4]) and nb[1] < 0.93 * H:
                    y1 = max(y1, nb[3])
                elif nb[1] > y1 + 7:
                    break
            self.captions.append((m.group(1), m.group(2), b[1], y1))
        self._tables = None
        self.images = [pymupdf.Rect(i['bbox']) for i in page.get_image_info()]
        body = [b for b in self.blocks if 0.06 * H < b[1] and b[3] < 0.95 * H]
        self.top = min((b[1] for b in body), default=0.08 * H)
        self.bottom = max((b[3] for b in body if not re.fullmatch(r'\s*\d+ of \d+\s*', b[4])), default=0.9 * H)

    def tables(self):
        if self._tables is None:
            try:
                self._tables = [pymupdf.Rect(t.bbox) for t in self.page.find_tables().tables]
            except Exception:
                self._tables = []
        return self._tables

    def float_of(self, y0, y1):
        """'Figure 5.13', 'Table 2.1', 'a table' or None for a changed band y0..y1."""
        for kind, num, cy0, cy1 in self.captions:
            if y0 <= cy1 + 2 and y1 >= cy0 - 2:
                return f'{kind} {num}'
        for r in self.images:
            if y0 <= r.y1 and y1 >= r.y0 and r.width > 0.3 * self.page.rect.width:
                return self._nearest('Figure', (r.y0 + r.y1) / 2) or 'a figure'
        if any(k == 'Table' for k, *_ in self.captions):     # find_tables is slow and also finds lists
            for r in self.tables():
                if y0 <= r.y1 + 2 and y1 >= r.y0 - 2:
                    return self._nearest('Table', (r.y0 + r.y1) / 2)
        return None

    def _nearest(self, kind, y):
        c = [(abs((cy0 + cy1) / 2 - y), f'{k} {n}') for k, n, cy0, cy1 in self.captions if k == kind]
        return min(c)[1] if c else None


def changed_spans(page):
    """[(y0, y1, colour, text, marked, font)] of the blue and red spans of a page.

    marked: the span carries latexdiff's own markup, i.e. it is a ':' glyph of the wavy underline of an
    addition (font LASY) or a deletion with a strike-through line drawn across it. Figures can contain
    pure blue or red labels too; a band without any marked span and with little text is one of those.
    """
    H = page.rect.height
    strikes = []
    for d in page.get_drawings():
        c = d.get('color') or d.get('fill')
        if c and tuple(round(x, 2) for x in c[:3]) == (1.0, 0.0, 0.0) and d['rect'].height < 1.5:
            strikes.append(d['rect'])
    spans = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            for s in line['spans']:
                if s['color'] not in (ADD, DEL) or not (0.05 * H < s['bbox'][1] < 0.95 * H):
                    continue
                x0, y0, x1, y1 = s['bbox']
                underline = s['color'] == ADD and 'LASY' in s['font'].upper() and s['text'].strip(' ') and not s['text'].strip(' :')
                struck = s['color'] == DEL and any(r.x0 < x1 and r.x1 > x0 and y0 + 2 < r.y0 < y1 - 1 for r in strikes)
                if underline:
                    spans.append((y0, y1, s['color'], '', True, s['font']))
                elif s['text'].strip(' :'):
                    spans.append((y0, y1, s['color'], s['text'], struck, s['font']))
    spans.sort(key=lambda t: t[0])
    return spans


def line_text(page, y0, y1):
    """All text (changed or not) on the lines between y0 and y1, for matching notes."""
    out = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            if line['bbox'][1] <= y1 and line['bbox'][3] >= y0:
                out.append(''.join(s['text'] for s in line['spans']))
    return ' '.join(out)


def regions(page):
    """Changed spans of one page grouped into vertical bands: [dict(y0, y1, add, del)]."""
    out = []
    for y0, y1, col, text, marked, font in changed_spans(page):
        if out and y0 - out[-1]['y1'] < GAP:
            r = out[-1]
            r['y1'] = max(r['y1'], y1)
        else:
            r = dict(y0=y0, y1=y1, add=[], dele=[], marked=False, chars=0)
            out.append(r)
        r['marked'] |= marked
        if text:
            (r['add'] if col == ADD else r['dele']).append(text)
            if not re.search(r'helvetica|dejavu|arialmt-?bold', font, re.I) or 'Arial' in font:
                r['chars'] += len(text.strip())
    # bands of coloured figure labels only (no latexdiff markup, little text) are not changes
    return [r for r in out if r['marked'] or r['chars'] >= 25]


def render_band(page, y0, y1):
    W, H = page.rect.width, page.rect.height
    top, bottom = max(0, y0 - PAD), min(H, y1 + PAD)
    # do not cut a line of text in half: move each edge to the gap between lines
    for _ in range(3):
        moved = False
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                ly0, ly1 = ln['bbox'][1], ln['bbox'][3]
                if ly0 < top < ly1 - 1:
                    top, moved = max(0, ly0 - 2), True
                if ly0 + 1 < bottom < ly1:
                    bottom, moved = min(H, ly1 + 2), True
        if not moved:
            break
    clip = pymupdf.Rect(0.06 * W, top, 0.94 * W, bottom)
    return jpeg(page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), clip=clip))


def clean(parts):
    # latexdiff draws its wavy underline with runs of ':' glyphs; drop them
    return ' '.join(w for w in ' '.join(parts).split() if w.strip(':'))


# -------------------------------------------------------------------------------------------- figures
def find_caption(doc, label):
    """(page, rect of the figure area above the caption) for 'Figure 5.13' in a PDF, or None."""
    kind, num = label.split(' ', 1)
    pat = re.compile(rf'^\s*{kind}\s+{re.escape(num)}\s*:')
    for p in doc:
        blocks = [b for b in p.get_text('blocks') if b[6] == 0]
        for b in blocks:
            if pat.match(b[4].replace('\n', ' ')):
                return p, float_area(p, blocks, b)
    return None


def float_area(page, blocks, cap):
    """Area of a float whose caption block is cap: from the last body paragraph above it to the caption."""
    W, H = page.rect.width, page.rect.height
    xs = [b[0] for b in blocks] + [b[2] for b in blocks]
    textw = (max(xs) - min(xs)) if xs else W
    top = 0.05 * H
    for b in blocks:
        if b[3] > cap[1] - 4 or b[1] < 0.05 * H:
            continue
        nlines = b[4].count('\n') + 1
        if (b[2] - b[0]) > 0.8 * textw and nlines >= 3 and not CAPTION.match(b[4]):
            top = max(top, b[3])
    # the caption itself, with its continuation blocks
    y1 = cap[3]
    for b in sorted(blocks, key=lambda b: b[1]):
        if b[1] > cap[1] and b[1] <= y1 + 7 and not CAPTION.match(b[4]):
            y1 = max(y1, b[3])
    return pymupdf.Rect(0.06 * W, max(0, top - 4), 0.94 * W, min(H, y1 + 6))


def render_file(blob, path):
    """JPEG (base64) of a figure file's bytes, or None."""
    ext = os.path.splitext(path)[1].lower().lstrip('.')
    try:
        d = pymupdf.open(stream=blob, filetype='jpg' if ext == 'jpeg' else ext)
        p = d[0]
        scale = min(4.0, FIG_PX / max(p.rect.width, p.rect.height))
        return jpeg(p.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False))
    except Exception as e:
        print(f'  cannot render {path}: {e}', file=sys.stderr)
        return None


def render_clip(page, rect):
    scale = min(3.0, FIG_PX / max(rect.width, rect.height))
    return jpeg(page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect))


# ------------------------------------------------------------------------------------- embedded PDF
PDF_SAVE = dict(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1)
STEPS = (None, None), (200, 80), (150, 72), (110, 65)    # image downsampling: (dpi, JPEG quality), lossless first


def _shrunk(path, dpi, q, pages=None):
    """The PDF (or the given 1-based pages of it) with its images downsampled to dpi (None: lossless)."""
    doc = pymupdf.open(path)
    if pages is not None:
        doc.select([p - 1 for p in pages])
    doc.set_toc([])                          # bookmarks would point at pages that may not be there
    if dpi:
        doc.rewrite_images(dpi_threshold=dpi + 20, dpi_target=dpi, quality=q)
    return doc


def subset_pdf(path, pages, max_mb):
    """(pdf bytes, how) of the given 1-based pages of a PDF, or (None, why).

    Lossless first (unused objects dropped, streams deflated); if that is over max_mb (MB), the images are
    downsampled in steps (200, 150, 110 dpi) until it is not; if none is within max_mb, nothing is embedded.
    """
    if not pages or max_mb <= 0:
        return None, 'not embedded'
    best = None
    for dpi, q in STEPS:
        try:
            doc = _shrunk(path, dpi, q, pages)
            b = doc.tobytes(**PDF_SAVE)
            doc.close()
        except Exception as e:                # an old PyMuPDF without rewrite_images, a damaged PDF, ...
            print(f'  subset of {path}{f" at {dpi} dpi" if dpi else ""} failed: {e}', file=sys.stderr)
            continue
        how = f'images at {dpi} dpi' if dpi else 'lossless'
        if best is None or len(b) < len(best[0]):
            best = (b, how)
        if len(b) <= max_mb * 1e6:
            break
    if best is None:
        return None, 'could not be made'
    if len(best[0]) > max_mb * 1e6:
        return None, f'{len(best[0]) / 1e6:.1f} MB even with {best[1]}, over --embed-pdf-mb {max_mb:g}'
    return best


def embed_pdf(path, diff_pages, max_mb):
    """(pdf bytes, how, pages) to embed for a view: pages lists the original (1-based) page of each page.

    In order, the first within max_mb (MB, before base64):
      1. the whole PDF, lossless, then with its images downsampled to 200, 150, 110 dpi;
      2. the whole PDF with the images of the pages that hold no slide at 50, then 25 dpi (those of the
         others at 110 dpi): every page is there, text and all, only the unchanged pages' figures are blurry;
      3. only the pages that hold a slide (subset_pdf).
    """
    if max_mb <= 0:
        return None, 'not embedded', []
    try:
        n = len(pymupdf.open(path))
    except Exception as e:
        return None, f'could not be opened: {e}', []
    allp = list(range(1, n + 1))
    best = None
    for dpi, q in STEPS:
        try:
            doc = _shrunk(path, dpi, q)
            b = doc.tobytes(**PDF_SAVE)
            doc.close()
        except Exception as e:
            print(f'  {path}{f" at {dpi} dpi" if dpi else ""} failed: {e}', file=sys.stderr)
            continue
        print(f'  whole PDF, {f"images at {dpi} dpi" if dpi else "lossless"}: {len(b) / 1e6:.1f} MB')
        if len(b) <= max_mb * 1e6:
            return b, 'whole PDF, ' + (f'images at {dpi} dpi' if dpi else 'lossless'), allp
        best = b if best is None or len(b) < len(best) else best
    keep = set(diff_pages)
    for ldpi in 50, 25:                       # the pages without slides: their images at low resolution
        try:
            hi, lo, out = _shrunk(path, 110, 65), _shrunk(path, ldpi, 40), pymupdf.open()
            i = 0
            while i < n:                      # runs of pages from one source (fonts are copied once per source)
                j, src = i, hi if i + 1 in keep else lo
                while j + 1 < n and ((j + 2 in keep) == (i + 1 in keep)):
                    j += 1
                out.insert_pdf(src, from_page=i, to_page=j)
                i = j + 1
            b = out.tobytes(**PDF_SAVE)
            out.close(); hi.close(); lo.close()
        except Exception as e:
            print(f'  {path} with low-resolution unchanged pages failed: {e}', file=sys.stderr)
            break
        print(f'  whole PDF, images of the unchanged pages at {ldpi} dpi: {len(b) / 1e6:.1f} MB')
        if len(b) <= max_mb * 1e6:
            return b, (f'whole PDF, images at 110 dpi, those of the {n - len(keep & set(allp))} pages without slides '
                       f'at {ldpi} dpi (low resolution)'), allp
    sub, how = subset_pdf(path, sorted(keep), max_mb)
    if sub:
        return sub, 'only the pages with slides, ' + how, sorted(keep)
    return None, how, []


# ---------------------------------------------------------------------------------------------- notes
def load_notes(path):
    if not path or not os.path.exists(path):
        return []
    text = pathlib.Path(path).read_text()
    try:
        import yaml
        data = yaml.safe_load(text)
    except ImportError:
        try:
            data = json.loads(text)
        except ValueError:
            print('notes: PyYAML is not installed; notes ignored', file=sys.stderr)
            return []
    if isinstance(data, dict):
        data = data.get('entries', [])
    return [e for e in data or [] if isinstance(e, dict) and e.get('reason')]


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def reason_path(e):
    path = [p.strip() for p in re.split(r'\s*(?:>|›)\s*', str(e['reason'])) if p.strip()]
    for sub in as_list(e.get('subreason')):
        path += [p.strip() for p in re.split(r'\s*(?:>|›)\s*', str(sub)) if p.strip()]
    return path


def entries_for_view(entries, repo, base, head, notes_rel):
    """The notes entries that belong to the commits base..head (see .github/review/README.md)."""
    if not (base and head):
        return entries
    log = git(repo, 'log', '--format=%H%x09%s', f'{base}..{head}') or ''
    commits = [l.split('\t', 1) for l in log.splitlines() if '\t' in l]
    old = git(repo, 'show', f'{base}:{notes_rel}') or ''
    old_ids = set(re.findall(r'^\s*-?\s*id:\s*["\']?([^"\'\n#]+?)["\']?\s*(?:#.*)?$', old, re.M))
    keep = []
    for e in entries:
        c = str(e.get('commit', '')).strip()
        if not c or c.lower() in ('unreleased', 'next', 'pending'):
            if str(e.get('id', '')).strip() not in old_ids:
                keep.append(e)
            continue
        ok = False
        for sha, subj in commits:
            if (re.fullmatch(r'[0-9a-f]{7,40}', c) and sha.startswith(c)) or subj.strip().lower().startswith(c.lower()):
                ok = True
                break
        if ok:
            keep.append(e)
    return keep


def rule_matches(rule, s, ctx):
    """Does one match rule (a dict, all of whose keys must hold) select slide s?"""
    if isinstance(rule, str):
        rule = {'text': rule}
    checks = 0
    blob_all = s['_norm_all']
    for key in ('text', 'texts'):
        if key in rule:
            checks += 1
            if not any(norm(t) and norm(t) in blob_all for t in as_list(rule[key])):
                return False
    if 'added' in rule:
        checks += 1
        if not any(norm(t) and norm(t) in s['_norm_add'] for t in as_list(rule['added'])):
            return False
    if 'deleted' in rule:
        checks += 1
        if not any(norm(t) and norm(t) in s['_norm_del'] for t in as_list(rule['deleted'])):
            return False
    if 'file' in rule:
        checks += 1
        chaps = {ctx['file_chapter'].get(f) for f in as_list(rule['file'])} - {None}
        if not chaps or s.get('_chapter') not in chaps:
            return False
    if 'chapter' in rule:
        checks += 1
        if str(s.get('_chapter')) not in {str(c) for c in as_list(rule['chapter'])}:
            return False
    if 'section' in rule:
        checks += 1
        nums = [n for _, n, _ in s.get('_loc', []) if n]
        if not any(any(n == str(sec) or n.startswith(str(sec) + '.') for n in nums) for sec in as_list(rule['section'])):
            return False
    if 'float' in rule:
        checks += 1
        if not s.get('float') or not any(fnmatch.fnmatchcase(s['float'], str(f)) for f in as_list(rule['float'])):
            return False
    if 'figure' in rule:
        checks += 1
        ok = False
        for f in as_list(rule['figure']):
            stem = re.sub(r'\.(pdf|png|jpe?g|tex)$', '', str(f).removeprefix('Figures/'))
            if s.get('file') and re.sub(r'\.(pdf|png|jpe?g|tex)$', '', s['file'].removeprefix('Figures/')) == stem:
                ok = True
            num = ctx['figure_float'].get(stem)
            if num and s.get('float') == num:
                ok = True
        if not ok:
            return False
    if 'label' in rule:
        checks += 1
        ok = False
        for lab in as_list(rule['label']):
            num = ctx['labels'].get(lab)
            if not num:
                continue
            kind = 'Table' if lab.upper().startswith('TAB') else 'Figure'
            if s.get('float') == f'{kind} {num}':
                ok = True
            nums = [n for _, n, _ in s.get('_loc', []) if n]
            if not lab.upper().startswith(('FIG', 'TAB', 'EQ')) and any(n == num or n.startswith(num + '.') for n in nums):
                ok = True
        if not ok:
            return False
    if 'pages' in rule:
        checks += 1
        lo, _, hi = str(rule['pages']).partition('-')
        if not any(int(lo) <= p <= int(hi or lo) for p in s['pages']):
            return False
    if 'kind' in rule:
        checks += 1
        if s['kind'] != rule['kind']:
            return False
    return checks > 0


# ----------------------------------------------------------------------------------------------- view
def build_view(spec, args, repo, head_labels, entries, notes_rel):
    vid = spec['id']
    prefix = spec.get('prefix') or vid[:1].upper()
    doc = pymupdf.open(spec['pdf'])
    head_rev, base_rev = spec.get('head'), spec.get('base')
    sources = source_files(repo, head_rev) if repo else {}
    subsubs = subsub_titles(sources)
    marks = outline(doc, subsubs)
    labels = dict(head_labels)
    view_labels = read_aux([spec['aux']]) if spec.get('aux') else {}
    for k, v in view_labels.items():
        labels.setdefault(k, v)

    # ---- text regions
    raw = []
    infos = {}
    for page in doc:
        rs = regions(page)
        if not rs:
            continue
        info = infos[page.number] = PageInfo(page)
        for r in rs:
            r['page'] = page.number
            r['float'] = info.float_of(r['y0'], r['y1'])
            r['loc'] = location(marks, page.number, r['y0'])
            r['ctx'] = line_text(page, r['y0'], r['y1'])
            raw.append(r)

    # ---- group: same float on one page; and over a page break in the same section
    groups = []
    for r in raw:
        if groups:
            last = groups[-1][-1]
            same_loc = [l[:2] for l in last['loc']] == [l[:2] for l in r['loc']]
            if r['page'] == last['page'] and r['float'] and r['float'] == last['float']:
                groups[-1].append(r)
                continue
            if r['page'] == last['page'] + 1 and same_loc and r['float'] == last['float']:
                li, ri = infos[last['page']], infos[r['page']]
                last_on_page = not any(x['page'] == last['page'] and x['y0'] > last['y0'] for x in raw)
                first_on_page = not any(x['page'] == r['page'] and x['y0'] < r['y0'] for x in raw)
                if last_on_page and first_on_page and last['y1'] > li.bottom - 70 and r['y0'] < ri.top + 70:
                    groups[-1].append(r)
                    continue
        groups.append([r])

    slides = []
    for g in groups[:MAX_SLIDES]:
        parts = []
        # several bands on one page (same float) become one crop spanning them
        for pg in sorted({r['page'] for r in g}):
            rs = [r for r in g if r['page'] == pg]
            y0, y1 = min(r['y0'] for r in rs), max(r['y1'] for r in rs)
            if g[0]['float'] and g[0]['float'].split()[0] in ('Figure', 'Table'):
                cap = [c for c in infos[pg].captions if f'{c[0]} {c[1]}' == g[0]['float']]
                if cap:
                    y0, y1 = min(y0, cap[0][2]), max(y1, cap[0][3])
            parts.append(dict(page=pg + 1, img=render_band(doc[pg], y0, y1), y=round(y0, 1), y1=round(y1, 1),
                              ph=round(doc[pg].rect.height, 1)))     # band in PDF points from the top, for the PDF views
        add = clean(sum((r['add'] for r in g), []))
        dele = clean(sum((r['dele'] for r in g), []))
        ctx = ' '.join(r['ctx'] for r in g)
        loc = g[0]['loc']
        slides.append(dict(kind='text', pages=[p['page'] for p in parts], parts=parts, float=g[0]['float'],
                           loc=loc_text(loc), _loc=loc, add=add, dele=dele, _key=(g[0]['page'], g[0]['y0']),
                           _norm_add=norm(add), _norm_del=norm(dele), _norm_all=norm(add + ' ' + dele + ' ' + ctx),
                           _chapter=next((n for l, n, _ in loc if l == 1), None)))

    # ---- figure files that changed
    figure_float = {}
    if repo and base_rev and head_rev:
        flts = floats_in(sources)
        fig_texts = {}
        names = git(repo, 'diff', '--name-status', '-M', f'{base_rev}...{head_rev}', '--', 'Figures/') or ''
        changed = []
        for line in names.splitlines():
            f = line.split('\t')
            if len(f) < 2:
                continue
            st, path = f[0][0], f[-1]
            old_path = f[1] if st == 'R' else path
            if path.lower().endswith(IMG_EXT + TEXT_EXT):
                changed.append((st, old_path, path))
        # which floats reference each file (directly, or through a Figures/*.tex that includes it)
        tex_users = {}
        for t in (git(repo, 'ls-tree', '-r', '--name-only', head_rev, '--', 'Figures') or '').split():
            if t.endswith('.tex'):
                body = git(repo, 'show', f'{head_rev}:{t}') or ''
                for ref in figure_refs(body):
                    tex_users.setdefault(ref, set()).add(re.sub(r'\.tex$', '', t.removeprefix('Figures/')))
        base_doc = None
        if spec.get('base_pdf') and os.path.exists(spec['base_pdf']):
            base_doc = pymupdf.open(spec['base_pdf'])
        base_labels = read_aux([spec['base_aux']]) if spec.get('base_aux') else {}
        for st, old_path, path in changed:
            rel = path.removeprefix('Figures/')
            stem = re.sub(r'\.(pdf|png|jpe?g|tex)$', '', rel)
            stems = {stem} | tex_users.get(stem, set())
            label = num = None
            for kind, labs, body, fname in flts:
                if stems & figure_refs(body) and labs:
                    label = labs[0]
                    num = labels.get(label)
                    if num:
                        num = f'{"Table" if kind == "table" else "Figure"} {num}'
                    break
            if num:
                figure_float[stem] = num
            before = after = None
            note = ''
            if path.lower().endswith(IMG_EXT):
                if st != 'A':
                    b = git(repo, 'show', f'{base_rev}:{old_path}', binary=True)
                    before = render_file(b, old_path) if b else None
                if st != 'D':
                    b = git(repo, 'show', f'{head_rev}:{path}', binary=True)
                    after = render_file(b, path) if b else None
            else:
                note = 'A TikZ/LaTeX figure: cropped from the old and new PDFs.'
                if num:
                    hit = find_caption(doc, num)
                    if hit:
                        after = render_clip(*hit)
                    blab = base_labels.get(label) if label else None
                    if base_doc is not None and blab:
                        hit = find_caption(base_doc, f'{num.split()[0]} {blab}')
                        if hit:
                            before = render_clip(*hit)
                if before is None and after is None:
                    continue
            if before is None and after is None:
                continue
            # place the slide next to the text changes of the page where the figure is
            key = (10 ** 6, 0)
            loc = []
            if num:
                pos = None
                for p in doc:
                    info = infos.get(p.number) or None
                    caps = info.captions if info else PageInfo(p).captions
                    for k, n, cy0, cy1 in caps:
                        if f'{k} {n}' == num:
                            pos = (p.number, cy0)
                            break
                    if pos:
                        break
                if pos:
                    key = (pos[0], pos[1] + 0.5)
                    loc = location(marks, pos[0], pos[1])
            at = dict(page=pos[0] + 1, y=round(pos[1], 1), ph=round(doc[pos[0]].rect.height, 1)) if num and pos else None
            slides.append(dict(kind='figure', file=path, status={'A': 'added', 'D': 'deleted'}.get(st, 'modified'),
                               before=before, after=after, float=num, label=label, note=note, at=at,
                               pages=[key[0] + 1] if key[0] < 10 ** 6 else [], loc=loc_text(loc), _loc=loc, _key=key,
                               add='', dele='', _norm_add='', _norm_del='', _norm_all=norm(path),
                               _chapter=(num.split()[1].split('.')[0] if num else None)))

    slides.sort(key=lambda s: s['_key'])

    # ---- reasons
    titles = chapter_titles(sources)
    toc_chapters = {norm(t): n for _, _, lvl, n, t in marks if lvl == 1 and n}
    file_chapter = {}
    for f, t in titles.items():
        if f.endswith('#short'):
            continue
        n = toc_chapters.get(norm(t)) or toc_chapters.get(norm(titles.get(f + '#short', '')))
        if n:
            file_chapter[f] = n
    mctx = dict(file_chapter=file_chapter, figure_float=figure_float, labels=labels)
    mine = entries_for_view(entries, repo, base_rev, head_rev, notes_rel) if repo else entries
    used = {}
    for i, s in enumerate(slides):
        s['id'] = f'{prefix}{i + 1:03d}'
        hits = []
        for e in mine:
            if any(rule_matches(r, s, mctx) for r in as_list(e.get('match'))):
                hits.append(e)
        s['reasons'] = [dict(path=reason_path(e), id=str(e.get('id', '')), summary=e.get('summary', ''),
                             commit=str(e.get('commit', ''))) for e in hits] or \
                       [dict(path=['Other / unclassified'], id='', summary='', commit='')]
        for e in hits:
            used[str(e.get('id'))] = used.get(str(e.get('id')), 0) + 1
        s['search'] = (' '.join(s['loc']) + ' ' + (s.get('float') or '') + ' ' + s.get('file', '') + ' ' +
                       s['add'][:400] + ' ' + s['dele'][:400]).lower()
        for k in [k for k in s if k.startswith('_')] + ['add', 'dele']:
            s.pop(k, None)
    unused = [str(e.get('id')) for e in mine if str(e.get('id')) not in used]
    n_text = sum(s['kind'] == 'text' for s in slides)
    print(f'view {vid}: {n_text} text slides, {len(slides) - n_text} figure slides, '
          f'{len(mine)} notes entries ({len(unused)} matched nothing: {", ".join(unused[:12])})')

    # ---- the diff PDF, to embed: the whole PDF when it fits (page numbers stay the thesis's: emb_pages lists
    # the original page of each embedded page; diff_pages the pages that hold a slide)
    want = set()
    for s in slides:
        want.update(s['pages'])
        want.update(p['page'] for p in s.get('parts', []))
        if s.get('at'):
            want.add(s['at']['page'])
    diff_pages = sorted(p for p in want if 1 <= p <= len(doc))
    sub, how, emb_pages = embed_pdf(spec['pdf'], diff_pages, args.embed_pdf_mb)
    if sub:
        print(f'view {vid}: embedded PDF of {len(emb_pages)} of {len(doc)} pages, {len(sub) / 1e6:.1f} MB '
              f'({len(sub) * 4 / 3e6:.1f} MB as base64; {how})')
    else:
        print(f'view {vid}: PDF not embedded ({how}); the panel asks for the downloaded file', file=sys.stderr)
    psz = [[round(doc[p - 1].rect.width, 1), round(doc[p - 1].rect.height, 1)] for p in emb_pages]
    return dict(id=vid, label=spec.get('label', vid), base=base_rev or '', head=head_rev or '',
                pdf_url=spec.get('pdf_url', ''), pdf_name=spec.get('pdf_name') or os.path.basename(spec['pdf']),
                pages=len(doc), slides=slides, unused=unused, diff_pages=diff_pages,
                sub_pages=emb_pages if sub else [], sub_how=how if sub else '', psz=psz if sub else [], _pdf=sub)


# ----------------------------------------------------------------------------------------------- main
def parse_view(s):
    spec = {}
    for kv in s.split(','):
        if '=' in kv:
            k, v = kv.split('=', 1)
            spec[k.strip()] = v.strip()
    if 'id' not in spec or 'pdf' not in spec:
        raise SystemExit(f'--view needs at least id= and pdf=: {s}')
    return spec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True)
    ap.add_argument('--view', action='append', required=True, help='id=..,label=..,pdf=..,base=..,head=..,aux=..,base_pdf=..,base_aux=..,pdf_url=..,pdf_name=..')
    ap.add_argument('--repo', default='.')
    ap.add_argument('--notes', default='.github/review/notes.yml')
    ap.add_argument('--aux', action='append', default=[], help='.aux file or directory of the head build (repeatable)')
    ap.add_argument('--pr', default='')
    ap.add_argument('--slug', default=os.environ.get('GITHUB_REPOSITORY', ''))
    ap.add_argument('--sha', default='')
    ap.add_argument('--title', default='Thesis changes')
    ap.add_argument('--embed-pdf-mb', type=float, default=15,
                    help='largest diff PDF to embed per view, MB before base64 (whole PDF, its images downsampled if needed, else only the pages with slides); 0: none')
    ap.add_argument('--stats', default='', help='write "main=12 prev=3" (slides per view) to this file')
    args = ap.parse_args()

    repo = args.repo if args.repo and git(args.repo, 'rev-parse', '--git-dir') else None
    head_labels = read_aux(args.aux)
    entries = load_notes(args.notes)
    notes_rel = os.path.relpath(args.notes, args.repo) if repo else args.notes
    views = []
    for v in args.view:
        spec = parse_view(v)
        if not os.path.exists(spec['pdf']):
            print(f'view {spec["id"]}: {spec["pdf"]} not found, skipped', file=sys.stderr)
            continue
        views.append(build_view(spec, args, repo, head_labels, entries, notes_rel))
    if not views:
        raise SystemExit('no view could be built')
    pdfs = {v['id']: v.pop('_pdf') for v in views}
    data = dict(title=args.title, pr=args.pr, slug=args.slug, sha=args.sha or views[0]['head'],
                built=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'), views=views)
    if args.out.endswith('.json'):       # for debugging: the data without the page
        pathlib.Path(args.out).write_text(json.dumps(data, indent=1))
        return
    template = (pathlib.Path(__file__).parent / 'review_template.html').read_text(encoding='utf-8')
    payload = json.dumps(data, separators=(',', ':')).replace('</', '<\\/')
    # each PDF in a script element of its own, not in the JSON: decoded only when needed (base64 has no '<')
    blobs = ''.join(f'<script type="application/pdf;base64" id="pdf-{html.escape(k)}">{base64.b64encode(b).decode()}</script>\n'
                    for k, b in pdfs.items() if b)
    out = template.replace('__TITLE__', html.escape(args.title)).replace('__DATA__', payload).replace('__PDFS__', blobs)
    pathlib.Path(args.out).write_text(out, encoding='utf-8')
    if args.stats:
        pathlib.Path(args.stats).write_text(' '.join(f'{v["id"]}={len(v["slides"])}' for v in views))
    total = sum(len(v['slides']) for v in views)
    print(f'{total} slides in {len(views)} view(s) -> {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
