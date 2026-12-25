# -*- coding: utf-8 -*-
{
    "name": "MRP & Barcode Labels",
    "summary": "Print product labels with MRP, batch and barcode",
    "description": """
MRP & Barcode Labels
====================
Print product labels with MRP, unit sale price, batch, dates, barcode and packer details, in your own label size.
From products, batches and transfers, on label rolls or A4 sheets. Missing declarations are shown before you print.
Free, for Odoo 17, 18, 19 and 20, Community and Enterprise.
""",
    "version": "18.0.1.0.0",
    "category": "Inventory/Inventory",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-mrp-labels",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["product", "stock", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "data/label_template_data.xml",
        "wizard/label_print_views.xml",
        "views/label_template_views.xml",
        "views/product_views.xml",
        "views/stock_views.xml",
        "views/menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
