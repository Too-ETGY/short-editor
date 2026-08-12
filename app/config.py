import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # loads .env automatically - works the same on Windows and Linux

# --- Storage (single flat folder, files prefixed by job_id for easy manual/auto cleanup) ---
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", "/data/editor/downloads"))
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# --- Cleanup ---
JOB_MAX_AGE_HOURS = float(os.getenv("JOB_MAX_AGE_HOURS", "1"))

# --- yt-dlp auth ---
# Optional but recommended: path to a cookies.txt exported from a logged-in
# browser session. Unauthenticated requests get rate-limited hard (429s) by
# YouTube, especially under repeated hits during testing/dev.
YTDLP_COOKIES_FILE = os.getenv("YTDLP_COOKIES_FILE", "")
# Without a JS runtime, yt-dlp can't solve YouTube's signature challenge and
# silently falls back to a throttled client (android_vr) - confirmed to be
# the cause of extremely slow downloads. "node" since that's what's already
# installed and confirmed working; switch to "deno" if you install that instead.
YTDLP_JS_RUNTIME = os.getenv("YTDLP_JS_RUNTIME", "node")

# --- Clip selection ---
CLIP_DURATION_SECONDS = int(os.getenv("CLIP_DURATION_SECONDS", "60"))
LIVE_RECENT_WINDOW_SECONDS = int(os.getenv("LIVE_RECENT_WINDOW_SECONDS", "600"))  # 10 min DVR attempt

# --- Gemini ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)

# --- Whisper (captions must stay in sync -> always run on the exact rendered clip, base model for CPU) ---
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")

# --- Cloudflare R2 (S3-compatible) ---
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "")
R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME", "")
R2_ENDPOINT_URL = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else ""
# Public base URL for reading back objects - either the r2.dev dev URL or your custom domain
R2_PUBLIC_BASE_URL = os.getenv("R2_PUBLIC_BASE_URL", "").rstrip("/")

# --- n8n callback ---
# ⚠️ PLACEHOLDER — you said you'll swap this manually. This is the ONLY place it lives.
N8N_CALLBACK_URL = os.getenv(
    "N8N_CALLBACK_URL", "https://CHANGE-ME.n8n.example/webhook/video-editor-callback"
)

# --- Concurrency ---
# Cheap VPS => process one job at a time, always. Do not raise this without upgrading the box.
MAX_CONCURRENT_JOBS = 1
