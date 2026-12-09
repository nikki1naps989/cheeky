"""Word-level transcription.

Transcript format used everywhere in the pipeline:
    {"language": "en", "words": [{"w": "Hello", "s": 0.00, "e": 0.42}, ...]}
Times are seconds in the SOURCE video.
"""
from __future__ import annotations

import json
from pathlib import Path

from .media import extract_audio


def transcribe(video: Path, workdir: Path, model_size: str = "small.en") -> dict:
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as e:  # pragma: no cover - depends on local install
        raise RuntimeError(
            "faster-whisper is not installed. Run: pip install faster-whisper "
            "(or pass --transcript with an existing transcript JSON)."
        ) from e
    wav = extract_audio(video, workdir / "audio16k.wav")
    model = WhisperModel(model_size, device="auto", compute_type="auto")
    segments, info = model.transcribe(str(wav), word_timestamps=True, vad_filter=False,
                                      condition_on_previous_text=False)
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                words.append({"w": text, "s": round(w.start, 3), "e": round(w.end, 3)})
    return {"language": info.language, "words": words}


def load_transcript(path: Path) -> dict:
    data = json.loads(Path(path).read_text())
    if "words" not in data:
        raise ValueError(f"{path} is not a transcript (missing 'words')")
    return data


def transcript_text(tr: dict, with_times: bool = True, every: int = 12) -> str:
    """Readable transcript for the planner: a [t=12.34] marker every N words."""
    out = []
    for i, w in enumerate(tr["words"]):
        if with_times and i % every == 0:
            out.append(f"[t={w['s']:.2f}]")
        out.append(w["w"])
    return " ".join(out)
