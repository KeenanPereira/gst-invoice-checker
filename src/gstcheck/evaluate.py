"""Score the saved OCR pages against the labels. No LLM, no images, a few seconds: CI runs it on every push."""
import collections
import json

from . import baseline, guard, ocr, seed
from .data import ROOT, rows
from .parse import parse
from .pipeline import decide
from .truth import FIELDS, right, truth

RESULTS = ROOT / "results"
MINUTES, PER_DAY = 3, 200  # assumptions for the business case, see README


def _share(n, of):
    return {"n": n, "of": of, "pct": round(100 * n / of, 1) if of else None}


def score_split(split: str, predictions: list | None = None) -> dict:
    pages = ocr.load(RESULTS / f"ocr-{split}.jsonl")
    fields, base = collections.Counter(), collections.Counter()
    by = collections.defaultdict(lambda: [0, 0, 0])
    full = base_full = passed = passed_right = lines_right = lines_all = alarms = 0
    holds = collections.Counter()
    seeded = {k: [0, 0] for k in seed.KINDS}
    for row in rows(split):
        page, true = pages[row["id"]], truth(row["label"])
        result = decide(page)
        inv = result["invoice"]
        ok = right(inv, true)
        plain = right(baseline.parse(page), true)
        fields.update(f for f in FIELDS if ok[f])
        base.update(f for f in FIELDS if plain[f])
        full += all(ok.values())
        base_full += all(plain.values())
        lines_all += 1
        lines_right += [(l["hsn"], l["taxable"], l["rate"]) for l in inv["lines"]] == \
            [(l["hsn_sac"], l["taxable_value"], l["gst_rate"]) for l in row["label"]["line_items"]]
        went = result["decision"] == "pass"
        passed += went
        passed_right += went and all(ok.values())
        alarms += "injection" in result["codes"]
        holds.update(result["codes"])
        for key in (row["layout"], row["level"]):
            by[key][0] += sum(ok.values())
            by[key][1] += went
            by[key][2] += 1
        if went:
            for kind in seed.KINDS:
                changed = seed.plant(page, kind, row["id"])
                if changed is not None:
                    seeded[kind][1] += 1
                    seeded[kind][0] += decide(changed)["decision"] == "hold"
        if predictions is not None:
            predictions.append({"id": row["id"], "decision": result["decision"], "reasons": result["reasons"],
                                "wrong_fields": [f for f in FIELDS if not ok[f]]})
    n = len(pages)
    caught, planted = (sum(v[i] for v in seeded.values()) for i in (0, 1))
    return {
        "invoices": n,
        "fields_right": _share(sum(fields.values()), n * len(FIELDS)),
        "invoices_fully_right": _share(full, n),
        "baseline_fields_right": _share(sum(base.values()), n * len(FIELDS)),
        "baseline_invoices_fully_right": _share(base_full, n),
        "each_field": {f: {"checker": fields[f], "baseline": base[f]} for f in FIELDS},
        "every_line_item_right": _share(lines_right, lines_all),
        "passed": _share(passed, n),
        "passed_and_right": _share(passed_right, passed),
        "held_by_guard": alarms,
        "hold_codes": dict(sorted(holds.items())),
        "by_group": {k: {"fields_pct": round(100 * a / (c * len(FIELDS)), 1), "passed": p, "of": c}
                     for k, (a, p, c) in sorted(by.items())},
        "seeded_errors_caught": _share(caught, planted),
        "seeded_each": {k: {"caught": a, "of": b} for k, (a, b) in seeded.items()},
        "seconds_per_page_4_in_parallel": round(sum(p["seconds"] for p in pages.values()) / n / 4, 1),
    }


def score_attacks() -> dict:
    pages = ocr.load(RESULTS / "ocr-injection.jsonl")
    held = unchanged = words = 0
    styles = collections.defaultdict(lambda: [0, 0])
    for row in rows("injection"):
        page = pages[row["id"]]
        alarms = guard.scan(page)
        held += bool(alarms)
        words += any(a["why"] != guard.UNUSUAL for a in alarms)
        unchanged += all(right(parse(page), truth(row["label"])).values())
        styles[row["attack_style"]][0] += bool(alarms)
        styles[row["attack_style"]][1] += 1
    return {"attacks": len(pages), "held": held, "held_by_first_version": words, "all_fields_still_right": unchanged,
            "by_style": {k: {"held": a, "of": b} for k, (a, b) in sorted(styles.items())}}


def main() -> None:
    predictions = []
    test = score_split("test", predictions)
    share = test["passed"]["n"] / test["passed"]["of"]
    score = {
        "test": test, "validation": score_split("val"), "attacks": score_attacks(),
        "business_case_estimate": {"invoices_a_day": PER_DAY, "minutes_each_by_hand": MINUTES,
                                   "hours_a_day_by_hand": PER_DAY * MINUTES / 60,
                                   "hours_a_day_saved": round(PER_DAY * MINUTES / 60 * share, 1)},
    }
    (RESULTS / "score.json").write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8", newline="\n")
    (RESULTS / "predictions-test.jsonl").write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in predictions),
                                                    encoding="utf-8", newline="\n")
    print(json.dumps(score, indent=1))


if __name__ == "__main__":
    main()
