import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from studio.brand import Brand
from studio.captions import build_ass, clip_words
from studio.media import probe
from studio.pipeline import process
from studio.plan import heuristic_plan, plan_from_json, tighten

# 14 words with a filler ("um"), a long pause, and a retake of "the real reason".
WORDS = [("So", 0.2, 0.4), ("um", 0.5, 0.8), ("here's", 1.0, 1.3), ("the", 1.35, 1.45), ("real", 1.5, 1.8),
         ("reason", 1.85, 2.3), ("the", 3.6, 3.7), ("real", 3.75, 4.0), ("reason", 4.05, 4.5),
         ("you're", 4.6, 4.9), ("exhausted.", 4.95, 5.6), ("Follow", 7.0, 7.4), ("for", 7.45, 7.6), ("more.", 7.65, 8.1)]
TR = {"language": "en", "words": [{"w": w, "s": s, "e": e} for w, s, e in WORDS]}

PLAN = {"summary": "test", "quality_flags": [], "compliance_flags": [], "reshoot_suggestions": [],
        "clips": [{"name": "Real reason", "hook_line": "The real reason you're exhausted.",
                   "segments": [{"first_word": 6, "last_word": 10, "purpose": "hook"},
                                {"first_word": 11, "last_word": 13, "purpose": "cta"}],
                   "punch_in_words": [11], "emphasis_words": [10], "broll": [{"at_word": 10, "idea": "tired mom on couch"}],
                   "on_screen_text": [{"at_word": 6, "text": "The real reason"}], "titles": ["The real reason"],
                   "post_caption": "It's not you.", "hashtags": ["#burnout"], "editor_notes": ["note"]}]}


@pytest.fixture(scope="module")
def source(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("src") / "raw take.mov"
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=9",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=9",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)], check=True)
    return p


def test_tighten_drops_filler_and_dead_air():
    r = tighten(TR["words"], 0, 5)
    assert len(r) == 2                       # "So" | "here's the real reason" (filler removed)
    assert r[0][1] <= r[1][0]                # no overlap
    assert r[1][0] < 1.0 < r[1][1]


def test_plan_reorders_and_maps_time():
    brand = Brand.load("nikki")
    plan = plan_from_json(PLAN, TR, brand)
    clip = plan.clips[0]
    assert clip.segments[0].start == pytest.approx(3.54, abs=0.01)   # opens on the retake, hook-first
    assert clip.src_to_out(3.7) == pytest.approx(0.16, abs=0.01)
    assert clip.src_to_out(0.3) is None                              # cut material
    assert any(s.zoom > 1 for s in clip.segments)
    assert 3.0 < clip.duration < 4.0


def test_overlapping_segments_are_dropped():
    bad = json.loads(json.dumps(PLAN))
    bad["clips"][0]["segments"].append({"first_word": 8, "last_word": 12, "purpose": "value"})
    clip = plan_from_json(bad, TR, Brand.load("nikki")).clips[0]
    assert len(clip.word_ranges) == 2


def test_captions_follow_output_timeline():
    brand = Brand.load("nikki")
    clip = plan_from_json(PLAN, TR, brand).clips[0]
    words = clip_words(clip, TR["words"])
    assert [w.text for w in words][:2] == ["the", "real"]
    assert words[0].s < 0.3
    ass = build_ass(words, brand.caption, 1080, 1920)
    assert ass.count("Dialogue:") == len(words)
    assert "&H004EC1F2" in ass                # brand highlight colour, ASS byte order


def test_heuristic_plan_keeps_everything_but_filler():
    plan = heuristic_plan(TR, Brand.load("nikki"))
    assert plan.planner == "heuristic"
    kept = clip_words(plan.clips[0], TR["words"])
    assert "um" not in [w.text for w in kept] and len(kept) == 13


def test_end_to_end_render(tmp_path, source):
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(PLAN))
    tr_file = tmp_path / "tr.json"
    tr_file.write_text(json.dumps(TR))
    job = process(source, "nikki", tmp_path / "out", transcript=tr_file, plan_file=plan_file, log=lambda *_: None)
    m = json.loads((job / "manifest.json").read_text())
    assert m["status"] == "Your review" and len(m["clips"]) == 1
    cdir = job / m["clips"][0]["folder"]
    master = probe(cdir / m["clips"][0]["master"])
    assert (master.width, master.height) == (1080, 1920)
    assert master.duration == pytest.approx(m["clips"][0]["seconds"], abs=0.25)
    assert (cdir / m["clips"][0]["preview"]).stat().st_size < 32 * 1024 * 1024
    root = ET.parse(next(cdir.glob("*.premiere-resolve.xml"))).getroot()
    assert root.tag == "xmeml"
    assert len(root.findall(".//video/track/clipitem")) == len(root.findall(".//audio/track/clipitem")) > 0
    assert len(root.findall(".//sequence/marker")) == 2
    brief = (cdir / "EDITOR-BRIEF.md").read_text()
    assert "tired mom on couch" in brief and "The real reason you're exhausted." in brief


def test_change_request_loop(tmp_path, source):
    from studio.cli import handle_changes
    review = tmp_path / "review"
    (tmp_path / "plan.json").write_text(json.dumps(PLAN))
    (tmp_path / "tr.json").write_text(json.dumps(TR))
    job = process(source, "nikki", review, transcript=tmp_path / "tr.json", plan_file=tmp_path / "plan.json",
                  log=lambda *_: None)
    (job / "changes.json").write_text(json.dumps({"notes": [{"text": "cut the CTA", "at": 3.1}]}))
    handle_changes(review, planner="heuristic")
    m = json.loads((job / "manifest.json").read_text())
    assert m["revision"] == 2 and "cut the CTA" in m["brief"] and "at 3.1s" in m["brief"]
    assert not (job / "changes.json").exists() and list(job.glob("changes.done-*.json"))
    assert len(m["clips"]) == 1 and (job / m["clips"][0]["folder"]).exists()
