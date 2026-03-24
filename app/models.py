from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class PredictionResponse(BaseModel):

    filename: str
    result: str
    confidence: float
    duration_sec: Optional[float] = None
    processing_time: float

class BatchPredictionResponse(BaseModel):

    task_id: str
    total_files: int
    status: str
    created_at: datetime
    completed_at: Optional[datetime] = None
    results: list[PredictionResponse] = []

class ExportResponse(BaseModel):

    filename: str
    content_type: str
    download_url: str