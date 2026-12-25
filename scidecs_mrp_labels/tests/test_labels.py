# -*- coding: utf-8 -*-
import io
from datetime import date

from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger
from odoo.tools.pdf import PdfFileReader

from ..models import compat


class LabelCase:

    @classmethod
    def _set_up_labels(cls):
        env = cls.env
        cls.india = env.ref("base.in")
        cls.karnataka = env.ref("base.state_in_ka")
        address = {"street": "12 MG Road", "city": "Bengaluru", "state_id": cls.karnataka.id, "zip": "560001",
                   "country_id": cls.india.id}
        cls.company = env.company
        cls.company.partner_id.write(dict(address, phone="+91 80 1234 5678", email="care@example.com"))
        cls.maker = env["res.partner"].create(dict(address, name="Test Foods", street="4 Factory Lane"))
        inr = env.ref("base.INR")
        inr.active = True
        cls.product = env["product.product"].create({
            "name": "Roasted Peanuts", "tracking": "lot", **compat.stocked_product(),
            "barcode": "8901234567890", "default_code": "PNT", "label_mrp": 120.0, "label_net_qty": 200,
            "label_net_unit": "g", "label_manufacturer_id": cls.maker.id, "list_price": 100.0,
        })
        cls.plain = env["product.product"].create({"name": "Jar", "type": "consu"})
        cls.Template = env["mrp.label.template"]
        cls.full = env.ref("scidecs_mrp_labels.label_roll_100x75")
        cls.stock_user = new_test_user(env, "label_stock_user", groups="base.group_user,stock.group_stock_user")
        cls.office_user = new_test_user(env, "label_office_user", groups="base.group_user")

    def _facts(self, product=None, template=None, **values):
        values.setdefault("mfg_date", date(2026, 12, 1))
        return (template or self.full)._facts(product or self.product, self.company, **values)

    def _text(self, facts, template=None):
        label = (template or self.full)._layout(facts)
        return "\n".join(shape[5] for shape in label.shapes if shape[0] == "text")

    def _wizard(self, records, user=None):
        records = records.with_user(user) if user else records
        action = records.action_print_mrp_labels()
        return records.env["mrp.label.print"].browse(action["res_id"])

    def _pages(self, content):
        self.assertEqual(content[:4], b"%PDF")
        return PdfFileReader(io.BytesIO(content)).pages


@tagged("post_install", "-at_install")
class TestLabels(LabelCase, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_labels()

    # ------------------------------------------------------------ sizes
    def test_ready_sizes(self):
        templates = self.Template.search([])
        self.assertGreaterEqual(len(templates), 10)
        for template in templates:
            self.assertFalse(template._dimension_error(), template.name)
            facts = template._sample_facts()
            label = template._layout(facts)
            self.assertFalse(label.dropped, "%s: %s" % (template.name, label.dropped))
            self.assertFalse(label.barcode_error, template.name)
            self.assertIn("<svg", template.preview)
            self.assertGreaterEqual(label.size, 5.5, template.name)
            page = template._page()
            pages = self._pages(template._test_pdf())
            self.assertAlmostEqual(float(pages[0].mediabox[2]) / 72 * 25.4, page["width"], places=2)
            self.assertAlmostEqual(float(pages[0].mediabox[3]) / 72 * 25.4, page["height"], places=2)
            self.assertEqual(len(pages), 1 if template.paper == "sheet" else 3)

    def test_bad_sizes_refused(self):
        for values in ({"label_width": 0}, {"columns": 0}, {"gap_h": -1}, {"min_font_size": 9, "font_size": 6},
                       {"padding": 40}, {"label_width": 5000},
                       {"paper": "sheet", "label_width": 100, "columns": 3}):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.Template.create(dict({"name": "Bad", "label_width": 50, "label_height": 25}, **values))

    def test_live_preview(self):
        with Form(self.Template) as form:
            form.name = "New"
            self.assertIn("Roasted Peanuts", form.preview)
            form.show_name = False
            self.assertNotIn("Roasted Peanuts", form.preview)
            form.label_width = 2
            self.assertFalse(form.preview)
            self.assertIn("alert-danger", form.preview_notes)
            form.label_width = 60

    # ------------------------------------------------------------ content
    def test_label_content(self):
        text = self._text(self._facts(batch="B7", expiry_date=date(2027, 6, 5)))
        flat = " ".join(text.split())
        for part in ("Roasted Peanuts", "MRP", "120.00 (inclusive of all taxes)", "0.60 per g", "Net quantity: 200 g",
                     "Batch: B7", "Mfd: 12/2026", "Best before: 05/06/2027", "Mfd. by: Test Foods, 4 Factory Lane",
                     "560001", "Packed by: " + self.company.name, "Consumer care:", "care@example.com", "8901234567890"):
            self.assertIn(part, flat)

    def test_label_text_is_english_in_every_language(self):
        self.env["res.lang"]._activate_lang("hi_IN")
        text = self._text(self.full.with_context(lang="hi_IN")._facts(self.product, self.company))
        self.assertIn("inclusive of all taxes", " ".join(text.split()))

    def test_missing_declarations(self):
        missing = " ".join(self.full._missing_declarations(self._facts(self.plain, mfg_date=False)))
        for part in ("MRP", "Net quantity", "Manufacturer", "Month and year"):
            self.assertIn(part, missing)
        self.assertEqual(self.full._missing_declarations(self._facts()), [])
        self.product.label_needs_expiry = True
        self.assertIn("Best before", " ".join(self.full._missing_declarations(self._facts())))
        self.maker.zip = False
        self.assertIn("PIN", " ".join(self.full._missing_declarations(self._facts())))

    def test_imported_goods(self):
        self.product.write({"label_manufacturer_id": False, "label_importer_id": self.maker.id})
        missing = " ".join(self.full._missing_declarations(self._facts()))
        self.assertIn("Country of origin", missing)
        self.assertNotIn("Manufacturer", missing)
        self.product.label_origin_id = self.env.ref("base.vn")
        facts = self._facts()
        self.assertEqual(self.full._missing_declarations(facts), [])
        self.assertRegex(" ".join(self._text(facts).split()), "Country of origin: Viet ?[Nn]am")
        self.product.label_importer_id = False
        self.assertIn("Importer", " ".join(self.full._missing_declarations(self._facts())))

    def test_small_and_bulk_packs_are_left_out(self):
        self.plain.write({"label_net_qty": 5, "label_net_unit": "g"})
        self.assertEqual(self.full._missing_declarations(self._facts(self.plain)), [])
        self.plain.write({"label_net_qty": 30, "label_net_unit": "kg"})
        self.assertEqual(self.full._missing_declarations(self._facts(self.plain)), [])

    def _levels(self, facts, template=None):
        template = template or self.full
        return template._issues(facts, template._layout(facts))

    def test_warnings(self):
        self.assertTrue(any("currency" in text for _l, text in self._levels(dict(self._facts(), inr=False))))
        facts = self._facts(expiry_date=date(2026, 1, 1))
        self.assertTrue(any(level == "danger" and "earlier" in text for level, text in self._levels(facts)))
        self.assertTrue(any("above the MRP" in text for _l, text in self._levels(dict(self._facts(), selling_price=130.0))))
        self.full.panel_area = "500"
        self.assertTrue(any("2.5 mm" in text for _l, text in self._levels(self._facts())))
        self.assertTrue(any("cannot print" in text for _l, text in self._levels(dict(self._facts(), name="मूंगफली"))))
        small = self.env.ref("scidecs_mrp_labels.label_roll_50x25")
        self.assertTrue(any(level == "info" and "elsewhere on the package" in text
                            for level, text in self._levels(self._facts(template=small), small)))

    def test_selling_price_includes_taxes(self):
        if "account.tax" not in self.env or "taxes_id" not in self.product._fields:
            self.assertEqual(self.product._label_selling_price(self.company), 100.0, "Accounting is not installed")
            return
        tax = self.env["account.tax"].create({"name": "GST 5 label", "amount": 5, "type_tax_use": "sale"})
        self.product.taxes_id = tax
        self.assertAlmostEqual(self.product._label_selling_price(self.company), 105.0)

    # ------------------------------------------------------------ products and lots
    def test_template_and_variant_values(self):
        template = self.env["product.template"].create({
            "name": "Soap", "type": "consu", "label_mrp": 45, "label_net_qty": 100, "label_net_unit": "g"})
        self.assertEqual(template.product_variant_id.label_mrp, 45)
        self.assertEqual(template.product_variant_id.label_net_unit, "g")
        template.label_mrp = 50
        self.assertEqual(template.product_variant_id.label_mrp, 50)
        template.product_variant_id.label_mrp = 55
        self.assertEqual(template.label_mrp, 55)
        attribute = self.env["product.attribute"].create({
            "name": "Pack", "value_ids": [(0, 0, {"name": "Small"}), (0, 0, {"name": "Large"})]})
        shampoo = self.env["product.template"].create({
            "name": "Shampoo", "type": "consu",
            "attribute_line_ids": [(0, 0, {"attribute_id": attribute.id, "value_ids": [(6, 0, attribute.value_ids.ids)]})]})
        small, large = shampoo.product_variant_ids
        small.label_mrp, large.label_mrp = 10, 90
        self.assertEqual((small.label_mrp, large.label_mrp), (10, 90))
        self.assertEqual(len(self._wizard(shampoo).line_ids), 2)
        self.assertIn("Small", small.display_name)
        self.assertIn("Small", self._text(self._facts(small)))

    def test_negative_values_refused(self):
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.product.label_mrp = -1
            self.env.flush_all()

    def test_product_list_shows_what_is_missing(self):
        self.assertFalse(self.product.label_missing)
        self.assertIn("MRP", self.plain.label_missing)

    def test_lot_values(self):
        lot = self.env["stock.lot"].create({
            "name": "L1", "product_id": self.product.id, "company_id": self.company.id, "label_mrp": 135,
            "label_mfg_date": "2026-11-20", "label_expiry_date": "2027-05-20"})
        wizard = self._wizard(lot)
        line = wizard.line_ids
        self.assertEqual((line.batch, line.mrp, line.mfg_date), ("L1", 135, date(2026, 11, 20)))
        flat = " ".join(self._text(line._facts()).split())
        self.assertIn("135.00", flat)
        self.assertIn("Best before: 20/05/2027", flat)
        line.mrp = 140
        self.assertEqual(line._facts()["mrp"], 140, "Typed value wins")
        self.assertEqual(self.product.label_mrp, 120, "The product keeps its MRP")

    # ------------------------------------------------------------ printing
    def test_print_from_products(self):
        wizard = self._wizard(self.product | self.plain, self.stock_user)
        self.assertEqual(wizard.total, 2)
        self.assertEqual(wizard.template_id, self.Template.search([], limit=1))
        wizard.line_ids[0].quantity = 5
        self.assertEqual(wizard.total, 6)
        self.assertIn("<svg", wizard.preview)
        self.assertIn("Jar", wizard.notes)
        self.assertEqual(wizard.action_print()["type"], "ir.actions.act_url")
        self.assertEqual(len(self._pages(wizard._pdf())), 6)

    def test_print_on_a_used_sheet(self):
        wizard = self._wizard(self.product)
        wizard.template_id = self.env.ref("scidecs_mrp_labels.label_a4_65")
        wizard.line_ids.quantity = 60
        wizard.start_position = 10
        self.assertEqual(len(self._pages(wizard._pdf())), 2)
        for wrong in (0, 66):
            wizard.start_position = wrong
            with self.assertRaises(UserError):
                wizard.action_print()

    def test_bad_quantities(self):
        wizard = self._wizard(self.product)
        for quantity in (0, -1, 5001):
            wizard.line_ids.quantity = quantity
            with self.assertRaises(UserError):
                wizard.action_print()
        empty = self.env["mrp.label.print"].create({})
        self.assertFalse(empty.preview)
        with self.assertRaises(UserError):
            empty.action_print()

    def test_no_label_size(self):
        self.Template.search([]).active = False
        self.assertFalse(self.product.label_missing)
        with self.assertRaises(UserError):
            self.product.action_print_mrp_labels()

    def test_wizard_form(self):
        with Form(self.env["mrp.label.print"]) as form:
            with form.line_ids.new() as line:
                line.product_id = self.product
                self.assertEqual(line.mrp, 120)
                line.batch = "TYPED"
                line.quantity = 3
            self.assertIn("<svg", form.preview)
            self.assertIn("TYPED", form.preview)
        wizard = form.record
        self.assertEqual((wizard.total, wizard.line_ids.batch), (3, "TYPED"))

    # ------------------------------------------------------------ transfers
    def _receipt(self, company=None, lots=(("LOT-A", 3), ("LOT-B", 2)), demand=4):
        company = company or self.company
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        kind = warehouse.in_type_id
        uom = "uom_id" if "uom_id" in self.env["stock.move"]._fields else "product_uom"
        supplier = self.env.ref("stock.stock_location_suppliers")
        moves = []
        for product, quantity in ((self.product, sum(q for _n, q in lots)), (self.plain, demand)):
            values = {"product_id": product.id, "product_uom_qty": quantity, uom: product.uom_id.id,
                      "location_id": supplier.id, "location_dest_id": warehouse.lot_stock_id.id,
                      "company_id": company.id}
            if "name" in self.env["stock.move"]._fields:
                values["name"] = product.name
            moves.append((0, 0, values))
        picking = self.env["stock.picking"].create({
            "picking_type_id": kind.id, "location_id": supplier.id, "location_dest_id": warehouse.lot_stock_id.id,
            "company_id": company.id, "move_ids": moves})
        picking.action_confirm()
        tracked = picking.move_ids.filtered(lambda m: m.product_id == self.product)
        tracked.move_line_ids.unlink()
        tracked.move_line_ids = [(0, 0, {
            "product_id": self.product.id, "lot_name": name, "quantity": quantity, "picking_id": picking.id,
            "location_id": supplier.id, "location_dest_id": warehouse.lot_stock_id.id}) for name, quantity in lots]
        return picking

    def test_transfer_quantities_and_lots(self):
        picking = self._receipt()
        wizard = self._wizard(picking, self.stock_user)
        found = {(line.product_id, line.batch or ""): line.quantity for line in wizard.line_ids}
        self.assertEqual(found, {(self.product, "LOT-A"): 3, (self.product, "LOT-B"): 2, (self.plain, ""): 4})
        self.assertEqual(len(self._pages(wizard._pdf())), 9)
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, "done")
        done = self._wizard(picking)
        self.assertEqual(set(done.line_ids.lot_id.mapped("name")), {"LOT-A", "LOT-B"})
        self.assertEqual(done.total, 9)

    def test_transfer_in_dozens_and_kilograms(self):
        dozen, kilogram = self.env.ref("uom.product_uom_dozen"), self.env.ref("uom.product_uom_kgm")
        loose = self.env["product.product"].create({"name": "Loose rice", "type": "consu", "uom_id": kilogram.id})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        picking = self.env["stock.picking"].create({
            "picking_type_id": warehouse.in_type_id.id, "location_id": self.env.ref("stock.stock_location_suppliers").id,
            "location_dest_id": warehouse.lot_stock_id.id})
        Move = self.env["stock.move"]
        uom = "uom_id" if "uom_id" in Move._fields else "product_uom"
        for product, unit, quantity in ((self.plain, dozen, 2), (loose, kilogram, 12.5)):
            values = {"picking_id": picking.id, "product_id": product.id, uom: unit.id, "product_uom_qty": quantity,
                      "location_id": picking.location_id.id, "location_dest_id": picking.location_dest_id.id}
            if "name" in Move._fields:
                values["name"] = product.name
            Move.create(values)
        found = {line["product_id"]: line["quantity"] for line in picking._mrp_label_lines()}
        self.assertEqual(found, {self.plain.id: 24, loose.id: 1})
        picking.move_ids._action_cancel()
        with self.assertRaises(UserError):
            picking.action_print_mrp_labels()

    # ------------------------------------------------------------ rights and companies
    def test_rights(self):
        template = self.full.with_user(self.stock_user)
        self.assertTrue(template.name)
        with self.assertRaises(AccessError):
            template.name = "Changed"
        with self.assertRaises(AccessError):
            self.full.with_user(self.office_user).read(["name"])
        with self.assertRaises(AccessError):
            self.product.with_user(self.office_user).action_print_mrp_labels()
        wizard = self._wizard(self.product)
        with self.assertRaises(AccessError):
            compat.check_read(wizard.with_user(self.stock_user))

    def test_companies(self):
        other = self.env["res.company"].create({"name": "Second Labels Co"})
        theirs = self.full.copy({"name": "Theirs", "company_id": other.id, "sequence": 1})
        visible = self.Template.with_user(self.stock_user)
        self.assertNotIn(theirs, visible.search([]))
        with self.assertRaises(AccessError):
            theirs.with_user(self.stock_user).read(["name"])
        self.assertNotEqual(self.Template._default_template(self.company), theirs)
        self.assertEqual(self.Template._default_template(other), theirs)
        text = " ".join(self._text(theirs._facts(self.plain, other), theirs).split())
        self.assertIn("Packed by: Second Labels Co", text)
        self.assertNotIn("Packed by: " + self.company.name, text)
        self.env.user.company_ids |= other
        both = self.env["stock.picking"].with_context(allowed_company_ids=[self.company.id, other.id])
        pickings = both.browse((self._receipt() | self._receipt(other, lots=(("X", 1),))).ids)
        with self.assertRaises(UserError):
            pickings.action_print_mrp_labels()

    def test_update_check_keeps_repeating(self):
        cron = self.env.ref("scidecs_mrp_labels.cron_scidecs_usage")
        self.assertTrue(cron.active)
        if "numbercall" in cron._fields:  # Odoo 17 stops after this many runs
            self.assertEqual(cron.numbercall, -1)

    def test_usage_counts_only(self):
        stats = self.env["mrp.label.usage"]._stats()
        self.assertEqual(set(stats), {"label_sizes", "products_with_mrp", "lots_with_mrp"})
        self.assertTrue(all(isinstance(value, int) for value in stats.values()))


@tagged("post_install", "-at_install")
class TestLabelDownload(LabelCase, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_labels()

    def test_download(self):
        for user in (self.stock_user, self.office_user):
            user.password = "label-test-pass"
        wizard = self._wizard(self.product, self.stock_user)
        url = "/scidecs_mrp_labels/print/%d" % wizard.id
        self.authenticate(self.stock_user.login, "label-test-pass")
        answer = self.url_open(url)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.headers["Content-Type"], "application/pdf")
        self.assertEqual(len(self._pages(answer.content)), 1)
        self.assertEqual(self.url_open("/scidecs_mrp_labels/test/%d" % self.full.id).status_code, 200)
        self.assertEqual(self.url_open("/scidecs_mrp_labels/print/999999999").status_code, 404)
        self.authenticate(self.office_user.login, "label-test-pass")
        self.assertEqual(self.url_open(url).status_code, 404)
        self.assertEqual(self.url_open("/scidecs_mrp_labels/test/%d" % self.full.id).status_code, 404)
        self.authenticate(None, None)
        self.assertNotIn("application/pdf", self.url_open(url).headers["Content-Type"])
