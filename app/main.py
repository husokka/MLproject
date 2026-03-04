from fastapi import FastAPI, UploadFile, File, Request, Depends, BackgroundTasks, HTTPException
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse, Response
from sqlalchemy.orm import Session
from datetime import datetime
import uuid
import csv
import io
from typing import List
import os
from sqlalchemy import func
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import codecs

from app.audio_processor import process_audio_file

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

from . import models, audio_processor, database
from .database import AudioRecord, BatchTask, get_db

app = FastAPI(title="Audio Classifier", description="Классификация звонков на OK/NOT OK")

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
templates = Jinja2Templates(directory="templates")

tasks_status = {}

ALLOWED_EXTENSIONS = {'.mp3', '.wav', '.m4a', '.ogg', '.amr'}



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
            print(f"The file is saved: {file.filename} -> {file_path}")

        except Exception as e:
            print(f"❌Saving error {file.filename}: {e}")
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
        saved_files,
        db
    )

    return {
        "task_id": task_id,
        "message": f"Uploaded {len(saved_files)} files. Processing started.",
        "rejected": rejected_files,
        "status_url": f"/api/status/{task_id}"
    }


async def process_files_background(task_id: str, saved_files: list, db: Session):
    results = []

    for i, file_info in enumerate(saved_files):
        try:
            class DummyFile:
                def __init__(self, filename, path):
                    self.filename = filename
                    self.path = path

            dummy_file = DummyFile(file_info["original_filename"], file_info["saved_path"])

            result = await process_audio_file(dummy_file, file_info["saved_path"])

            db_record = AudioRecord(
                filename=result["filename"],
                file_path=str(file_info["saved_path"]),
                result=result["result"],
                confidence=result["confidence"],
                duration=result.get("duration", 0),
                processing_time=result["processing_time"],
                task_id=task_id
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

    # Завершаем задачу
    tasks_status[task_id]["status"] = "completed"

    # Обновляем в БД
    db.query(BatchTask).filter(BatchTask.id == task_id).update({
        "status": "completed",
        "completed_at": datetime.utcnow()
    })
    db.commit()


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

    if result_filter and result_filter in ["OK", "NOT OK"]:
        query = query.filter(AudioRecord.result == result_filter)

    total = query.count()
    records = query.order_by(AudioRecord.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "results": [
            {
                "id": r.id,
                "filename": r.filename,
                "result": r.result,
                "confidence": r.confidence,
                "duration": r.duration,
                "created_at": r.created_at,
                "task_id": r.task_id
            } for r in records
        ]
    }


@app.get("/api/export/csv")
async def export_csv(db: Session = Depends(get_db)):
    """Экспорт результатов в CSV с корректными разделителями для Excel."""
    records = db.query(AudioRecord).order_by(AudioRecord.created_at.desc()).all()

    output = io.StringIO()

    # 1. Строка, явно указывающая разделитель (для Excel)
    output.write("sep=,\n")

    # 2. Пишем данные, используя стандартный csv.writer с разделителем-запятой
    writer = csv.writer(output, delimiter=',', quoting=csv.QUOTE_ALL)

    # Заголовки
    writer.writerow(["ID", "Filename", "Result", "Confidence", "Duration (sec)", "Created At"])

    # Данные
    for r in records:
        writer.writerow([
            r.id,
            r.filename,
            r.result,
            f"{r.confidence:.3f}",
            f"{r.duration:.2f}" if r.duration else "",
            r.created_at.strftime("%Y-%m-%d %H:%M:%S")
        ])

    # Добавляем BOM для UTF-8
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
    """Получить статистику"""
    try:
        total = db.query(AudioRecord).count()
        ok_count = db.query(AudioRecord).filter(AudioRecord.result == "OK").count()
        not_ok_count = db.query(AudioRecord).filter(AudioRecord.result == "NOT OK").count()

        # Среднее время обработки (используем func из SQLAlchemy)
        avg_time = db.query(func.avg(AudioRecord.processing_time)).scalar() or 0

        # Последние 7 дней
        week_ago = datetime.utcnow() - timedelta(days=7)

        # Для SQLite нужно по-другому работать с датами
        daily_stats = []
        try:
            # Пробуем получить статистику по дням
            records = db.query(AudioRecord).filter(AudioRecord.created_at >= week_ago).all()

            # Группируем вручную (для SQLite)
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
        # Возвращаем пустую статистику, чтобы не ломать фронтенд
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
    """Получить аудиофайл для прослушивания (inline)"""
    record = db.query(AudioRecord).filter(AudioRecord.id == record_id).first()
    if not record or not record.file_path:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = Path(record.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    # Для прослушивания НЕ ставим Content-Disposition: attachment
    return FileResponse(
        path=file_path,
        filename=record.filename,
        media_type="audio/mpeg"  # Браузер сам решит, что делать
    )


@app.get("/api/audio/{record_id}/download")
async def download_audio(record_id: int, db: Session = Depends(get_db)):
    """Скачать аудиофайл (attachment)"""
    record = db.query(AudioRecord).filter(AudioRecord.id == record_id).first()
    if not record or not record.file_path:
        raise HTTPException(status_code=404, detail="File not found")

    file_path = Path(record.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found on disk")

    # Для скачивания ЯВНО указываем attachment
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
        # 1. Очищаем папку uploads (удаляем все файлы)
        upload_dir = Path("uploads")
        if upload_dir.exists():
            for file_path in upload_dir.glob("*"):
                if file_path.is_file():
                    file_path.unlink()

        # 2. Очищаем таблицы БД
        db.query(AudioRecord).delete()
        db.query(BatchTask).delete()
        db.commit()

        # 3. Сбрасываем in-memory словарь статусов
        global tasks_status
        tasks_status.clear()

        return {"status": "success", "message": "All data cleared"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Для локального запуска
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)