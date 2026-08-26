#!/usr/bin/env python3
"""
Assemble chapter clips into the master film and slice it into scrub frames.

  python3 tools/build_frames.py

Steps: reverse the disassembly clip, crossfade-concat all chapters,
extract WebP frames at SCRUB_FPS, write frames/frames.json manifest.
Prints per-chapter scroll fractions for caption calibration.
"""

import json
import os
import subprocess
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLIPS = os.path.join(PROJECT, "assets", "clips")
FRAMES = os.path.join(PROJECT, "frames")

XFADE = 0.4        # seconds of dissolve between chapters
SCRUB_FPS = 12     # frames per second of footage kept for scrubbing
WIDTH = 1400       # output frame width

CHAPTERS = [
    ("lens",      "ch1-lens.mp4",      False),
    ("sensor",    "ch2-sensor.mp4",    False),
    ("stabilize", "ch3-stabilize.mp4", False),
    ("assembly",  "ch4-assembly.mp4",  True),   # reversed: explosion → assembly
    ("shutter",   "ch5-shutter.mp4",   False),
    ("rotate",    "ch6-rotate.mp4",    False),
]


def run(cmd):
    print("+", " ".join(cmd[:8]), "..." if len(cmd) > 8 else "")
    subprocess.run(cmd, check=True)


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def main():
    inputs = []
    for name, fname, rev in CHAPTERS:
        src = os.path.join(CLIPS, fname)
        if not os.path.exists(src):
            sys.exit(f"missing clip: {src}")
        if rev:
            revd = os.path.join(CLIPS, fname.replace(".mp4", "-rev.mp4"))
            if not os.path.exists(revd):
                run(["ffmpeg", "-y", "-v", "error", "-i", src,
                     "-vf", "reverse", "-an", "-crf", "16", revd])
            src = revd
        inputs.append((name, src, duration(src)))

    # crossfade chain
    args = ["ffmpeg", "-y", "-v", "error"]
    for _, src, _ in inputs:
        args += ["-i", src]

    filters, chapters_meta = [], []
    prev, prev_end = "[0:v]", inputs[0][2]
    chapters_meta.append({"name": inputs[0][0], "start": 0.0})
    for i in range(1, len(inputs)):
        name, _, dur = inputs[i]
        offset = prev_end - XFADE
        out = f"[v{i}]"
        filters.append(f"{prev}[{i}:v]xfade=transition=fade:duration={XFADE}:offset={offset:.4f}{out}")
        chapters_meta.append({"name": name, "start": offset})
        prev, prev_end = out, offset + dur
    total = prev_end

    master = os.path.join(PROJECT, "assets", "master.mp4")
    args += ["-filter_complex", ";".join(filters), "-map", prev,
             "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", master]
    run(args)

    # slice into frames (ffmpeg build lacks webp encoder → png, then Pillow)
    os.makedirs(FRAMES, exist_ok=True)
    for f in os.listdir(FRAMES):
        if f.endswith((".webp", ".png")):
            os.remove(os.path.join(FRAMES, f))
    run(["ffmpeg", "-y", "-v", "error", "-i", master,
         "-vf", f"fps={SCRUB_FPS},scale={WIDTH}:-2",
         os.path.join(FRAMES, "frame_%04d.png")])

    from PIL import Image
    pngs = sorted(f for f in os.listdir(FRAMES) if f.endswith(".png"))
    print(f"converting {len(pngs)} png → webp ...")
    for f in pngs:
        p = os.path.join(FRAMES, f)
        Image.open(p).save(p.replace(".png", ".webp"), "WEBP", quality=82)
        os.remove(p)

    count = len([f for f in os.listdir(FRAMES) if f.endswith(".webp")])
    manifest = {"count": count, "pattern": "frames/frame_%04d.webp"}
    with open(os.path.join(FRAMES, "frames.json"), "w") as f:
        json.dump(manifest, f)

    size_mb = sum(os.path.getsize(os.path.join(FRAMES, f))
                  for f in os.listdir(FRAMES)) / 1e6
    print(f"\nmaster: {total:.1f}s  →  {count} frames, {size_mb:.1f} MB")
    print("\nchapter scroll fractions (for caption data-in/out):")
    for m in chapters_meta:
        print(f"  {m['name']:<9} starts at {m['start'] / total:.3f}")


if __name__ == "__main__":
    main()
