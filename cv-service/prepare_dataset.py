"""
Prepare a downloaded image dataset into the train/val layout train.py expects:
    data/train/<class>/*
    data/val/<class>/*

Handles the two common Kaggle layouts automatically:
  1. Already split  — the dataset has train/ and val|valid|validation|test/ folders.
  2. Class folders  — the dataset is just one subfolder per class (we split it).

It also descends through a single wrapper folder (e.g. the zip unpacked into
raw/Some-Dataset-Name/...).

Usage:
    python prepare_dataset.py --src raw --out data --val-split 0.2
"""

import argparse
import os
import random
import shutil

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VAL_NAMES = ["val", "valid", "validation", "test"]


def _subdirs(p):
    return [d for d in os.listdir(p) if os.path.isdir(os.path.join(p, d))]


def _has_images(p):
    for _, _, files in os.walk(p):
        if any(os.path.splitext(f)[1].lower() in IMG_EXTS for f in files):
            return True
    return False


def resolve_root(src):
    """Descend through single-wrapper folders to the real dataset root."""
    cur = src
    for _ in range(4):
        subs = _subdirs(cur)
        names = {s.lower() for s in subs}
        if "train" in names or len(subs) >= 2:
            return cur
        if len(subs) == 1:
            cur = os.path.join(cur, subs[0])
        else:
            break
    return cur


def copy_tree_images(src_dir, dst_dir):
    os.makedirs(dst_dir, exist_ok=True)
    for cls in _subdirs(src_dir):
        s = os.path.join(src_dir, cls)
        d = os.path.join(dst_dir, cls)
        os.makedirs(d, exist_ok=True)
        for root, _, files in os.walk(s):
            for f in files:
                if os.path.splitext(f)[1].lower() in IMG_EXTS:
                    shutil.copy2(os.path.join(root, f), os.path.join(d, f))


def arrange_presplit(root, train_name, val_name, out):
    print(f"Detected a pre-split dataset: train='{train_name}', val='{val_name}'")
    copy_tree_images(os.path.join(root, train_name), os.path.join(out, "train"))
    copy_tree_images(os.path.join(root, val_name), os.path.join(out, "val"))


def split_classes(root, out, val_split, seed):
    print("Detected class folders — splitting into train/val")
    random.seed(seed)
    classes = _subdirs(root)
    for cls in classes:
        files = [f for f in os.listdir(os.path.join(root, cls))
                 if os.path.splitext(f)[1].lower() in IMG_EXTS]
        random.shuffle(files)
        n_val = max(1, int(len(files) * val_split)) if files else 0
        for split, group in (("train", files[n_val:]), ("val", files[:n_val])):
            d = os.path.join(out, split, cls)
            os.makedirs(d, exist_ok=True)
            for f in group:
                shutil.copy2(os.path.join(root, cls, f), os.path.join(d, f))
        print(f"  {cls}: {len(files) - n_val} train / {n_val} val")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", default="data")
    ap.add_argument("--val-split", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    root = resolve_root(args.src)
    subs = _subdirs(root)
    names = {s.lower(): s for s in subs}

    if os.path.exists(args.out):
        shutil.rmtree(args.out)

    if "train" in names:
        val_name = next((names[v] for v in VAL_NAMES if v in names), None)
        if val_name is None:
            # only a train folder exists → split it
            split_classes(os.path.join(root, names["train"]), args.out, args.val_split, args.seed)
        else:
            arrange_presplit(root, names["train"], val_name, args.out)
    else:
        split_classes(root, args.out, args.val_split, args.seed)

    # Report
    tr = os.path.join(args.out, "train")
    classes = _subdirs(tr) if os.path.isdir(tr) else []
    print(f"\nDone. Classes: {classes}")
    print(f"Train on it with:\n  python train.py --data_dir {args.out} --epochs 15")


if __name__ == "__main__":
    main()
