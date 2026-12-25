# -*- coding: utf-8 -*-
from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..models import compat


class LabelController(http.Controller):
    """The PDF is drawn when it is opened: nothing is stored. Records are read with the user's own rights."""

    def _pdf(self, model, record_id, method, filename):
        record = request.env[model].browse(record_id).exists()
        if not record:
            return request.not_found()
        try:
            compat.check_read(record)
            content = getattr(record, method)()
        except AccessError:
            return request.not_found()
        except UserError as error:
            return request.make_response(
                str(error), headers=[("Content-Type", "text/plain; charset=utf-8")], status=400)
        return request.make_response(content, headers=[
            ("Content-Type", "application/pdf"), ("Content-Length", str(len(content))),
            ("Content-Disposition", 'inline; filename="%s"' % filename), ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff")])

    @http.route("/scidecs_mrp_labels/print/<int:record_id>", type="http", auth="user")
    def print_labels(self, record_id, **_kwargs):
        return self._pdf("mrp.label.print", record_id, "_pdf", "labels.pdf")

    @http.route("/scidecs_mrp_labels/test/<int:record_id>", type="http", auth="user")
    def test_page(self, record_id, **_kwargs):
        return self._pdf("mrp.label.template", record_id, "_test_pdf", "label-test.pdf")
