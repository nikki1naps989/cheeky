"""Thin wrappers around ffprobe/ffmpeg."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


class MediaError(RuntimeError):
    pass


def require_ffmpeg() -> None:
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise MediaError(f"{tool} is not installed. Install FFmpeg first (see README).")


@dataclass
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    fps_fraction: Fraction
    has_audio: bool

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width


def probe(path: str | Path) -> MediaInfo:
    require_ffmpeg()
    path = Path(path)
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise MediaError(f"Could not read {path.name}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        raise MediaError(f"{path.name} has no video stream")
    audio = any(s["codec_type"] == "audio" for s in data["streams"])
    w, h = int(video["width"]), int(video["height"])
    # Phones store portrait video as landscape + rotation metadata.
    rot = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"]))
    if rot in (90, 270):
        w, h = h, w
    fr = Fraction(video.get("avg_frame_rate") or video.get("r_frame_rate") or "30/1")
    if fr == 0:
        fr = Fraction(30, 1)
    duration = float(data["format"].get("duration") or video.get("duration") or 0)
    return MediaInfo(path, duration, w, h, float(fr), fr, audio)


def run_ffmpeg(args: list[str], log: Path | None = None, cwd: Path | None = None) -> None:
    require_ffmpeg()
    cmd = ["ffmpeg", "-hide_banner", "-y", *args]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if log:
        log.write_text(" ".join(cmd) + "\n\n" + res.stderr)
    if res.returncode != 0:
        tail = "\n".join(res.stderr.strip().splitlines()[-15:])
        raise MediaError(f"ffmpeg failed:\n{tail}")


def extract_audio(src: Path, dst: Path) -> Path:
    """16 kHz mono WAV for transcription."""
    run_ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)])
    return dst
