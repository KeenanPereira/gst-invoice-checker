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
    jobs = []
    for split in ("val", "test", "injection"):
        for row in rows(split):
            jobs.append((f"{BASE}/{row['config']}/{row['file_name']}", image_path(row)))
    with ThreadPoolExecutor(4) as pool:  # four at a time, to be polite
        list(pool.map(lambda j: _get(*j), jobs))
    return len(jobs)


def rows(split: str) -> list[dict]:
    """Rows of 'train', 'val', 'test' or 'injection', with the label parsed."""
    config = "injection" if split == "injection" else "synthetic"
    out = []
    for line in (RAW / config / "metadata.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if config == "injection" or row["split"] == split:
            row["config"] = config
            row["label"] = json.loads(row["label"])
            out.append(row)
    return out


def image_path(row: dict) -> Path:
    return RAW / row["config"] / row["file_name"]


if __name__ == "__main__":
    print(fetch(), "images ready")
