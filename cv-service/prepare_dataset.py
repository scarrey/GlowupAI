"""
Split a raw image dataset (one subfolder per class) into the train/val layout
that train.py expects.

Many Kaggle dermatology datasets come as:
    raw/
      clear/     img1.jpg ...
      mild/      img2.jpg ...
      moderate/  ...
      severe/    ...

This script turns that into:
    data/
      train/<class>/...
      val/<class>/...

Usage:
    python prepare_dataset.py --src raw --out data --val-split 0.2
"""

import argparse
import os
import random
import shutil

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="folder with one subfolder per class")
    ap.add_argument("--out", default="data", help="output folder (gets train/ and val/)")
    ap.add_argument("--val-split", type=float, default=0.2, help="fraction held out for validation")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    random.seed(args.seed)
    classes = [d for d in os.listdir(args.src) if os.path.isdir(os.path.join(args.src, d))]
    if not classes:
        raise SystemExit(f"No class subfolders found in {args.src}")

    print(f"Found {len(classes)} classes: {classes}")
    for cls in classes:
        src_dir = os.path.join(args.src, cls)
        files = [f for f in os.listdir(src_dir) if os.path.splitext(f)[1].lower() in IMG_EXTS]
        random.shuffle(files)
        n_val = int(len(files) * args.val_split)
        val_files, train_files = files[:n_val], files[n_val:]

        for split, split_files in (("train", train_files), ("val", val_files)):
            dst_dir = os.path.join(args.out, split, cls)
            os.makedirs(dst_dir, exist_ok=True)
            for f in split_files:
                shutil.copy2(os.path.join(src_dir, f), os.path.join(dst_dir, f))
        print(f"  {cls}: {len(train_files)} train / {len(val_files)} val")

    print(f"\nDone. Train on it with:\n  python train.py --data_dir {args.out} --epochs 15")


if __name__ == "__main__":
    main()
