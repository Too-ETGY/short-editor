import json
import re

import httpx

from app.config import GEMINI_API_KEY, GEMINI_ENDPOINT, CLIP_DURATION_SECONDS
from app.models import PipelineError

_SYSTEM_PROMPT = """You select the single best highlight from a video transcript for a short-form
vertical clip (YouTube Shorts / Facebook Reels), and you write the metadata for it.

Rules:
- Pick a self-contained {duration}-second window using ONLY timestamps that appear in the
  transcript. Never invent a timestamp.
- start_time and end_time must be exactly {duration} seconds apart, in HH:MM:SS format.
- title: a short, punchy title for the short-form video (under 60 characters).
- caption: a social-media-ready caption/description for the post (1-2 sentences, no hashtags
  unless clearly earned by the content).

Respond with ONLY a JSON object, no markdown fences, no commentary:
{{"start_time": "HH:MM:SS", "end_time": "HH:MM:SS", "title": "...", "caption": "..."}}
"""


async def pick_clip_and_metadata(transcript: str, video_title: str) -> dict:
    if not GEMINI_API_KEY:
        raise PipelineError("ai_selection", "GEMINI_API_KEY is not configured")

    prompt = _SYSTEM_PROMPT.format(duration=CLIP_DURATION_SECONDS)
    body = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": f"{prompt}\n\nSource video title: {video_title}\n\nTranscript:\n{transcript}"}
                ],
            }
        ],
        "generationConfig": {"temperature": 0.4},
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            GEMINI_ENDPOINT,
            params={"key": GEMINI_API_KEY},
            json=body,
        )

    if resp.status_code != 200:
        raise PipelineError("ai_selection", f"Gemini API error {resp.status_code}: {resp.text[:1200]}")

    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as e:
        raise PipelineError("ai_selection", f"unexpected Gemini response shape: {data}") from e

    text = re.sub(r"^```json|```$", "", text.strip(), flags=re.MULTILINE).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as e:
        raise PipelineError("ai_selection", f"Gemini did not return valid JSON: {text[:300]}") from e

    for field in ("start_time", "end_time", "title", "caption"):
        if field not in parsed:
            raise PipelineError("ai_selection", f"Gemini response missing '{field}'")

    return parsed
