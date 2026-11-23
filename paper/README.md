# EPHEMO-6G manuscripts

> **Publication status: coming soon.** This paper is being prepared for submission to an
> IEEE journal, with a preprint on TechRxiv. Links will be added here once they are available:
> - TechRxiv preprint: *coming soon*
> - IEEE journal version: *coming soon*
>
> Until then, these sources are a working draft. Please cite the repository (see
> [`CITATION.cff`](../CITATION.cff)) rather than this draft.

One set of shared sections, three LaTeX drivers:

| Driver | What it is | Pages |
|---|---|---|
| `ieee_access/main.tex` | IEEE Access submission, on the official IEEE Access LaTeX template (`ieeeaccess.cls`) | 16 |
| `techrxiv/main.tex` | TechRxiv preprint of the same paper, with the IEEE preprint notice and no biography | 15 |
| `supplement/main.tex` | Supplementary material: RRC configuration example, learned-model figure, extra tables, real-constellation validation, real-city data, calibration study, field check, reproducibility | 6 |

`sections/*.tex` hold the text. `generated/*.tex` (tables and number macros) are written by
`scripts/make_tables.py` from `results/*.json`, so the tables and most numbers are not typed by hand.

Build: `python scripts/make_tables.py`, then compile a driver with pdflatex + bibtex from its
folder, or run `python scripts/package_papers.py OUT_DIR` and upload a folder to Overleaf.

The IEEE Access class, style, font and logo files are not included in this repository (the fonts
are proprietary). Download `ACCESS_latex_template_20240429.zip` from the IEEE Access
submission guidelines (ieeeaccess.ieee.org) and unzip its files into `ieee_access/` before
compiling that driver. It needs pdfLaTeX (the template's spot colour does not work with XeLaTeX).
