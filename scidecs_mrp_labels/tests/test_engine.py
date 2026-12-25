# -*- coding: utf-8 -*-
import io
from decimal import Decimal

from odoo.tests import TransactionCase, tagged
from odoo.tools.pdf import PdfFileReader

from ..tools import label_engine as engine
from ..tools import rules

PAGE = {"width": 50.0, "height": 25.0, "columns": 1, "rows": 1, "left": 0.0, "top": 0.0, "gap_h": 0.0, "gap_v": 0.0}


@tagged("post_install", "-at_install")
class TestLabelEngine(TransactionCase):

    def _pages(self, content):
        reader = PdfFileReader(io.BytesIO(content))
        return [(float(p.mediabox[2]) / 72 * 25.4, float(p.mediabox[3]) / 72 * 25.4) for p in reader.pages]

    def test_net_quantity(self):
        cases = {(500, "g"): "500 g", (0.5, "kg"): "500 g", (1500, "g"): "1.5 kg", (1, "kg"): "1 kg",
                 (0.75, "l"): "750 ml", (2, "l"): "2 L", (1000, "ml"): "1 L", (90, "cm"): "90 cm", (150, "cm"): "1.5 m",
                 (1, "piece"): "1 piece", (10, "piece"): "10 pieces", (0, "g"): "", (5, False): "", (100, "g"): "100 g"}
        for (qty, unit), text in cases.items():
            self.assertEqual(rules.net_quantity(qty, unit), text)

    def test_unit_sale_price(self):
        self.assertEqual(rules.unit_sale_price(120, 200, "g"), (Decimal("0.60"), "g"))
        self.assertEqual(rules.unit_sale_price(100, 0.3, "kg"), (Decimal("0.33"), "g"))
        self.assertEqual(rules.unit_sale_price(500, 5, "kg"), (Decimal("100.00"), "kg"))
        self.assertEqual(rules.unit_sale_price(99, 1500, "ml"), (Decimal("66.00"), "L"))
        self.assertEqual(rules.unit_sale_price(10, 4, "piece"), (Decimal("2.50"), "piece"))
        self.assertEqual(rules.unit_sale_price(1.25, 10, "piece")[0], Decimal("0.13"), "Half a paisa rounds up")
        self.assertIsNone(rules.unit_sale_price(100, 1, "kg"), "Equal to the MRP: not needed")
        self.assertIsNone(rules.unit_sale_price(100, 1, "piece"))
        self.assertIsNone(rules.unit_sale_price(0, 200, "g"))
        self.assertIsNone(rules.unit_sale_price(100, 0, "g"))

    def test_exempt_packs(self):
        self.assertTrue(rules.is_tiny(10, "g"))
        self.assertTrue(rules.is_tiny(0.01, "l"))
        self.assertFalse(rules.is_tiny(10.5, "ml"))
        self.assertFalse(rules.is_tiny(5, "piece"))
        self.assertTrue(rules.is_bulk(26, "kg"))
        self.assertFalse(rules.is_bulk(25, "kg"))

    def test_money(self):
        self.assertEqual(rules.money(125000, "₹"), "₹1,25,000.00")
        self.assertEqual(rules.money(12345678.5, "₹"), "₹1,23,45,678.50")
        self.assertEqual(rules.money(999, "₹"), "₹999.00")
        self.assertEqual(rules.money(125000, "$", indian=False), "$125,000.00")

    def test_symbology(self):
        pick = engine.pick_symbology
        self.assertEqual(pick("auto", "8901234567890"), ("EAN13", "8901234567890"))
        self.assertEqual(pick("auto", "8901234567891")[0], "Code128", "Wrong check digit")
        self.assertEqual(pick("auto", "036000291452"), ("EAN13", "0036000291452"), "UPC-A")
        self.assertEqual(pick("auto", "0036000291452")[0], "EAN13", "A leading 0 is valid")
        self.assertEqual(pick("auto", "96385074")[0], "EAN8")
        self.assertEqual(pick("ean13", "ABC")[0], "Code128")
        self.assertEqual(pick("code128", "8901234567890")[0], "Code128")
        self.assertEqual(pick("qr", "x")[0], "QR")
        self.assertIsNone(pick("auto", False)[0])
        self.assertIsNone(pick("none", "123")[0])
        self.assertEqual(engine.bars("EAN13", "8901234567890")[0], 95)
        self.assertEqual(engine.bars("EAN8", "96385074")[0], 67)

    def test_bars_are_whole_printer_dots(self):
        code = {"kind": "auto", "value": "8901234567890", "height": 9, "human": True}
        label = engine.layout(50, 25, 1.5, [], code, dpi=203)
        dots = label.module * 203 / 25.4
        self.assertAlmostEqual(dots, round(dots), places=5)
        self.assertGreaterEqual(round(dots), 1)
        self.assertIsNone(label.barcode_error)

    def test_everything_stays_inside_the_label(self):
        blocks = [{"name": "n", "text": "Long name " * 12, "bold": True}, {"name": "w", "text": "W" * 200},
                  {"name": "q", "text": "Net quantity: 200 g", "clear": True}]
        for kind in ("auto", "code128", "qr", "none"):
            for width, height in ((38.0, 21.0), (50.0, 25.0), (100.0, 75.0)):
                label = engine.layout(width, height, 1.5, blocks, {
                    "kind": kind, "value": "8901234567890", "height": 9, "human": True}, 8, 5.5, 203)
                for shape in label.shapes:
                    if shape[0] == "rect":
                        x, y, w, h = shape[1:]
                    else:
                        x, y, w, h = shape[1], shape[2] - shape[3] * engine.PT, engine.text_width(shape[5], shape[3], shape[4]), 0
                    self.assertGreaterEqual(x, -0.01)
                    self.assertGreaterEqual(y, -0.5)
                    self.assertLessEqual(x + w, width + 0.01)
                    self.assertLessEqual(y + h, height + 0.01)

    def test_dropped_blocks_are_reported(self):
        blocks = [{"name": "first", "text": "First"}, {"name": "second", "text": "words " * 200}]
        label = engine.layout(50, 25, 1.5, blocks, None, 7, 5.5)
        self.assertEqual(label.dropped, ["second"])
        self.assertEqual(label.size, 5.5)

    def test_bad_barcodes(self):
        long_code = engine.layout(38, 21, 1, [], {"kind": "code128", "value": "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "height": 8, "human": True})
        self.assertEqual(long_code.barcode_error, "tight")
        for kind in ("code128", "auto"):
            hindi = engine.layout(50, 25, 1, [], {"kind": kind, "value": "बैच", "height": 8, "human": True})
            self.assertEqual(hindi.barcode_error, "invalid")

    def test_unprintable_text(self):
        self.assertEqual(engine.unprintable("Café ₹10"), [])
        self.assertTrue(engine.unprintable("मूंगफली"))
        self.assertNotIn("म", engine.clean("म 200 g"))

    def test_items_on_one_line_stay_apart(self):
        cells = [{"name": "d", "cells": ["Batch: B1", "Mfd: 12/2026"]}]
        label = engine.layout(100, 75, 1.5, cells)
        self.assertEqual([shape[5] for shape in label.shapes], ["Batch: B1    Mfd: 12/2026"])
        self.assertIn("B1" + "\u00a0" * 4 + "Mfd", engine.to_svg(label))
        narrow = engine.layout(22, 75, 1.5, cells)
        self.assertEqual([shape[5] for shape in narrow.shapes], ["Batch: B1", "Mfd: 12/2026"])

    def test_svg_is_escaped(self):
        label = engine.layout(50, 25, 1, [{"name": "n", "text": "<script>alert(1)</script> & co"}], None)
        svg = str(engine.to_svg(label))
        self.assertNotIn("<script", svg)
        self.assertIn("&lt;script&gt;", svg)

    def test_page_size_and_count(self):
        label = engine.layout(50, 25, 1, [{"name": "n", "text": "A"}], None)
        pages = self._pages(engine.to_pdf([(label, 3)], PAGE))
        self.assertEqual(len(pages), 3)
        self.assertAlmostEqual(pages[0][0], 50, places=2)
        self.assertAlmostEqual(pages[0][1], 25, places=2)
        sheet = dict(PAGE, width=210.0, height=297.0, columns=4, rows=10)
        self.assertEqual(len(self._pages(engine.to_pdf([(label, 40)], sheet))), 1, "No empty page at the end")
        self.assertEqual(len(self._pages(engine.to_pdf([(label, 40)], sheet, skip=1))), 2)
