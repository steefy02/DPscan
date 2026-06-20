import json
import re
import argparse
import csv
from pathlib import Path


def normalize(label: str) -> str:
    return re.sub(r"[^a-z0-9]", "", label.strip().lower())


def evaluate_session(session: dict) -> dict:
    gt_norm  = set(normalize(g) for g in session.get("ground_truth") or [])
    pred_raw = session.get("dynamic_dps") or []
    pred_norm = [normalize(p) for p in pred_raw]

    # deduplicate predictions
    seen = set()
    pred_raw_dedup, pred_norm_dedup = [], []
    for raw, norm in zip(pred_raw, pred_norm):
        if norm not in seen:
            seen.add(norm)
            pred_raw_dedup.append(raw)
            pred_norm_dedup.append(norm)
    pred_raw, pred_norm = pred_raw_dedup, pred_norm_dedup

    tp_raw = [r for r, n in zip(pred_raw, pred_norm) if n in gt_norm]
    fp_raw = [r for r, n in zip(pred_raw, pred_norm) if n not in gt_norm]
    fn_raw = [g for g in (session.get("ground_truth") or []) if normalize(g) not in set(pred_norm)]

    tp, fp, fn = len(tp_raw), len(fp_raw), len(fn_raw)

    if tp + fp == 0 and fn == 0:
        precision = recall = f1 = 1.0
    else:
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall    = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1        = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    return {
        "session_id": session["session_id"],
        "platform": session.get("platform_type", "?"),
        "tp": tp, "fp": fp, "fn": fn,
        "tp_labels": tp_raw, "fp_labels": fp_raw, "fn_labels": fn_raw,
        "precision": precision, "recall": recall, "f1": f1,
    }


def per_label_stats(results: list[dict]) -> list[dict]:
    stats = {}
    def touch(label):
        key = normalize(label)
        if key not in stats:
            stats[key] = {"label": label, "tp": 0, "fp": 0, "fn": 0}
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


def micro_avg(results: list[dict]) -> dict:
    tp = sum(r["tp"] for r in results)
    fp = sum(r["fp"] for r in results)
    fn = sum(r["fn"] for r in results)
    p  = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    r  = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def macro_avg(results: list[dict]) -> dict:
    p  = sum(r["precision"] for r in results) / len(results)
    r  = sum(r["recall"]    for r in results) / len(results)
    f1 = sum(r["f1"]        for r in results) / len(results)
    return {"precision": p, "recall": r, "f1": f1, "n": len(results)}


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

SEP = "─" * 72


def print_report(results, per_label, micro, macro):
    print()
    print(bold("  Final Analysis — Dynamic DP Evaluation"))
    print(dim("  Predictions: dynamic_dps from session GT JSON"))
    print(dim("  Ground truth: manually annotated ground_truth per session"))
    print()

    m = micro
    print(f"  micro  TP={m['tp']}  FP={m['fp']}  FN={m['fn']}    "
          f"P={score_color(m['precision'])}  "
          f"R={score_color(m['recall'])}  "
          f"F1={score_color(m['f1'])}")
    mc = macro
    print(f"  macro ({mc["n"]}/{len(results)} sessions)          "
          f"P={score_color(mc["precision"])}  "
          f"R={score_color(mc["recall"])}  "
          f"F1={score_color(mc["f1"])}")
    print()

    print(bold("  Per-label breakdown"))
    col_w = max(len(s["label"]) for s in per_label) + 2
    hdr = f"  {'Label':<{col_w}}  {'TP':>4}  {'FP':>4}  {'FN':>4}    {'P':>8}  {'R':>8}  {'F1':>8}"
    print(hdr)
    print("  " + "─" * (len(hdr) - 2))
    for s in per_label:
        print(f"  {s['label']:<{col_w}}  {s['tp']:>4}  {s['fp']:>4}  {s['fn']:>4}    "
              f"{score_color(s['precision']):>8}  "
              f"{score_color(s['recall']):>8}  "
              f"{score_color(s['f1']):>8}")
    print()
    print(dim("  Color key: ") + green("≥ 0.75") + "  " + yellow("≥ 0.45") + "  " + red("< 0.45"))
    print()


def write_csv(path, results, per_label, micro, macro):
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["=== AGGREGATE ==="])
        w.writerow(["type", "TP", "FP", "FN", "Precision", "Recall", "F1"])
        m = micro
        w.writerow(["micro", m["tp"], m["fp"], m["fn"],
                    f"{m['precision']:.4f}", f"{m['recall']:.4f}", f"{m['f1']:.4f}"])
        mc = macro
        w.writerow(["macro", "", "", "",
                    f"{mc['precision']:.4f}", f"{mc['recall']:.4f}", f"{mc['f1']:.4f}"])
        w.writerow([])
        w.writerow(["=== PER-SESSION ==="])
        w.writerow(["session_id", "platform", "TP", "FP", "FN",
                    "Precision", "Recall", "F1",
                    "TP_labels", "FP_labels", "FN_labels"])
        for r in results:
            w.writerow([r["session_id"], r["platform"],
                        r["tp"], r["fp"], r["fn"],
                        f"{r['precision']:.4f}", f"{r['recall']:.4f}", f"{r['f1']:.4f}",
                        "; ".join(r["tp_labels"]),
                        "; ".join(r["fp_labels"]),
                        "; ".join(r["fn_labels"])])
        w.writerow([])
        w.writerow(["=== PER-LABEL ==="])
        w.writerow(["label", "TP", "FP", "FN", "Precision", "Recall", "F1"])
        for s in per_label:
            w.writerow([s["label"], s["tp"], s["fp"], s["fn"],
                        f"{s['precision']:.4f}", f"{s['recall']:.4f}", f"{s['f1']:.4f}"])
    print(f"  CSV saved → {Path(path).resolve()}")


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate dynamic DP detection from session GT JSON."
    )
    parser.add_argument("input", help="Session GT JSON with dynamic_dps and ground_truth fields")
    parser.add_argument("--output", metavar="FILE", help="Export results to CSV")
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as f:
        sessions = json.load(f)

    results = [evaluate_session(s) for s in sessions]
    pl      = per_label_stats(results)
    micro   = micro_avg(results)
    macro   = macro_avg(results)

    print_report(results, pl, micro, macro)

    if args.output:
        write_csv(args.output, results, pl, micro, macro)


if __name__ == "__main__":
    main()