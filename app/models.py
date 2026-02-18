from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class PredictionResponse(BaseModel):
    """Ответ модели для одного файла"""
    filename: str
    result: str  # "OK" или "NOT OK"
    confidence: float
    duration_sec: Optional[float] = None
    processing_time: float

class BatchPredictionResponse(BaseModel):
    """Ответ для пачки файлов"""
    task_id: str
    total_files: int
    status: str  # "processing", "completed", "failed"
    created_at: datetime
    completed_at: Optional[datetime] = None
    results: list[PredictionResponse] = []

class ExportResponse(BaseModel):
    """CSV export response"""
    filename: str
    content_type: str
    download_url: str