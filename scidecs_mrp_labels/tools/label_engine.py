# -*- coding: utf-8 -*-
"""Draws one label as a list of simple shapes, in millimetres from the top-left corner.

The same list becomes the PDF and the on-screen preview, so what is previewed is what is printed. The PDF is
written directly at its real size: no HTML-to-PDF engine, no scaling, and the barcodes are vector bars.
This file knows nothing about Odoo records.
"""
import io

from markupsafe import Markup, escape
from reportlab.graphics import shapes
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from odoo.tools.misc import file_path

REGULAR, BOLD = "ScidecsLabel", "ScidecsLabel-Bold"
FONT_FILES = {
    REGULAR: "web/static/fonts/google/Roboto/Roboto-Regular.ttf",
    BOLD: "web/static/fonts/google/Roboto/Roboto-Bold.ttf",
}
PT = 25.4 / 72.0  # one point in millimetres
LINE = 1.18  # line height, in font sizes
X_HEIGHT = 0.528  # height of a small letter in Roboto, in font sizes
CAP_HEIGHT = 0.711  # height of a capital or a numeral
MAX_MODULE = 0.40  # widest bar unit drawn, in mm
MIN_MODULE = {"EAN13": 0.249, "EAN8": 0.249, "Code128": 0.19, "QR": 0.25}
QUIET = {"EAN13": (11, 7), "EAN8": (7, 7), "Code128": (10, 10)}


def fonts():
    """Register the label font (it ships with Odoo and has the rupee sign)."""
    for name, path in FONT_FILES.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, file_path(path)))


def text_width(text, size, bold=False):
    """Width in mm of ``text`` at ``size`` points."""
    return pdfmetrics.stringWidth(text, BOLD if bold else REGULAR, size) * PT


def unprintable(text):
    """Characters the label font has no shape for."""
    fonts()
    glyphs = pdfmetrics.getFont(REGULAR).face.charToGlyph
    return sorted({c for c in text or "" if not c.isspace() and ord(c) not in glyphs})


def clean(text):
    missing = set(unprintable(text))
    return " ".join("".join("?" if c in missing else c for c in str(text or "")).split())


def wrap(text, size, width, bold=False):
    lines, current = [], ""
    for word in text.split(" "):
        candidate = "%s %s" % (current, word) if current else word
        if text_width(candidate, size, bold) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        while text_width(word, size, bold) > width and len(word) > 1:
            cut = len(word) - 1
            while cut > 1 and text_width(word[:cut], size, bold) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    return lines + ([current] if current else [])


# ---------------------------------------------------------------- barcodes
def _valid_ean(value, length):
    """True for ``length`` digits that end in the right check digit. Odoo's own check refuses a leading 0."""
    if len(value) != length or not (value.isascii() and value.isdigit()):
        return False
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(reversed(value)))
    return total % 10 == 0


def pick_symbology(kind, value):
    """(symbology, value) for the template's barcode type; EAN only with a valid check digit."""
    value = (value or "").strip()
    if not value or kind == "none":
        return None, value
    if kind == "qr":
        return "QR", value
    if kind in ("auto", "ean13"):
        if _valid_ean(value, 12):
            return "EAN13", "0" + value  # UPC-A is an EAN-13 that starts with 0
        if _valid_ean(value, 13):
            return "EAN13", value
        if _valid_ean(value, 8):
            return "EAN8", value
    return "Code128", value


def _rects(node, found):
    for child in getattr(node, "contents", []):
        if isinstance(child, shapes.Rect):
            if child.fillColor is not None and child.width and child.height:
                found.append((child.x, child.y, child.width, child.height))
        elif isinstance(child, shapes.Group):
            _rects(child, found)
        elif not isinstance(child, shapes.Shape) or hasattr(child, "draw"):
            _rects(child.draw(), found)
    return found


def bars(symbology, value):
    """(modules wide, [(x, width)]) for a linear code, one unit per module, without quiet zones."""
    drawing = createBarcodeDrawing(symbology, value=value, barWidth=1, barHeight=10, humanReadable=False, quiet=False)
    rects = _rects(drawing, [])
    left = min(r[0] for r in rects)
    right = max(r[0] + r[2] for r in rects)
    return right - left, [(r[0] - left, r[2]) for r in rects]


def qr_squares(value):
    """(modules wide, [(x, y, w, h)]) for a QR code, y from the top, without the quiet zone."""
    drawing = createBarcodeDrawing("QR", value=value, barWidth=1000, barHeight=1000, barBorder=0, barLevel="M")
    widget = drawing.contents[0]
    rects = _rects(drawing, [])
    count = widget.qr.getModuleCount()
    unit = 1000.0 / count
    return count, [(round(x / unit), count - round((y + h) / unit), round(w / unit), round(h / unit))
                   for x, y, w, h in rects]


def _snap(module, dpi):
    """Largest bar unit made of whole printer dots."""
    if not dpi:
        return module
    dot = 25.4 / dpi
    return max(int(module / dot + 1e-6), 1) * dot


# ---------------------------------------------------------------- layout
class Label:
    """The shapes of one label, and what went wrong while fitting them."""

    def __init__(self, width, height):
        self.width, self.height = width, height
        self.shapes = []  # ("text", x, baseline, size_pt, bold, text) or ("rect", x, y, w, h) or ("frame",)
        self.dropped = []  # names of the blocks that did not fit
        self.size = 0  # font size used, in points
        self.symbology = None
        self.module = 0
        self.barcode_error = None  # "invalid", "tight" or None

    def text(self, x, y, size, text, bold=False):
        self.shapes.append(("text", x, y, size, bold, text))

    def rect(self, x, y, w, h):
        self.shapes.append(("rect", x, y, w, h))


CELL_GAP = " " * 4  # between items that share a line


def _measure(blocks, size, width):
    """[(block, [lines], height)] for a font size. ``cells`` blocks share lines when they fit side by side."""
    result = []
    for block in blocks:
        points = size * block.get("scale", 1.0)
        if block.get("cells"):
            rows = []
            for cell in filter(None, block["cells"]):
                candidate = rows and CELL_GAP.join((rows[-1], cell))
                if rows and text_width(candidate, points, block.get("bold")) <= width:
                    rows[-1] = candidate
                else:
                    rows.append(cell)
            lines = []
            for row in rows:
                fits = text_width(row, points, block.get("bold")) <= width
                lines += [row] if fits else wrap(row, points, width, block.get("bold"))
        else:
            lines = wrap(block["text"], points, width, block.get("bold"))
        # Room above and below the net quantity, at least the height of its numerals.
        pad = points * PT * CAP_HEIGHT if block.get("clear") else 0.0
        result.append((block, lines, len(lines) * points * PT * LINE + 2 * pad, points, pad))
    return result


def layout(width, height, padding, blocks, barcode=None, font_size=7.0, min_font_size=5.5, dpi=0, frame=False):
    """Fit ``blocks`` and an optional ``barcode`` = {kind, value, height, human} on one label."""
    fonts()
    label = Label(width, height)
    if frame:
        label.shapes.append(("frame",))
    blocks = [dict(b, text=clean(b.get("text")), cells=[clean(c) for c in b.get("cells") or []]) for b in blocks]
    inner_w, inner_h = width - 2 * padding, height - 2 * padding
    text_w, text_h = inner_w, inner_h

    symbology, value = pick_symbology(barcode["kind"], barcode["value"]) if barcode else (None, "")
    if symbology:
        try:
            if symbology == "QR":
                count, squares = qr_squares(value)
                side = min(barcode["height"], inner_h, inner_w * (0.55 if blocks else 1.0))
                module = _snap(side / (count + 8.0), dpi)
                side = module * (count + 8.0)
                x0, y0 = width - padding - side, padding
                for x, y, w, h in squares:
                    label.rect(x0 + (x + 4) * module, y0 + (y + 4) * module, w * module, h * module)
                text_w = inner_w - side - 0.5
            else:
                count, stripes = bars(symbology, value)
                left, right = QUIET[symbology]
                module = _snap(min(inner_w / (count + left + right), MAX_MODULE), dpi)
                total = module * (count + left + right)
                human = max(min_font_size, min(font_size, 7.0)) if barcode.get("human") else 0
                human_h = human * PT * LINE
                bar_h = min(barcode["height"], inner_h) - human_h
                y0 = height - padding - human_h - bar_h
                x0 = padding + (inner_w - total) / 2.0 + left * module
                for x, w in stripes:
                    label.rect(x0 + x * module, y0, w * module, bar_h)
                if human:
                    shown = clean(value)
                    while text_width(shown, human) > inner_w and human > 3:
                        human -= 0.5
                    label.text(x0 + (count * module - text_width(shown, human)) / 2.0,
                               y0 + bar_h + human * PT * 0.95, human, shown)
                text_h = inner_h - human_h - bar_h - 0.8
            label.symbology, label.module = symbology, module
            if module < MIN_MODULE[symbology] or symbology != "QR" and total > inner_w + 0.01:
                label.barcode_error = "tight"
        except (ValueError, AttributeError, KeyError, IndexError):
            label.symbology, label.barcode_error = None, "invalid"
            text_w, text_h = inner_w, inner_h

    # Shrink the text down to the smallest allowed size, then leave whole blocks out, last first.
    size, minimum = float(font_size), min(float(min_font_size), float(font_size))
    fitted = _measure(blocks, size, text_w)
    while sum(m[2] for m in fitted) > text_h + 0.01 and size > minimum:
        size = max(size - 0.25, minimum)
        fitted = _measure(blocks, size, text_w)
    while fitted and sum(m[2] for m in fitted) > text_h + 0.01:
        label.dropped.insert(0, fitted.pop()[0]["name"])
    label.size = size
    y = padding
    for block, lines, _height, points, pad in fitted:
        y += pad
        for line in lines:
            label.text(padding, y + points * PT * 0.92, points, line, bool(block.get("bold")))
            y += points * PT * LINE
        y += pad
    return label


# ---------------------------------------------------------------- output
def to_svg(label, max_px=460):
    """Inline SVG for the preview. ``textLength`` keeps the widths of the printed font."""
    k = 10.0  # drawing units per mm: browsers round very small font sizes
    scale = min(max_px / label.width, 10.0)
    out = [Markup(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.1f %.1f" width="%d" height="%d" '
        'style="background:#fff;border:1px solid #ced4da;border-radius:4px;max-width:100%%;height:auto;" role="img">'
        ) % (label.width * k, label.height * k, label.width * scale, label.height * scale)]
    for shape in label.shapes:
        if shape[0] == "rect":
            out.append(Markup('<rect x="%.3f" y="%.3f" width="%.3f" height="%.3f" fill="#000"/>')
                       % tuple(v * k for v in shape[1:]))
        elif shape[0] == "text":
            _kind, x, y, size, bold, text = shape
            out.append(Markup(
                '<text x="%.2f" y="%.2f" font-size="%.2f" font-weight="%s" textLength="%.2f" '
                'lengthAdjust="spacingAndGlyphs" font-family="Roboto, Arial, sans-serif" fill="#000">%s</text>')
                % (x * k, y * k, size * PT * k, "700" if bold else "400", text_width(text, size, bold) * k,
                   escape(text.replace("  ", "\u00a0\u00a0"))))  # HTML would join the spaces between two items
        else:
            out.append(Markup('<rect x="1" y="1" width="%.1f" height="%.1f" fill="none" stroke="#000" stroke-width="2"/>')
                       % (label.width * k - 2, label.height * k - 2))
    out.append(Markup("</svg>"))
    return Markup("").join(out)


def _draw(canvas, label):
    """Draw on a canvas whose origin is the label's bottom-left corner."""
    canvas.setFillGray(0)
    for shape in label.shapes:
        if shape[0] == "rect":
            _kind, x, y, w, h = shape
            canvas.rect(x * mm, (label.height - y - h) * mm, w * mm, h * mm, stroke=0, fill=1)
        elif shape[0] == "text":
            _kind, x, y, size, bold, text = shape
            canvas.setFont(BOLD if bold else REGULAR, size)
            canvas.drawString(x * mm, (label.height - y) * mm, text)
        else:
            canvas.setLineWidth(0.4)
            canvas.rect(0.2 * mm, 0.2 * mm, (label.width - 0.4) * mm, (label.height - 0.4) * mm, stroke=1, fill=0)


def to_pdf(jobs, page, title="Labels", skip=0):
    """PDF bytes for ``jobs`` = [(label, copies)].

    ``page``: width, height, columns, rows, left, top, gap_h, gap_v (mm). ``skip`` leaves the first positions
    of the first page empty, for a sheet that is already partly used.
    """
    fonts()
    buffer = io.BytesIO()
    size = (page["width"] * mm, page["height"] * mm)
    canvas = Canvas(buffer, pagesize=size, pageCompression=1)
    canvas.setTitle(title)
    canvas.setCreator("MRP & Barcode Labels")
    # The print dialog must not shrink the page.
    canvas.setViewerPreference("PrintScaling", "None")
    per_page = page["columns"] * page["rows"]
    position = skip % per_page
    started = False
    for number, (label, copies) in enumerate(jobs):
        form = "label%d" % number
        canvas.beginForm(form, 0, 0, label.width * mm, label.height * mm)
        _draw(canvas, label)
        canvas.endForm()
        for _copy in range(copies):
            if started and position == 0:
                canvas.showPage()
            started = True
            row, column = divmod(position, page["columns"])
            x = page["left"] + column * (label.width + page["gap_h"])
            y = page["top"] + row * (label.height + page["gap_v"])
            canvas.saveState()
            canvas.translate(x * mm, (page["height"] - y - label.height) * mm)
            canvas.doForm(form)
            canvas.restoreState()
            position = (position + 1) % per_page
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()
