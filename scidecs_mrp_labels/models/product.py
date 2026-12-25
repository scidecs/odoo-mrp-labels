# -*- coding: utf-8 -*-
from odoo import api, fields, models

from . import compat

NET_UNITS = [
    ("g", "g"), ("kg", "kg"), ("ml", "ml"), ("l", "Litre"), ("cm", "cm"), ("m", "Metre"),
    ("piece", "Pieces"), ("unit", "Units"), ("pair", "Pairs"), ("set", "Sets"),
]
VARIANT_FIELDS = ["label_mrp", "label_net_qty", "label_net_unit"]


class ProductTemplate(models.Model):
    _inherit = "product.template"

    # Kept on the variant (each size has its own MRP); shown here for products without variants.
    label_mrp = fields.Monetary(
        "MRP", compute="_compute_label_mrp", inverse="_inverse_label_mrp", store=True, currency_field="currency_id",
        help="Maximum retail price of one package, inclusive of all taxes.")
    label_net_qty = fields.Float(
        "Net Quantity", compute="_compute_label_net_qty", inverse="_inverse_label_net_qty", store=True,
        digits=(12, 3), help="Contents of one package without the wrapping.")
    label_net_unit = fields.Selection(
        NET_UNITS, "Net Quantity Unit", compute="_compute_label_net_unit", inverse="_inverse_label_net_unit",
        store=True)

    label_generic_name = fields.Char("Common Name", help="Common or generic name of the goods, e.g. Peanuts.")
    label_manufacturer_id = fields.Many2one(
        "res.partner", "Manufacturer on Label", help="Empty: your company, if the label size says you manufacture.")
    label_packer_id = fields.Many2one(
        "res.partner", "Packer on Label", help="Empty: your company, if the label size says you pack.")
    label_importer_id = fields.Many2one(
        "res.partner", "Importer on Label", help="For imported goods. Empty: your company, if the label size says you import.")
    label_origin_id = fields.Many2one(
        "res.country", "Origin on Label", help="Country of origin, manufacture or assembly. Required for imported goods.")
    label_needs_expiry = fields.Boolean(
        "Needs a Best Before Date", help="Goods that become unfit for consumption. A label without the date gets a warning.")

    @api.depends("product_variant_ids.label_mrp")
    def _compute_label_mrp(self):
        self._compute_template_field_from_variant_field("label_mrp")

    def _inverse_label_mrp(self):
        self._set_product_variant_field("label_mrp")

    @api.depends("product_variant_ids.label_net_qty")
    def _compute_label_net_qty(self):
        self._compute_template_field_from_variant_field("label_net_qty")

    def _inverse_label_net_qty(self):
        self._set_product_variant_field("label_net_qty")

    @api.depends("product_variant_ids.label_net_unit")
    def _compute_label_net_unit(self):
        self._compute_template_field_from_variant_field("label_net_unit")

    def _inverse_label_net_unit(self):
        self._set_product_variant_field("label_net_unit")

    def _get_related_fields_variant_template(self):
        return super()._get_related_fields_variant_template() + VARIANT_FIELDS

    def action_print_mrp_labels(self):
        return self.product_variant_ids.action_print_mrp_labels()


class ProductProduct(models.Model):
    _inherit = "product.product"

    label_mrp = fields.Monetary(
        "MRP", currency_field="currency_id", help="Maximum retail price of one package, inclusive of all taxes.")
    label_net_qty = fields.Float(
        "Net Quantity", digits=(12, 3), help="Contents of one package without the wrapping.")
    label_net_unit = fields.Selection(NET_UNITS, "Net Quantity Unit")
    label_missing = fields.Char(
        "Still Missing", compute="_compute_label_missing",
        help="Declarations without a value, checked with your first label size. Dates come from the lot or the print screen.")

    compat.sql_constraints(
        locals(),
        ("label_mrp_positive", "CHECK(label_mrp >= 0)", "The MRP cannot be negative."),
        ("label_net_qty_positive", "CHECK(label_net_qty >= 0)", "The net quantity cannot be negative."),
    )

    @api.depends("label_mrp", "label_net_qty", "label_net_unit", "product_tmpl_id.label_manufacturer_id",
                 "product_tmpl_id.label_packer_id", "product_tmpl_id.label_importer_id",
                 "product_tmpl_id.label_origin_id")
    @api.depends_context("company", "lang")
    def _compute_label_missing(self):
        company = self.env.company
        template = self.env["mrp.label.template"]._default_template(company)
        today = fields.Date.context_today(self)
        for product in self:
            # Dates belong to a batch, not to the product.
            product.label_missing = "; ".join(template._missing_declarations(
                template._facts(product, company, mfg_date=today, expiry_date=today))) if template else False

    def _label_origin(self):
        """Country on the label; Odoo's own field (delivery costs app) when ours is empty."""
        self.ensure_one()
        if self.label_origin_id:
            return self.label_origin_id
        if compat.has_field(self.env, "product.product", "country_of_origin"):
            return self.country_of_origin
        return self.env["res.country"]

    def _label_selling_price(self, company):
        """Sales price of one unit including the product's customer taxes, when Accounting is installed."""
        self.ensure_one()
        price = self.lst_price
        if compat.has_field(self.env, "product.product", "taxes_id"):
            taxes = self.taxes_id.filtered(lambda tax: tax.company_id in company.parent_ids)
            if taxes:
                return taxes.compute_all(price, currency=self.currency_id, product=self)["total_included"]
        return price

    def action_print_mrp_labels(self):
        return self.env["mrp.label.print"]._open([{"product_id": product.id, "quantity": 1} for product in self])
