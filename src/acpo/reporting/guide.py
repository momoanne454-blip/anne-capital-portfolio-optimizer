"""Guide d'utilisation : conversion du Markdown (sous-ensemble simple) en PDF à la charte.

Syntaxe prise en charge : titres ``#``/``##``, paragraphes, listes à puces ``-``, listes
numérotées ``1.``, sous-listes indentées, ``**gras**`` et ``code`` en ligne.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from acpo import __version__
from acpo.reporting.pdf import BRAND, GREY, NAVY, _Styles

_ITEM = re.compile(r"^(\s*)(?:-|(\d+)\.)\s+(.*)$")


def _inline(text: str, bold_font: str) -> str:
    t = escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", rf'<font name="{bold_font}">\1</font>', t)
    return re.sub(r"`(.+?)`", r'<font name="Courier" size="8.5">\1</font>', t)


def guide_source() -> Path:
    """Guide en Markdown, empaqueté avec l'application."""
    from importlib import resources

    return Path(str(resources.files("acpo.resources").joinpath("docs",
                                                              "GUIDE_UTILISATEUR.md")))


def build_guide(markdown: Path, out: Path) -> Path:
    st = _Styles()
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = markdown.read_text(encoding="utf-8").splitlines()
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "Guide")
    story: list[Any] = [Spacer(1, 50 * mm), Paragraph(BRAND, st.cover_brand),
                        Spacer(1, 4 * mm),
                        Paragraph("ANNE CAPITAL PORTFOLIO OPTIMIZER", st.cover_sub),
                        Spacer(1, 16 * mm), Paragraph(escape(title), st.cover_title),
                        Spacer(1, 4 * mm), Paragraph(f"Version {__version__}", st.cover_sub),
                        PageBreak()]
    para: list[str] = []
    item: tuple[int, str | None, list[str]] | None = None

    def flush() -> None:
        nonlocal para, item
        if para:
            story.append(Paragraph(_inline(" ".join(para), st.bold), st.body))
            para = []
        if item is not None:
            depth, num, parts = item
            style = ParagraphStyle(f"li{depth}", parent=st.bullet,
                                   leftIndent=12 + 14 * depth, bulletIndent=2 + 14 * depth)
            story.append(Paragraph(_inline(" ".join(parts), st.bold), style,
                                   bulletText=f"{num}." if num else "•"))
            item = None

    for raw in lines:
        if raw.startswith("# "):
            continue
        if raw.startswith("## "):
            flush()
            story.append(Paragraph(_inline(raw[3:].strip(), st.bold), st.h1))
            continue
        if raw.startswith("### "):
            flush()
            story.append(Paragraph(_inline(raw[4:].strip(), st.bold), st.h2))
            continue
        if not raw.strip():
            flush()
            continue
        m = _ITEM.match(raw)
        if m:
            flush()
            item = (len(m.group(1)) // 2, m.group(2), [m.group(3).strip()])
        elif item is not None:
            item[2].append(raw.strip())
        else:
            para.append(raw.strip())
    flush()

    def page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, A4[1] - 14 * mm, A4[0], 14 * mm, stroke=0, fill=1)
        canvas.setFillColorRGB(1, 1, 1)
        canvas.setFont(st.bold, 9)
        canvas.drawString(18 * mm, A4[1] - 9 * mm, BRAND)
        canvas.setFont(st.reg, 8)
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 9 * mm,
                               f"ACPO {__version__} — {title}")
        canvas.setFillColor(GREY)
        canvas.setFont(st.reg, 7)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                      topMargin=24 * mm, bottomMargin=18 * mm, title=f"ACPO — {title}",
                      author=BRAND).build(story, onFirstPage=page, onLaterPages=page)
    return out


if __name__ == "__main__":  # pragma: no cover - utilisé par le script de construction
    import sys

    build_guide(guide_source(), Path(sys.argv[1]))
