# Get only DP image names from the annotations
import json

with open("annotations.json", "r") as f:
    annotations = json.load(f)

with open("UIGuard_image_list_dp_only.txt", "w") as f:
    count = 0
    for image_name, entry in annotations.items():
        instances = entry.get("instances", {})
        if instances:
            f.write(image_name + "\n")
            count += 1

print(f"Done! Written {count} images with DPs.")