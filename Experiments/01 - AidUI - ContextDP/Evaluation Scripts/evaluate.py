import json
import sys
from collections import defaultdict

def evaluate(json_path):
    with open(json_path, encoding='utf-8') as f:
        data = json.load(f)

    # All known DP categories (excluding No DP)
    all_categories = set()
    for entry in data:
        for label in entry["ground_truth"]:
            if label != "No DP":
                all_categories.add(label)

    # Per-category counters
    tp = defaultdict(int)
    fp = defaultdict(int)
    fn = defaultdict(int)

    # No DP tracking
    no_dp_tp = 0  # ground truth No DP, model returns no detections
    no_dp_fp = 0  # ground truth No DP, model returns detections
    no_dp_fn = 0  # ground truth has DPs, model returns dark_patterns_found=false

    skipped = 0

    for entry in data:
        # Skip entries where model_response is null (not yet evaluated)
        if entry.get("model_response") is None:
            skipped += 1
            continue

        gt = set(entry["ground_truth"])
        response = entry["model_response"]

        # Get predicted labels
        if response.get("dark_patterns_found") and response.get("detections"):
            predicted = set(d["DP_name"] for d in response["detections"])
        else:
            predicted = set()

        is_no_dp_image = gt == {"No DP"}

        if is_no_dp_image:
            if len(predicted) == 0:
                no_dp_tp += 1
            else:
                no_dp_fp += 1
        else:
            # Per-label evaluation
            dp_labels = gt  # already excludes No DP by construction

            if len(predicted) == 0:
                # model said no DP but there are DPs — all FN
                no_dp_fn += 1

            for label in dp_labels:
                if label in predicted:
                    tp[label] += 1
                else:
                    fn[label] += 1

            for label in predicted:
                if label not in dp_labels:
                    fp[label] += 1

    print(f"\n{'='*60}")
    print(f"EVALUATION RESULTS FOR {json_path}")
    print(f"{'='*60}")
    print(f"Total images: {len(data)}, Skipped (null response): {skipped}")
    print(f"Evaluated: {len(data) - skipped}\n")

    print(f"{'DP Category':<30} {'Instances':>9} {'Precision':>10} {'Recall':>8} {'F1':>8}")
    print(f"{'-'*65}")

    avg_p, avg_r, avg_f1 = [], [], []

    for cat in sorted(all_categories):
        instances = tp[cat] + fn[cat]
        p = tp[cat] / (tp[cat] + fp[cat]) if (tp[cat] + fp[cat]) > 0 else 0.0
        r = tp[cat] / (tp[cat] + fn[cat]) if (tp[cat] + fn[cat]) > 0 else 0.0
        f = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
        print(f"{cat:<30} {instances:>9} {p:>10.2f} {r:>8.2f} {f:>8.2f}")
        avg_p.append(p)
        avg_r.append(r)
        avg_f1.append(f)

    print(f"{'-'*65}")
    
    total_instances = sum(tp[cat] + fn[cat] for cat in all_categories)
    weighted_p = sum(avg_p[i] * (tp[cat] + fn[cat]) for i, cat in enumerate(sorted(all_categories))) / total_instances
    weighted_r = sum(avg_r[i] * (tp[cat] + fn[cat]) for i, cat in enumerate(sorted(all_categories))) / total_instances
    weighted_f1 = sum(avg_f1[i] * (tp[cat] + fn[cat]) for i, cat in enumerate(sorted(all_categories))) / total_instances
    print(f"{'Avg. (DP categories)':<30} {'':>9} {weighted_p:>10.2f} {weighted_r:>8.2f} {weighted_f1:>8.2f}")

    # No DP row
    total_no_dp = no_dp_tp + no_dp_fp
    no_dp_p = no_dp_tp / total_no_dp if total_no_dp > 0 else 0.0
    no_dp_r = no_dp_tp / (no_dp_tp + no_dp_fn) if (no_dp_tp + no_dp_fn) > 0 else 0.0
    no_dp_f = 2 * no_dp_p * no_dp_r / (no_dp_p + no_dp_r) if (no_dp_p + no_dp_r) > 0 else 0.0
    print(f"\n{'No DP':<30} {total_no_dp:>9} {no_dp_p:>10.2f} {no_dp_r:>8.2f} {no_dp_f:>8.2f}")

    print(f"\n{'='*60}")
    print(f"False positive rate on No DP images: {no_dp_fp}/{total_no_dp} ({no_dp_fp/total_no_dp*100:.1f}%)" if total_no_dp > 0 else "No No-DP images found")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: py evaluate.py <path_to_file>")
        sys.exit(1)
    evaluate(sys.argv[1])