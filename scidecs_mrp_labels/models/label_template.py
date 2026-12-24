# -*- coding: utf-8 -*-
from datetime import date

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..tools import label_engine as engine
from ..tools import rules
from . import compat

MAX_LABELS = 5000

ROLE_TEXT = {
    "manufacturer": "Mfd. by", "packer": "Packed by", "importer": "Imported by", "marketer": "Marketed by",
}
LAYOUT_FIELDS = (
    "paper", "label_width", "label_height", "page_width", "page_height", "columns", "rows", "margin_left",
    "margin_top", "gap_h", "gap_v", "padding", "font_size", "min_font_size", "printer_dpi", "show_border",
    "barcode_type", "barcode_source", "barcode_height", "show_barcode_text", "show_name", "show_generic",
    "show_mrp", "show_usp", "show_selling_price", "show_net_qty", "show_batch", "show_mfg_date",
    "show_pack_date", "show_expiry", "show_maker", "show_origin", "show_care", "show_reference", "extra_text",
    "date_format", "own_role", "care_name", "care_phone", "care_email", "panel_area", "company_id",
)


class MrpLabelTemplate(models.Model):
    _name = "mrp.label.template"
    _description = "Label Size"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", string="Company", help="Leave empty to use this size in every company.")

    # Paper
    paper = fields.Selection(
        [("roll", "Roll (label printer)"), ("sheet", "Sheet (A4 printer)")], required=True, default="roll")
    label_width = fields.Float("Label Width (mm)", required=True, default=50.0, digits=(6, 2))
    label_height = fields.Float("Label Height (mm)", required=True, default=25.0, digits=(6, 2))
    columns = fields.Integer("Labels Across", required=True, default=1)
    rows = fields.Integer("Labels Down", required=True, default=1)
    page_width = fields.Float("Sheet Width (mm)", default=210.0, digits=(6, 2))
    page_height = fields.Float("Sheet Height (mm)", default=297.0, digits=(6, 2))
    margin_left = fields.Float("Left Margin (mm)", digits=(6, 2))
    margin_top = fields.Float("Top Margin (mm)", digits=(6, 2))
    gap_h = fields.Float("Gap Across (mm)", digits=(6, 2))
    gap_v = fields.Float("Gap Down (mm)", digits=(6, 2))
    padding = fields.Float("Inner Margin (mm)", default=1.5, digits=(6, 2))
    printer_dpi = fields.Selection(
        [("0", "Office printer"), ("203", "Label printer, 203 dpi"), ("300", "Label printer, 300 dpi")],
        string="Printer", required=True, default="203",
        help="For a label printer, bars are made of whole printer dots, so that they stay sharp.")
    show_border = fields.Boolean("Print a Border")

    # Text
    font_size = fields.Float("Text Size (pt)", required=True, default=7.0, digits=(6, 2))
    min_font_size = fields.Float(
        "Smallest Text Size (pt)", required=True, default=5.5, digits=(6, 2),
        help="Text shrinks down to this size to fit. What still does not fit is left out, with a warning.")
    panel_area = fields.Selection(
        [("50", "Up to 50 cm²"), ("100", "50 to 100 cm²"), ("500", "100 to 500 cm²"),
         ("2500", "500 to 2,500 cm²"), ("over", "Over 2,500 cm²")],
        string="Front of the Package", required=True, default="50",
        help="Area of the principal display panel of the package this label goes on. It decides the smallest "
             "letter height in rule 7: 1, 1.5, 2.5, 4 or 6 mm.")

    # Barcode
    barcode_type = fields.Selection(
        [("auto", "Automatic (EAN-13, EAN-8 or Code 128)"), ("ean13", "EAN-13"), ("code128", "Code 128"),
         ("qr", "QR Code"), ("none", "No barcode")], string="Barcode", required=True, default="auto")
    barcode_source = fields.Selection(
        [("product", "Product barcode, else internal reference"), ("lot", "Batch or serial number")],
        string="Barcode Contains", required=True, default="product")
    barcode_height = fields.Float("Barcode Height (mm)", default=9.0, digits=(6, 2))
    show_barcode_text = fields.Boolean("Number Under the Barcode", default=True)

    # What to print
    show_name = fields.Boolean("Product Name", default=True)
    show_generic = fields.Boolean("Common Name", default=True)
    show_reference = fields.Boolean("Internal Reference")
    show_mrp = fields.Boolean("MRP", default=True)
    show_usp = fields.Boolean("Unit Sale Price", default=True)
    show_selling_price = fields.Boolean("Selling Price")
    show_net_qty = fields.Boolean("Net Quantity", default=True)
    show_batch = fields.Boolean("Batch / Serial Number", default=True)
    show_mfg_date = fields.Boolean("Manufacturing Month", default=True)
    show_pack_date = fields.Boolean("Packing Date")
    show_expiry = fields.Boolean("Best Before / Use By", default=True)
    show_maker = fields.Boolean("Manufacturer, Packer, Importer", default=True)
    show_origin = fields.Boolean("Country of Origin", default=True)
    show_care = fields.Boolean("Consumer Care", default=True)
    extra_text = fields.Char("Extra Line", translate=True)
    date_format = fields.Selection(
        [("%m/%Y", "12/2026"), ("%b %Y", "Dec 2026"), ("%d/%m/%Y", "25/12/2026")],
        string="Manufacturing and Packing Dates", required=True, default="%m/%Y")

    # Company details
    own_role = fields.Selection(
        [("manufacturer", "Manufacturer"), ("packer", "Packer"), ("importer", "Importer"),
         ("marketer", "Marketer"), ("none", "Not printed")],
        string="Our Company Is the", required=True, default="packer",
        help="How your company's name and address appear when the product names nobody else for that role.")
    care_name = fields.Char("Consumer Care Name", help="Person or office for complaints. Empty: the company name.")
    care_phone = fields.Char("Consumer Care Phone", help="Empty: the company's phone.")
    care_email = fields.Char("Consumer Care Email", help="Empty: the company's email.")

    preview_product_id = fields.Many2one(
        "product.product", string="Preview With", store=False,
        help="Choose one of your products, or leave empty for an example.")
    preview = fields.Html(compute="_compute_preview", sanitize=False)
    preview_notes = fields.Html(compute="_compute_preview", sanitize=False)

    compat.sql_constraints(
        locals(),
        ("label_size_positive", "CHECK(label_width >= 10 AND label_height >= 8)",
         "A label is at least 10 mm wide and 8 mm high."),
    )

    @api.constrains("label_width", "label_height", "columns", "rows", "page_width", "page_height", "margin_left",
                    "margin_top", "gap_h", "gap_v", "padding", "font_size", "min_font_size", "barcode_height", "paper")
    def _check_dimensions(self):
        for template in self:
            error = template._dimension_error()
            if error:
                raise ValidationError(error)

    def _dimension_error(self):
        self.ensure_one()
        if not (10 <= self.label_width <= 1000 and 8 <= self.label_height <= 1000):
            return self.env._("A label is 10 to 1,000 mm wide and 8 to 1,000 mm high.")
        if self.columns < 1 or self.rows < 1:
            return self.env._("There must be at least one label across and one down.")
        if min(self.margin_left, self.margin_top, self.gap_h, self.gap_v, self.padding, self.barcode_height) < 0:
            return self.env._("Margins, gaps and heights cannot be negative.")
        if self.padding * 2 > min(self.label_width, self.label_height) - 5:
            return self.env._("The inner margin leaves no room on the label.")
        if not (3 <= self.min_font_size <= self.font_size <= 72):
            return self.env._("Text sizes must be between 3 and 72 points, the smallest one first.")
        page = self._page()
        if page["width"] > 2000 or page["height"] > 2000:
            return self.env._("The page is larger than 2 metres.")
        wide = self.margin_left + self.columns * self.label_width + (self.columns - 1) * self.gap_h
        high = self.margin_top + page["rows"] * self.label_height + (page["rows"] - 1) * self.gap_v
        if wide > page["width"] + 0.05 or high > page["height"] + 0.05:
            return self.env._(
                "The labels do not fit on the sheet: they need %(wide).1f x %(high).1f mm, the sheet is "
                "%(width).1f x %(height).1f mm.",
                wide=wide, high=high, width=page["width"], height=page["height"])
        return False

    # ------------------------------------------------------------------ paper
    def _page(self):
        """One printed page, in mm. A roll page is one row of labels: the printer feeds the gap by itself."""
        self.ensure_one()
        columns = max(self.columns, 1)
        page = {"columns": columns, "left": self.margin_left, "gap_h": self.gap_h}
        if self.paper == "sheet":
            page.update(width=self.page_width, height=self.page_height, rows=max(self.rows, 1),
                        top=self.margin_top, gap_v=self.gap_v)
        else:
            page.update(width=2 * self.margin_left + columns * self.label_width + (columns - 1) * self.gap_h,
                        height=self.label_height + 2 * self.margin_top, rows=1, top=self.margin_top, gap_v=0.0)
        return page

    # ------------------------------------------------------------------ facts: what is known about one label
    def _company(self):
        return self.company_id or self.env.company

    @api.model
    def _address(self, partner):
        parts = [partner.street, partner.street2, partner.city,
                 " ".join(p for p in (partner.state_id.name, partner.zip) if p)]
        if partner.country_id and partner.country_id.code != "IN":
            parts.append(partner.country_id.name)
        return ", ".join(p.strip() for p in parts if p and p.strip())

    def _makers(self, product, company):
        """[{role, name, address, complete}] for the names and addresses on the label."""
        partners = {}
        if product:
            partners = {"manufacturer": product.label_manufacturer_id, "packer": product.label_packer_id,
                        "importer": product.label_importer_id}
        if self.own_role in ROLE_TEXT and not partners.get(self.own_role):
            partners[self.own_role] = company.partner_id
        makers = []
        for role in ("manufacturer", "packer", "importer", "marketer"):
            partner = partners.get(role)
            if partner:
                makers.append({
                    "role": role, "name": partner.name or "", "address": self._address(partner),
                    "complete": bool(partner.street and partner.city and partner.state_id and partner.zip)})
        return makers

    def _care(self, company):
        return {"name": self.care_name or company.name or "", "address": self._address(company.partner_id),
                "phone": self.care_phone or company.phone or "", "email": self.care_email or company.email or ""}

    def _facts(self, product, company, **values):
        """Everything one label can show. ``values``: mrp, batch, mfg_date, pack_date, expiry_date, expiry_kind."""
        self.ensure_one()
        product = product.with_company(company)
        currency = product.currency_id or company.currency_id
        return {
            "name": product.with_context(display_default_code=False).display_name or product.name or "",
            "generic": product.label_generic_name or "",
            "reference": product.default_code or "",
            "barcode": product.barcode or product.default_code or "",
            "batch": values.get("batch") or "",
            "mrp": values["mrp"] if "mrp" in values else product.label_mrp,
            "selling_price": product._label_selling_price(company),
            "symbol": currency.symbol or currency.name or "",
            "inr": currency.name == "INR",
            "net_qty": product.label_net_qty,
            "net_unit": product.label_net_unit or "",
            "mfg_date": values.get("mfg_date"),
            "pack_date": values.get("pack_date"),
            "expiry_date": values.get("expiry_date"),
            "expiry_kind": values.get("expiry_kind") or "best_before",
            "needs_expiry": product.label_needs_expiry,
            "makers": self._makers(product, company),
            "origin": product._label_origin(),
            "imported": bool(product.label_importer_id) or self.own_role == "importer"
            or product._label_origin().code not in (False, "IN"),
            "care": self._care(company),
        }

    def _sample_facts(self):
        """An example, so that a size can be judged before any product is set up."""
        company = self._company()
        today = date.today()
        return {
            "name": self.env._("Roasted Peanuts, Salted"), "generic": self.env._("Peanuts"), "reference": "PNT-200",
            "barcode": "8901234567890", "batch": "B1226", "mrp": 120.0, "selling_price": 110.0, "symbol": "₹",
            "inr": True, "net_qty": 200.0, "net_unit": "g", "mfg_date": today, "pack_date": today,
            "expiry_date": today.replace(year=today.year + 1, day=min(today.day, 28)), "expiry_kind": "best_before",
            "needs_expiry": True, "makers": self._makers(None, company), "origin": self.env["res.country"],
            "imported": False, "care": self._care(company),
        }

    # ------------------------------------------------------------------ label content
    def _date(self, value, full=False):
        return value.strftime("%d/%m/%Y" if full else self.date_format or "%m/%Y") if value else ""

    def _expiry_text(self, facts):
        return "%s: %s" % ("Use by" if facts["expiry_kind"] == "use_by" else "Best before",
                           self._date(facts["expiry_date"], full=True))

    def _blocks(self, facts):
        """The text of the label, in printing order. The last blocks are the first to go when there is no room.

        Label text is English on purpose: rule 9(4) wants English or Hindi, whatever language the user works in.
        """
        self.ensure_one()
        symbol, indian = facts["symbol"], facts["inr"]
        blocks = []

        def add(name, text=None, **options):
            if text or options.get("cells"):
                blocks.append(dict(options, name=name, text=text or ""))

        if self.show_name:
            add(self.env._("Product name"), facts["name"], bold=True, scale=1.15)
        if self.show_generic and facts["generic"] and facts["generic"].lower() != facts["name"].lower():
            add(self.env._("Common name"), facts["generic"])
        if self.show_mrp and facts["mrp"] > 0:
            add(self.env._("MRP"), "MRP %s (inclusive of all taxes)" % rules.money(facts["mrp"], symbol, indian),
                bold=True, scale=1.15)
        usp = rules.unit_sale_price(facts["mrp"], facts["net_qty"], facts["net_unit"])
        if self.show_usp and usp:
            add(self.env._("Unit sale price"),
                "Unit sale price: %s per %s" % (rules.money(usp[0], symbol, indian), usp[1]))
        if self.show_selling_price and facts["selling_price"] > 0:
            add(self.env._("Selling price"), "Our price: %s" % rules.money(facts["selling_price"], symbol, indian),
                bold=True)
        quantity = rules.net_quantity(facts["net_qty"], facts["net_unit"])
        if self.show_net_qty and quantity:
            add(self.env._("Net quantity"), "Net quantity: %s" % quantity, clear=True)
        cells = []
        if self.show_batch and facts["batch"]:
            cells.append("Batch: %s" % facts["batch"])
        if self.show_mfg_date and facts["mfg_date"]:
            cells.append("Mfd: %s" % self._date(facts["mfg_date"]))
        if self.show_pack_date and facts["pack_date"]:
            cells.append("Pkd: %s" % self._date(facts["pack_date"]))
        if self.show_expiry and facts["expiry_date"]:
            cells.append(self._expiry_text(facts))
        if cells:
            add(self.env._("Batch and dates"), cells=cells)
        if self.show_maker:
            for maker in facts["makers"]:
                add(self.env._("Name and address"), "%s: %s" % (
                    ROLE_TEXT[maker["role"]], ", ".join(p for p in (maker["name"], maker["address"]) if p)))
        if self.show_origin and facts["origin"]:
            add(self.env._("Country of origin"), "Country of origin: %s" % facts["origin"].with_context(lang="en_US").name)
        if self.show_care:
            care = facts["care"]
            same = any(m["name"] == care["name"] and m["address"] == care["address"] for m in facts["makers"])
            parts = [care["name"]] + ([] if same and self.show_maker else [care["address"]])
            parts += ["Tel %s" % care["phone"] if care["phone"] else "", care["email"]]
            if same and self.show_maker and care["address"]:
                parts.insert(1, "at the address above")
            add(self.env._("Consumer care"), "Consumer care: %s" % ", ".join(p for p in parts if p))
        if self.show_reference and facts["reference"]:
            add(self.env._("Internal reference"), "Ref: %s" % facts["reference"])
        add(self.env._("Extra line"), self.extra_text)
        return blocks

    def _layout(self, facts, border=False):
        self.ensure_one()
        value = facts["batch"] if self.barcode_source == "lot" else facts["barcode"]
        barcode = {"kind": self.barcode_type, "value": value, "height": self.barcode_height or 9.0,
                   "human": self.show_barcode_text}
        return engine.layout(
            self.label_width, self.label_height, self.padding, self._blocks(facts), barcode,
            font_size=self.font_size, min_font_size=self.min_font_size, dpi=int(self.printer_dpi or 0),
            frame=border or self.show_border)

    # ------------------------------------------------------------------ checks
    def _missing_declarations(self, facts):
        """Declarations of rule 6 that have no value yet: [text]. Empty for packs the rules leave out."""
        env = self.env
        if rules.is_tiny(facts["net_qty"], facts["net_unit"]) or rules.is_bulk(facts["net_qty"], facts["net_unit"]):
            return []
        missing = []
        if not facts["mrp"] > 0:
            missing.append(env._("MRP"))
        if not rules.net_quantity(facts["net_qty"], facts["net_unit"]):
            missing.append(env._("Net quantity"))
        makers = {m["role"]: m for m in facts["makers"]}
        if facts["imported"]:
            if "importer" not in makers:
                missing.append(env._("Importer's name and address"))
            if not facts["origin"]:
                missing.append(env._("Country of origin"))
        elif "manufacturer" not in makers:
            missing.append(env._("Manufacturer's name and address"))
        for maker in facts["makers"]:
            if not maker["complete"]:
                missing.append(env._("Complete address with PIN code for %s", maker["name"]))
        if not facts["mfg_date"]:
            missing.append(env._("Month and year of manufacture"))
        if facts["needs_expiry"] and not facts["expiry_date"]:
            missing.append(env._("Best before or use by date"))
        care = facts["care"]
        gaps = [text for key, text in (("address", env._("address")), ("phone", env._("phone")),
                                       ("email", env._("email"))) if not care[key]]
        if gaps:
            missing.append(env._("Consumer care %s", ", ".join(gaps)))
        return missing

    def _switched_off(self, facts):
        """Declarations of rule 6 this size does not print: [text]."""
        env = self.env
        wanted = [
            (self.show_name or self.show_generic, env._("product name")), (self.show_mrp, env._("MRP")),
            (self.show_net_qty, env._("net quantity")), (self.show_mfg_date, env._("month of manufacture")),
            (self.show_maker, env._("manufacturer, packer or importer")), (self.show_care, env._("consumer care")),
        ]
        if rules.unit_sale_price(facts["mrp"], facts["net_qty"], facts["net_unit"]):
            wanted.append((self.show_usp, env._("unit sale price")))
        if facts["needs_expiry"]:
            wanted.append((self.show_expiry, env._("best before")))
        if facts["imported"]:
            wanted.append((self.show_origin, env._("country of origin")))
        return [text for shown, text in wanted if not shown]

    def _issues(self, facts, label):
        """[(level, text)] for one label; level is ``danger``, ``warning`` or ``info``."""
        env = self.env
        issues = []
        if label.dropped:
            issues.append(("danger", env._(
                "No room for: %s. Use a larger label, a smaller text size, or print fewer items.",
                ", ".join(dict.fromkeys(label.dropped)))))
        if label.barcode_error == "invalid":
            issues.append(("danger", env._("The barcode value cannot be drawn, so no barcode is printed.")))
        elif label.barcode_error == "tight":
            issues.append(("danger", env._(
                "The barcode is too small to scan reliably (bar unit %.2f mm). Use a wider label or a QR code.",
                label.module)))
        elif self.barcode_type != "none" and not label.symbology:
            issues.append(("warning", env._("No barcode: this product has no barcode or internal reference.")
                           if self.barcode_source == "product" else env._("No barcode: there is no batch number.")))
        elif self.barcode_type == "ean13" and label.symbology != "EAN13":
            issues.append(("warning", env._("The barcode is not a valid EAN-13 number; it is printed as Code 128.")))
        strange = engine.unprintable("".join([facts["name"], facts["generic"], facts["batch"], self.extra_text or ""]
                                             + [m["name"] + m["address"] for m in facts["makers"]]
                                             + [facts["care"]["name"]]))
        if strange:
            issues.append(("danger", env._(
                "The label font cannot print these characters, they become '?': %s", " ".join(strange[:15]))))
        if 0 < facts["mrp"] < facts["selling_price"]:
            issues.append(("danger", env._(
                "The selling price with taxes (%(price)s) is above the MRP (%(mrp)s).",
                price=rules.money(facts["selling_price"], facts["symbol"], facts["inr"]),
                mrp=rules.money(facts["mrp"], facts["symbol"], facts["inr"]))))
        if facts["mrp"] > 0 and not facts["inr"]:
            issues.append(("warning", env._("The MRP must be in Indian rupees; this product's currency is not.")))
        if facts["mfg_date"] and facts["expiry_date"] and facts["expiry_date"] < facts["mfg_date"]:
            issues.append(("danger", env._("The best before date is earlier than the manufacturing date.")))
        missing = self._missing_declarations(facts)
        if missing:
            issues.append(("warning", env._("Missing: %s.", "; ".join(missing))))
        exempt = rules.is_tiny(facts["net_qty"], facts["net_unit"])
        if exempt:
            issues.append(("info", env._(
                "10 g or 10 ml or less: rule 26(a) leaves such packs out, except tobacco and pan masala.")))
        elif rules.is_bulk(facts["net_qty"], facts["net_unit"]):
            issues.append(("info", env._("Over 25 kg or 25 litres: rule 3 leaves such packs out of the retail rules.")))
        else:
            off = self._switched_off(facts)
            if off:
                issues.append(("info", env._(
                    "This size does not print: %s. They must be elsewhere on the package.", ", ".join(off))))
            needed = rules.PANEL_HEIGHT[self.panel_area or "50"]
            height = label.size * engine.PT * engine.X_HEIGHT
            if height < needed - 0.005:
                issues.append(("warning", env._(
                    "Small letters are %(height).1f mm high; rule 7 asks for %(needed).1f mm on this package size. "
                    "Text of %(size).1f pt is needed.",
                    height=height, needed=needed, size=needed / engine.PT / engine.X_HEIGHT + 0.05)))
        return issues

    @api.model
    def _issues_html(self, issues):
        return Markup("").join(
            Markup('<div class="alert alert-%s py-2 px-3 mb-2" role="status">%s</div>') % issue for issue in issues)

    # ------------------------------------------------------------------ preview and test page
    @api.depends("preview_product_id", *LAYOUT_FIELDS)
    @api.depends_context("company", "lang")
    def _compute_preview(self):
        for template in self:
            error = template._dimension_error()
            if error:
                template.preview = False
                template.preview_notes = self._issues_html([("danger", error)])
                continue
            product = template.preview_product_id
            facts = template._facts(product, template._company()) if product else template._sample_facts()
            label = template._layout(facts)
            template.preview = engine.to_svg(label)
            template.preview_notes = self._issues_html(template._issues(facts, label))

    def _render(self, jobs, skip=0, border=False):
        """PDF for ``jobs`` = [(facts, copies)]."""
        self.ensure_one()
        jobs = [(facts, copies) for facts, copies in jobs if copies > 0]
        total = sum(copies for _facts, copies in jobs)
        if not total:
            raise UserError(self.env._("Enter how many labels to print."))
        if total > MAX_LABELS:
            raise UserError(self.env._(
                "%(total)s labels is too many for one file. Print at most %(limit)s at a time.",
                total=total, limit=MAX_LABELS))
        return engine.to_pdf([(self._layout(facts, border), copies) for facts, copies in jobs], self._page(),
                             title=self.name or "Labels", skip=max(skip, 0))

    def _test_pdf(self):
        """One full page (three on a roll) of the example, with borders, to check the paper and the printer."""
        self.ensure_one()
        page = self._page()
        return self._render([(self._sample_facts(), page["columns"] * (page["rows"] if self.paper == "sheet" else 3))],
                            border=True)

    def action_test_page(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": "/scidecs_mrp_labels/test/%d" % self.id, "target": "new"}

    @api.model
    def _default_template(self, company):
        return self.search([("company_id", "in", [False, company.id])], limit=1)
