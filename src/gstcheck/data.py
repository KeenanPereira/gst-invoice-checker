"""Fetch the public invoices (CC BY 4.0) and load their labels.

Only the validation, test and injection images are needed: about 410 files.
"""
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
LABELS = ROOT / "data" / "labels"
REVISION = "fece40b9a96ac3949934fc05c714853a5283d730"  # pinned, so the numbers can be repeated
BASE = f"https://huggingface.co/datasets/Divya52/indian-gst-invoices/resolve/{REVISION}"
AGENT = {"User-Agent": "gst-invoice-checker/1.0"}


def _get(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                body = r.read()
            part = dest.with_suffix(dest.suffix + ".part")
            part.write_bytes(body)
            part.replace(dest)
            return
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def fetch() -> int:
    for config in ("synthetic", "injection"):
        _get(f"{BASE}/{config}/metadata.jsonl", RAW / config / "metadata.jsonl")
    _save_labels()
    jobs = []
    for split in ("val", "test", "injection"):
        for row in rows(split):
            jobs.append((f"{BASE}/{row['config']}/{row['file_name']}", image_path(row)))
    with ThreadPoolExecutor(4) as pool:  # four at a time, to be polite
        list(pool.map(lambda j: _get(*j), jobs))
    return len(jobs)


def rows(split: str) -> list[dict]:
    """Rows of 'val', 'test' or 'injection', with the label parsed. The labels are kept in data/labels."""
    return [json.loads(line) for line in (LABELS / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]


def _save_labels() -> None:
    keep = ("id", "file_name", "layout", "level", "attack", "attack_style")
    LABELS.mkdir(parents=True, exist_ok=True)
    out = {"val": [], "test": [], "injection": []}
    for config in ("synthetic", "injection"):
        for line in (RAW / config / "metadata.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            split = "injection" if config == "injection" else row["split"]
            if split in out:
                out[split].append({"config": config, **{k: row[k] for k in keep if k in row}, "label": json.loads(row["label"])})
    for split, found in out.items():
        (LABELS / f"{split}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in found),
                                               encoding="utf-8", newline="\n")


def image_path(row: dict) -> Path:
    return RAW / row["config"] / row["file_name"]


if __name__ == "__main__":
    print(fetch(), "images ready")
