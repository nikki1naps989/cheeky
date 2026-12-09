"""Hand-off package for a human finishing editor: FCP7 XML timeline (Premiere Pro / DaVinci Resolve) + brief."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

from .brand import Brand
from .media import MediaInfo
from .plan import Clip, Plan


def _timebase(info: MediaInfo) -> tuple[int, bool]:
    fps = info.fps
    for base, real in ((24, 23.976), (30, 29.97), (60, 59.94)):
        if abs(fps - real) < 0.02:
            return base, True
    return max(1, round(fps)), False


def _tc(sec: float) -> str:
    m, s = divmod(max(0.0, sec), 60)
    return f"{int(m)}:{s:04.1f}"


def _word_out(clip: Clip, words: list[dict], idx: int) -> float | None:
    if 0 <= idx < len(words):
        return clip.src_to_out((words[idx]["s"] + words[idx]["e"]) / 2)
    return None


def build_xmeml(clip: Clip, info: MediaInfo, words: list[dict], seq_w: int, seq_h: int,
                source_path: Path) -> str:
    tb, ntsc = _timebase(info)
    nt = "TRUE" if ntsc else "FALSE"
    rate = f"<rate><timebase>{tb}</timebase><ntsc>{nt}</ntsc></rate>"
    f = lambda sec: int(round(sec * tb * (1000 / 1001 if ntsc else 1)))
    src_frames = f(info.duration)
    url = "file://localhost" + quote(str(source_path.resolve()))
    file_full = (f'<file id="file-1"><name>{escape(source_path.name)}</name><pathurl>{escape(url)}</pathurl>'
                 f"{rate}<duration>{src_frames}</duration><media><video><samplecharacteristics>{rate}"
                 f"<width>{info.width}</width><height>{info.height}</height></samplecharacteristics></video>"
                 f"<audio><channelcount>2</channelcount></audio></media></file>")
    v_items, a_items, t = [], [], 0
    for i, s in enumerate(clip.segments):
        start, end = t, t + f(s.end) - f(s.start)
        file_xml = file_full if i == 0 else '<file id="file-1"/>'
        motion = ""
        if s.zoom != 1.0:
            motion = ("<filter><effect><name>Basic Motion</name><effectid>basic</effectid>"
                      "<effectcategory>motion</effectcategory><effecttype>motion</effecttype>"
                      "<mediatype>video</mediatype><parameter><parameterid>scale</parameterid><name>Scale</name>"
                      f"<valuemin>0</valuemin><valuemax>1000</valuemax><value>{round(s.zoom * 100, 1)}</value>"
                      "</parameter></effect></filter>")
        common = (f"<name>{escape(clip.name)} {i + 1}</name><enabled>TRUE</enabled><duration>{src_frames}</duration>"
                  f"{rate}<start>{start}</start><end>{end}</end><in>{f(s.start)}</in><out>{f(s.end)}</out>")
        v_items.append(f'<clipitem id="v{i}">{common}{file_xml}{motion}</clipitem>')
        a_items.append(f'<clipitem id="a{i}">{common}<file id="file-1"/>'
                       f"<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack></clipitem>")
        t = end
    markers = []
    def add_marker(sec, name, comment):
        if sec is not None:
            fr = f(sec)
            markers.append(f"<marker><name>{escape(name)}</name><comment>{escape(comment)}</comment>"
                           f"<in>{fr}</in><out>-1</out></marker>")
    for b in clip.broll:
        add_marker(_word_out(clip, words, b["at_word"]), "B-ROLL", b["idea"])
    for o in clip.on_screen_text:
        add_marker(_word_out(clip, words, o["at_word"]), "TEXT", o["text"])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE xmeml>
<xmeml version="5">
<sequence id="seq-1"><name>{escape(clip.name)} (AI rough cut)</name><duration>{t}</duration>{rate}
<media>
<video><format><samplecharacteristics>{rate}<width>{seq_w}</width><height>{seq_h}</height>
<pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>
<track>{''.join(v_items)}</track></video>
<audio><track>{''.join(a_items)}</track></audio>
</media>
{''.join(markers)}
</sequence>
</xmeml>
"""


def build_brief(plan: Plan, clip: Clip, words: list[dict], brand: Brand, render: dict) -> str:
    def at(idx):
        t = _word_out(clip, words, idx)
        return _tc(t) if t is not None else "cut"
    lines = [f"# Editor brief — {clip.name}", "",
             f"**Brand:** {brand.name} {brand.handle}  ",
             f"**Length:** {_tc(clip.duration)} · {render['width']}x{render['height']}  ",
             f"**Hook (first 2 seconds):** {clip.hook_line or '—'}", "",
             "## What is already done (AI rough cut)",
             "- Story order, hook-first open, retakes and filler removed",
             f"- Punch-ins on alternate cuts ({brand.punch_in:.2f}x), audio cleaned and leveled to {brand.loudness_lufs} LUFS",
             "- Word-by-word captions in brand colours (also as .srt / .ass)", "",
             "## What we need from you (finishing pass)",
             "1. Watch the draft. Fix any cut that feels jumpy or clips a word. Tighten pacing where energy dips.",
             "2. Add the B-roll and on-screen text below (markers are already on the timeline).",
             "3. Sound design: subtle whooshes on transitions, a low music bed (-24 dB under voice), a hit on the punchline.",
             "4. Colour: correct white balance and skin tone; gentle contrast. No heavy filters.",
             "5. Check captions for typos and the safe zones (nothing important in the bottom 20% or right edge).",
             "6. Export 1080x1920 H.264, 30fps, AAC 48k, -14 LUFS. Upload to the Finals folder.", ""]
    if clip.broll:
        lines += ["## B-roll", "| At | Idea |", "| --- | --- |"]
        lines += [f"| {at(b['at_word'])} | {b['idea']} |" for b in clip.broll]
        lines.append("")
    if clip.on_screen_text:
        lines += ["## On-screen text", "| At | Text |", "| --- | --- |"]
        lines += [f"| {at(o['at_word'])} | {o['text']} |" for o in clip.on_screen_text]
        lines.append("")
    if clip.editor_notes:
        lines += ["## Notes from the AI editor"] + [f"- {n}" for n in clip.editor_notes] + [""]
    if plan.quality_flags or plan.compliance_flags:
        lines += ["## Flags"] + [f"- Quality: {q}" for q in plan.quality_flags] + \
                 [f"- **Compliance:** {c}" for c in plan.compliance_flags] + [""]
    lines += ["## Brand rules", f"- Voice: {brand.voice}"] + [f"- Never: {d}" for d in brand.do_not]
    return "\n".join(lines) + "\n"
