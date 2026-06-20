# Extract all images from Rico dataset that UIGuard is using
# run: py .\copy_images.py <txt file with image name, each on a new line> <source directory> <destination directory>

import shutil
import os
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('list_file', help='Path to the text file with image names (one per line)')
parser.add_argument('src_folder', help='Folder containing the images')
parser.add_argument('dst_folder', help='Destination folder')
args = parser.parse_args()

with open(args.list_file) as f:
    filenames = [line.strip() for line in f if line.strip()]

os.makedirs(args.dst_folder, exist_ok=True)

copied = 0
missing = 0

for filename in filenames:
    src = os.path.join(args.src_folder, filename)
    dst = os.path.join(args.dst_folder, filename)
    if os.path.exists(src):
        shutil.copy2(src, dst)
        copied += 1
    else:
        print(f"MISSING: {filename}")
        missing += 1

print(f"\nDone. Copied: {copied}, Missing: {missing}")