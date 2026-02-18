import subprocess
import os
import time
import random
import uuid
import shutil
from pathlib import Path
from fastapi import UploadFile
import io

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


async def save_upload_file(upload_file: UploadFile) -> Path:
    """Сохраняет загруженный файл и возвращает путь"""
    # Генерируем уникальное имя, но сохраняем расширение
    original_ext = Path(upload_file.filename).suffix
    file_path = UPLOAD_DIR / f"{uuid.uuid4()}{original_ext}"

    # ВАЖНО: читаем файл синхронно, пока он открыт
    content = await upload_file.read()  # читаем все содержимое

    # Сохраняем синхронно
    with open(file_path, "wb") as buffer:
        buffer.write(content)

    print(f"💾 Файл сохранен: {file_path} (размер: {len(content)} байт)")
    return file_path


def convert_to_wav(input_path: Path, target_sr: int = 16000) -> Path:
    """Конвертирует аудио в WAV 16kHz моно через ffmpeg"""
    output_path = input_path.with_suffix(".wav")

    try:
        # Проверяем, существует ли файл
        if not input_path.exists():
            print(f"❌ Файл не найден: {input_path}")
            return input_path

        # Проверяем размер файла
        file_size = input_path.stat().st_size
        if file_size == 0:
            print(f"❌ Файл пустой: {input_path}")
            return input_path

        # Конвертируем через ffmpeg
        cmd = [
            'ffmpeg', '-i', str(input_path),
            '-ar', str(target_sr),
            '-ac', '1',
            '-acodec', 'pcm_s16le',
            '-y',
            str(output_path)
        ]

        print(f"🎵 Конвертация: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

        if result.returncode != 0:
            print(f"❌ FFmpeg error: {result.stderr}")
            return input_path

        # Проверяем, создался ли выходной файл
        if not output_path.exists() or output_path.stat().st_size == 0:
            print(f"❌ Выходной файл пустой или не создан")
            return input_path

        print(f"✅ Конвертировано: {output_path} (размер: {output_path.stat().st_size} байт)")
        return output_path

    except subprocess.TimeoutExpired:
        print(f"❌ Таймаут конвертации для {input_path}")
        return input_path
    except Exception as e:
        print(f"❌ Ошибка конвертации: {e}")
        return input_path


def get_audio_duration(file_path: Path) -> float:
    """Получает длительность аудио через ffprobe"""
    try:
        if not file_path.exists():
            return 0.0

        cmd = [
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            str(file_path)
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)

        if result.returncode == 0 and result.stdout.strip():
            duration = float(result.stdout.strip())
            print(f"⏱️ Длительность {file_path.name}: {duration:.2f}с")
            return duration
        return 0.0

    except Exception as e:
        print(f"❌ Ошибка получения длительности: {e}")
        return 0.0


# ЗАГЛУШКА МОДЕЛИ
def predict_with_model(file_path: Path) -> tuple[str, float]:
    """
    Анализирует аудио и возвращает (результат, confidence)
    """
    if not file_path.exists():
        return "ERROR", 0.0

    # Имитация обработки
    time.sleep(random.uniform(0.3, 1.0))

    # Рандомный результат с привязкой к имени файла (для воспроизводимости)
    seed = hash(str(file_path)) % 100
    if seed < 70:  # 70% OK
        return "OK", random.uniform(0.85, 0.99)
    else:
        return "NOT OK", random.uniform(0.75, 0.95)


async def process_audio_file(file, saved_path: Path) -> dict:
    """Полный пайплайн обработки одного файла (принимает объект файла и путь)"""
    start_time = time.time()

    print(f"\n📂 Начало обработки файла: {file.filename}")

    try:
        # Файл уже сохранен по пути saved_path
        # 1. Получаем длительность
        duration = get_audio_duration(saved_path)

        # 2. Конвертируем в формат для модели
        wav_path = convert_to_wav(saved_path)

        # 3. Запускаем модель
        result, confidence = predict_with_model(wav_path)

        processing_time = time.time() - start_time
        print(f"✅ Файл обработан: {file.filename} -> {result} ({processing_time:.2f}с)")

        return {
            "filename": file.filename,
            "result": result,
            "confidence": confidence,
            "duration": duration,
            "processing_time": processing_time
        }

    except Exception as e:
        print(f"❌ Критическая ошибка обработки {file.filename}: {e}")
        processing_time = time.time() - start_time
        return {
            "filename": file.filename,
            "result": "ERROR",
            "confidence": 0.0,
            "duration": 0.0,
            "processing_time": processing_time,
            "error": str(e)
        }