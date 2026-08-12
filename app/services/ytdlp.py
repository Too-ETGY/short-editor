import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Optional

import psutil

from app.config import DOWNLOAD_DIR, LIVE_RECENT_WINDOW_SECONDS, YTDLP_COOKIES_FILE, YTDLP_JS_RUNTIME
from app.models import PipelineError

logger = logging.getLogger("editor.ytdlp")


# def _with_cookies(cmd: list[str]) -> list[str]:
#     """Appends --cookies when a cookies file is configured. Cuts YouTube's
#     429 rate-limiting dramatically vs unauthenticated requests."""
#     if YTDLP_COOKIES_FILE:
#         return cmd + ["--cookies", YTDLP_COOKIES_FILE]
#     return cmd


def _with_extra_args(cmd: list[str]) -> list[str]:
    """Appends --cookies (if configured) and --js-runtimes to every yt-dlp
    call. The JS runtime flag matters a lot: without it, yt-dlp can't solve
    YouTube's signature challenge and silently falls back to a throttled
    client (android_vr) - confirmed root cause of very slow downloads.
    """
    if YTDLP_COOKIES_FILE:
        cmd = cmd + ["--cookies", YTDLP_COOKIES_FILE]
    if YTDLP_JS_RUNTIME:
        cmd = cmd + ["--js-runtimes", YTDLP_JS_RUNTIME]
    return cmd


def _kill_process_tree(pid: int) -> None:
    """subprocess.run's built-in timeout only kills the direct child. On
    Windows, if that child (yt-dlp) spawned a grandchild (ffmpeg) to seek
    deep into a video, the grandchild survives and holds the output pipes
    open - which makes subprocess.run's own cleanup step hang indefinitely
    waiting for those pipes to close. Kill the whole tree ourselves instead.
    """
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    for child in parent.children(recursive=True):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    try:
        parent.kill()
    except psutil.NoSuchProcess:
        pass


def _popen_run(cmd: list[str], timeout: int) -> tuple[int, str, str]:
    """Manual Popen + communicate so a timeout can properly tree-kill,
    instead of relying on subprocess.run's timeout (see _kill_process_tree)."""
    logger.info("running: %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc.pid)
        raise
    return proc.returncode, stdout, stderr


def _run(cmd: list[str], stage: str, timeout: int = 120) -> subprocess.CompletedProcess:
    cmd = _with_extra_args(cmd)
    try:
        returncode, stdout, stderr = _popen_run(cmd, timeout)
    except subprocess.TimeoutExpired as e:
        raise PipelineError(stage, f"yt-dlp timed out after {timeout}s (process tree killed)") from e
    if returncode != 0:
        raise PipelineError(stage, f"yt-dlp failed: {stderr[-500:]}")
    return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)


def probe(url: str) -> dict:
    """Metadata-only fetch. Never downloads video. Tells us if this is a
    live stream so the pipeline can branch."""
    cmd = ["yt-dlp", "--dump-json", "--skip-download", "--ignore-no-formats-error", "--no-warnings", url]
    result = _run(cmd, stage="probe")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise PipelineError("probe", f"could not parse yt-dlp metadata: {e}") from e

    return {
        "title": data.get("title", ""),
        "duration": data.get("duration"),
        "live_status": data.get("live_status"),  # is_live / was_live / not_live / is_upcoming
        "is_live": data.get("live_status") == "is_live",
    }


def fetch_transcript(url: str, job_id: str) -> str:
    """Pulls auto-generated captions (timestamps + text) for a finished
    video/VOD, without downloading any video. This is what gets handed to
    Gemini for clip selection."""
    out_template = str(DOWNLOAD_DIR / f"{job_id}_subs.%(ext)s")
    cmd = [
        "yt-dlp",
        "--write-auto-sub",
        "--sub-lang", "en",
        "--sub-format", "vtt",
        "--skip-download",
        "--ignore-no-formats-error",
        "--no-warnings",
        "-o", out_template,
        url,
    ]
    _run(cmd, stage="transcript_fetch")

    vtt_path = DOWNLOAD_DIR / f"{job_id}_subs.en.vtt"
    if not vtt_path.exists():
        raise PipelineError("transcript_fetch", "no auto-captions available for this video")

    return _vtt_to_timestamped_text(vtt_path)


def _vtt_to_timestamped_text(vtt_path: Path) -> str:
    """Collapses a VTT file into `[HH:MM:SS] line` text — compact enough to
    hand to Gemini as context, while keeping the timestamps it needs to pick
    a real, existing window rather than hallucinating one."""
    raw = vtt_path.read_text(encoding="utf-8", errors="ignore")
    lines_out = []
    seen = set()
    time_re = re.compile(r"(\d{2}:\d{2}:\d{2})\.\d{3} --> ")
    current_ts: Optional[str] = None

    for line in raw.splitlines():
        m = time_re.match(line)
        if m:
            current_ts = m.group(1)
            continue
        line = line.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:")):
            continue
        line = re.sub(r"<[^>]+>", "", line)  # strip inline vtt markup
        if current_ts and line not in seen:
            lines_out.append(f"[{current_ts}] {line}")
            seen.add(line)

    return "\n".join(lines_out)


def download_slice(url: str, start: str, end: str, job_id: str) -> Path:
    """Downloads only the chosen HH:MM:SS-HH:MM:SS window from a VOD."""
    out_template = str(DOWNLOAD_DIR / f"{job_id}_clip.%(ext)s")
    cmd = [
        "yt-dlp",
        "--download-sections", f"*{start}-{end}",
        "-f", "bv*[height<=720]+ba/b[height<=720]",
        "--merge-output-format", "mp4",
        "--no-warnings",
        "-o", out_template,
        url,
    ]
    _run(cmd, stage="download", timeout=900)

    clip_path = DOWNLOAD_DIR / f"{job_id}_clip.mp4"
    if not clip_path.exists():
        raise PipelineError("download", "expected clip file was not produced")
    return clip_path


def try_download_live_recent(url: str, job_id: str) -> Optional[Path]:
    """Attempt to grab the last LIVE_RECENT_WINDOW_SECONDS of an in-progress
    stream via yt-dlp's negative-offset section syntax against the live
    edge. This depends on YouTube exposing a DVR window and on yt-dlp
    version support — it is not guaranteed. Returns None (never raises) if
    it doesn't work, so the caller can fail the job cleanly instead of
    building a full ring-buffer recorder for v1.
    """
    out_template = str(DOWNLOAD_DIR / f"{job_id}_clip.%(ext)s")
    cmd = [
        "yt-dlp",
        "--download-sections", f"*-{LIVE_RECENT_WINDOW_SECONDS}",
        "-f", "bv*[height<=720]+ba/b[height<=720]",
        "--merge-output-format", "mp4",
        "--no-warnings",
        "-o", out_template,
        url,
    ]
    cmd = _with_extra_args(cmd)
    try:
        returncode, _, stderr = _popen_run(cmd, timeout=300)
    except subprocess.TimeoutExpired:
        logger.warning("live DVR attempt for %s timed out and was killed", job_id)
        return None
    if returncode != 0:
        logger.warning("live DVR attempt failed for %s: %s", job_id, stderr[-300:])
        return None

    clip_path = DOWNLOAD_DIR / f"{job_id}_clip.mp4"
    return clip_path if clip_path.exists() else None