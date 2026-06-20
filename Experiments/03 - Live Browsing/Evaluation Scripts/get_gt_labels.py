import json, sys

path = sys.argv[1] if len(sys.argv) > 1 else "dataset.json"

data = json.load(open(path, encoding="utf-8"))

gt_labels = set()
for record in data:
    for gt in record.get("ground_truth", []):
        gt_labels.add(gt)

for label in sorted(gt_labels):
    print(label)

print(f"\nTotal: {len(gt_labels)}")