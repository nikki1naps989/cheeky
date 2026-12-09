"""FFmpeg render of a planned clip: cuts, reframe, punch-ins, audio finishing, branded captions."""
from __future__ import annotations

from pathlib import Path

from .brand import Brand
from .media import MediaInfo, run_ffmpeg
from .plan import Clip

FORMATS = {"vertical": (1080, 1920), "horizontal": (1920, 1080), "square": (1080, 1080)}


def _even(x: float) -> int:
    return max(2, int(x) // 2 * 2)


def crop_for(info: MediaInfo, out_w: int, out_h: int, zoom: float) -> str:
    target = out_w / out_h
    if info.width / info.height > target:
        ch, cw = info.height, info.height * target
    else:
        cw, ch = info.width, info.width / target
    cw, ch = _even(cw / zoom), _even(ch / zoom)
    x = _even((info.width - cw) / 2)
    y = _even((info.height - ch) * 0.4)   # slight upward bias keeps face/headroom on punch-ins
    return f"crop={cw}:{ch}:{x}:{y},scale={out_w}:{out_h}:flags=lanczos,setsar=1"


def build_filtergraph(clip: Clip, info: MediaInfo, brand: Brand, out_w: int, out_h: int,
                      ass_name: str | None, fps: int = 30) -> str:
    parts, concat_in = [], []
    for i, s in enumerate(clip.segments):
        parts.append(f"[0:v]trim=start={s.start:.3f}:end={s.end:.3f},setpts=PTS-STARTPTS,"
                     f"{crop_for(info, out_w, out_h, s.zoom)},fps={fps}[v{i}]")
        fade_out = max(0.0, s.dur - 0.012)
        parts.append(f"[0:a]atrim=start={s.start:.3f}:end={s.end:.3f},asetpts=PTS-STARTPTS,"
                     f"aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"afade=t=in:d=0.012,afade=t=out:st={fade_out:.3f}:d=0.012[a{i}]")
        concat_in.append(f"[v{i}][a{i}]")
    n = len(clip.segments)
    parts.append(f"{''.join(concat_in)}concat=n={n}:v=1:a=1[vc][ac]")
    vchain = "[vc]"
    if ass_name:
        fonts = f":fontsdir={brand.fonts_dir}" if brand.fonts_dir else ""
        parts.append(f"[vc]ass=filename={ass_name}{fonts}[vs]")
        vchain = "[vs]"
    parts.append(f"{vchain}format=yuv420p[vout]")
    # Voice finishing: rumble cut, gentle denoise, de-harsh, level, broadcast loudness for social.
    parts.append("[ac]highpass=f=80,afftdn=nf=-28,equalizer=f=6500:t=q:w=2:g=-2,"
                 "acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=3,"
                 f"loudnorm=I={brand.loudness_lufs}:TP=-1.0:LRA=9[aout]")
    return ";\n".join(parts)


def render_clip(clip: Clip, info: MediaInfo, brand: Brand, outdir: Path, stem: str,
                fmt: str = "vertical", ass_name: str | None = "captions.ass") -> dict:
    if not info.has_audio:
        raise ValueError("Source has no audio track; talking-head pipeline needs audio.")
    out_w, out_h = FORMATS[fmt]
    graph = build_filtergraph(clip, info, brand, out_w, out_h, ass_name)
    script = outdir / f"{stem}.filtergraph.txt"
    script.write_text(graph)
    master = outdir / f"{stem}.mp4"
    preview = outdir / f"{stem}.preview.mp4"
    run_ffmpeg(["-i", str(info.path.resolve()), "-filter_complex_script", script.name,
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                master.name], log=outdir / f"{stem}.ffmpeg.log", cwd=outdir)
    # Small review copy (fits the Marketing HQ upload limit).
    run_ffmpeg(["-i", master.name, "-vf", f"scale={out_w // 2}:{out_h // 2}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", preview.name], cwd=outdir)
    return {"master": master.name, "preview": preview.name, "format": fmt,
            "width": out_w, "height": out_h, "seconds": round(clip.duration, 2)}
