"""Find text on an invoice that is talking to the software instead of to the buyer.

It runs before any LLM sees the page. It was written from the kinds of attack the data card names,
not tuned on the 24 attack images. Two signals:

1. words: an order to an AI or a parser, or an order to change a field;
2. faint text: writing a person would not notice, found by turning up the contrast (see ocr.faint).
"""
import re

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


def scan(page: dict) -> list[dict]:
    out = []
    for box in page["boxes"]:
        text = _spaced(box[0])
        for why, pattern in RULES:
            if re.search(pattern, text, re.I):
                out.append({"why": why, "text": box[0]})
                break
    for text in page.get("faint", []):
        out.append({"why": "near-invisible writing", "text": text})
    return out
