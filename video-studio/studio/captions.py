"""Branded word-by-word captions (ASS) and plain SRT, on the clip's output timeline."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .brand import CaptionStyle
from .plan import Clip, _norm, FILLERS


@dataclass
class TimedWord:
    text: str
    s: float
    e: float
    idx: int
    emphasis: bool = False


def clip_words(clip: Clip, words: list[dict]) -> list[TimedWord]:
    out: list[TimedWord] = []
    emph = set(clip.emphasis_words)
    for a, b in clip.word_ranges:
        for i in range(a, b + 1):
            w = words[i]
            if _norm(w["w"]) in FILLERS:
                continue
            mid = (w["s"] + w["e"]) / 2
            t = clip.src_to_out(mid)
            if t is None:
                continue
            half = (w["e"] - w["s"]) / 2
            out.append(TimedWord(w["w"], max(0.0, t - half), t + half, i, i in emph))
    out.sort(key=lambda x: x.s)
    return out


def chunk(words: list[TimedWord], per_line: int) -> list[list[TimedWord]]:
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= per_line or w.s - cur[-1].e > 0.45):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.!?,;:]$", w.text):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(text: str, upper: bool) -> str:
    text = text.replace("{", "(").replace("}", ")").replace("\\", "")
    return text.upper() if upper else text


def build_ass(words: list[TimedWord], style: CaptionStyle, width: int, height: int) -> str:
    scale = width / 1080
    size = round(style.size * scale)
    prim, hi, outl = _ass_color(style.primary), _ass_color(style.highlight), _ass_color(style.outline)
    y = round(height * style.position_pct)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{style.font},{size},{prim},{hi},{outl},&H64000000,-1,0,0,0,100,100,0,0,1,{round(style.outline_width * scale)},{style.shadow},5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for group in chunk(words, style.words_per_line):
        g_start, g_end = group[0].s, group[-1].e
        for k, active in enumerate(group):
            start = g_start if k == 0 else active.s
            end = group[k + 1].s if k + 1 < len(group) else g_end + 0.08
            parts = []
            for w in group:
                txt = _clean(w.text, style.uppercase)
                if w is active:
                    parts.append(f"{{\\c{hi}\\fscx108\\fscy108}}{txt}{{\\c{prim}\\fscx100\\fscy100}}")
                elif w.emphasis:
                    parts.append(f"{{\\c{hi}}}{txt}{{\\c{prim}}}")
                else:
                    parts.append(txt)
            text = f"{{\\pos({width // 2},{y})}}" + " ".join(parts)
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{text}")
    return header + "\n".join(lines) + "\n"


def build_srt(words: list[TimedWord], per_line: int = 6) -> str:
    def ts(t: float) -> str:
        ms = int(round(max(0.0, t) * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    out = []
    for n, g in enumerate(chunk(words, per_line), 1):
        out.append(f"{n}\n{ts(g[0].s)} --> {ts(g[-1].e)}\n{' '.join(w.text for w in g)}\n")
    return "\n".join(out)
