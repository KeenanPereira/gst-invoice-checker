"""Turn OCR boxes into invoice fields, using where the text sits as well as what it says.

A phone photo is tilted, and the tilt changes down the page, so rows are found by following the
local slope of the text. Labels are matched loosely because OCR drops letters.
"""
import re
from datetime import date
from statistics import median

from rapidfuzz import fuzz

from .gstin import STATES, tidy

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
TOTAL_LABELS = {
    "taxable": ("taxablevalue", "taxable"),
    "cgst": ("cgst",), "sgst": ("sgst",), "igst": ("igst",),
    "round_off": ("roundoff",),
    "grand_total": ("grandtotal", "total"),
}


class Box:
    __slots__ = ("text", "score", "x0", "x1", "xc", "yc", "h", "slope", "row")

    def __init__(self, raw):
        self.text, self.score, self.x0, y0, self.x1, y1, self.slope = raw
        self.xc, self.yc = (self.x0 + self.x1) / 2, (y0 + y1) / 2
        self.h = max(6.0, (y1 - y0) - abs(self.slope) * (self.x1 - self.x0))
        self.row = self.yc


def _slope_model(boxes):
    """slope = a + b*y, from the long boxes, whose tilt is measured best."""
    import numpy as np
    long = [b for b in boxes if b.x1 - b.x0 > 6 * b.h] or [b for b in boxes if b.x1 - b.x0 > 3 * b.h]
    if len(long) < 3:
        return median([b.slope for b in boxes] or [0.0]), 0.0
    y = np.array([b.yc for b in long])
    s = np.array([b.slope for b in long])
    keep = np.ones(len(y), bool)
    a = c = 0.0
    for _ in range(3):
        c, a = np.polyfit(y[keep], s[keep], 1) if keep.sum() >= 3 else (0.0, float(np.median(s)))
        miss = np.abs(s - (a + c * y))
        keep = miss <= max(0.006, 2 * float(np.median(miss)))
    return float(a), float(c)


def rows_of(page: dict) -> list[list[Box]]:
    boxes = [Box(b) for b in page["boxes"] if b[0].strip()]
    if not boxes:
        return []
    a, c = _slope_model(boxes)
    middle = page["w"] / 2
    for b in boxes:
        b.row = b.yc - (a + c * b.yc) * (b.xc - middle)
    boxes.sort(key=lambda b: b.row)
    rows = [[boxes[0]]]
    for b in boxes[1:]:
        centre = sum(x.row for x in rows[-1]) / len(rows[-1])
        if b.row - centre < 0.5 * min(b.h, median(x.h for x in rows[-1])):
            rows[-1].append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b.x0) for r in rows]


def letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower().replace("0", "o").replace("1", "l"))


def money(text: str) -> float | None:
    """'Rs.35.740.00', '9,36270' and '1,16,630.28' all end in two paise digits, whatever OCR made of the marks."""
    m = re.search(r"(-?)\s*(\d[\d.,\s]*)$", re.sub(r"(?i)^\W*(rs|rl|r5(?=[.\s])|inr|₹)[.\s]*", "", text.strip()))
    if not m:
        return None
    digits = re.sub(r"\D", "", m[2])
    if len(digits) < 3:
        return None
    return round(int(digits) / 100 * (-1 if m[1] else 1), 2)


def find_date(text: str) -> str | None:
    """Indian order: day first. Accepts 03/06/2026, 03-06-26, 3 Jun 2026 and 2026-06-03."""
    t = text.replace("O", "0").replace("o", "0") if re.search(r"\d[-/.]", text) else text
    if m := re.search(r"(20\d{2})-(\d{2})-(\d{2})", t):
        y, mo, d = (int(x) for x in m.groups())
    elif m := re.search(r"(?<![\d,.])(\d{1,2})[-/. ](\d{1,2})[-/. ](20\d{2}|\d{2})(?![\d,.])", t):
        d, mo, y = (int(x) for x in m.groups())
        y += 2000 if y < 100 else 0
    elif m := re.search(r"(?<!\d)(\d{1,2})[-/. ]?([A-Za-z]{3})[a-z]*[-/., ]*(20\d{2})", t):
        name = m[2].lower()
        near = sorted(MONTHS, key=lambda k: -sum(a == b for a, b in zip(k, name)))
        score = [sum(a == b for a, b in zip(k, name)) for k in near]
        if score[0] < 2 or score[1] == score[0]:  # 'juw' could be Jun or Jul: do not guess
            return None
        d, mo, y = int(m[1]), MONTHS[near[0]], int(m[3])
    else:
        return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _value_right(row, i, label_words):
    """The value printed after a label: the rest of the label's own box, else the next box."""
    text = row[i].text
    m = re.search(r"[:!;]\s*(\S.*)$", text)
    if m:
        return m[1]
    return row[i + 1].text if i + 1 < len(row) else None


def _invoice_number(rows):
    for row in rows:
        for i, b in enumerate(row):
            key = letters(b.text.split(":")[0])
            if (fuzz.ratio(key[:9], "invoiceno") >= 80 and "date" not in key) or re.match(r"(?i)^b[i1l]{1,3}[l1i]?\s*(no)?\.?\s*:\s*\S*\d", b.text):
                value = _value_right(row, i, 2)
                if value and re.search(r"\d", value):
                    score = next((x.score for x in row if value in x.text), b.score)
                    return _tidy_number(re.sub(r"\s", "", value).strip(".:")).upper(), score
    return None, 0.0


def _tidy_number(value: str) -> str:
    """In a part that is nearly all digits, a lone look-alike letter is a digit: 'INV/2S-26' is 'INV/25-26'."""
    swap = str.maketrans("OoSsIlBZ", "00551182")
    return "".join(p.translate(swap) if sum(c.isdigit() for c in p) >= len(p) / 2 else p
                   for p in re.split(r"([/-])", value))


def _gstins(rows):
    """GSTINs down the page (supplier first, then buyer), and how many GSTIN labels have no readable number."""
    found, unread = [], 0
    for row in rows:
        for b in row:
            m = re.search(r"(?i)[G6C][S5]T[I1L]{0,2}N\s*[:.;]?\s*([0-9A-Z ]{12,})", b.text)
            raw = m[1] if m else None
            if raw is None:
                bare = re.sub(r"\s", "", b.text)
                if re.fullmatch(r"[0-9OI]{2}[0-9A-Z]{13}", bare):
                    raw = bare
            if raw and re.search(r"\d", raw):  # "GSTIN: UNREGISTERED" is a buyer without one
                found.append(tidy(raw))
            elif re.search(r"(?i)[G6C][S5]T[I1L]{0,2}N", b.text) and fuzz.partial_ratio("unregistered", letters(b.text)) < 75:
                unread += 1
    return found, unread


def _state_code(rows):
    """The two digits in 'Place of Supply: Kerala (32)', or failing that the state's name."""
    for row in rows:
        text = " ".join(b.text for b in row).replace("（", "(").replace("）", ")")
        m = re.search(r"(?i)(?:supply|\bpos\b)\W*(.*)$", text)
        if not m:
            continue
        code = re.search(r"\(\s*([0-9OoIl]{2})\s*\)?", m[1])
        code = re.sub("[Oo]", "0", re.sub("[Il]", "1", code[1])) if code else None
        if code in STATES:
            return code
        name = letters(re.split(r"\(", m[1])[0])
        best = max(STATES, key=lambda c: fuzz.ratio(name, letters(STATES[c])))
        if fuzz.ratio(name, letters(STATES[best])) >= 80:
            return best
    return None


def _label_of(row):
    """Which total a row states, if any."""
    for b in row:
        key = letters(re.split(r"\d", b.text)[0] if re.match(r"[A-Za-z]", b.text) else b.text)
        key = re.sub(r"rs$", "", key)
        for name, words in TOTAL_LABELS.items():
            if any(fuzz.ratio(key, w) >= (75 if len(w) > 5 else 100) for w in words):
                return name
        if key in ("cgsi", "cg5t", "ccst", "cgs"):
            return "cgst"
        if key in ("sgsi", "s6st", "scst", "sgs"):
            return "sgst"
        if key in ("lgst", "igsi", "gst", "lgsi"):
            return "igst"
    return None


def _totals(rows):
    """Read upwards from the grand total, so table headings that share the words are never mistaken for totals."""
    end = None
    for n, row in enumerate(rows):
        if _label_of(row) == "grand_total" and money(row[-1].text) is not None:
            end = n
    if end is None:
        end = len(rows) - 1
    out, first = {}, len(rows)
    for n in range(end, -1, -1):
        name = _label_of(rows[n])
        if name is None or name in out:
            if len(out) >= 3 and end - n > 8:
                break
            continue
        value = money(rows[n][-1].text) if len(rows[n]) <= 3 else None
        if value is not None:
            out[name] = value
            first = n
            if name == "taxable":
                break
    return out, first


RATES = {"0", "3", "5", "12", "18", "28", "40"}


def _rate(digits: str) -> float:
    """OCR often reads the % sign as a digit: '5%' as '54', '18%' as '184'. Drop it only if a real rate is left."""
    if digits not in RATES and digits[:-1] in RATES:
        digits = digits[:-1]
    return float(digits)


def _split_glued(items_row, taxable):
    """'1816,983.90' is '18' and '16,983.90' run together. The split counts only if the tax then works out."""
    for b, _ in items_row:
        for rate in sorted(RATES, key=len, reverse=True):
            if b.text.startswith(rate) and rate != "0":
                tax = money(b.text[len(rate):].strip())
                full = taxable * float(rate) / 100
                if tax is not None and min(abs(tax - full), abs(tax - full / 2)) <= 0.02:
                    return b, float(rate), tax
    return None


def _rate_from_tax(taxable: float, tax: float) -> float | None:
    """The rate that explains a line's tax to the paisa, for lines where OCR missed the rate."""
    fits = [float(r) for r in RATES if abs(taxable * float(r) / 100 - tax) <= 0.02]
    return fits[0] if len(fits) == 1 else None


def _lines(rows, end, taxes_per_line):
    """Line items above the totals: HSN, taxable value, GST rate and tax."""
    items = []
    start = 0
    for n, row in enumerate(rows[:end]):
        text = letters("".join(b.text for b in row))
        if "description" in text or "hsnsac" in text or ("item" in text and "amount" in text):
            start = n + 1
    pending = None
    for row in rows[start:end]:
        joined = " ".join(b.text for b in row)
        slip = re.search(r"(?i)H[S5]?[NHM]?\D{0,3}(\d{4,8})\W*G[S5]T\W{0,2}(\d{1,3})", joined)
        if slip:  # till receipt: the amount is on the row above
            items.append({"hsn": slip[1], "taxable": pending, "rate": _rate(slip[2]), "tax": None})
            pending = None
            continue
        amounts = [(b, money(b.text)) for b in row if re.fullmatch(r"[\d.,\s]*\d[.,]?\d{2}", b.text.strip())
                   and re.search(r"[.,]", b.text)]
        hsn = next((b for b in row if re.fullmatch(r"\d{4}|\d{6}|\d{8}", b.text.strip())), None)
        if hsn is None:
            pending = amounts[-1][1] if amounts else pending
            continue
        after = [(b, v) for b, v in amounts if b.x0 > hsn.x0]
        pct = [b for b in row if b.x0 > hsn.x1 and re.fullmatch(r"\d{1,2}\s*%?", b.text.strip())]
        gst = pct[-1] if pct else None
        before = [v for b, v in after if gst is None or b.xc < gst.xc]
        taxes = [money(b.text) for b in row if gst is not None and b.xc > gst.xc and re.search(r"\d{3}|\d\D\d\d", b.text)]
        taxes = [v for v in taxes if v is not None]
        taxes = taxes if len(taxes) == taxes_per_line else []
        if gst is None and len(after) >= 2:
            for n in range(1, len(after)):
                glued = _split_glued(after[n:n + 1], after[n - 1][1])
                if glued:
                    b, rate, tax = glued
                    rest = [v for x, v in after[n + 1:]]
                    items.append({"hsn": hsn.text.strip(), "taxable": after[n - 1][1], "rate": rate,
                                  "tax": round(tax + sum(rest), 2)})
                    break
            else:
                values = [v for _, v in after]
                item = {"hsn": hsn.text.strip(), "taxable": None, "rate": None, "tax": None}
                if len(values) == 2 + taxes_per_line:  # unit rate, taxable value, tax
                    item["taxable"], item["tax"] = values[1], round(sum(values[2:]), 2)
                    item["rate"] = _rate_from_tax(item["taxable"], item["tax"])
                items.append(item)
            continue
        items.append({"hsn": hsn.text.strip(), "taxable": before[-1] if before else None,
                      "rate": float(re.sub(r"[%\s]", "", gst.text)) if gst else None,
                      "tax": round(sum(taxes), 2) if taxes else None})
    return items


def parse(page: dict) -> dict:
    rows = rows_of(page)
    totals, first = _totals(rows)
    gstins, unread = _gstins(rows[:first])
    dates = [d for d in (find_date(b.text) for r in rows for b in r) if d]
    pos = _state_code(rows)
    number, score = _invoice_number(rows)
    return {
        "invoice_number": number, "invoice_number_score": score,
        "invoice_date": dates[0] if dates else None,
        "supplier_gstin": gstins[0] if gstins else None,
        "buyer_gstin": gstins[1] if len(gstins) > 1 else None,
        "gstins_unread": unread,
        "place_of_supply": pos,
        "taxable_value": totals.get("taxable"),
        "cgst": totals.get("cgst"),
        "sgst": totals.get("sgst"),
        "igst": totals.get("igst"),
        "round_off": totals.get("round_off"),
        "grand_total": totals.get("grand_total"),
        "lines": _lines(rows, first, 2 if "igst" not in totals else 1),
    }
