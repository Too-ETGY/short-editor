# Shorts editor backend (v1)

FastAPI service that takes a YouTube link, clips the best 60s highlight,
renders it as a captioned vertical short, uploads it to Cloudflare R2, and
POSTs the result back to n8n.

## Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in GEMINI_API_KEY, R2_*, N8N_CALLBACK_URL
```

You also need `ffmpeg` and `yt-dlp` on the system PATH (yt-dlp is also a
pip dependency, but confirm `ffmpeg -version` works on the VPS).

## Run

```bash
export $(cat .env | xargs)   # or use a proper env loader / systemd EnvironmentFile
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Endpoint

`POST /api/edit-video`
```json
{ "link_id": "abc123", "vid_link": "https://youtube.com/watch?v=..." }
```
Responds immediately (202) with `{"status": "queued", "job_id": "...", "link_id": "abc123"}`.
Actual processing happens in a single background worker (concurrency = 1,
intentional for a cheap VPS — see `app/main.py`).

When the job finishes (success or failure), the backend POSTs to
`N8N_CALLBACK_URL` (see `.env` — **this is the only place that URL lives**,
change it there when you're ready to point at your real n8n webhook).

## File layout on disk

Everything for a job lands in one flat folder (`DOWNLOAD_DIR`), prefixed
by `job_id`:
```
{job_id}_subs.en.vtt
{job_id}_clip.mp4
{job_id}_captions.ass
{job_id}_render.mp4
```
So a human can clear one job by hand with `rm DOWNLOAD_DIR/{job_id}_*`, and
the pipeline's own cleanup does exactly that in a `finally` block after
every job. A startup sweep also deletes anything older than
`JOB_MAX_AGE_HOURS` in case a job crashed the whole process before its
`finally` could run.

## v1 scope, and what's upgradeable later

- **Layout is generalized** (blurred/padded fill, no per-content-type
  cropping). Swap `app/services/render.py`'s single filter for a
  preset-lookup keyed by a `layout_type` once you want gaming/podcast/
  single-presenter-specific crops — the render step is the only place
  that needs to change.
- **Live clipping** only works if yt-dlp's negative-offset DVR trick
  (`--download-sections "*-600"`) succeeds against the stream. If it
  doesn't, the job fails cleanly with `stage: "live_unsupported"` rather
  than falling back to a full ring-buffer recorder — that's a bigger
  standalone system, build it only if this turns out to be a real gap.
- **No agent loop anywhere.** Every stage is a plain deterministic
  function; Gemini is one single-shot completion call for clip selection
  + title/caption. Nothing here autonomously decides what to do next.
