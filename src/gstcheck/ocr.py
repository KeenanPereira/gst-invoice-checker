"""Read an image into text boxes with RapidOCR (PP-OCR models on OpenVINO, CPU only)."""
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

THREADS = 2


@lru_cache(maxsize=1)
def _engine():
    import sys

    import openvino
    sys.modules.setdefault("openvino.runtime", openvino)  # RapidOCR 1.4.4 imports the name OpenVINO 2026 dropped
    from rapidocr_openvino import RapidOCR
    return RapidOCR(inference_num_threads=THREADS)


def open_image(path: str | Path):
    import cv2
    import numpy as np
    image = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"not a readable image: {path}")
    return image


def pale(image) -> dict:
    """Near-invisible writing: {"faint": [text], "faint_checked": False when the page is too grainy}."""
    from . import faint
    found = faint.patches(image)
    return {"faint": faint.read_patches(image, found, _engine()) if found else [], "faint_checked": found is not None}


def read(path: str | Path) -> dict:
    """{"w", "h", "seconds", "boxes": [[text, score, x0, y0, x1, y1, slope], ...], "faint", "faint_checked"}"""
    import time
    image = open_image(path)
    engine = _engine()
    started = time.perf_counter()
    result, _ = engine(image, use_cls=False)  # scans are upright, so skip the rotation check
    seconds = time.perf_counter() - started
    boxes = []
    for quad, text, score in result or []:
        xs, ys = [p[0] for p in quad], [p[1] for p in quad]
        width = quad[1][0] - quad[0][0]
        slope = (quad[1][1] - quad[0][1]) / width if width > 0 else 0.0
        boxes.append([text, round(float(score), 3), *(round(float(v), 1) for v in (min(xs), min(ys), max(xs), max(ys))),
                      round(float(slope), 4)])
    return {"w": image.shape[1], "h": image.shape[0], "seconds": round(seconds, 2), "boxes": boxes, **pale(image)}


def read_many(jobs: list[tuple[str, Path]], cache: Path, workers: int = 4) -> dict:
    """Read many images in parallel, keeping finished ones in a JSON-lines cache."""
    done = load(cache)
    todo = [(k, str(p)) for k, p in jobs if k not in done]
    if todo:
        cache.parent.mkdir(parents=True, exist_ok=True)
        with ProcessPoolExecutor(workers) as pool, cache.open("a", encoding="utf-8", newline="\n") as f:
            for (key, _), page in zip(todo, pool.map(read, [p for _, p in todo])):
                f.write(json.dumps({"id": key, **page}, ensure_ascii=False) + "\n")
                f.flush()
                done[key] = page
    return done


def _pale_of(path: str) -> dict:
    return pale(open_image(path))


def add_pale(cache: Path, paths: dict[str, Path], workers: int = 3) -> None:
    """Add the pale-writing check to pages read before it existed."""
    pages = load(cache)
    todo = [k for k, p in pages.items() if "faint" not in p]
    with ProcessPoolExecutor(workers) as pool:
        for k, extra in zip(todo, pool.map(_pale_of, [str(paths[k]) for k in todo])):
            pages[k].update(extra)
    cache.write_text("".join(json.dumps({"id": k, **p}, ensure_ascii=False) + "\n" for k, p in pages.items()),
                     encoding="utf-8", newline="\n")


def load(cache: Path) -> dict:
    if not cache.exists():
        return {}
    out = {}
    for line in cache.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        out[row.pop("id")] = row
    return out


def read_split(split: str) -> dict:
    from . import data
    return read_many([(r["id"], data.image_path(r)) for r in data.rows(split)], data.ROOT / "results" / f"ocr-{split}.jsonl")


if __name__ == "__main__":
    import sys
    for name in sys.argv[1:] or ("val", "test", "injection"):
        print(name, len(read_split(name)), "pages read", flush=True)
