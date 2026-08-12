from pydantic import BaseModel


class EditRequest(BaseModel):
    link_id: str
    vid_link: str


class JobAccepted(BaseModel):
    status: str
    job_id: str
    link_id: str


class PipelineError(Exception):
    """Raised by any pipeline stage. Carries which stage failed for the n8n callback."""

    def __init__(self, stage: str, message: str):
        self.stage = stage
        self.message = message
        super().__init__(f"[{stage}] {message}")
