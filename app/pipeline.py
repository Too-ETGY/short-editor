import asyncio
import logging

from app.cleanup import cleanup_job_files
from app.models import PipelineError
from app.services import callback, captions, gemini, render, storage, ytdlp

logger = logging.getLogger("editor.pipeline")


async def process_job(job: dict) -> None:
    job_id = job["job_id"]
    link_id = job["link_id"]
    vid_link = job["vid_link"]

    logger.info("job %s starting (link_id=%s)", job_id, link_id)

    try:
        # Every call below is blocking (subprocess, ffmpeg, whisper, boto3).
        # asyncio.to_thread runs it off the main event loop so incoming HTTP
        # requests (new /api/edit-video calls) keep getting answered
        # instantly no matter what stage this job is in.
        meta = await asyncio.to_thread(ytdlp.probe, vid_link)

        if meta["is_live"]:
            clip_path = await asyncio.to_thread(ytdlp.try_download_live_recent, vid_link, job_id)
            if clip_path is None:
                raise PipelineError(
                    "live_unsupported",
                    "could not pull a recent window from this live stream "
                    "(no DVR window available) - not building a live recorder in v1",
                )
            ai_result = {
                "title": meta["title"] or "Live highlight",
                "caption": "Clipped from a live stream.",
            }
        else:
            transcript = await asyncio.to_thread(ytdlp.fetch_transcript, vid_link, job_id)
            ai_result = await gemini.pick_clip_and_metadata(transcript, meta["title"])
            clip_path = await asyncio.to_thread(
                ytdlp.download_slice, vid_link, ai_result["start_time"], ai_result["end_time"], job_id
            )

        logger.info("job %s: stage=captions (whisper) starting - first run downloads model weights", job_id)
        ass_path = await asyncio.to_thread(captions.transcribe_and_build_ass, clip_path, job_id)
        logger.info("job %s: stage=captions done", job_id)

        logger.info("job %s: stage=render (ffmpeg) starting", job_id)
        rendered_path = await asyncio.to_thread(render.render_vertical, clip_path, ass_path, job_id)
        logger.info("job %s: stage=render done", job_id)

        logger.info("job %s: stage=upload (R2) starting", job_id)
        video_url = await asyncio.to_thread(storage.upload_to_r2, rendered_path, job_id)
        logger.info("job %s: stage=upload done", job_id)

        await callback.notify_success(
            link_id=link_id,
            video_url=video_url,
            title=ai_result["title"],
            caption=ai_result["caption"],
        )
        logger.info("job %s finished successfully", job_id)

    except PipelineError as e:
        logger.error("job %s failed at stage=%s: %s", job_id, e.stage, e.message)
        await callback.notify_failure(link_id=link_id, stage=e.stage, message=e.message)
    except Exception as e:  # noqa: BLE001 - last-resort catch so a bug never kills the worker loop
        logger.exception("job %s failed with unexpected error", job_id)
        await callback.notify_failure(link_id=link_id, stage="unknown", message=str(e))
    finally:
        cleanup_job_files(job_id)