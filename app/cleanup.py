import logging
import time

from app.config import DOWNLOAD_DIR, JOB_MAX_AGE_HOURS

logger = logging.getLogger("editor.cleanup")


def cleanup_job_files(job_id: str) -> None:
    """Delete every file for this job. Everything for a job lives in one flat
    folder with a job_id prefix, so this is a single glob+unlink, and a human
    can do the same thing by hand: `rm DOWNLOAD_DIR/{job_id}_*`.
    """
    removed = 0
    for path in DOWNLOAD_DIR.glob(f"{job_id}_*"):
        try:
            path.unlink()
            removed += 1
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning("could not remove %s: %s", path, e)
    logger.info("cleanup: removed %d file(s) for job %s", removed, job_id)


def startup_sweep() -> None:
    """Catches orphans left behind by a crashed process or a VPS reboot,
    which the per-job `finally` block can never run for. Anything older
    than JOB_MAX_AGE_HOURS gets deleted on boot.
    """
    cutoff = time.time() - (JOB_MAX_AGE_HOURS * 3600)
    removed = 0
    for path in DOWNLOAD_DIR.glob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError as e:
            logger.warning("sweep could not remove %s: %s", path, e)
    if removed:
        logger.info("startup sweep: removed %d orphaned file(s)", removed)
