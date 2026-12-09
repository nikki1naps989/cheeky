"""One job: raw footage in, review package out."""
from __future__ import annotations

import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from .brand import Brand
from .captions import build_ass, build_srt, clip_words
from .export import build_brief, build_xmeml
from .media import probe
from .plan import Plan, claude_plan, heuristic_plan, plan_from_json
from .render import FORMATS, render_clip
from .transcribe import load_transcript, transcribe


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48] or "clip"


def process(video: Path, brand_key: str, out_root: Path, *, brief: str = "", fmt: str = "vertical",
            transcript: Path | None = None, plan_file: Path | None = None, planner: str = "claude",
            max_clips: int = 3, whisper_model: str = "small.en", job_dir: Path | None = None,
            revision_notes: list[dict] | None = None, log=print) -> Path:
    t0 = time.time()
    video = Path(video)
    brand = Brand.load(brand_key)
    info = probe(video)
    job = job_dir or out_root / f"{datetime.now():%Y-%m-%d}_{slug(video.stem)}"
    job.mkdir(parents=True, exist_ok=True)
    revision = 1
    if revision_notes:
        old = job / "manifest.json"
        revision = (json.loads(old.read_text()).get("revision", 1) + 1) if old.exists() else 2
        notes = "; ".join((f"at {n['at']:.1f}s of the previous draft: " if n.get("at") is not None else "") + n["text"]
                          for n in revision_notes)
        brief = (brief + "\n" if brief else "") + f"REVISION {revision}. The creator reviewed the last draft and asked: {notes}"
        for old_clip in job.glob("[0-9][0-9]-*"):
            shutil.rmtree(old_clip, ignore_errors=True)
    log(f"[1/5] {video.name}: {info.width}x{info.height} {info.fps:.2f}fps {info.duration:.1f}s")

    if transcript:
        tr = load_transcript(transcript)
    elif (job / "transcript.json").exists():
        tr = load_transcript(job / "transcript.json")
    else:
        log("[2/5] Transcribing…")
        tr = transcribe(video, job, whisper_model)
    (job / "transcript.json").write_text(json.dumps(tr, indent=1))
    if not tr["words"]:
        raise ValueError("No speech found in this video.")

    log("[3/5] Planning the edit…")
    if plan_file:
        plan = plan_from_json(json.loads(Path(plan_file).read_text()), tr, brand, planner="provided")
    elif planner == "claude":
        plan = claude_plan(tr, brand, brief, max_clips)
    else:
        plan = heuristic_plan(tr, brand)
    (job / "plan.json").write_text(json.dumps(plan.to_json(), indent=1, default=str))

    out_w, out_h = FORMATS[fmt]
    clips_meta = []
    for n, clip in enumerate(plan.clips, 1):
        stem = f"{n:02d}-{slug(clip.name)}"
        cdir = job / stem
        cdir.mkdir(exist_ok=True)
        log(f"[4/5] Rendering clip {n}/{len(plan.clips)}: {clip.name} ({clip.duration:.1f}s)")
        words = clip_words(clip, tr["words"])
        (cdir / "captions.ass").write_text(build_ass(words, brand.caption, out_w, out_h))
        (cdir / f"{stem}.srt").write_text(build_srt(words))
        r = render_clip(clip, info, brand, cdir, stem, fmt)
        (cdir / f"{stem}.premiere-resolve.xml").write_text(build_xmeml(clip, info, tr["words"], out_w, out_h, video))
        (cdir / "EDITOR-BRIEF.md").write_text(build_brief(plan, clip, tr["words"], brand, r))
        clips_meta.append({"name": clip.name, "folder": stem, "hook": clip.hook_line, **r,
                           "titles": clip.titles, "post_caption": clip.post_caption,
                           "hashtags": clip.hashtags, "cuts": len(clip.segments)})

    log("[5/5] Writing review manifest")
    manifest = {"source": video.name, "brand": brand_key, "brief": brief, "planner": plan.planner,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "summary": plan.summary, "quality_flags": plan.quality_flags,
                "compliance_flags": plan.compliance_flags, "reshoot_suggestions": plan.reshoot_suggestions,
                "clips": clips_meta, "status": "Your review", "revision": revision,
                "source_path": str(video.resolve()), "processing_seconds": round(time.time() - t0, 1)}
    (job / "manifest.json").write_text(json.dumps(manifest, indent=1))
    for tmp in job.glob("audio16k.wav"):
        tmp.unlink()
    return job
