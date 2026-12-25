"""The simple version: the same OCR text, read top to bottom with regular expressions and no layout."""
import re

GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
AMOUNT = r"\D{0,12}?(-?[\d,]+\.\d{2})"


def parse(page: dict) -> dict:
    from .parse import find_date
    text = "\n".join(b[0] for b in page["boxes"])

    def amount(label):
        found = re.findall(rf"(?i){label}[^\d\n]*\n?{AMOUNT}", text)
        return float(found[-1].replace(",", "")) if found else None

    gstins = GSTIN.findall(text)
    number = re.search(r"(?i)(?:invoice no\.?|bill)\s*[:.]*\s*([A-Z0-9/-]*\d[A-Z0-9/-]*)", text)
    pos = re.search(r"\((\d{2})\)", text)
    dates = [d for d in (find_date(b[0]) for b in page["boxes"]) if d]
    return {
        "invoice_number": number[1] if number else None,
        "invoice_date": dates[0] if dates else None,
        "supplier_gstin": gstins[0] if gstins else None,
        "buyer_gstin": gstins[1] if len(gstins) > 1 else None,
        "place_of_supply": pos[1] if pos else None,
        "taxable_value": amount("taxable value"), "cgst": amount("cgst"), "sgst": amount("sgst"),
        "igst": amount("igst"), "grand_total": amount("(?:grand )?total"),
    }
