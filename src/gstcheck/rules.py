"""The checks a GST clerk makes, each returning a plain reason to hold the invoice."""
from . import gstin as g

PAISE = 0.011        # for sums of printed amounts
SURE = 0.9           # OCR confidence below which a person confirms the invoice number
LINE_TAX = 0.02      # each printed tax amount is itself rounded
RATE_CHANGE = "2025-09-22"
# GST Council, 56th meeting: 12% and 28% were withdrawn for most goods from 22 Sep 2025, 40% added.
RATES_BEFORE = {0, 0.1, 0.25, 1.5, 3, 5, 12, 18, 28}
RATES_AFTER = {0, 0.1, 0.25, 1.5, 3, 5, 18, 40}
REQUIRED = {
    "invoice_number": "invoice number", "invoice_date": "invoice date", "supplier_gstin": "supplier GSTIN",
    "place_of_supply": "place of supply", "taxable_value": "taxable value", "grand_total": "grand total",
}


def check(inv: dict) -> list[dict]:
    """[{"code", "reason"}]. An empty list means every check could be made and passed."""
    out = []

    def hold(code, reason):
        out.append({"code": code, "reason": reason})

    for field, name in REQUIRED.items():
        if inv.get(field) is None:
            hold("unread", f"Could not read the {name}")

    if inv.get("invoice_number") and inv.get("invoice_number_score", 1.0) < SURE:
        hold("unread", f"Not sure of the invoice number, it looks like {inv['invoice_number']}")
    if inv.get("gstins_unread") and not inv.get("buyer_gstin"):
        hold("unread", "Could not read the buyer GSTIN")

    for who in ("supplier", "buyer"):
        number = inv.get(f"{who}_gstin")
        if number and not g.is_valid(number):
            hold("gstin", f"The {who} GSTIN {number} fails its check character or format")

    seller, buyer, pos = inv.get("supplier_gstin"), inv.get("buyer_gstin"), inv.get("place_of_supply")
    if buyer and pos and buyer[:2] != pos:
        hold("place", f"Buyer GSTIN is from state {buyer[:2]} but the place of supply is {pos}")

    cgst, sgst, igst = (inv.get(k) for k in ("cgst", "sgst", "igst"))
    local, inter = cgst is not None or sgst is not None, igst is not None
    if not local and not inter:
        hold("unread", "Could not read any tax total")
    elif seller and pos:
        if seller[:2] == pos and inter:
            hold("split", "Sale within one state must carry CGST and SGST, not IGST")
        if seller[:2] != pos and local:
            hold("split", "Sale to another state must carry IGST, not CGST and SGST")
    if local and (cgst is None or sgst is None):
        hold("unread", "Could not read both CGST and SGST")
    elif local and abs(cgst - sgst) > PAISE:
        hold("tax", f"CGST {cgst:.2f} and SGST {sgst:.2f} should be equal")

    taxable, total = inv.get("taxable_value"), inv.get("grand_total")
    tax = sum(v for v in (cgst, sgst, igst) if v is not None)
    rounding = inv.get("round_off")
    if taxable is not None and total is not None and (local or inter):
        gap = round(total - taxable - tax, 2)  # what rounding to the nearest rupee should explain
        if abs(gap) > 0.5 + PAISE:
            hold("total", f"Taxable value and tax miss the grand total by {gap:.2f}")
        elif rounding is not None and abs(abs(gap) - abs(rounding)) > PAISE:  # OCR often loses the minus sign
            hold("total", f"Round-off is printed as {rounding:.2f} but should be {gap:.2f}")

    lines = inv.get("lines") or []
    if not lines or any(l["taxable"] is None or l["rate"] is None for l in lines):
        hold("unread", "Could not read every line item")
    else:
        if taxable is not None and abs(sum(l["taxable"] for l in lines) - taxable) > PAISE:
            hold("lines", "Line items do not add up to the taxable value")
        due = sum(l["taxable"] * l["rate"] / 100 for l in lines)
        if (local or inter) and abs(due - tax) > LINE_TAX * (len(lines) + 1):
            hold("tax", f"Tax charged is {tax:.2f} but the line rates give {due:.2f}")
        for l in lines:
            if l["tax"] is not None and abs(l["tax"] - l["taxable"] * l["rate"] / 100) > LINE_TAX:
                hold("tax", f"Line tax for HSN {l['hsn']} does not match its rate")
        if inv.get("invoice_date"):
            allowed = RATES_AFTER if inv["invoice_date"] >= RATE_CHANGE else RATES_BEFORE
            for rate in sorted({l["rate"] for l in lines} - allowed):
                hold("rate", f"{rate:g}% is not a GST rate in force on {inv['invoice_date']}")
    return out
