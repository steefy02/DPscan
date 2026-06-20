#!/usr/bin/env python3
"""
dp_eval.py — Dark Pattern Detection Evaluator
Computes precision, recall, and F1 from DPscan-style JSON result files.

Single file:
    python dp_eval.py results.json

Multiple files (pooled):
    python dp_eval.py a.json b.json c.json

Category breakdown — one folder per category, one JSON per website inside:
    python dp_eval.py results/
    python dp_eval.py results/ecommerce/ results/news/ results/booking/

Flags:
    --include-suspicions    also count suspicions as positive predictions
    --output FILE           export full results to CSV
"""

import json
import re
import sys
import argparse
import csv
from pathlib import Path


def normalize(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.strip().lower())


def evaluate_item(item: dict, include_suspicions: bool = False) -> dict:
    gt_raw: list[str] = item.get("ground_truth") or []
    gt_norm = set(normalize(g) for g in gt_raw)

    detections = item.get("model_response", {}).get("detections") or []
    det_raw = [d["DP_name"] for d in detections if "DP_name" in d]

    if include_suspicions:
        suspicions = item.get("model_response", {}).get("suspicions") or []
        sus_raw = [s["DP_name"] for s in suspicions if "DP_name" in s]
        det_norm_set = set(normalize(d) for d in det_raw)
        for s in sus_raw:
            if normalize(s) not in det_norm_set:
                det_raw.append(s)
                det_norm_set.add(normalize(s))

    det_norm = [normalize(d) for d in det_raw]
    seen = set()
    det_norm_dedup, det_raw_dedup = [], []
    for raw, norm in zip(det_raw, det_norm):
        if norm not in seen:
            seen.add(norm)
            det_norm_dedup.append(norm)
            det_raw_dedup.append(raw)
    det_norm, det_raw = det_norm_dedup, det_raw_dedup

    tp_raw = [r for r, n in zip(det_raw, det_norm) if n in gt_norm]
    fp_raw = [r for r, n in zip(det_raw, det_norm) if n not in gt_norm]
    fn_raw = [g for g in gt_raw if normalize(g) not in set(det_norm)]

    tp, fp, fn = len(tp_raw), len(fp_raw), len(fn_raw)

    if tp + fp == 0 and fn == 0:
        precision = recall = f1 = 1.0
    else:
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1        = (2 * precision * recall / (precision + recall)
                     if (precision + recall) > 0 else 0.0)

    return {
        "image_name": item.get("image_name", "?"),
        "image_id":   item.get("image_id"),
        "tp_labels": tp_raw, "fp_labels": fp_raw, "fn_labels": fn_raw,
        "tp": tp, "fp": fp, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
    }


def evaluate_per_label(results: list[dict]) -> list[dict]:
    stats: dict[str, dict] = {}

    def touch(label_raw):
        key = normalize(label_raw)
        if key not in stats:
            stats[key] = {"label": label_raw, "tp": 0, "fp": 0, "fn": 0}
        return key

    for r in results:
        for l in r["tp_labels"]: stats[touch(l)]["tp"] += 1
        for l in r["fp_labels"]: stats[touch(l)]["fp"] += 1
        for l in r["fn_labels"]: stats[touch(l)]["fn"] += 1

    out = []
    for s in stats.values():
        tp, fp, fn = s["tp"], s["fp"], s["fn"]
        p  = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r  = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
        out.append({**s, "precision": p, "recall": r, "f1": f1})
    return sorted(out, key=lambda x: x["f1"], reverse=True)


def micro_average(results: list[dict]) -> dict:
    tp = sum(r["tp"] for r in results)
    fp = sum(r["fp"] for r in results)
    fn = sum(r["fn"] for r in results)
    p  = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    r  = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def macro_average(results: list[dict]) -> dict:
    if not results:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    p  = sum(r["precision"] for r in results) / len(results)
    r  = sum(r["recall"]    for r in results) / len(results)
    f1 = sum(r["f1"]        for r in results) / len(results)
    return {"precision": p, "recall": r, "f1": f1}


def collect_files(paths: list[str]) -> list[Path]:
    files = []
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            print(f"Warning: path not found — {p}", file=sys.stderr)
            continue
        if p.is_dir():
            found = sorted(p.glob("*.json"))
            if not found:
                print(f"Warning: no JSON files in {p}", file=sys.stderr)
            files.extend(found)
        elif p.suffix.lower() == ".json":
            files.append(p)
        else:
            print(f"Warning: skipping non-JSON file — {p}", file=sys.stderr)
    return files


def load_file(path: Path, include_suspicions: bool) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"Error: invalid JSON in {path} — {e}", file=sys.stderr)
        return []
    if not isinstance(data, list):
        print(f"Error: {path} must contain a JSON array.", file=sys.stderr)
        return []
    return [evaluate_item(item, include_suspicions) for item in data]


def color(text, code): return f"\033[{code}m{text}\033[0m"
def green(t):  return color(t, "32")
def yellow(t): return color(t, "33")
def red(t):    return color(t, "31")
def bold(t):   return color(t, "1")
def dim(t):    return color(t, "2")

def score_color(v: float) -> str:
    s = f"{v:.3f}"
    if v >= 0.75: return green(s)
    if v >= 0.45: return yellow(s)
    return red(s)

SEP  = "─" * 72
SEP2 = "━" * 72


def print_micro_row(micro: dict, label: str = "", indent: str = "  "):
    print(f"{indent}{label:<32}  "
          f"TP={micro['tp']:>3}  FP={micro['fp']:>3}  FN={micro['fn']:>3}    "
          f"P={score_color(micro['precision'])}  "
          f"R={score_color(micro['recall'])}  "
          f"F1={score_color(micro['f1'])}")


def print_per_label_block(per_label: list[dict], indent: str = "  "):
    if not per_label:
        return
    col_w = max(len(s["label"]) for s in per_label) + 2
    hdr = f"{indent}{'Label':<{col_w}}  {'TP':>4}  {'FP':>4}  {'FN':>4}    {'P':>8}  {'R':>8}  {'F1':>8}"
    print(hdr)
    print(indent + "─" * (len(hdr) - len(indent)))
    for s in per_label:
        print(f"{indent}{s['label']:<{col_w}}  {s['tp']:>4}  {s['fp']:>4}  {s['fn']:>4}    "
              f"{score_color(s['precision']):>8}  "
              f"{score_color(s['recall']):>8}  "
              f"{score_color(s['f1']):>8}")


def print_report(
    categories: dict,
    overall_per_image: list[dict],
    overall_micro: dict,
    overall_macro: dict,
    include_suspicions: bool,
):
    mode = "detections + suspicions" if include_suspicions else "detections only"
    multi_category = len(categories) > 1

    print()
    print(bold("  DPscan Evaluation Report"))
    print(dim(f"  Mode: {mode}"))
    print()

    if multi_category:
        print(bold("  Category summary"))
        print()
        for cat_name, cat in categories.items():
            n_sites  = len(cat["files"])
            n_images = sum(len(v) for v in cat["files"].values())
            label = f"{cat_name}  ({n_sites} site{'s' if n_sites!=1 else ''}, {n_images} pg)"
            print_micro_row(cat["micro"], label)
        print()
        print_micro_row(overall_micro, bold("OVERALL"), indent="  ")
        print()
        print(SEP2)

    for cat_name, cat in categories.items():
        n_sites  = len(cat["files"])
        n_images = sum(len(v) for v in cat["files"].values())

        print()
        if multi_category:
            print(bold(f"  Category: {cat_name}") +
                  dim(f"  ({n_sites} site{'s' if n_sites!=1 else ''}, {n_images} page{'s' if n_images!=1 else ''})"))
        else:
            print(bold(f"  {cat_name}"))
        print()

        for fname, per_image in cat["files"].items():
            file_micro = micro_average(per_image)
            n = len(per_image)
            print_micro_row(file_micro, f"{fname}  ({n} pg)", indent="    ")

        print()
        print(f"    {dim('micro')}   ", end="")
        m = cat["micro"]
        print(f"TP={m['tp']:>3}  FP={m['fp']:>3}  FN={m['fn']:>3}    "
              f"P={score_color(m['precision'])}  R={score_color(m['recall'])}  F1={score_color(m['f1'])}")
        mc = cat["macro"]
        print(f"    {dim('macro')}              "
              f"             P={score_color(mc['precision'])}  R={score_color(mc['recall'])}  F1={score_color(mc['f1'])}")
        print()

        print(dim("    Per-label:"))
        print_per_label_block(cat["per_label"], indent="    ")
        print()
        print(SEP)

    if multi_category:
        print()
        print(bold("  Overall"))
        print()
        m = overall_micro
        print(f"    {'micro':<32}  TP={m['tp']:>3}  FP={m['fp']:>3}  FN={m['fn']:>3}    "
              f"P={score_color(m['precision'])}  R={score_color(m['recall'])}  F1={score_color(m['f1'])}")
        mc = overall_macro
        print(f"    {'macro':<32}               "
              f"             P={score_color(mc['precision'])}  R={score_color(mc['recall'])}  F1={score_color(mc['f1'])}")
        print()
        print(bold("  Per-label (all categories):"))
        print_per_label_block(evaluate_per_label(overall_per_image))
        print()

    print(dim("  Color key: ") + green("≥ 0.75") + "  " + yellow("≥ 0.45") + "  " + red("< 0.45"))
    print()


def write_csv(out_path, categories, overall_per_image, overall_micro, overall_macro):
    p = Path(out_path)
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)

        w.writerow(["=== CATEGORY SUMMARY ==="])
        w.writerow(["category", "n_sites", "n_pages",
                    "TP", "FP", "FN",
                    "micro_P", "micro_R", "micro_F1",
                    "macro_P", "macro_R", "macro_F1"])
        for cat_name, cat in categories.items():
            n_sites  = len(cat["files"])
            n_images = sum(len(v) for v in cat["files"].values())
            m, mc = cat["micro"], cat["macro"]
            w.writerow([cat_name, n_sites, n_images,
                        m["tp"], m["fp"], m["fn"],
                        f"{m['precision']:.4f}", f"{m['recall']:.4f}", f"{m['f1']:.4f}",
                        f"{mc['precision']:.4f}", f"{mc['recall']:.4f}", f"{mc['f1']:.4f}"])
        om, omc = overall_micro, overall_macro
        w.writerow(["OVERALL",
                    sum(len(c["files"]) for c in categories.values()),
                    len(overall_per_image),
                    om["tp"], om["fp"], om["fn"],
                    f"{om['precision']:.4f}", f"{om['recall']:.4f}", f"{om['f1']:.4f}",
                    f"{omc['precision']:.4f}", f"{omc['recall']:.4f}", f"{omc['f1']:.4f}"])
        w.writerow([])

        w.writerow(["=== PER-LABEL BY CATEGORY ==="])
        w.writerow(["category", "label", "TP", "FP", "FN", "Precision", "Recall", "F1"])
        for cat_name, cat in categories.items():
            for s in cat["per_label"]:
                w.writerow([cat_name, s["label"], s["tp"], s["fp"], s["fn"],
                            f"{s['precision']:.4f}", f"{s['recall']:.4f}", f"{s['f1']:.4f}"])
        w.writerow([])

        w.writerow(["=== PER-LABEL OVERALL ==="])
        w.writerow(["label", "TP", "FP", "FN", "Precision", "Recall", "F1"])
        for s in evaluate_per_label(overall_per_image):
            w.writerow([s["label"], s["tp"], s["fp"], s["fn"],
                        f"{s['precision']:.4f}", f"{s['recall']:.4f}", f"{s['f1']:.4f}"])

    print(f"  CSV saved → {p.resolve()}")


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate dark pattern detection results (precision / recall / F1).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python dp_eval.py results.json
  python dp_eval.py a.json b.json c.json
  python dp_eval.py results/
  python dp_eval.py results/ecommerce results/news
  python dp_eval.py results/ --output report.csv
        """,
    )
    parser.add_argument("inputs", nargs="+",
                        help="JSON file(s) or folder(s) to evaluate")
    parser.add_argument("--include-suspicions", action="store_true",
                        help="Also count suspicions as positive predictions")
    parser.add_argument("--output", metavar="FILE",
                        help="Export full results to a CSV file")
    args = parser.parse_args()

    files = collect_files(args.inputs)
    if not files:
        print("Error: no JSON files found.", file=sys.stderr)
        sys.exit(1)

    categories: dict[str, dict] = {}
    for fpath in files:
        cat_name = fpath.parent.name
        if cat_name not in categories:
            categories[cat_name] = {"files": {}, "per_label": [], "micro": {}, "macro": {}}
        per_image = load_file(fpath, args.include_suspicions)
        if per_image:
            categories[cat_name]["files"][fpath.name] = per_image

    for cat in categories.values():
        all_items = [item for img_list in cat["files"].values() for item in img_list]
        cat["per_label"] = evaluate_per_label(all_items)
        cat["micro"]     = micro_average(all_items)
        cat["macro"]     = macro_average(all_items)

    overall_per_image = [item for cat in categories.values()
                         for img_list in cat["files"].values()
                         for item in img_list]
    overall_micro = micro_average(overall_per_image)
    overall_macro = macro_average(overall_per_image)

    print_report(
        categories, overall_per_image, overall_micro, overall_macro,
        include_suspicions=args.include_suspicions,
    )

    if args.output:
        write_csv(args.output, categories, overall_per_image, overall_micro, overall_macro)


if __name__ == "__main__":
    main()