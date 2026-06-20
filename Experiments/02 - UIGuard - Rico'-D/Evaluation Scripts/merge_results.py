import json
import sys

def main():
    if len(sys.argv) < 3:
        print("Usage: python merge_results.py <results.json> <ground_truth.json> [output.json]")
        sys.exit(1)

    results_path     = sys.argv[1]
    ground_truth_path = sys.argv[2]
    output_path      = sys.argv[3] if len(sys.argv) > 3 else sys.argv[1]

    with open(results_path, encoding='utf-8') as f:
        results = json.load(f)

    with open(ground_truth_path, encoding='utf-8') as f:
        ground_truth = json.load(f)

    lookup = {entry['image_name']: entry for entry in ground_truth}

    merged = []
    for entry in results:
        meta = lookup.get(entry['image_name'])
        if not meta:
            print(f"No ground truth found for: {entry['image_name']}")
            merged.append({**entry, 'image_id': None, 'ground_truth': None})
        else:
            merged.append({
                'image_name':     entry['image_name'],
                'image_id':       meta['image_id'],
                'ground_truth':   meta['ground_truth'],
                'model_response': entry.get('model_response'),
            })

    merged.sort(key=lambda x: (x['image_id'] is None, x['image_id'] or 0))

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)

    print(f"Done: {output_path}")

if __name__ == '__main__':
    main()