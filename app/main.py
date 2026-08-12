import asyncio
import logging
import uuid

from fastapi import FastAPI

from app.cleanup import startup_sweep
from app.config import N8N_CALLBACK_URL
from app.models import EditRequest, JobAccepted
from app.pipeline import process_job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("editor.main")

app = FastAPI(title="Shorts Editor Backend")

# Single in-memory queue -> single worker = hard concurrency=1, no extra
# infra needed. Appropriate for a cheap VPS. Swap for Redis + N workers
# later if you outgrow this.
job_queue: asyncio.Queue = asyncio.Queue()


@app.on_event("startup")
async def on_startup():
    if N8N_CALLBACK_URL.startswith("https://CHANGE-ME"):
        logger.warning(
            "N8N_CALLBACK_URL is still the placeholder - set the N8N_CALLBACK_URL "
            "env var before this backend can notify n8n of results."
        )
    startup_sweep()
    asyncio.create_task(_worker())
    logger.info("worker started, listening for jobs")


async def _worker():
    while True:
        job = await job_queue.get()
        try:
            await process_job(job)
        finally:
            job_queue.task_done()


@app.post("/api/edit-video", response_model=JobAccepted, status_code=202)
async def edit_video(req: EditRequest):
    job_id = str(uuid.uuid4())
    await job_queue.put({"job_id": job_id, "link_id": req.link_id, "vid_link": req.vid_link})
    logger.info("queued job %s for link_id=%s (queue depth=%d)", job_id, req.link_id, job_queue.qsize())
    return JobAccepted(status="queued", job_id=job_id, link_id=req.link_id)


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "queue_depth": job_queue.qsize()}
