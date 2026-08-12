import logging

import httpx

from app.config import N8N_CALLBACK_URL

logger = logging.getLogger("editor.callback")


async def notify_success(link_id: str, video_url: str, title: str, caption: str) -> None:
    payload = {
        "link_id": link_id,
        "status": "success",
        "video_url": video_url,
        "title": title,
        "caption": caption,
    }
    await _post(payload)


async def notify_failure(link_id: str, stage: str, message: str) -> None:
    payload = {
        "link_id": link_id,
        "status": "failed",
        "stage": stage,
        "error": message,
    }
    await _post(payload)


async def _post(payload: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(N8N_CALLBACK_URL, json=payload)
            resp.raise_for_status()
        logger.info("n8n callback delivered: %s", payload.get("status"))
    except httpx.HTTPError as e:
        # Deliberately does not raise further - the pipeline job is already
        # finished (success or failure) by the time we call this. A dead
        # n8n webhook shouldn't crash the worker; it just gets logged loudly.
        logger.error("FAILED to reach n8n callback at %s: %s | payload=%s", N8N_CALLBACK_URL, e, payload)
