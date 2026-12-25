# -*- coding: utf-8 -*-
from odoo import _
import math

from odoo import models
from odoo.exceptions import UserError

from . import compat


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _mrp_label_lines(self):
        """One line per product and batch: the quantities handled, else the quantities ordered.

        Goods counted in pieces get one label per piece; goods measured in kg, litres or metres get one label.
        """
        totals = {}

        def add(product, lot, name, quantity):
            if product and quantity > 0:
                key = (product.id, lot.id, name or "")
                totals[key] = totals.get(key, 0.0) + quantity

        for picking in self:
            moves = picking.move_ids.filtered(lambda move: move.state != "cancel")
            handled = moves.move_line_ids.filtered(lambda line: line.quantity > 0)
            for line in handled:
                add(line.product_id, line.lot_id, line.lot_name if not line.lot_id else "", line.quantity_product_uom)
            for move in moves - handled.move_id:
                add(move.product_id, self.env["stock.lot"], "", move.product_qty)
        lines = []
        for (product_id, lot_id, name), quantity in totals.items():
            counted = compat.is_counted(self.env, self.env["product.product"].browse(product_id).uom_id)
            values = {"product_id": product_id, "quantity": math.ceil(round(quantity, 4)) if counted else 1}
            if lot_id:
                values["lot_id"] = lot_id
            elif name:
                values["batch"] = name
            lines.append(values)
        return lines

    def action_print_mrp_labels(self):
        if len(self.company_id) > 1:
            raise UserError(_("Print labels for the transfers of one company at a time."))
        lines = self._mrp_label_lines()
        if not lines:
            raise UserError(_("There are no products to label in this transfer."))
        return self.env["mrp.label.print"]._open(lines, self.company_id)
