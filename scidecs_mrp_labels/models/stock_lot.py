# -*- coding: utf-8 -*-
from odoo import fields, models

from . import compat


class StockLot(models.Model):
    _inherit = "stock.lot"

    label_currency_id = fields.Many2one(related="product_id.currency_id", string="Label Currency")
    label_mrp = fields.Monetary(
        "Batch MRP", currency_field="label_currency_id", help="Only when this batch has another MRP than the product.")
    label_mfg_date = fields.Date("Manufactured On")
    label_pack_date = fields.Date("Packed On")
    label_expiry_date = fields.Date(
        "Best Before", help="Empty: the best before date, else the expiration date, of Odoo's Expiration Dates feature.")

    compat.sql_constraints(
        locals(), ("label_mrp_positive", "CHECK(label_mrp >= 0)", "The MRP cannot be negative."))

    def _label_expiry(self):
        """(date, 'best_before' or 'use_by') of this batch."""
        self.ensure_one()
        if self.label_expiry_date:
            return self.label_expiry_date, "best_before"
        for name, kind in (("use_date", "best_before"), ("expiration_date", "use_by")):
            if compat.has_field(self.env, "stock.lot", name) and self[name]:
                return fields.Datetime.context_timestamp(self, self[name]).date(), kind
        return False, "best_before"

    def action_print_mrp_labels(self):
        company = self.company_id[:1] if len(self.company_id) == 1 else self.env.company
        return self.env["mrp.label.print"]._open(
            [{"product_id": lot.product_id.id, "lot_id": lot.id, "quantity": 1} for lot in self], company)
