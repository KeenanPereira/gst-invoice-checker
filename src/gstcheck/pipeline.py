"""A folder of invoice images in, a pass-or-hold queue out."""
import csv
import html
import json
import time
from pathlib import Path

from . import guard, llm, rules
from .parse import parse

IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
COLUMNS = ["file", "decision", "reasons", "suggestion", "invoice_number", "invoice_date", "supplier_gstin", "buyer_gstin",
           "place_of_supply", "taxable_value", "cgst", "sgst", "igst", "round_off", "grand_total", "hsn_codes"]


def decide(page: dict, seen: set | None = None, use_llm: bool = False) -> dict:
    """Read, guard and check one OCR'd page. `seen` holds (supplier GSTIN, invoice number) already processed."""
    invoice = parse(page)
    alarms = guard.scan(page)
    reasons = [f"Text for a person to look at ({a['why']}): {a['text'][:120]}" for a in alarms]
    found = rules.check(invoice)
    reasons += [f["reason"] for f in found]
    key = (invoice["supplier_gstin"], invoice["invoice_number"])
    if seen is not None and all(key):
        if key in seen:
            reasons.append(f"Invoice {key[1]} from {key[0]} was already processed")
        seen.add(key)
    suggestion = {}
    if use_llm and not alarms:
        for field in rules.REQUIRED:
            if invoice[field] is None and (guess := llm.suggest(page, field)):
                suggestion[field] = guess
    return {"decision": "hold" if reasons else "pass", "reasons": reasons, "suggestion": suggestion,
            "codes": sorted({f["code"] for f in found} | ({"injection"} if alarms else set())), "invoice": invoice}


def _record(file: str, result: dict) -> dict:
    inv = result["invoice"]
    row = {"file": file, "decision": result["decision"], "reasons": " | ".join(result["reasons"]),
           "suggestion": "; ".join(f"{k}: {v}" for k, v in result["suggestion"].items()),
           "hsn_codes": " ".join(l["hsn"] for l in inv["lines"])}
    row |= {k: inv[k] for k in COLUMNS if k in inv}
    # A cell that starts like a formula could run in a spreadsheet, and invoice text is untrusted
    return {k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for k, v in row.items()}


def run(inbox: Path, out: Path, use_llm: bool = False) -> list[dict]:
    """Process images not yet in out/queue.csv, then rewrite the hold list a person works from."""
    from .ocr import read
    out.mkdir(parents=True, exist_ok=True)
    queue = out / "queue.csv"
    rows = list(csv.DictReader(queue.open(encoding="utf-8-sig", newline=""))) if queue.exists() else []
    done = {r["file"] for r in rows}
    seen = {(r["supplier_gstin"], r["invoice_number"]) for r in rows if r["supplier_gstin"] and r["invoice_number"]}
    for path in sorted(p for p in inbox.iterdir() if p.suffix.lower() in IMAGES and p.name not in done):
        try:
            result = decide(read(path), seen, use_llm)
            row = _record(path.name, result)
        except Exception as error:  # one bad file must not stop the batch
            row = {"file": path.name, "decision": "hold", "reasons": f"Could not process the file: {error}"}
        rows.append({c: row.get(c, "") if row.get(c) is not None else "" for c in COLUMNS})
        print(f"{rows[-1]['decision'].upper():5} {path.name}  {rows[-1]['reasons']}", flush=True)
    with queue.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    _hold_page(rows, out / "holds.html")
    return rows


def watch(inbox: Path, out: Path, use_llm: bool, every: int = 30) -> None:
    while True:
        run(inbox, out, use_llm)
        time.sleep(every)


def _hold_page(rows: list[dict], path: Path) -> None:
    held = [r for r in rows if r["decision"] == "hold"]
    e = html.escape
    body = "".join(f"<tr><td>{e(r['file'])}<td>{e(r['invoice_number'])}<td>{e(str(r['grand_total']))}<td>"
                   + "<br>".join(e(x) for x in r["reasons"].split(" | "))
                   + (f"<br><i>LLM suggestion, not checked: {e(r['suggestion'])}</i>" if r["suggestion"] else "") for r in held)
    path.write_text(f"<!doctype html><meta charset=utf-8><title>Invoices on hold</title><style>body{{font:15px system-ui;margin:2rem}}"
                    f"td,th{{padding:.5rem;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}}</style>"
                    f"<h1>{len(held)} of {len(rows)} invoices on hold</h1><table><tr><th>File<th>Invoice<th>Total<th>Why{body}</table>",
                    encoding="utf-8")


def to_json(result: dict) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False)
