
# Get all image names from the annotations
import json

with open("annotations.json", "r") as f:
    annotations = json.load(f)

with open("UIGuard_image_list.txt", "w") as f:
    for image_name in annotations.keys():
        f.write(image_name + "\n")

print(f"Done! Written {len(annotations)} image names.")