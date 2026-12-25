# -*- coding: utf-8 -*-
"""Small shims so one code base installs on Odoo 18, 19 and 20."""
from odoo import models, release

ODOO_MAJOR = int(str(release.version_info[0]).split("~")[-1].split(".")[0])

# Odoo 19+ ignores ``_sql_constraints``; ``models.Constraint`` does not exist on
# Odoo 18. Both forms yield the same PostgreSQL constraint name.
HAS_CONSTRAINT = hasattr(models, "Constraint")

# ``type='json'`` is a deprecated alias of ``jsonrpc`` since Odoo 19.
JSON_ROUTE = "jsonrpc" if ODOO_MAJOR >= 19 else "json"


def sql_constraints(namespace, *specs):
    """Declare ``(key, definition, message)`` constraints in a model body."""
    if HAS_CONSTRAINT:
        for key, definition, message in specs:
            namespace["_%s" % key] = models.Constraint(definition, message)
    else:
        namespace["_sql_constraints"] = [tuple(spec) for spec in specs]


def has_field(env, model, field):
    return field in env[model]._fields


def is_counted(env, uom):
    """True when the unit of measure counts pieces (units, dozens...), so that quantity means labels."""
    if not uom:
        return False
    if "category_id" in uom._fields:  # Odoo 18
        return uom.category_id == env.ref("uom.product_uom_categ_unit", raise_if_not_found=False)
    unit = env.ref("uom.product_uom_unit", raise_if_not_found=False)
    return bool(unit) and uom._has_common_reference(unit)


def check_read(records):
    """Raise ``AccessError`` unless the user may read ``records`` (rights and record rules)."""
    if hasattr(records, "check_access"):
        records.check_access("read")
    else:  # Odoo 17
        records.check_access_rights("read")
        records.check_access_rule("read")


def stocked_product():
    """Values of a stocked product: ``is_storable`` does not exist on Odoo 17."""
    return {"type": "product"} if ODOO_MAJOR < 18 else {"type": "consu", "is_storable": True}
