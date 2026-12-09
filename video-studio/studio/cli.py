"""Command line.

    python -m studio process clip.mov --brand nikki
    python -m studio watch "~/Google Drive/Video Studio"
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import traceback
from pathlib import Path

from .pipeline import process

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}


def cmd_process(a) -> None:
    job = process(Path(a.video), a.brand, Path(a.out), brief=a.brief, fmt=a.format,
                  transcript=Path(a.transcript) if a.transcript else None,
                  plan_file=Path(a.plan) if a.plan else None,
                  planner=a.planner, max_clips=a.max_clips, whisper_model=a.whisper_model)
    print(f"Done → {job}")


def _stable(p: Path, wait: float = 5.0) -> bool:
    """Drive may still be syncing: only take files whose size has stopped changing."""
    a = p.stat().st_size
    time.sleep(wait)
    return p.exists() and p.stat().st_size == a and a > 0


def handle_changes(review: Path, planner: str) -> None:
    """Marketing HQ 'Request changes' → the daily run drops changes.json in the job folder → re-edit."""
    for req in sorted(review.glob("*/changes.json")):
        job = req.parent
        try:
            notes = json.loads(req.read_text())
            notes = notes.get("notes", notes) if isinstance(notes, dict) else notes
            m = json.loads((job / "manifest.json").read_text())
            src = Path(m["source_path"])
            print(f"↻ changes for {job.name}: {len(notes)} note(s)")
            process(src, m["brand"], review, brief=m.get("brief", ""), planner=planner,
                    job_dir=job, revision_notes=notes)
            req.rename(job / f"changes.done-{int(time.time())}.json")
            print("  ✓ new draft ready")
        except Exception as e:
            (job / "changes.ERROR.txt").write_text(f"{e}\n\n{traceback.format_exc()}")
            req.rename(job / f"changes.failed-{int(time.time())}.json")
            print(f"  ✗ {e}", file=sys.stderr)


def cmd_watch(a) -> None:
    root = Path(a.root).expanduser()
    inbox, review, done = root / "1 - Drop videos here", root / "2 - Ready for review", root / "_processed"
    for d in (inbox, review, done):
        d.mkdir(parents=True, exist_ok=True)
    print(f"Watching {inbox} (one subfolder per brand). Ctrl+C to stop.")
    while True:
        for brand_dir in sorted(p for p in inbox.iterdir() if p.is_dir()):
            for vid in sorted(brand_dir.iterdir()):
                if vid.suffix.lower() not in VIDEO_EXT or not _stable(vid):
                    continue
                note = vid.with_suffix(".txt")
                brief = note.read_text().strip() if note.exists() else ""
                print(f"→ {brand_dir.name}/{vid.name}")
                try:
                    job = process(vid, brand_dir.name, review, brief=brief, planner=a.planner)
                    dest = done / brand_dir.name
                    dest.mkdir(exist_ok=True)
                    shutil.move(str(vid), dest / vid.name)
                    if note.exists():
                        shutil.move(str(note), dest / note.name)
                    print(f"  ✓ {job.name}")
                except Exception as e:  # keep watching; leave an error note next to the file
                    vid.with_suffix(".ERROR.txt").write_text(f"{e}\n\n{traceback.format_exc()}")
                    print(f"  ✗ {e}", file=sys.stderr)
        handle_changes(review, a.planner)
        time.sleep(a.every)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="studio")
    sub = p.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("process", help="edit one video")
    pr.add_argument("video")
    pr.add_argument("--brand", required=True, help="nikki | vital-minds | unfiltered-woman | maternal-minds")
    pr.add_argument("--out", default="output")
    pr.add_argument("--brief", default="", help="what the video is about / what you want")
    pr.add_argument("--format", default="vertical", choices=["vertical", "horizontal", "square"])
    pr.add_argument("--transcript", help="use an existing transcript JSON")
    pr.add_argument("--plan", help="use an existing edit plan JSON (skips Claude)")
    pr.add_argument("--planner", default="claude", choices=["claude", "heuristic"])
    pr.add_argument("--max-clips", type=int, default=3)
    pr.add_argument("--whisper-model", default="small.en")
    pr.set_defaults(fn=cmd_process)
    w = sub.add_parser("watch", help="watch a synced folder and process new uploads")
    w.add_argument("root")
    w.add_argument("--every", type=int, default=30)
    w.add_argument("--planner", default="claude", choices=["claude", "heuristic"])
    w.set_defaults(fn=cmd_watch)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
