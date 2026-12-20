# Figures

One folder per chapter (e.g. `Figures/intro/`, `Figures/research1/`), referred to without the
`Figures/` prefix: `\includegraphics{research1/spectra.pdf}` (main.tex sets `\graphicspath{{Figures/}}`).

Prefer vector PDFs for plots. Make them 14 cm wide (the text width) or less, so their fonts are not rescaled.
When a figure file changes in a pull request, the review slide show shows it before and after.
