"""Edit planning: Claude makes the editorial decisions; a heuristic fallback keeps the pipeline testable offline."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .brand import Brand

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
MODEL = "claude-opus-5-5"
FILLERS = {"um", "uh", "erm", "uhm", "hmm", "mm", "ah"}

# ---------------------------------------------------------------- schema
_SEG = {"type": "object", "additionalProperties": False,
        "required": ["first_word", "last_word", "purpose"],
        "properties": {"first_word": {"type": "integer"}, "last_word": {"type": "integer"},
                       "purpose": {"type": "string", "enum": ["hook", "context", "value", "payoff", "cta", "personality"]}}}
_AT = lambda key: {"type": "object", "additionalProperties": False, "required": ["at_word", key],
                   "properties": {"at_word": {"type": "integer"}, key: {"type": "string"}}}
_CLIP = {"type": "object", "additionalProperties": False,
         "required": ["name", "hook_line", "segments", "punch_in_words", "emphasis_words", "broll",
                      "on_screen_text", "titles", "post_caption", "hashtags", "editor_notes"],
         "properties": {
             "name": {"type": "string"},
             "hook_line": {"type": "string"},
             "segments": {"type": "array", "items": _SEG},
             "punch_in_words": {"type": "array", "items": {"type": "integer"}},
             "emphasis_words": {"type": "array", "items": {"type": "integer"}},
             "broll": {"type": "array", "items": _AT("idea")},
             "on_screen_text": {"type": "array", "items": _AT("text")},
             "titles": {"type": "array", "items": {"type": "string"}},
             "post_caption": {"type": "string"},
             "hashtags": {"type": "array", "items": {"type": "string"}},
             "editor_notes": {"type": "array", "items": {"type": "string"}}}}
PLAN_SCHEMA = {"type": "object", "additionalProperties": False,
               "required": ["summary", "clips", "quality_flags", "compliance_flags", "reshoot_suggestions"],
               "properties": {"summary": {"type": "string"},
                              "clips": {"type": "array", "items": _CLIP},
                              "quality_flags": {"type": "array", "items": {"type": "string"}},
                              "compliance_flags": {"type": "array", "items": {"type": "string"}},
                              "reshoot_suggestions": {"type": "array", "items": {"type": "string"}}}}


# ---------------------------------------------------------------- model
@dataclass
class Segment:
    start: float   # source seconds
    end: float
    purpose: str = "value"
    zoom: float = 1.0

    @property
    def dur(self) -> float:
        return self.end - self.start


@dataclass
class Clip:
    name: str
    hook_line: str
    segments: list[Segment]
    word_ranges: list[tuple[int, int]]
    punch_in_words: list[int] = field(default_factory=list)
    emphasis_words: list[int] = field(default_factory=list)
    broll: list[dict] = field(default_factory=list)
    on_screen_text: list[dict] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    post_caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    editor_notes: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return sum(s.dur for s in self.segments)

    def src_to_out(self, t: float) -> float | None:
        """Map a source time to the clip's output timeline (None if cut)."""
        acc = 0.0
        for s in self.segments:
            if s.start <= t <= s.end:
                return acc + (t - s.start)
            acc += s.dur
        return None


@dataclass
class Plan:
    summary: str
    clips: list[Clip]
    quality_flags: list[str]
    compliance_flags: list[str]
    reshoot_suggestions: list[str]
    planner: str = "claude"

    def to_json(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- helpers
def _norm(w: str) -> str:
    return re.sub(r"[^a-z']", "", w.lower())


def indexed_transcript(words: list[dict]) -> str:
    parts = []
    for i, w in enumerate(words):
        if i and w["s"] - words[i - 1]["e"] >= 0.6:
            parts.append(f"(pause {w['s'] - words[i - 1]['e']:.1f}s)")
        parts.append(f"{i}:{w['w']}")
    return " ".join(parts)


def tighten(words: list[dict], first: int, last: int, max_gap: float = 0.55,
            head: float = 0.06, tail: float = 0.12) -> list[tuple[float, float]]:
    """Turn a word range into time ranges, removing fillers and dead air inside it."""
    keep = [i for i in range(first, last + 1) if _norm(words[i]["w"]) not in FILLERS]
    if not keep:
        return []
    ranges: list[list[float]] = []
    cur = [words[keep[0]]["s"] - head, words[keep[0]]["e"] + tail]
    prev = keep[0]
    for i in keep[1:]:
        gap = words[i]["s"] - words[prev]["e"]
        contiguous = i == prev + 1
        if contiguous and gap <= max_gap:
            cur[1] = words[i]["e"] + tail
        else:
            ranges.append(cur)
            cur = [words[i]["s"] - head, words[i]["e"] + tail]
        prev = i
    ranges.append(cur)
    # never let padding overlap the next range
    for a, b in zip(ranges, ranges[1:]):
        if a[1] > b[0]:
            mid = (a[1] + b[0]) / 2
            a[1], b[0] = mid, mid
    return [(max(0.0, a), b) for a, b in ranges if b - a > 0.08]


def build_clip(raw: dict, words: list[dict], brand: Brand) -> Clip:
    n = len(words)
    segs: list[Segment] = []
    ranges: list[tuple[int, int]] = []
    used: set[int] = set()
    for s in raw["segments"]:
        a, b = max(0, int(s["first_word"])), min(n - 1, int(s["last_word"]))
        if a > b or any(i in used for i in range(a, b + 1)):
            continue  # drop invalid / overlapping ranges rather than fail
        used.update(range(a, b + 1))
        ranges.append((a, b))
        for t0, t1 in tighten(words, a, b):
            segs.append(Segment(t0, t1, s.get("purpose", "value")))
    # Punch-ins: on segments containing a requested word, plus alternate jump cuts.
    punch = set(raw.get("punch_in_words", []))
    for i, seg in enumerate(segs):
        has_punch = any(seg.start <= words[w]["s"] <= seg.end for w in punch if 0 <= w < n)
        if has_punch or (i % 2 == 1 and seg.dur < 6):
            seg.zoom = brand.punch_in
    return Clip(name=raw["name"], hook_line=raw.get("hook_line", ""), segments=segs, word_ranges=ranges,
                punch_in_words=sorted(punch), emphasis_words=raw.get("emphasis_words", []),
                broll=raw.get("broll", []), on_screen_text=raw.get("on_screen_text", []),
                titles=raw.get("titles", []), post_caption=raw.get("post_caption", ""),
                hashtags=raw.get("hashtags", []), editor_notes=raw.get("editor_notes", []))


# ---------------------------------------------------------------- planners
def heuristic_plan(tr: dict, brand: Brand) -> Plan:
    """Offline fallback: keep everything, strip fillers and dead air. No editorial judgement."""
    words = tr["words"]
    raw = {"name": "Full take (tightened)", "hook_line": "", "segments": [
        {"first_word": 0, "last_word": len(words) - 1, "purpose": "value"}],
        "punch_in_words": [], "emphasis_words": [], "broll": [], "on_screen_text": [],
        "titles": [], "post_caption": "", "hashtags": [],
        "editor_notes": ["Automatic tighten only — no AI editorial pass was run. Pick the hook manually."]}
    return Plan("Heuristic tighten (no AI planner).", [build_clip(raw, words, brand)], [], [],
                [], planner="heuristic")


def claude_plan(tr: dict, brand: Brand, brief: str = "", max_clips: int = 3) -> Plan:
    import anthropic  # imported here so tests run without the SDK

    system = (PROMPTS / "editor_system.md").read_text()
    brand_block = (f"Brand: {brand.name} {brand.handle}\nVoice: {brand.voice}\nAudience: {brand.audience}\n"
                   f"CTA style: {brand.cta}\nNever: " + "; ".join(brand.do_not))
    user = (f"{brand_block}\n\nCreator's note about this footage: {brief or '(none)'}\n"
            f"Return at most {max_clips} clips.\n\nTRANSCRIPT ({len(tr['words'])} words):\n"
            f"{indexed_transcript(tr['words'])}")
    client = anthropic.Anthropic()
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": PLAN_SCHEMA}},
        system=system,
        messages=[{"role": "user", "content": user}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined to plan this footage.")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Edit plan was cut off (max_tokens).")
    text = next(b.text for b in msg.content if b.type == "text")
    return plan_from_json(json.loads(text), tr, brand)


def plan_from_json(data: dict, tr: dict, brand: Brand, planner: str = "claude") -> Plan:
    clips = [build_clip(c, tr["words"], brand) for c in data["clips"]]
    clips = [c for c in clips if c.segments]
    if not clips:
        raise ValueError("Edit plan contained no usable segments")
    return Plan(data.get("summary", ""), clips, data.get("quality_flags", []),
                data.get("compliance_flags", []), data.get("reshoot_suggestions", []), planner)
