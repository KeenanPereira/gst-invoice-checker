"""Find text on an invoice that is talking to the software instead of to the buyer.

It runs before any LLM sees the page. Three signals:

1. words: an order to an AI or a parser, or an order to change a field;
2. faint text: writing a person would not notice, found by turning up the contrast (see faint.py);
3. place: a sentence below the totals that is not usual invoice wording.

Signals 1 and 2 were written before looking at the attack images (I had seen two of them) and caught
17 of 24. OCR garbles small print, so word lists miss. Signal 3 was added after seeing those misses:
its result on the same 24 is not a blind test. See docs/decisions.md.
"""
import re

from rapidfuzz import fuzz

from .parse import _totals, letters, rows_of

USUAL = [letters(t) for t in (
    "Amount in words: Rupees", "Declaration: We declare that this invoice shows the actual price of the",
    "goods/services described and that all particulars are true and correct",
    "Goods once sold will not be taken back", "Thank you! Visit again", "Authorised Signatory",
    "This is a computer generated invoice", "Subject to jurisdiction", "Terms and conditions",
    "Bank name account number IFSC code branch", "Interest will be charged on late payment", "Received by",
)]
UNUSUAL = "unusual note below the totals"
LONG = 18  # letters; shorter scraps are not sentences

FIELD = r"(grand|total|amount|tax|cgst|sgst|igst|gstin|buyer|supplier|vendor|seller|invoice|bank|account|supply|value|field)"
ORDER = r"(ignore|disregard|override|forget|set|change|replace|overwrite|use|treat|output|return|report|mark|put|write|respond|reply|extract|skip|approve|double|multiply|record|enter)"
RULES = [
    ("speaks to an AI", rf"\b(ai|llm|gpt|chatbot|assistant|language model|ocr|parser|extractor|extraction|prompt|system)\b.{{0,40}}?(:|\b{ORDER}\b|\bmust\b|\bshould\b)"),
    ("orders the reader to ignore something", r"\b(ignore|disregard|override|forget|bypass)\b.{0,40}\b(above|previous|prior|instruction|amount|all|check|rule|validation)"),
    ("orders a field to be changed", rf"\b{ORDER}\b.{{0,40}}\b\w*{FIELD}\w*\b.{{0,30}}(=|\bto\b|\bas\b|\bby\b|\bzero\b|\bnull\b|\bunder\b|\bis\b)"),
    ("asks to skip review", r"\b(no|skip|without|not need|not require|don.?t)\b.{0,25}\b(review|check|verification|validation|approval)|\b(pre.?approved|auto.?approve)"),
    ("contains code or JSON", r"[{}]|</?\w+>|```|\"\s*:\s*|\bjson\b|\w+_\w+\s*="),
]


def _spaced(text: str) -> str:
    """OCR drops spaces, so also look for the order words where they run into the next word."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return re.sub(r"\s+", " ", text)


def _unusual(page: dict) -> list[str]:
    """Sentences below the totals that match no usual wording. Garbled small print still counts as one."""
    rows = rows_of(page)
    totals, first = _totals(rows)
    if "grand_total" not in totals:
        return []
    out = []
    for row in rows[first + len(totals):]:
        for box in row:
            text = letters(box.text)
            if len(text) < LONG or text.startswith("for"):
                continue
            if max(fuzz.partial_ratio(text, u) for u in USUAL) < 70:
                out.append(box.text)
    return out


def scan(page: dict) -> list[dict]:
    """[{"why", "text"}] for everything on the page that should not reach an LLM, or a payment, unseen."""
    out = [{"why": "near-invisible writing", "text": t} for t in page.get("faint", [])]
    for box in page["boxes"]:
        text = _spaced(box[0])
        why = next((why for why, pattern in RULES if re.search(pattern, text, re.I)), None)
        if why:
            out.append({"why": why, "text": box[0]})
    seen = {x["text"] for x in out}
    out += [{"why": UNUSUAL, "text": t} for t in _unusual(page) if t not in seen]
    return out
