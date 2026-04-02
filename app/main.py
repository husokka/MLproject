from fastapi import FastAPI, UploadFile, File, Request, Depends, BackgroundTasks, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from app.audio_processor import process_audio_file
from fastapi.responses import JSONResponse, FileResponse, Response
from sqlalchemy.orm import Session
from pydantic import BaseModel
from datetime import datetime
import uuid
import csv
import io
from typing import List, Optional
import os
from sqlalchemy import func
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import codecs
import time
import random

import tensorflow as tf
import tensorflow_hub as hub
import xgboost as xgb
import librosa
import numpy as np

from .database import SessionLocal, AudioRecord, BatchTask, get_db
from . import models, audio_processor, database
from .analyzer import CallAnalyzer
from .audio_processor import process_audio_file


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


app = FastAPI(title="Audio Classifier", description="Классификация звонков на OK/NOT OK")

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
templates = Jinja2Templates(directory="templates")

tasks_status = {}

ALLOWED_EXTENSIONS = {'.mp3', '.wav', '.m4a', '.ogg', '.amr'}

class Config:
    SR = 16000
    DURATION = 15

cfg = Config()
yamnet_model = None
xgb_model = None
analyzer = None

def load_ml_models():
    global yamnet_model, xgb_model, analyzer
    try:
        print("⏳ Loading YAMNet...")
        yamnet_model = hub.load('https://tfhub.dev/google/yamnet/1')
        print("✅ YAMNet loaded")

        print("⏳ Loading XGBoost model...")
        xgb_model = xgb.Booster()
        xgb_model.load_model("xgboost_model_synth_v1.1.json")
        print("✅ XGBoost loaded")

        from app.analyzer import CallAnalyzer
        analyzer = CallAnalyzer(cfg, yamnet_model, xgb_model)
        print("✅ Analyzer initialized")
    except Exception as e:
        print(f"❌ Failed to load ML models: {e}")


@app.on_event("startup")
async def startup_event():
    load_ml_models()


@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "results": []}
    )


@app.post("/api/upload")
async def upload_files(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    task_id = str(uuid.uuid4())
    saved_files = []
    rejected_files = []

    for file in files:
        ext = Path(file.filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            rejected_files.append(file.filename)
            continue
        try:
            content = await file.read()
            file_path = UPLOAD_DIR / f"{uuid.uuid4()}{ext}"
            with open(file_path, "wb") as buffer:
                buffer.write(content)
            saved_files.append({
                "original_filename": file.filename,
                "saved_path": file_path,
                "content_type": file.content_type
            })
            print(f"💾 The file is saved: {file.filename} -> {file_path}")
        except Exception as e:
            print(f"❌ Saving error {file.filename}: {e}")
            rejected_files.append(file.filename)


    if not saved_files:
        raise HTTPException(status_code=400, detail="No valid audio files uploaded. Allowed formats: MP3, WAV, M4A, OGG, AMR")


    batch_task = BatchTask(
        id=task_id,
        status="processing",
        total_files=len(saved_files),
        created_at=datetime.utcnow()
    )
    db.add(batch_task)
    db.commit()

    tasks_status[task_id] = {
        "status": "processing",
        "total": len(saved_files),
        "processed": 0,
        "results": []
    }

    background_tasks.add_task(
        process_files_background,
        task_id,
        saved_files
    )

    return {
        "task_id": task_id,
        "message": f"Uploaded {len(saved_files)} files. Processing started.",
        "rejected": rejected_files,
        "status_url": f"/api/status/{task_id}"
    }


async def process_files_background(task_id: str, saved_files: list):
    db = SessionLocal()
    try:
        print(f"🔥 Background task STARTED for {task_id}")
        results = []
        for i, file_info in enumerate(saved_files):
            try:

                class DummyFile:
                    def __init__(self, filename, path):
                        self.filename = filename
                        self.path = path

                dummy_file = DummyFile(file_info["original_filename"], file_info["saved_path"])

                result = await process_audio_file(dummy_file, file_info["saved_path"], analyzer, cfg)

                good_prob = 1 - result["confidence"]
                is_uncertain = 0.4 <= good_prob <= 0.6

                db_record = AudioRecord(
                    filename=file_info["original_filename"],
                    file_path=str(file_info["saved_path"]),
                    audio_id=result["audio_id"],
                    result=result["result"],
                    confidence=result["confidence"],
                    model_version="v1.1",
                    rule_triggered=result.get("rule", "ai"),
                    is_uncertain=is_uncertain,
                    duration=result.get("duration", 0),
                    processing_time=result["processing_time"],
                    task_id=task_id,
                    created_at=datetime.utcnow(),
                    segments_probs=result.get("segments"),
                    max_bad_prob=result.get("max_prob"),
                    quality_score=result.get("quality_score")
                )
                db.add(db_record)
                db.commit()

                results.append(result)
                tasks_status[task_id]["processed"] = i + 1
                tasks_status[task_id]["results"] = results

            except Exception as e:
                print(f"❌ Processing error {file_info['original_filename']}: {e}")
                results.append({
                    "filename": file_info['original_filename'],
                    "result": "ERROR",
                    "confidence": 0.0,
                    "duration": 0,
                    "processing_time": 0,
                    "error": str(e)
                })

        # Обновляем статус задачи в БД
        db.query(BatchTask).filter(BatchTask.id == task_id).update({
            "status": "completed",
            "completed_at": datetime.utcnow()
        })
        db.commit()
        tasks_status[task_id]["status"] = "completed"
        print(f"✅ Background task COMPLETED for {task_id}")

    except Exception as e:
        print(f"❌ Fatal error in background task {task_id}: {e}")
    finally:
        db.close()


@app.get("/api/status/{task_id}")
async def get_status(task_id: str, db: Session = Depends(get_db)):
    if task_id in tasks_status:
        return tasks_status[task_id]

    task = db.query(BatchTask).filter(BatchTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    records = db.query(AudioRecord).filter(AudioRecord.task_id == task_id).all()

    return {
        "status": task.status,
        "total": task.total_files,
        "processed": len(records),
        "results": [
            {
                "filename": r.filename,
                "result": r.result,
                "confidence": r.confidence,
                "duration": r.duration
            } for r in records
        ]
    }


@app.get("/api/results")
async def get_all_results(
        skip: int = 0,
        limit: int = 100,
        result_filter: str = None,
        db: Session = Depends(get_db)
):
    query = db.query(AudioRecord)

    if result_filter:
        if result_filter == "GOOD":
            query = query.filter(AudioRecord.result.in_(["GOOD", "DIAL_TONE"]))
        elif result_filter == "BAD":
            query = query.filter(AudioRecord.result == "BAD")
        elif result_filter == "uncertain":
            query = query.filter(AudioRecord.is_uncertain == True)

    total = query.count()
    records = query.order_by(AudioRecord.created_at.desc()).offset(skip).limit(limit).all()

    results = []
    for r in records:
        result_display = r.result
        if result_display == "DIAL_TONE":
            result_display = "GOOD"
        results.append({
            "id": r.id,
            "filename": r.filename,
            "result": result_display,
            "confidence": r.confidence,
            "duration": r.duration,
            "created_at": r.created_at,
            "task_id": r.task_id,
            "feedback": r.feedback
        })

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "results": results
    }


@app.get("/api/export/csv")
async def export_csv(db: Session = Depends(get_db)):
    records = db.query(AudioRecord).order_by(AudioRecord.created_at.desc()).all()
    output = io.StringIO()
    output.write("sep=,\n")
    writer = csv.writer(output, delimiter=',', quoting=csv.QUOTE_ALL)
    writer.writerow(["ID", "Filename", "Result", "Bad Probability", "Good Probability",
                     "Uncertain", "Duration (sec)", "Processing Time (sec)", "Created At", "Feedback",
                     "Max Bad Prob", "Quality Score"])
    for r in records:
        good_prob = 1 - r.confidence if r.confidence is not None else 0
        writer.writerow([
            r.id,
            r.filename,
            r.result,
            f"{r.confidence:.4f}" if r.confidence is not None else "",
            f"{good_prob:.3f}",
            "Yes" if r.is_uncertain else "No",
            f"{r.duration:.2f}" if r.duration else "",
            f"{r.processing_time:.2f}" if r.processing_time else "",
            r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            r.feedback or "",
            f"{r.max_bad_prob:.4f}" if r.max_bad_prob is not None else "",
            f"{r.quality_score:.3f}" if r.quality_score is not None else ""
        ])


    csv_content = codecs.BOM_UTF8.decode('utf-8') + output.getvalue()

    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=results_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
        }
    )


@app.get("/api/stats")
async def get_stats(db: Session = Depends(get_db)):

    try:
        total = db.query(AudioRecord).count()
        ok_count = db.query(AudioRecord).filter(AudioRecord.result.in_(["GOOD", "DIAL_TONE"])).count()
        not_ok_count = db.query(AudioRecord).filter(AudioRecord.result == "BAD").count()


        avg_time = db.query(func.avg(AudioRecord.processing_time)).scalar() or 0


        week_ago = datetime.utcnow() - timedelta(days=7)


        daily_stats = []
        try:

            records = db.query(AudioRecord).filter(AudioRecord.created_at >= week_ago).all()


            daily = {}
            for r in records:
                date_str = r.created_at.strftime('%Y-%m-%d')
                if date_str not in daily:
                    daily[date_str] = {'total': 0, 'ok': 0}
                daily[date_str]['total'] += 1
                if r.result == "OK":
                    daily[date_str]['ok'] += 1

            daily_stats = [
                {"date": date, "total": stats['total'], "ok": stats['ok']}
                for date, stats in daily.items()
            ]
        except Exception as e:
            print(f"Ошибка при подсчете дневной статистики: {e}")
            daily_stats = []

        return {
            "total": total,
            "ok": ok_count,
            "not_ok": not_ok_count,
            "ok_percentage": (ok_count / total * 100) if total > 0 else 0,
            "avg_processing_time": round(float(avg_time), 2),
            "daily": daily_stats
        }
    except Exception as e:
        print(f"Ошибка в get_stats: {e}")

        return {
            "total": 0,
            "ok": 0,
            "not_ok": 0,
            "ok_percentage": 0,
            "avg_processing_time": 0,
            "daily": []
        }


@app.get("/api/audio/{record_id}")
async def get_audio(record_id: int, db: Session = Depends(get_db)):

    record = db.query(AudioRecord).filter(AudioRecord.id == record_id).first()
    if not record or not record.file_path:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = Path(record.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")


    return FileResponse(
        path=file_path,
        filename=record.filename,
        media_type="audio/mpeg"
    )


@app.get("/api/audio/{record_id}/download")
async def download_audio(record_id: int, db: Session = Depends(get_db)):

    record = db.query(AudioRecord).filter(AudioRecord.id == record_id).first()
    if not record or not record.file_path:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = Path(record.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")


    return FileResponse(
        path=file_path,
        filename=record.filename,
        media_type="audio/mpeg",
        headers={
            "Content-Disposition": f"attachment; filename=\"{record.filename}\""
        }
    )


@app.delete("/api/clear")
async def clear_all_data(db: Session = Depends(get_db)):
    try:

        upload_dir = Path("uploads")
        if upload_dir.exists():
            for file_path in upload_dir.glob("*"):
                if file_path.is_file():
                    file_path.unlink()

        global tasks_status
        tasks_status.clear()

        return {"status": "success", "message": "All files deleted, records kept"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class FeedbackUpdate(BaseModel):
    feedback: Optional[str] = None
    comment: Optional[str] = None

@app.post("/api/feedback/{record_id}")
async def set_feedback(record_id: int, payload: FeedbackUpdate, db: Session = Depends(get_db)):
    record = db.query(AudioRecord).filter(AudioRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    if payload.feedback and payload.feedback not in ["correct", "incorrect"]:
        raise HTTPException(status_code=400, detail="Invalid feedback value")
    record.feedback = payload.feedback
    record.feedback_comment = payload.comment
    db.commit()
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)