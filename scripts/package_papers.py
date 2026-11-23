# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Package the EPHEMO-6G manuscripts as flat, Overleaf-ready source folders.

Usage:
    python scripts/package_papers.py OUT_DIR [ieee_access|techrxiv|supplement|tvt|tvt_supplement ...]

For each manuscript, OUT_DIR/<name>/ receives main.tex (with flattened \\input paths),
preamble.tex, sections/, generated/, figures/ (only the PDFs used), references.bib and,
if it has been compiled, main.pdf. Upload the folder to Overleaf (or run pdflatex + bibtex)
to rebuild the 6G NTN paper without the rest of the repository.
"""

from __future__ import annotations

import os
import re
import shutil
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PAPER = os.path.join(ROOT, "paper")
TEMPLATE_EXT = (".cls", ".sty", ".bst", ".png", ".pfb", ".tfm", ".map", ".fd")


def flatten(tex: str) -> str:
    tex = tex.replace("\\input{../", "\\input{").replace("\\bibliography{../references}", "\\bibliography{references}")
    return tex


def package(name: str, out_root: str) -> None:
    src = os.path.join(PAPER, name)
    out = os.path.join(out_root, name)
    os.makedirs(out, exist_ok=True)
    for entry in os.listdir(out):  # empty the folder but keep it (it may be open in a shell or editor)
        p = os.path.join(out, entry)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    os.makedirs(os.path.join(out, "figures"))
    main = flatten(open(os.path.join(src, "main.tex"), encoding="utf-8").read())
    open(os.path.join(out, "main.tex"), "w", encoding="utf-8").write(main)
    pre = open(os.path.join(PAPER, "preamble.tex"), encoding="utf-8").read()
    pre = re.sub(r"\\graphicspath\{.*\}", r"\\graphicspath{{figures/}}", pre)
    open(os.path.join(out, "preamble.tex"), "w", encoding="utf-8").write(flatten(pre))
    for sub in ("sections", "sections_tvt", "generated"):
        if not os.path.isdir(os.path.join(PAPER, sub)):
            continue
        shutil.copytree(os.path.join(PAPER, sub), os.path.join(out, sub))
        for f in os.listdir(os.path.join(out, sub)):
            p = os.path.join(out, sub, f)
            with open(p, encoding="utf-8") as fh:
                text = flatten(fh.read())
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
    shutil.copy(os.path.join(PAPER, "references.bib"), out)
    used = set()
    for folder in (out, os.path.join(out, "sections"), os.path.join(out, "sections_tvt"), os.path.join(out, "generated")):
        if not os.path.isdir(folder):
            continue
        for f in os.listdir(folder):
            if f.endswith(".tex"):
                used |= set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}",
                                       open(os.path.join(folder, f), encoding="utf-8").read()))
    for fig in sorted(used):
        shutil.copy(os.path.join(ROOT, "figures", fig), os.path.join(out, "figures", fig))
    # journal template files placed next to main.tex (e.g. the IEEE Access class, fonts and logos)
    template = [f for f in os.listdir(src) if f.endswith(TEMPLATE_EXT) or f == "main.bbl"]
    for f in template:
        shutil.copy(os.path.join(src, f), os.path.join(out, f))
    pdf = os.path.join(src, "main.pdf")
    if os.path.exists(pdf):
        shutil.copy(pdf, os.path.join(out, "main.pdf"))
    print(f"{name}: {len(used)} figures, {len(template)} template files -> {out}")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    names = sys.argv[2:] or ["ieee_access", "techrxiv", "supplement", "tvt", "tvt_supplement"]
    for n in names:
        package(n, sys.argv[1])


if __name__ == "__main__":
    main()
