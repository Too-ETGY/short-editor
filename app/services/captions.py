from pathlib import Path

from app.config import DOWNLOAD_DIR, WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE
from app.models import PipelineError

_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,64,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,0,2,60,60,180,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _fmt_ts(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:01d}:{m:02d}:{s:05.2f}"


def _words_to_karaoke_line(words: list[dict]) -> tuple[str, float, float]:
    """Builds one ASS event line with \\k tags so each word highlights as it's spoken."""
    if not words:
        return "", 0.0, 0.0
    start = words[0]["start"]
    end = words[-1]["end"]
    parts = []
    for w in words:
        dur_cs = max(1, round((w["end"] - w["start"]) * 100))  # centiseconds
        parts.append(f"{{\\k{dur_cs}}}{w['word'].strip()} ")
    return "".join(parts).strip(), start, end


def transcribe_and_build_ass(clip_path: Path, job_id: str) -> Path:
    """Runs Whisper on the SAME file that will be rendered, so word timing
    is already relative to 0:00 of the clip and needs no offset math.
    Groups words into ~4-word caption chunks with karaoke-style highlight.
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise PipelineError("captions", "faster-whisper is not installed") from e

    try:
        model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
        segments, _ = model.transcribe(str(clip_path), word_timestamps=True)
    except Exception as e:
        raise PipelineError("captions", f"whisper transcription failed: {e}") from e

    all_words = []
    for seg in segments:
        for w in seg.words or []:
            all_words.append({"word": w.word, "start": w.start, "end": w.end})

    if not all_words:
        raise PipelineError("captions", "whisper produced no words for this clip")

    ass_lines = [_ASS_HEADER]
    chunk_size = 4
    for i in range(0, len(all_words), chunk_size):
        chunk = all_words[i:i + chunk_size]
        text, start, end = _words_to_karaoke_line(chunk)
        if not text:
            continue
        ass_lines.append(
            f"Dialogue: 0,{_fmt_ts(start)},{_fmt_ts(end)},Default,,0,0,0,,{text}"
        )

    ass_path = DOWNLOAD_DIR / f"{job_id}_captions.ass"
    ass_path.write_text("\n".join(ass_lines), encoding="utf-8")
    return ass_path
