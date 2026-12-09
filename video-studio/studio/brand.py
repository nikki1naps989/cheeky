"""Brand style profiles (captions, colors, safe zones, voice)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

BRANDS_DIR = Path(__file__).resolve().parent.parent / "brands"


@dataclass
class CaptionStyle:
    font: str = "Inter"
    size: int = 78                # px at 1080 wide
    primary: str = "#FFFFFF"      # resting word colour
    highlight: str = "#F2C14E"    # active / emphasis word colour
    outline: str = "#000000"
    outline_width: int = 5
    shadow: int = 0
    uppercase: bool = False
    words_per_line: int = 3
    position_pct: float = 0.64    # vertical centre of captions, as share of height (keeps clear of app UI)


@dataclass
class Brand:
    key: str
    name: str
    handle: str = ""
    caption: CaptionStyle = field(default_factory=CaptionStyle)
    voice: str = ""
    audience: str = ""
    cta: str = ""
    do_not: list[str] = field(default_factory=list)
    punch_in: float = 1.12        # zoom used on alternate cuts
    loudness_lufs: float = -14.0
    music_bed_db: float = -24.0
    fonts_dir: str | None = None

    @classmethod
    def load(cls, key: str) -> "Brand":
        path = BRANDS_DIR / f"{key}.json"
        if not path.exists():
            known = ", ".join(sorted(p.stem for p in BRANDS_DIR.glob("*.json")))
            raise FileNotFoundError(f"No brand '{key}'. Known brands: {known}")
        raw = {k: v for k, v in json.loads(path.read_text()).items() if not k.startswith("_")}
        cap = CaptionStyle(**raw.pop("caption", {}))
        return cls(key=key, caption=cap, **raw)
