from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import (
    R2_ACCESS_KEY_ID,
    R2_BUCKET_NAME,
    R2_ENDPOINT_URL,
    R2_PUBLIC_BASE_URL,
    R2_SECRET_ACCESS_KEY,
)
from app.models import PipelineError


def _client():
    return boto3.client(
        "s3",
        endpoint_url=R2_ENDPOINT_URL,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def upload_to_r2(file_path: Path, job_id: str) -> str:
    if not (R2_ENDPOINT_URL and R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_BUCKET_NAME):
        raise PipelineError("upload", "R2 credentials are not fully configured")

    key = f"shorts/{job_id}.mp4"

    try:
        client = _client()
        # stream the upload rather than reading the whole file into memory -
        # important on a small VPS
        client.upload_file(
            str(file_path),
            R2_BUCKET_NAME,
            key,
            ExtraArgs={"ContentType": "video/mp4"},
        )
    except (BotoCoreError, ClientError) as e:
        raise PipelineError("upload", f"R2 upload failed: {e}") from e

    if not R2_PUBLIC_BASE_URL:
        raise PipelineError("upload", "R2_PUBLIC_BASE_URL is not configured")

    return f"{R2_PUBLIC_BASE_URL}/{key}"
