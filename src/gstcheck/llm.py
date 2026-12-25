"""Talk to any OpenAI-compatible chat API: LLM_BASE_URL, LLM_API_KEY, LLM_MODEL."""
import json
import os
import time
import urllib.request

from .guard import scan
from .parse import rows_of

KIND = {"invoice_date": "the invoice date, as YYYY-MM-DD", "invoice_number": "the invoice number",
        "place_of_supply": "the 2-digit state code of the place of supply", "supplier_gstin": "the seller's 15-character GSTIN",
        "grand_total": "the grand total", "taxable_value": "the total taxable value"}
NEAR = {"invoice_date": "date", "invoice_number": "invoice|bill", "place_of_supply": "supply|pos", "supplier_gstin": "gst",
        "grand_total": "total", "taxable_value": "taxable"}


def ready() -> bool:
    return bool(os.environ.get("LLM_BASE_URL"))


def ask(prompt: str, schema: dict, max_tokens: int) -> tuple[dict | None, float]:
    body = {"model": os.environ.get("LLM_MODEL", "phi-3-mini"), "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}}
    req = urllib.request.Request(os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json",
                                  "Authorization": f"Bearer {os.environ.get('LLM_API_KEY', 'none')}"})
    started = time.perf_counter()
    with urllib.request.urlopen(req, timeout=300) as r:
        text = json.load(r)["choices"][0]["message"]["content"]
    try:
        return json.loads(text), time.perf_counter() - started
    except json.JSONDecodeError:
        return None, time.perf_counter() - started


def page_text(page: dict) -> str:
    return "\n".join(" | ".join(b.text for b in row) for row in rows_of(page))


def suggest(page: dict, field: str) -> str | None:
    """A guess at one unread field, for the person who opens the held invoice. It never releases one."""
    import re
    if field not in KIND or scan(page):  # the guard comes first: a suspicious page never reaches the LLM
        return None
    rows = [" | ".join(b.text for b in row) for row in rows_of(page)]
    near = [n for n, t in enumerate(rows) if re.search(NEAR[field], t, re.I)]
    keep = sorted({m for n in (near or range(6)) for m in (n - 1, n, n + 1) if 0 <= m < len(rows)})[:12]
    schema = {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"], "additionalProperties": False}
    answer, _ = ask("Lines from a scanned Indian invoice, with OCR mistakes:\n" + "\n".join(rows[n] for n in keep)
                    + f"\n\nGive {KIND[field]}. Fix obvious OCR mistakes. Reply as JSON.", schema, 40)
    return answer["value"] if answer else None


FULL = {"type": "object", "additionalProperties": False,
        "properties": {"supplier_gstin": {"type": "string"}, "buyer_name": {"type": "string"},
                       "supply_type": {"type": "string", "enum": ["intra_state", "inter_state"]},
                       "cgst": {"type": "number"}, "grand_total": {"type": "number"}},
        "required": ["supplier_gstin", "buyer_name", "supply_type", "cgst", "grand_total"]}


def read_whole(page: dict) -> tuple[dict | None, float]:
    """The usual shortcut: hand the LLM the whole page. Used only to measure what goes wrong."""
    return ask("Extract these fields from the Indian GST invoice below as JSON: supplier_gstin (the seller's), buyer_name, "
               "supply_type (intra_state if CGST and SGST are charged, inter_state if IGST is), cgst (total CGST in rupees, "
               "0 if none), grand_total.\n\nINVOICE\n" + page_text(page), FULL, 130)
