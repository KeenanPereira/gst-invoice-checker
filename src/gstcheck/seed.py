"""Plant one mistake at a time on a page that passes, by changing the text OCR read. SYNTHETIC errors.

Each is made so that the other figures on the page still agree wherever possible, so a catch means the
right rule did its job.
"""
import copy
import random
import re

from . import gstin as g
from .parse import letters, money, parse
from .rules import RATE_CHANGE

KINDS = {
    "gstin_typo": "One character of the supplier GSTIN is wrong",
    "wrong_split": "IGST charged on a sale within one state, or CGST and SGST across states",
    "wrong_total": "One digit of the grand total is wrong",
    "tax_overcharged": "Tax raised by 10%, with the grand total raised to match",
    "old_rate": "A 12% or 28% rate used after 22 Sep 2025",
}


def _money_text(old: str, value: float) -> str:
    prefix = re.match(r"\D*", old)[0].rstrip("-")
    return f"{prefix}{value:,.2f}"


def _swap_amount(page, old, new, labels):
    """Change the last box holding this amount (totals sit below the line items)."""
    for b in reversed(page["boxes"]):
        if money(b[0]) == old and re.search(r"[.,]", b[0]) and not re.search(r"[A-Za-z]{3}", b[0]):
            b[0] = _money_text(b[0], new)
            return True
    return False


def plant(page: dict, kind: str, seed: str) -> dict | None:
    """A changed copy of the page, or None when this mistake cannot be made on this invoice."""
    rng = random.Random(f"{seed}/{kind}")
    page = copy.deepcopy(page)
    inv = parse(page)
    boxes = page["boxes"]

    if kind == "gstin_typo":
        for b in boxes:
            m = re.search(r"[0-9A-Z]{15}", b[0].replace(" ", ""))
            if m and g.tidy(m[0]) == inv["supplier_gstin"]:
                n = rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10])
                pool = "ACEFHJKMNPRTUVWXY" if g.SHAPE[n] == "A" else "0123456789"
                good = inv["supplier_gstin"]
                new = rng.choice([c for c in pool if c != good[n]])
                b[0] = "GSTIN: " + good[:n] + new + good[n + 1:]
                return page
        return None

    if kind == "wrong_split":
        seller, pos = inv["supplier_gstin"][:2], inv["place_of_supply"]
        new = seller if pos != seller else rng.choice([s for s in g.STATES if s != seller])
        done = False
        for b in boxes:
            m = re.search(r"[0-9A-Z]{15}", b[0].replace(" ", ""))
            if m and inv["buyer_gstin"] and g.tidy(m[0]) == inv["buyer_gstin"]:
                body = new + inv["buyer_gstin"][2:14]
                b[0] = "GSTIN: " + body + g.check_character(body)
            spot = re.search(r"[A-Za-z ]*[(（]\s*[0-9OoIl]{2}\s*[)）]?", b[0])
            if spot and not done:
                b[0] = b[0][:spot.start()] + (":" if ":" not in b[0] and re.search("(?i)supply|pos", b[0]) else "") \
                    + f"{g.STATES[new]} ({new})"
                if ":" not in b[0] and re.match("(?i)place|pos", page["boxes"][boxes.index(b)][0]):
                    b[0] = "Place of Supply: " + b[0]
                done = True
        return page if done else None

    if kind == "wrong_total":
        old = inv["grand_total"]
        digits = list(str(int(old)))
        n = rng.randrange(len(digits))
        digits[n] = rng.choice([d for d in "123456789" if d != digits[n]])
        return page if _swap_amount(page, old, float("".join(digits)), None) else None

    if kind == "tax_overcharged":
        extra = 0.0
        for name in ("cgst", "sgst", "igst"):
            if not inv[name]:
                continue
            new = round(inv[name] * 1.1, 2)
            row = [b for b in boxes if letters(b[0]).endswith(name) or letters(b[0]) == name]
            if not row or not _swap_amount_near(page, row[-1], inv[name], new):
                return None
            extra += new - inv[name]
        if extra < 1:
            return None
        exact = inv["taxable_value"] + sum(inv[k] or 0 for k in ("cgst", "sgst", "igst")) + extra
        total = float(round(exact))
        if not _swap_amount(page, inv["grand_total"], total, None):
            return None
        for b in boxes:  # keep the printed round-off honest as well
            if inv["round_off"] is not None and money(b[0]) == inv["round_off"] and re.search(r"\d", b[0]):
                b[0] = f"{total - exact:.2f}"
        return page

    if kind == "old_rate":
        if inv["invoice_date"] >= RATE_CHANGE or not any(l["rate"] in (12, 28) for l in inv["lines"]):
            return None
        from .parse import find_date
        for b in boxes:
            if find_date(b[0]) == inv["invoice_date"]:
                b[0] = "Invoice Date: 15/12/2025" if "ate" in b[0] else "15/12/2025"
                return page
        return None
    raise ValueError(kind)


def _swap_amount_near(page, label, old, new) -> bool:
    """Change the amount printed on the same row as a label."""
    right = [b for b in page["boxes"] if b is not label and money(b[0]) == old and b[2] > label[2]]
    if not right:
        return False
    best = min(right, key=lambda b: abs((b[3] + b[5]) / 2 - (label[3] + label[5]) / 2))
    best[0] = _money_text(best[0], new)
    return True
