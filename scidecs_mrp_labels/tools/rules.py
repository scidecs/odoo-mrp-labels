# -*- coding: utf-8 -*-
"""Quantities, prices and required declarations, from the Legal Metrology (Packaged Commodities) Rules, 2011.

Read in the Department of Consumer Affairs' book of the rules and its FAQ (consumeraffairs.gov.in), and in a
consolidated text as amended up to 13 February 2026. Rule numbers are given next to each check.
This helps to fill a label in; it does not decide whether a package complies.
"""
from decimal import ROUND_HALF_UP, Decimal

# unit: (base unit, how many base units, larger unit, base units in the larger unit)
UNITS = {
    "g": ("g", 1, "kg", 1000), "kg": ("g", 1000, "kg", 1000),
    "ml": ("ml", 1, "L", 1000), "l": ("ml", 1000, "L", 1000),
    "cm": ("cm", 1, "m", 100), "m": ("cm", 100, "m", 100),
}
COUNTED = {"piece": ("piece", "pieces"), "unit": ("unit", "units"), "pair": ("pair", "pairs"), "set": ("set", "sets")}

# Rule 7(2), Table I: area of the package's principal display panel -> smallest letter or numeral, in mm
PANEL_HEIGHT = {"50": 1.0, "100": 1.5, "500": 2.5, "2500": 4.0, "over": 6.0}


def _number(value):
    text = "%f" % value.quantize(Decimal("0.001"), ROUND_HALF_UP)
    return text.rstrip("0").rstrip(".") if "." in text else text


def net_quantity(qty, unit):
    """'500 g', '1.5 kg', '750 ml', '10 pieces'. Rule 13: g, ml and cm below one kg, litre or metre."""
    qty = Decimal(str(qty or 0))
    if qty <= 0 or not unit:
        return ""
    if unit in COUNTED:
        return "%s %s" % (_number(qty), COUNTED[unit][0 if qty == 1 else 1])
    base, factor, big, size = UNITS[unit]
    amount = qty * factor
    return "%s %s" % ((_number(amount / size), big) if amount >= size else (_number(amount), base))


def unit_sale_price(mrp, qty, unit):
    """(price, unit) or None. Rule 6(11): per g, ml or cm below one kg, litre or metre, else per kg, litre or
    metre; per number for counted goods; two decimals; not needed when it equals the MRP."""
    mrp, qty = Decimal(str(mrp or 0)), Decimal(str(qty or 0))
    if mrp <= 0 or qty <= 0 or not unit:
        return None
    if unit in COUNTED:
        amount, name = qty, COUNTED[unit][0]
    else:
        base, factor, big, size = UNITS[unit]
        amount = qty * factor
        amount, name = (amount / size, big) if amount >= size else (amount, base)
    if amount == 1:
        return None
    return (mrp / amount).quantize(Decimal("0.01"), ROUND_HALF_UP), name


def is_tiny(qty, unit):
    """Rule 26(a): 10 g or 10 ml or less."""
    return unit in ("g", "kg", "ml", "l") and 0 < Decimal(str(qty or 0)) * UNITS[unit][1] <= 10


def is_bulk(qty, unit):
    """Rule 3(a): more than 25 kg or 25 litres."""
    return unit in ("g", "kg", "ml", "l") and Decimal(str(qty or 0)) * UNITS[unit][1] > 25000


def money(value, symbol, indian=True):
    """'₹1,25,000.00' (Indian grouping) or '$125,000.00'."""
    value = Decimal(str(value or 0)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, cents = ("%.2f" % value).split(".")
    if indian and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(groups + [tail])
    elif not indian:
        whole = "{:,}".format(int(whole))
    return "%s%s.%s" % (symbol, whole, cents)
