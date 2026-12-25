"""python -m gstcheck fetch | read | run <inbox> | check <image> | evaluate | llm-eval"""
import argparse
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser(prog="gstcheck")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch", help="download the public invoices (95 MB)")
    sub.add_parser("read", help="OCR them (about 10 minutes on a laptop)")
    r = sub.add_parser("run", help="check every new image in a folder")
    r.add_argument("inbox", type=Path)
    r.add_argument("--out", type=Path, default=Path("out"))
    r.add_argument("--watch", action="store_true", help="keep checking the folder")
    r.add_argument("--llm", action="store_true", help="ask the LLM to suggest unread fields")
    c = sub.add_parser("check", help="check one image and print JSON")
    c.add_argument("image", type=Path)
    sub.add_parser("evaluate", help="score the saved OCR and write results/score.json")
    sub.add_parser("llm-eval", help="measure the LLM (needs LLM_BASE_URL)")
    a = p.parse_args()

    if a.command == "fetch":
        from .data import fetch
        print(fetch(), "images ready")
    elif a.command == "read":
        from . import ocr
        for split in ("val", "test", "injection"):
            ocr.read_split(split)
    elif a.command == "run":
        from .pipeline import run, watch
        (watch if a.watch else run)(a.inbox, a.out, a.llm)
    elif a.command == "check":
        from .ocr import read
        from .pipeline import decide, to_json
        print(to_json(decide(read(a.image))))
    elif a.command == "evaluate":
        from .evaluate import main as go
        go()
    else:
        from .llm_eval import main as go
        go()


if __name__ == "__main__":
    main()
