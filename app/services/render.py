import subprocess
from pathlib import Path

from app.config import DOWNLOAD_DIR
from app.models import PipelineError

# v1: single generalized preset regardless of source content (gaming / podcast /
# single presenter). Foreground video is scaled to fit a 1080x1920 canvas,
# background is the same footage blurred and stretched to fill behind it.
# UPGRADE PATH: swap this function's body per layout_type using a preset
# lookup (see project notes) once you want category-aware cropping.
_FILTER_COMPLEX = (
    "split=2[bg][fg];"
    "[bg]scale=1080:1920,boxblur=20:5,setsar=1[bg];"
    "[fg]scale=1080:-2,setsar=1[fg];"
    "[bg][fg]overlay=(W-w)/2:(H-h)/2[merged];"
    "[merged]ass='{ass_path}'[out]"
)


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """ffmpeg filter strings treat backslash as an escape char, so a raw
    Windows path (E:\\foo\\bar) silently corrupts inside a filter graph.
    Convert to forward slashes (ffmpeg accepts these fine on Windows too),
    then escape the drive-letter colon, then the caller wraps it in quotes.
    """
    p = str(path).replace("\\", "/")
    p = p.replace(":", "\\:")
    return p


def render_vertical(clip_path: Path, ass_path: Path, job_id: str) -> Path:
    out_path = DOWNLOAD_DIR / f"{job_id}_render.mp4"

    # ffmpeg's ass filter needs an escaped path (colons in Windows-style paths
    # break it; on Linux this mainly matters for paths containing ':').
    ass_escaped = _escape_ffmpeg_filter_path(ass_path)
    filter_complex = _FILTER_COMPLEX.format(ass_path=ass_escaped)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(clip_path),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        str(out_path),
    ]

    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=True)
    except subprocess.CalledProcessError as e:
        raise PipelineError("render", f"ffmpeg failed: {e.stderr[-500:]}") from e
    except subprocess.TimeoutExpired as e:
        raise PipelineError("render", "ffmpeg render timed out") from e

    if not out_path.exists():
        raise PipelineError("render", "expected rendered file was not produced")
    return out_path
