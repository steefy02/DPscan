import json
import sys
from collections import defaultdict

# UIGuard category mapping
CATEGORY_MAP = {
    "POP-UP AD":                  "Nagging (NG)",
    "POP-UP TO RATE":             "Nagging (NG)",
    "POP-UP TO UPGRADE":          "Nagging (NG)",
    "FORCED CONTINUITY":          "Sneaking (SN)",
    "CHECKBOX SELECTED":          "Interface Inference (II)",
    "NO CHECKBOX":                "Interface Inference (II)",
    "FALSE HIERARCHY":            "Interface Inference (II)",
    "DISGUISED AD":               "Interface Inference (II)",
    "SMALL CLOSE BUTTON":         "Interface Inference (II)",
    "SOCIAL PYRAMID":             "Forced Action (FA)",
    "PRIVACY ZUCKERING":          "Forced Action (FA)",
    "COUNTDOWN AD":               "Forced Action (FA)",
    "WATCH AD TO UNLOCK FEATURES":"Forced Action (FA)",
    "PAY TO AVOID AD":            "Forced Action (FA)",
}

CATEGORIES = ["Nagging (NG)", "Sneaking (SN)", "Interface Inference (II)", "Forced Action (FA)"]
N_THRESHOLD = 10

def evaluate(json_path):
    with open(json_path, encoding='utf-8') as f:
        data = json.load(f)

    skipped = sum(1 for e in data if e.get("model_response") is None)
    evaluated = len(data) - skipped

    # Per DP type counters
    tp_type = defaultdict(int)
    fp_type = defaultdict(int)
    fn_type = defaultdict(int)

    # No DP tracking
    no_dp_tp = no_dp_fp = no_dp_fn = 0

    for entry in data:
        if entry.get("model_response") is None:
            continue

        gt = set(g.upper().strip() for g in entry["ground_truth"])
        response = entry["model_response"]

        if response.get("dark_patterns_found") and response.get("detections"):
            predicted = set(d["DP_name"].upper().strip() for d in response["detections"])
        else:
            predicted = set()

        is_no_dp = gt == {"NO DP"}

        if is_no_dp:
            if len(predicted) == 0:
                no_dp_tp += 1
            else:
                no_dp_fp += 1
        else:
            dp_labels = gt
            if len(predicted) == 0:
                no_dp_fn += 1
            for label in dp_labels:
                if label in predicted:
                    tp_type[label] += 1
                else:
                    fn_type[label] += 1
            for label in predicted:
                if label not in dp_labels:
                    fp_type[label] += 1

    # --- Per DP type table ---
    all_types = sorted(set(list(tp_type.keys()) + list(fn_type.keys()) + list(fp_type.keys())),
                       key=lambda x: -(tp_type[x] + fn_type[x]))

    print(f"\n{'='*75}")
    print(f"EVALUATION RESULTS (UIGuard-style) — {json_path}")
    print(f"{'='*75}")
    print(f"Total: {len(data)}  |  Skipped: {skipped}  |  Evaluated: {evaluated}\n")

    print(f"{'DP Type':<40} {'GT':>5} {'Det':>5} {'Prec':>7} {'Rec':>7} {'F1':>7}")
    print("-"*75)
    for dp in all_types:
        tp = tp_type[dp]; fp = fp_type[dp]; fn = fn_type[dp]
        gt_n = tp + fn
        det_n = tp + fp
        p = tp/(tp+fp) if (tp+fp) > 0 else 0.0
        r = tp/(tp+fn) if (tp+fn) > 0 else 0.0
        f = 2*p*r/(p+r) if (p+r) > 0 else 0.0
        flag = " *" if gt_n < N_THRESHOLD else ""
        print(f"{dp:<40} {gt_n:>5} {det_n:>5} {p:>7.2f} {r:>7.2f} {f:>7.2f}{flag}")

    # --- Category-level aggregation (UIGuard style) ---
    print(f"\n{'--- Category-level (UIGuard macro style) ---':}")
    print(f"{'Category':<25} {'GT':>5} {'Det':>5} {'Prec':>7} {'Rec':>7} {'F1':>7}")
    print("-"*55)

    cat_f1s = []
    cat_f1s_filtered = []  # excluding n<10 types

    for cat in CATEGORIES:
        cat_tp = cat_fp = cat_fn = 0
        cat_tp_f = cat_fp_f = cat_fn_f = 0
        for dp, mapped_cat in CATEGORY_MAP.items():
            if mapped_cat != cat:
                continue
            gt_n = tp_type[dp] + fn_type[dp]
            cat_tp += tp_type[dp]
            cat_fp += fp_type[dp]
            cat_fn += fn_type[dp]
            if gt_n >= N_THRESHOLD:
                cat_tp_f += tp_type[dp]
                cat_fp_f += fp_type[dp]
                cat_fn_f += fn_type[dp]

        gt_total = cat_tp + cat_fn
        det_total = cat_tp + cat_fp
        p = cat_tp/(cat_tp+cat_fp) if (cat_tp+cat_fp) > 0 else 0.0
        r = cat_tp/(cat_tp+cat_fn) if (cat_tp+cat_fn) > 0 else 0.0
        f = 2*p*r/(p+r) if (p+r) > 0 else 0.0
        cat_f1s.append((p, r, f))

        gt_total_f = cat_tp_f + cat_fn_f
        det_total_f = cat_tp_f + cat_fp_f
        p_f = cat_tp_f/(cat_tp_f+cat_fp_f) if (cat_tp_f+cat_fp_f) > 0 else 0.0
        r_f = cat_tp_f/(cat_tp_f+cat_fn_f) if (cat_tp_f+cat_fn_f) > 0 else 0.0
        f_f = 2*p_f*r_f/(p_f+r_f) if (p_f+r_f) > 0 else 0.0
        cat_f1s_filtered.append((p_f, r_f, f_f, gt_total_f, det_total_f))

        print(f"{cat:<25} {gt_total:>5} {det_total:>5} {p:>7.2f} {r:>7.2f} {f:>7.2f}")

    # Macro = average of category F1s (UIGuard style)
    macro_p = sum(x[0] for x in cat_f1s) / len(cat_f1s)
    macro_r = sum(x[1] for x in cat_f1s) / len(cat_f1s)
    macro_f1 = sum(x[2] for x in cat_f1s) / len(cat_f1s)

    print(f"\n--- Category-level (excluding n<10 types) ---")
    print(f"{'Category':<25} {'GT':>5} {'Det':>5} {'Prec':>7} {'Rec':>7} {'F1':>7}")
    print("-"*55)
    for cat, vals in zip(CATEGORIES, cat_f1s_filtered):
        p_f, r_f, f_f, gt_f, det_f = vals
        print(f"{cat:<25} {gt_f:>5} {det_f:>5} {p_f:>7.2f} {r_f:>7.2f} {f_f:>7.2f}")

    # Only average over categories that have at least one n>=10 type (mirrors UIGuard: SN dropped when Forced Continuity n=1)
    eligible = [(p, r, f, g, d) for p, r, f, g, d in cat_f1s_filtered if g > 0]
    macro_p_f = sum(x[0] for x in eligible) / len(eligible) if eligible else 0.0
    macro_r_f = sum(x[1] for x in eligible) / len(eligible) if eligible else 0.0
    macro_f1_f = sum(x[2] for x in eligible) / len(eligible) if eligible else 0.0

    # Micro = aggregate all TP/FP/FN
    total_tp = sum(tp_type.values())
    total_fp = sum(fp_type.values())
    total_fn = sum(fn_type.values())
    micro_p = total_tp/(total_tp+total_fp) if (total_tp+total_fp) > 0 else 0.0
    micro_r = total_tp/(total_tp+total_fn) if (total_tp+total_fn) > 0 else 0.0
    micro_f1 = 2*micro_p*micro_r/(micro_p+micro_r) if (micro_p+micro_r) > 0 else 0.0

    # Micro excluding n<10
    total_tp_f = sum(tp_type[dp] for dp in CATEGORY_MAP if (tp_type[dp]+fn_type[dp]) >= N_THRESHOLD)
    total_fp_f = sum(fp_type[dp] for dp in CATEGORY_MAP if (tp_type[dp]+fn_type[dp]) >= N_THRESHOLD)
    total_fn_f = sum(fn_type[dp] for dp in CATEGORY_MAP if (tp_type[dp]+fn_type[dp]) >= N_THRESHOLD)
    micro_p_f = total_tp_f/(total_tp_f+total_fp_f) if (total_tp_f+total_fp_f) > 0 else 0.0
    micro_r_f = total_tp_f/(total_tp_f+total_fn_f) if (total_tp_f+total_fn_f) > 0 else 0.0
    micro_f1_f = 2*micro_p_f*micro_r_f/(micro_p_f+micro_r_f) if (micro_p_f+micro_r_f) > 0 else 0.0

    print(f"\nExcluding n<10 types (* marked above):")
    print(f"  Macro  P={macro_p_f:.2f}  R={macro_r_f:.2f}  F1={macro_f1_f:.2f}")
    print(f"  Micro  P={micro_p_f:.2f}  R={micro_r_f:.2f}  F1={micro_f1_f:.2f}")

    print(f"\nOVERALL:")
    print(f"  Macro  P={macro_p:.2f}  R={macro_r:.2f}  F1={macro_f1:.2f}")
    print(f"  Micro  P={micro_p:.2f}  R={micro_r:.2f}  F1={micro_f1:.2f}")

    # No DP row
    total_no_dp = no_dp_tp + no_dp_fp
    if total_no_dp > 0:
        no_dp_p = no_dp_tp/total_no_dp
        no_dp_r = no_dp_tp/(no_dp_tp+no_dp_fn) if (no_dp_tp+no_dp_fn) > 0 else 0.0
        no_dp_f = 2*no_dp_p*no_dp_r/(no_dp_p+no_dp_r) if (no_dp_p+no_dp_r) > 0 else 0.0
        print(f"\n  No DP  P={no_dp_p:.2f}  R={no_dp_r:.2f}  F1={no_dp_f:.2f}  (FP rate: {no_dp_fp}/{total_no_dp} = {no_dp_fp/total_no_dp*100:.1f}%)")

    print(f"\n* = n<10 (excluded from filtered averages)")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python evaluate_uiguard_style.py <path_to_json>")
        sys.exit(1)
    evaluate(sys.argv[1])