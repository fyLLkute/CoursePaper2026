"""Генератор .docx за «Вимогами та методичними вказівками щодо оформлення курсових робіт 2026».

Times New Roman 14 пт, інтервал 1,5, абзац 1,25 см (5 знаків), поля: верхнє, нижнє, ліве — 20 мм,
праве — 10 мм; номер сторінки вгорі праворуч, без номерів на титульній, анотації та змісті;
порожній рядок між заголовком і текстом; короткі тире; джерела в порядку згадування.
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, Emu

FONT = "Times New Roman"
TEXT_WIDTH_TW = 10205         # ширина тексту: 21 − 2 − 1 см = 18 см ≈ 10205 twip
BLANK = 21                    # «один вільний рядок» біля заголовків, пт (14 пт × 1,5)
CITE_RE = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)((?:,\s*с\.\s*[\d–-]+)?)\]")
LABEL_RE = re.compile(r"@(fig|tab):([\w-]+)@")   # посилання на рисунок/таблицю за міткою


def _set_fonts(rpr_parent, name=FONT):
    rpr = rpr_parent.get_or_add_rPr() if hasattr(rpr_parent, "get_or_add_rPr") else rpr_parent
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(a), name)


def _el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k), str(v))
    return e


class Builder:
    def __init__(self, labels=None, cite_map=None):
        """labels і cite_map — результати попереднього проходу (двопрохідне збирання)."""
        self.doc = Document()
        self.fig_no = {}
        self.tab_no = {}
        self.chapter = 0
        self.prefix = "0"
        self.labels = labels or {}          # мітка -> номер рисунка/таблиці (з першого проходу)
        self.new_labels = {}
        self.cite_map = cite_map or {}      # старий номер джерела -> новий (порядок згадування)
        self.cite_order = []
        self._setup_page()
        self._setup_styles()
        self._setup_numbering()
        self.body = self.doc.element.body
        # прибрати порожній перший абзац шаблону
        for p in list(self.doc.paragraphs):
            p._p.getparent().remove(p._p)

    # ------------------------------------------------------------------ налаштування
    def _setup_page(self):
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        s.left_margin, s.right_margin = Cm(2.0), Cm(1.0)
        s.top_margin = s.bottom_margin = Cm(2.0)
        s.header_distance, s.footer_distance = Cm(1.0), Cm(1.25)
        # перша секція (титульна, анотація, зміст) — без номерів сторінок
        s.header.paragraphs[0].text = ""

    def numbered_section(self):
        """Нова секція з нової сторінки: номер угорі праворуч, нумерація наскрізна."""
        s = self.doc.add_section(WD_SECTION.NEW_PAGE)
        s.header.is_linked_to_previous = False
        hp = s.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hp.paragraph_format.first_line_indent = Cm(0)
        hp.paragraph_format.line_spacing = 1.0
        r = hp.add_run()
        r.font.size = Pt(14)
        self._field(r, "PAGE")
        self._after_section_break = True

    def _setup_styles(self):
        st = self.doc.styles
        # параметри за замовчуванням документа
        rpr_def = self.doc.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
        _set_fonts(rpr_def)
        for tag in ("w:sz", "w:szCs"):
            e = rpr_def.find(qn(tag))
            if e is None:
                e = OxmlElement(tag)
                rpr_def.append(e)
            e.set(qn("w:val"), "28")
        for tag in ("w:lang",):
            e = rpr_def.find(qn(tag))
            if e is None:
                e = OxmlElement(tag)
                rpr_def.append(e)
            e.set(qn("w:val"), "uk-UA")
            e.set(qn("w:eastAsia"), "uk-UA")
            e.set(qn("w:bidi"), "ar-SA")

        normal = st["Normal"]
        normal.font.name, normal.font.size = FONT, Pt(14)
        _set_fonts(normal.element)
        pf = normal.paragraph_format
        pf.line_spacing, pf.space_before, pf.space_after = 1.5, Pt(0), Pt(0)
        pf.first_line_indent = Cm(1.25)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        pf.widow_control = True

        for name, size, before, after, center, pb in (("Heading 1", 14, 0, BLANK, True, True),
                                                      ("Heading 2", 14, BLANK, BLANK, False, False)):
            h = st[name]
            h.font.name, h.font.size, h.font.bold = FONT, Pt(size), True
            h.font.italic = False
            h.font.color.rgb = None
            _set_fonts(h.element)
            rpr = h.element.get_or_add_rPr()
            color = rpr.find(qn("w:color"))
            if color is not None:
                color.set(qn("w:val"), "000000")
            for t in ("w:rFonts",):
                pass
            f = h.paragraph_format
            f.space_before, f.space_after = Pt(before), Pt(after)
            f.line_spacing = 1.5
            f.keep_with_next = True
            f.page_break_before = pb
            f.alignment = WD_ALIGN_PARAGRAPH.CENTER if center else WD_ALIGN_PARAGRAPH.LEFT
            f.first_line_indent = Cm(0) if center else Cm(1.25)
            # прибрати теми шрифтів, щоб не підставлявся Calibri Light
            fonts = rpr.find(qn("w:rFonts"))
            for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                if fonts is not None and fonts.get(qn(a)) is not None:
                    del fonts.attrib[qn(a)]

        from docx.enum.style import WD_STYLE_TYPE
        for name, sid, indent in (("toc 1", "TOC1", 0), ("toc 2", "TOC2", 0.75)):
            # Word впізнає стилі змісту за ім'ям «toc N» і ідентифікатором «TOCN»
            existing = [s for s in st if s.style_id == sid or s.name.lower() == name]
            for s in existing:
                s.element.getparent().remove(s.element)
            t = st.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            t.element.set(qn("w:styleId"), sid)
            t.base_style = normal
            t.element.append(_el("w:uiPriority", **{"w:val": 39}))
            t.font.name, t.font.size = FONT, Pt(14)
            f = t.paragraph_format
            f.line_spacing, f.space_before, f.space_after = 1.3, Pt(0), Pt(0)
            f.first_line_indent, f.left_indent = Cm(0), Cm(indent)
            f.alignment = WD_ALIGN_PARAGRAPH.LEFT
            ppr = t.element.get_or_add_pPr()
            tabs = _el("w:tabs")
            tabs.append(_el("w:tab", **{"w:val": "right", "w:pos": TEXT_WIDTH_TW, "w:leader": "dot"}))
            ppr.append(tabs)

    def _setup_numbering(self):
        """Маркований список «–» і нумерований «1)» як у зразку."""
        numbering = self.doc.part.numbering_part.element
        def abstract(aid, fmt, text, left, hanging):
            a = _el("w:abstractNum", **{"w:abstractNumId": aid})
            a.append(_el("w:multiLevelType", **{"w:val": "singleLevel"}))
            lvl = _el("w:lvl", **{"w:ilvl": 0})
            lvl.append(_el("w:start", **{"w:val": 1}))
            lvl.append(_el("w:numFmt", **{"w:val": fmt}))
            lvl.append(_el("w:lvlText", **{"w:val": text}))
            lvl.append(_el("w:lvlJc", **{"w:val": "left"}))
            ppr = _el("w:pPr")
            ppr.append(_el("w:ind", **{"w:left": left, "w:hanging": hanging}))
            lvl.append(ppr)
            rpr = _el("w:rPr")
            rpr.append(_el("w:rFonts", **{"w:ascii": FONT, "w:hAnsi": FONT, "w:cs": FONT, "w:eastAsia": FONT}))
            lvl.append(rpr)
            a.append(lvl)
            return a
        numbering.insert(0, abstract(90, "bullet", "–", 1069, 360))
        numbering.insert(1, abstract(91, "decimal", "%1)", 1109, 400))
        self._num_ids = {"bullet": 900, "decimal_base": 91}
        n = _el("w:num", **{"w:numId": 900})
        n.append(_el("w:abstractNumId", **{"w:val": 90}))
        numbering.append(n)
        self._next_num = 901

    # ------------------------------------------------------------------ допоміжне
    @staticmethod
    def _field(run, instr):
        r = run._r
        b = _el("w:fldChar", **{"w:fldCharType": "begin"})
        i = _el("w:instrText", **{"xml:space": "preserve"})
        i.text = instr
        s = _el("w:fldChar", **{"w:fldCharType": "separate"})
        t = _el("w:t")
        t.text = "1"
        e = _el("w:fldChar", **{"w:fldCharType": "end"})
        for x in (b, i, s, t, e):
            r.append(x)

    def _prep(self, text):
        """Короткі тире замість довгих, мітки {fig:x}/{tab:x} і перенумерація джерел."""
        text = text.replace("—", "–")
        text = LABEL_RE.sub(lambda m: self.labels.get(m.group(2), "?"), text)

        def cite(m):
            nums = []
            for part in re.split(r"\s*,\s*", m.group(1)):
                rng = re.split(r"\s*[–-]\s*", part)
                if len(rng) == 2:
                    nums += list(range(int(rng[0]), int(rng[1]) + 1))
                else:
                    nums.append(int(part))
            for n in nums:
                if n not in self.cite_order:
                    self.cite_order.append(n)
            new = sorted(self.cite_map.get(n, n) for n in nums)
            return "[" + ", ".join(map(str, new)) + m.group(2) + "]"
        return CITE_RE.sub(cite, text)

    def _runs(self, p, text, size=None, bold=None, italic=None, font=None):
        """Текст з розміткою **жирний** та *курсив*."""
        text = self._prep(text)
        for part in re.split(r"(\*\*[^*]+\*\*|(?<![*\w])\*[^*\s][^*]*\*(?![*\w]))", text):
            if not part:
                continue
            b, it = bold, italic
            if part.startswith("**") and part.endswith("**"):
                part, b = part[2:-2], True
            elif part.startswith("*") and part.endswith("*") and len(part) > 2:
                part, it = part[1:-1], True
            r = p.add_run(part)
            if b is not None:
                r.bold = b
            if it is not None:
                r.italic = it
            if size:
                r.font.size = Pt(size)
            if font:
                r.font.name = font
                _set_fonts(r._r, font)
        return p

    def par(self, text="", align=None, indent=True, bold=None, size=None, before=None, after=None,
            line=None, keep_next=False, left=None, page_break=False, italic=None):
        p = self.doc.add_paragraph()
        f = p.paragraph_format
        if align == "center":
            f.alignment, f.first_line_indent = WD_ALIGN_PARAGRAPH.CENTER, Cm(0)
        elif align == "left":
            f.alignment = WD_ALIGN_PARAGRAPH.LEFT
        elif align == "right":
            f.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if not indent:
            f.first_line_indent = Cm(0)
        if left is not None:
            f.left_indent = Cm(left)
        if before is not None:
            f.space_before = Pt(before)
        if after is not None:
            f.space_after = Pt(after)
        if line is not None:
            f.line_spacing = line
        if keep_next:
            f.keep_with_next = True
        if page_break:
            f.page_break_before = True
        self._runs(p, text, size=size, bold=bold, italic=italic)
        return p

    P = par

    def title(self, text):
        """Заголовок структурного елемента без нумерації (АНОТАЦІЯ, ЗМІСТ…), з нового аркуша."""
        p = self.par(text, align="center", bold=True, after=BLANK, page_break=True, keep_next=True)
        return p

    def h1(self, text, chapter=True):
        if chapter:
            self.chapter += 1
            self.prefix = str(self.chapter)
            self.fig_no[self.prefix] = 0
            self.tab_no[self.prefix] = 0
        return self.doc.add_paragraph(text.replace("—", "–"), style="Heading 1")

    def appendix(self, letter, title):
        """«ДОДАТОК А» посередині рядка, нижче — заголовок; нумерація рисунків/таблиць А.1."""
        self.prefix = letter
        self.fig_no[letter] = 0
        self.tab_no[letter] = 0
        p = self.doc.add_paragraph(style="Heading 1")
        p.add_run(f"ДОДАТОК {letter}")
        p.add_run().add_break()
        p.add_run(title)
        return p

    def h2(self, text):
        return self.doc.add_paragraph(text.replace("—", "–"), style="Heading 2")

    def h3(self, text):
        """Підзаголовок усередині підрозділу (без нумерації, не потрапляє до змісту)."""
        return self.par(text, bold=True, before=BLANK, after=6, keep_next=True, align="left")

    def bullets(self, items, numbered=False):
        if numbered:
            nid = self._next_num
            self._next_num += 1
            numbering = self.doc.part.numbering_part.element
            n = _el("w:num", **{"w:numId": nid})
            n.append(_el("w:abstractNumId", **{"w:val": 91}))
            ov = _el("w:lvlOverride", **{"w:ilvl": 0})
            ov.append(_el("w:startOverride", **{"w:val": 1}))
            n.append(ov)
            numbering.append(n)
        else:
            nid = 900
        out = []
        for i, it in enumerate(items):
            p = self.doc.add_paragraph(style="List Paragraph")
            f = p.paragraph_format
            f.first_line_indent = None
            f.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            f.line_spacing = 1.5
            ppr = p._p.get_or_add_pPr()
            numpr = _el("w:numPr")
            numpr.append(_el("w:ilvl", **{"w:val": 0}))
            numpr.append(_el("w:numId", **{"w:val": nid}))
            ppr.append(numpr)
            text = it
            if not text.rstrip().endswith((".", ";", ":")):
                text = text + (";" if i < len(items) - 1 else ".")
            self._runs(p, text)
            out.append(p)
        return out

    def figure(self, path, caption, width_cm=15.5, label=None):
        self.fig_no[self.prefix] = self.fig_no.get(self.prefix, 0) + 1
        num = f"{self.prefix}.{self.fig_no[self.prefix]}"
        for lb in ((label,) if isinstance(label, str) else (label or ())):
            self.new_labels[lb] = num
        p = self.doc.add_paragraph()
        f = p.paragraph_format
        f.alignment, f.first_line_indent = WD_ALIGN_PARAGRAPH.CENTER, Cm(0)
        f.space_before, f.space_after, f.line_spacing = Pt(6), Pt(3), 1.0
        f.keep_with_next = True
        p.add_run().add_picture(str(path), width=Cm(width_cm))
        self.par(f"Рисунок {num} – {caption}", align="center", after=BLANK)
        return num

    def next_fig(self):
        return f"{self.prefix}.{self.fig_no.get(self.prefix, 0) + 1}"

    def next_tab(self):
        return f"{self.prefix}.{self.tab_no.get(self.prefix, 0) + 1}"

    def table(self, caption, header, rows, widths_cm, align=None, font_size=11, label=None):
        self.tab_no[self.prefix] = self.tab_no.get(self.prefix, 0) + 1
        num = f"{self.prefix}.{self.tab_no[self.prefix]}"
        if label:
            self.new_labels[label] = num
        self.par(f"Таблиця {num} – {caption}", indent=False, align="left", before=6, after=3, keep_next=True)
        total = sum(widths_cm)
        tw = [int(TEXT_WIDTH_TW * w / total) for w in widths_cm]
        t = self.doc.add_table(rows=1 + len(rows), cols=len(header))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl = t._tbl
        tblpr = tbl.tblPr
        tblpr.append(_el("w:tblW", **{"w:w": sum(tw), "w:type": "dxa"}))
        borders = _el("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            borders.append(_el(f"w:{side}", **{"w:val": "single", "w:sz": 4, "w:space": 0, "w:color": "000000"}))
        tblpr.append(borders)
        tblpr.append(_el("w:tblLayout", **{"w:type": "fixed"}))
        mar = _el("w:tblCellMar")
        for side, v in (("top", 30), ("left", 80), ("bottom", 30), ("right", 80)):
            mar.append(_el(f"w:{side}", **{"w:w": v, "w:type": "dxa"}))
        tblpr.append(mar)
        grid = tbl.tblGrid
        for gc, w in zip(grid.findall(qn("w:gridCol")), tw):
            gc.set(qn("w:w"), str(w))
        for ri, row in enumerate([header] + rows):
            tr = t.rows[ri]
            trpr = tr._tr.get_or_add_trPr()
            trpr.append(_el("w:cantSplit"))
            if ri == 0:
                trpr.append(_el("w:tblHeader"))
            for ci, val in enumerate(row):
                cell = tr.cells[ci]
                tcpr = cell._tc.get_or_add_tcPr()
                tcpr.append(_el("w:tcW", **{"w:w": tw[ci], "w:type": "dxa"}))
                if ri == 0:
                    tcpr.append(_el("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": "F2F2F2"}))
                tcpr.append(_el("w:vAlign", **{"w:val": "center"}))
                p = cell.paragraphs[0]
                f = p.paragraph_format
                f.first_line_indent, f.line_spacing = Cm(0), 1.0
                f.space_before, f.space_after = Pt(1), Pt(1)
                # таблиця не розривається між сторінками (усі таблиці вміщаються на аркуш)
                f.keep_with_next = ri < len(rows)
                if ri == 0:
                    f.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    self._runs(p, str(val), size=font_size, bold=True)
                else:
                    a = (align or ["left"] * len(header))[ci]
                    f.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                                   "right": WD_ALIGN_PARAGRAPH.RIGHT}[a]
                    self._runs(p, str(val), size=font_size)
        # невеликий відступ після таблиці
        self.par("", line=1.0, after=0, size=8)
        return num

    def code(self, text, size=10):
        """Лістинг: Courier New, одинарний інтервал, у рамці."""
        t = self.doc.add_table(rows=1, cols=1)
        tblpr = t._tbl.tblPr
        tblpr.append(_el("w:tblW", **{"w:w": TEXT_WIDTH_TW, "w:type": "dxa"}))
        borders = _el("w:tblBorders")
        for side in ("top", "left", "bottom", "right"):
            borders.append(_el(f"w:{side}", **{"w:val": "single", "w:sz": 4, "w:space": 0, "w:color": "808080"}))
        tblpr.append(borders)
        mar = _el("w:tblCellMar")
        for side, v in (("top", 60), ("left", 120), ("bottom", 60), ("right", 120)):
            mar.append(_el(f"w:{side}", **{"w:w": v, "w:type": "dxa"}))
        tblpr.append(mar)
        cell = t.rows[0].cells[0]
        cell._tc.get_or_add_tcPr().append(_el("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": "F7F7F7"}))
        lines = text.strip("\n").split("\n")
        first = True
        for ln in lines:
            p = cell.paragraphs[0] if first else cell.add_paragraph()
            first = False
            f = p.paragraph_format
            f.first_line_indent, f.line_spacing = Cm(0), 1.0
            f.alignment = WD_ALIGN_PARAGRAPH.LEFT
            f.space_before = f.space_after = Pt(0)
            r = p.add_run((ln if ln else " ").replace("—", "–"))
            r.font.size = Pt(size)
            r.font.name = "Courier New"
            _set_fonts(r._r, "Courier New")
        self.par("", line=1.0, size=8)

    def listing_caption(self, text):
        return self.par(text, indent=False, align="left", before=6, after=3, keep_next=True)

    def page_break(self):
        p = self.doc.add_paragraph()
        p.add_run().add_break(WD_BREAK.PAGE)

    def toc(self):
        self.title("ЗМІСТ")
        p = self.doc.add_paragraph()
        r = p.add_run()
        fc1 = _el("w:fldChar", **{"w:fldCharType": "begin"})
        it = _el("w:instrText", **{"xml:space": "preserve"})
        it.text = 'TOC \\o "1-2" \\h \\z \\u'
        fc2 = _el("w:fldChar", **{"w:fldCharType": "separate"})
        t = _el("w:t")
        t.text = "Зміст оновлюється в Word: правою кнопкою → «Оновити поле»."
        fc3 = _el("w:fldChar", **{"w:fldCharType": "end"})
        for x in (fc1, it, fc2, t, fc3):
            r._r.append(x)

    def save(self, path):
        self.doc.core_properties.title = "Курсова робота"
        self.doc.core_properties.language = "uk-UA"
        self.doc.save(str(path))
