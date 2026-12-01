"""Shared pieces of the printed reports: styles, the crest header, the footer, a striped table, Excel sheets."""
from __future__ import annotations

import base64
import io

from .daily import ACCENT, INK, LINE, MUTED, _fonts
from .texts import Words

STRIPE = '#F6F7F9'


class TextsWords(Words):
    """Words with a report's own texts on top of the shared ones."""

    def __init__(self, lang: str, texts: dict, club=None):
        super().__init__(lang)
        self.m = texts.get(self.lang) or texts['ru']
        self.m_ru = texts['ru']
        if club is not None:
            from football.services.thresholds import as_dict, for_club
            self.set_thresholds(as_dict(for_club(club)))

    def __call__(self, key, **kw):
        s = self.m.get(key) or self.m_ru.get(key)
        if s is None:
            return super().__call__(key, **kw)
        return s.format(**{**self.thv, **kw}) if '{' in s else s


def styles():
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle

    _fonts()
    C = colors.HexColor
    base = ParagraphStyle('b', fontName='FDC', fontSize=8.5, leading=10.5, textColor=C(INK))
    return {
        'base': base,
        'small': ParagraphStyle('s', parent=base, fontSize=7.5, leading=9.5, textColor=C(MUTED)),
        'bold': ParagraphStyle('bb', parent=base, fontName='FDC-B'),
        'right': ParagraphStyle('r', parent=base, alignment=2),
        'th': ParagraphStyle('th', parent=base, fontName='FDC-B', fontSize=7.5, leading=9.5, textColor=C(MUTED)),
        'th_r': ParagraphStyle('thr', parent=base, fontName='FDC-B', fontSize=7.5, leading=9.5, textColor=C(MUTED), alignment=2),
        'h1': ParagraphStyle('h1', parent=base, fontName='FDC-B', fontSize=18, leading=21),
        'h2': ParagraphStyle('h2', parent=base, fontName='FDC-B', fontSize=11, leading=14),
        'big': ParagraphStyle('big', parent=base, fontName='FDC-B', fontSize=17, leading=20),
    }


def header(st, width, logo_data: str, kicker: str, title: str, sub: str, club: str):
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, Table, TableStyle

    logo = None
    if logo_data:
        try:
            logo = Image(io.BytesIO(base64.b64decode(logo_data.split(',', 1)[1])), width=16 * mm, height=16 * mm, kind='proportional')
        except Exception:
            logo = None
    lw = 19 * mm if logo else 0.1
    head = Table([[logo or '', [Paragraph(kicker, st['small']), Paragraph(title, st['h1']), Paragraph(sub, st['small'])],
                   Paragraph(club, st['bold'].clone('club', alignment=2))]],
                 colWidths=[lw, width - lw - 50 * mm, 50 * mm])
    head.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                              ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
    return head


def tiles(st, width, items):
    """items: [(label, value, sub)] → a row of boxed numbers."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    C = colors.HexColor
    row = [[Paragraph(lbl, st['small']), Paragraph(val, st['big']), Paragraph(sub or '', st['small'])] for lbl, val, sub in items]
    t = Table([row], colWidths=[width / len(items)] * len(items))
    t.setStyle(TableStyle([('BOX', (i, 0), (i, 0), 0.6, C(LINE)) for i in range(len(items))] +
                          [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 0), (-1, -1), 6), ('BACKGROUND', (0, 0), (-1, -1), C(STRIPE))]))
    return t


def table(body, width, fractions, extra=(), rule_rows=()):
    """A report table: header rule, hairlines, zebra rows; `rule_rows` get a strong line above (e.g. keepers)."""
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    C = colors.HexColor
    t = Table(body, colWidths=[width * f for f in fractions], repeatRows=1)
    style = [('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -1), 0.3, C(LINE)),
             ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('TOPPADDING', (0, 0), (-1, -1), 3),
             ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3)]
    style += [('BACKGROUND', (0, i), (-1, i), C(STRIPE)) for i in range(2, len(body), 2)]
    style += [('LINEABOVE', (0, i), (-1, i), 0.8, C(INK)) for i in rule_rows]
    t.setStyle(TableStyle(style + list(extra)))
    return t


def build_pdf(story, w, title: str, generated: str, landscape_page=False) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate

    C = colors.HexColor
    size = landscape(A4) if landscape_page else A4
    page_w, page_h = size
    margin = 13 * mm

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('FDC', 7)
        canvas.setFillColor(C(MUTED))
        canvas.drawString(margin, 7 * mm, f"Football Data Center.  {w('generated', t=generated)}")
        canvas.drawRightString(page_w - margin, 7 * mm, w('page', n=doc.page))
        canvas.setFillColor(C(ACCENT))
        canvas.rect(margin, page_h - 8 * mm, 18 * mm, 1.2 * mm, stroke=0, fill=1)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=margin, rightMargin=margin, topMargin=12 * mm,
                            bottomMargin=13 * mm, title=title, author='Football Data Center')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def page_width(landscape_page=False) -> float:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm
    return (landscape(A4) if landscape_page else A4)[0] - 26 * mm


def sheet(wb, title: str, header: list, rows: list[list], first=False, caption: str | None = None, wide_col: int = 2):
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    ws = wb.active if first else wb.create_sheet()
    ws.title = title[:30]
    top = 1
    if caption:
        ws['A1'] = caption
        ws['A1'].font = Font(bold=True, size=14)
        top = 3
    for c, h in enumerate(header, start=1):
        ws.cell(row=top, column=c, value=h).font = Font(bold=True)
    for i, r in enumerate(rows, start=top + 1):
        for c, v in enumerate(r, start=1):
            ws.cell(row=i, column=c, value=v)
    for c in range(1, len(header) + 1):
        ws.column_dimensions[get_column_letter(c)].width = 24 if c == wide_col else 11
    return ws


def xlsx_bytes(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
