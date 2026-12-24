# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.label_template import MAX_LABELS
from ..tools import label_engine as engine

SHOWN = 20  # products listed in the checks


class MrpLabelPrint(models.TransientModel):
    _name = "mrp.label.print"
    _description = "Print MRP Labels"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    template_id = fields.Many2one(
        "mrp.label.template", string="Label Size", required=True,
        domain="[('company_id', 'in', [False, company_id])]",
        default=lambda self: self.env["mrp.label.template"]._default_template(self.env.company))
    paper = fields.Selection(related="template_id.paper")
    line_ids = fields.One2many("mrp.label.print.line", "print_id", string="Labels")
    start_position = fields.Integer(
        "Start at Label", default=1, help="On a sheet that is partly used: the first free label, counted row by row.")
    total = fields.Integer("Labels to Print", compute="_compute_total")
    preview = fields.Html(compute="_compute_preview", sanitize=False)
    notes = fields.Html(compute="_compute_preview", sanitize=False)

    @api.depends("line_ids.quantity")
    def _compute_total(self):
        for wizard in self:
            wizard.total = sum(max(line.quantity, 0) for line in wizard.line_ids)

    @api.depends("template_id", "company_id", "line_ids.product_id", "line_ids.batch", "line_ids.mrp",
                 "line_ids.mfg_date", "line_ids.pack_date", "line_ids.expiry_date", "line_ids.quantity")
    @api.depends_context("lang")
    def _compute_preview(self):
        for wizard in self:
            template = wizard.template_id
            lines = wizard.line_ids.filtered("product_id")
            if not template or not lines:
                wizard.preview = wizard.notes = False
                continue
            preview, notes = False, []
            for line in lines[:SHOWN]:
                facts = line._facts()
                label = template._layout(facts)
                if not preview:
                    preview = engine.to_svg(label, 360)
                issues = template._issues(facts, label)
                if issues:
                    notes.append(Markup("<div class='fw-bold mb-1'>%s</div>%s") % (
                        facts["name"] + (" (%s)" % facts["batch"] if facts["batch"] else ""),
                        template._issues_html(issues)))
            if len(lines) > SHOWN:
                notes.append(Markup("<p>%s</p>") % self.env._(
                    "Only the first %s lines are checked here.", SHOWN))
            wizard.preview = preview
            wizard.notes = Markup("").join(notes) or False

    @api.model
    def _open(self, lines, company=None):
        company = company or self.env.company
        wizard = self.create({
            "company_id": company.id,
            "template_id": self._require_template(company).id,
            "line_ids": [(0, 0, values) for values in lines],
        })
        return {
            "type": "ir.actions.act_window", "name": self.env._("Print MRP Labels"), "res_model": self._name,
            "res_id": wizard.id, "view_mode": "form", "views": [(False, "form")], "target": "new",
        }

    @api.model
    def _require_template(self, company):
        template = self.env["mrp.label.template"]._default_template(company)
        if not template:
            raise UserError(self.env._("There is no label size yet. Create one in Labels > Label Sizes."))
        return template

    def _pdf(self):
        self.ensure_one()
        if self.start_position < 1:
            raise UserError(self.env._("The first label on the sheet is number 1."))
        jobs = [(line._facts(), line.quantity) for line in self.line_ids if line.product_id and line.quantity > 0]
        return self.template_id._render(jobs, skip=self.start_position - 1 if self.paper == "sheet" else 0)

    def action_print(self):
        self.ensure_one()
        if self.total < 1:
            raise UserError(self.env._("Enter how many labels to print."))
        if self.total > MAX_LABELS:
            raise UserError(self.env._(
                "%(total)s labels is too many for one file. Print at most %(limit)s at a time.",
                total=self.total, limit=MAX_LABELS))
        if any(line.quantity < 0 for line in self.line_ids):
            raise UserError(self.env._("The number of labels cannot be negative."))
        page = self.template_id._page()
        if self.paper == "sheet" and not 1 <= self.start_position <= page["columns"] * page["rows"]:
            raise UserError(self.env._("This sheet has labels 1 to %s.", page["columns"] * page["rows"]))
        return {"type": "ir.actions.act_url", "url": "/scidecs_mrp_labels/print/%d" % self.id, "target": "new"}


class MrpLabelPrintLine(models.TransientModel):
    _name = "mrp.label.print.line"
    _description = "Print MRP Labels: line"

    print_id = fields.Many2one("mrp.label.print", required=True, ondelete="cascade")
    company_id = fields.Many2one(related="print_id.company_id", store=True)
    product_id = fields.Many2one("product.product", required=True, domain="[('type', 'not in', ['service', 'combo'])]")
    lot_id = fields.Many2one("stock.lot", string="Lot", domain="[('product_id', '=', product_id)]")
    quantity = fields.Integer("Labels", default=1, required=True)
    currency_id = fields.Many2one(related="product_id.currency_id")
    batch = fields.Char("Batch", compute="_compute_from_lot", store=True, readonly=False)
    mrp = fields.Monetary("MRP", compute="_compute_mrp", store=True, readonly=False, currency_field="currency_id")
    mfg_date = fields.Date("Manufactured", compute="_compute_from_lot", store=True, readonly=False)
    pack_date = fields.Date("Packed", compute="_compute_from_lot", store=True, readonly=False)
    expiry_date = fields.Date("Best Before", compute="_compute_from_lot", store=True, readonly=False)

    @api.depends("product_id", "lot_id")
    def _compute_mrp(self):
        for line in self:
            line.mrp = line.lot_id.label_mrp or line.product_id.label_mrp

    @api.depends("lot_id")
    def _compute_from_lot(self):
        for line in self:
            lot = line.lot_id
            line.batch = lot.name if lot else line.batch
            line.mfg_date = lot.label_mfg_date if lot else line.mfg_date
            line.pack_date = lot.label_pack_date if lot else line.pack_date
            line.expiry_date = lot._label_expiry()[0] if lot else line.expiry_date

    @api.onchange("product_id")
    def _onchange_product_id(self):
        if self.lot_id and self.lot_id.product_id != self.product_id:
            self.lot_id = False

    def _facts(self):
        self.ensure_one()
        kind = "best_before"
        if self.lot_id:
            lot_date, lot_kind = self.lot_id._label_expiry()
            kind = lot_kind if lot_date == self.expiry_date else kind
        wizard = self.print_id
        return wizard.template_id._facts(
            self.product_id, wizard.company_id or self.env.company, mrp=self.mrp, batch=self.batch,
            mfg_date=self.mfg_date, pack_date=self.pack_date, expiry_date=self.expiry_date, expiry_kind=kind)
