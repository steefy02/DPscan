import json

CODE_TO_NAME = {
    "NG-AD": "POP-UP ADS",
    "NG-RATE": "POP-UP TO RATE",
    "NG-UPGRADE": "POP-UP TO UPGRADE",
    "SN-FC": "FORCED CONTINUITY",
    "II-PRE": "CHECKBOX SELECTED",
    "II-PRE-Nocheckbox": "NO CHECKBOX",
    "II-AM-FH": "FALSE HIERARCHY",
    "II-AM-DA": "DISGUISED ADS",
    "II-AM-G-SMALL": "SMALL CLOSE BUTTON",
    "FA-SOCIALPYRAMID": "SOCIAL PYRAMID",
    "FA-Privacy": "PRIVACY ZUCKERING",
    "FA-G-COUNTDOWNAD": "COUNTDOWN ADS",
    "FA-G-WATCHAD": "WATCH ADS TO UNLOCK FEATURES",
    "FA-G-PRO": "PAY TO AVOID ADS",
}

with open("annotations.json", "r") as f:
    annotations = json.load(f)

output = []

for image_id, (image_name, entry) in enumerate(annotations.items()):
    instances = entry.get("instances", {})

    if not instances:
        ground_truth = ["No DP"]
    else:
        ground_truth = list({CODE_TO_NAME[key] for key in instances if key in CODE_TO_NAME})

    output.append({
        "image_name": image_name,
        "image_id": image_id,
        "ground_truth": ground_truth,
        "model_response": None
    })

with open("rico_ground_truth.json", "w") as f:
    json.dump(output, f, indent=2)

print(f"Done! Processed {len(output)} images.")