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

from app.audio_processor import process_audio_file

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

from . import models, audio_processor, database
from .database import AudioRecord, BatchTask, get_db

app = FastAPI(title="Audio Classifier", description="Классификация звонков на OK/NOT OK")

# Подключаем статику и шаблоны
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
templates = Jinja2Templates(directory="templates")

# Глобальный словарь для хранения статусов задач
tasks_status = {}


@app.get("/")
async def home(request: Request):
    """Главная страница"""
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
    """
    Загружает несколько файлов и запускает обработку
    """
    task_id = str(uuid.uuid4())

    # ВАЖНО: Сохраняем файлы СРАЗУ, пока они открыты
    saved_files = []
    for file in files:
        try:
            # Читаем содержимое файла
            content = await file.read()

            # Сохраняем на диск
            original_ext = Path(file.filename).suffix
            file_path = UPLOAD_DIR / f"{uuid.uuid4()}{original_ext}"

            with open(file_path, "wb") as buffer:
                buffer.write(content)

            saved_files.append({
                "original_filename": file.filename,
                "saved_path": file_path,
                "content_type": file.content_type
            })

            print(f"💾 Файл сохранен: {file.filename} -> {file_path}")

        except Exception as e:
            print(f"❌ Ошибка сохранения {file.filename}: {e}")

    # Создаём запись о задаче в БД
    batch_task = BatchTask(
        id=task_id,
        status="processing",
        total_files=len(saved_files),
        created_at=datetime.utcnow()
    )
    db.add(batch_task)
    db.commit()

    # Сохраняем статус в память (для быстрых проверок)
    tasks_status[task_id] = {
        "status": "processing",
        "total": len(saved_files),
        "processed": 0,
        "results": []
    }

    # Запускаем фоновую обработку с ПУТЯМИ к файлам, а не с UploadFile
    background_tasks.add_task(
        process_files_background,
        task_id,
        saved_files,  # теперь передаем список словарей с путями
        db
    )

    return {
        "task_id": task_id,
        "message": f"Загружено {len(saved_files)} файлов. Обработка начата",
        "status_url": f"/api/status/{task_id}"
    }


async def process_files_background(task_id: str, saved_files: list, db: Session):
    """Фоновая обработка файлов (принимает пути к файлам)"""
    results = []

    for i, file_info in enumerate(saved_files):
        try:
            # Создаем объект, похожий на UploadFile, но без закрытого файла
            class DummyFile:
                def __init__(self, filename, path):
                    self.filename = filename
                    self.path = path

            dummy_file = DummyFile(file_info["original_filename"], file_info["saved_path"])

            # Обрабатываем файл
            result = await process_audio_file(dummy_file, file_info["saved_path"])

            # Сохраняем в БД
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

            # Обновляем статус
            tasks_status[task_id]["processed"] = i + 1
            tasks_status[task_id]["results"] = results

        except Exception as e:
            print(f"❌ Ошибка обработки {file_info['original_filename']}: {e}")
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
    """Получить статус обработки"""
    if task_id in tasks_status:
        return tasks_status[task_id]

    # Если нет в памяти, ищем в БД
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
    """Получить все результаты с пагинацией и фильтрацией"""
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
    """Экспорт результатов в CSV"""
    records = db.query(AudioRecord).order_by(AudioRecord.created_at.desc()).all()

    # Создаём CSV в памяти
    output = io.StringIO()
    writer = csv.writer(output)

    # Заголовки
    writer.writerow(["ID", "Filename", "Result", "Confidence", "Duration (sec)", "Processing Time", "Created At"])

    # Данные
    for r in records:
        writer.writerow([
            r.id,
            r.filename,
            r.result,
            f"{r.confidence:.3f}",
            f"{r.duration:.2f}" if r.duration else "",
            f"{r.processing_time:.2f}",
            r.created_at.strftime("%Y-%m-%d %H:%M:%S")
        ])

    # Возвращаем как plain response
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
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

# Для локального запуска
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)