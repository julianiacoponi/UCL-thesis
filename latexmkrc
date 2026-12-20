# latexmk configuration. Read by both a local `latexmk` run and by Overleaf.
#
# The document needs LuaLaTeX: fontspec/\setmainfont, the emoji package and
# tikz-feynman will not work under pdfLaTeX. main.tex also carries the
# "% !TeX program = lualatex" magic comment, which is what Overleaf and
# VS Code / LaTeX-Workshop read; this file is what a bare `latexmk` reads.

$pdf_mode = 4;              # 4 = compile with lualatex
$dvi_mode = 0;
$postscript_mode = 0;

$bibtex_use = 2;            # run biber for biblatex, and clean its output
$max_repeat = 7;            # toc + lof + glossary + biblatex need several passes

# glossaries-extra is used in \makenoidxglossaries mode, so there is no
# makeglossaries/xindy call to configure -- the glossary is assembled from the
# .aux file on the following LaTeX pass, which $max_repeat allows for.

# Extra extensions for `latexmk -c` / `-C` to remove.
push @generated_exts, 'glg', 'glo', 'gls', 'glsdefs', 'acn', 'acr', 'alg',
                      'loa', 'lol', 'tdo', 'bbl', 'run.xml';
$clean_ext .= ' synctex.gz %R-blx.bib';

# ---------------------------------------------------------------------------
# Word count for the title page. Before compiling, texcount counts the words of
# the abstract, the impact statement and Chapters 1-6 (words of running text, headings
# and captions; equations, the rest of the front matter, appendices and bibliography
# excluded; Abstract/abstract.tex marks its dedication and acknowledgements %TC:ignore) and writes the total,
# with thousands separated by commas, to wordcount.aux, which main.tex \inputs
# (the .aux extension keeps the generated file out of git). No shell escape is
# needed, so this runs the same locally, in the GitHub Actions build (texcount
# ships with TeX Live) and on Overleaf. If texcount is missing the file is not
# written (an old one is removed) and the title page prints a placeholder.
# ---------------------------------------------------------------------------
{
    my @chapters = ('Abstract/abstract.tex', sort glob('Chapters/[1-6].tex'));
    my $count = '';
    if (@chapters) {
        my $files = join(' ', map { "\"$_\"" } @chapters);
        my $out = `texcount -utf8 -q -total $files 2>/dev/null`;
        if (!$? && $out =~ /Words in text:\s*(\d+)/) {
            $count = $1;
            $count += $1 if $out =~ /Words in headers:\s*(\d+)/;
            $count += $1 if $out =~ /Words outside text[^:]*:\s*(\d+)/;
        }
    }
    if (defined $count && $count ne '') {
        1 while $count =~ s/^(\d+)(\d{3})/$1,$2/;
        if (open(my $fh, '>', 'wordcount.aux')) {
            print $fh "% Written by latexmkrc (texcount on the abstract, impact statement and Chapters 1-6). Do not edit.\n";
            print $fh "\\def\\thesisWordCount{$count}\n";
            close($fh);
        }
    } else {
        unlink 'wordcount.aux';   # never leave a stale count behind
    }
}
