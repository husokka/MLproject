import subprocess
import os
import time
import random
import uuid
import shutil
from pathlib import Path
from fastapi import UploadFile
import io
import time
from pathlib import Path
from .analyzer import CallAnalyzer


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


async def save_upload_file(upload_file: UploadFile) -> Path:

    original_ext = Path(upload_file.filename).suffix
    file_path = UPLOAD_DIR / f"{uuid.uuid4()}{original_ext}"


    content = await upload_file.read()


    with open(file_path, "wb") as buffer:
        buffer.write(content)

    print(f"💾 Файл сохранен: {file_path} (размер: {len(content)} байт)")
    return file_path


def convert_to_wav(input_path: Path, target_sr: int = 16000) -> Path:

    output_path = input_path.with_suffix(".wav")

    try:

        if not input_path.exists():
            print(f"❌ Файл не найден: {input_path}")
            return input_path


        file_size = input_path.stat().st_size
        if file_size == 0:
            print(f"❌ Файл пустой: {input_path}")
            return input_path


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



def predict_with_model(file_path: Path) -> tuple[str, float]:

    if not file_path.exists():
        return "ERROR", 0.0


    time.sleep(random.uniform(0.3, 1.0))

    seed = hash(str(file_path)) % 100
    if seed < 70:
        return "OK", random.uniform(0.85, 0.99)
    else:
        return "NOT OK", random.uniform(0.75, 0.95)


async def process_audio_file(file, saved_path: Path, analyzer, cfg) -> dict:
    start_time = time.time()
    print(f"\n📂 Processing file: {file.filename}")

    try:

        wav_path = saved_path

        if analyzer is None:
            # заглушка
            result = "GOOD" if random.random() < 0.7 else "BAD"
            confidence = random.uniform(0.75, 0.99)
            duration = 10.0
            rule = "dummy"
            segments = []
            max_prob = confidence
            quality_score = 1 - confidence
        else:
            analysis = analyzer.analyze_file(str(wav_path))
            result = analysis["result"]
            confidence = analysis["confidence"]
            duration = analysis["duration"]
            rule = analysis["rule"]
            segments = analysis["segments"]
            max_prob = analysis.get("max_prob", confidence)
            quality_score = analysis.get("quality_score", 1 - confidence)

        processing_time = time.time() - start_time
        print(f"✅ File processed: {file.filename} -> {result} ({processing_time:.2f}s)")

        return {
            "filename": file.filename,
            "result": result,
            "confidence": confidence,
            "duration": duration,
            "processing_time": processing_time,
            "rule": rule,
            "segments": segments,
            "audio_id": saved_path.stem,
            "max_prob": max_prob,
            "quality_score": quality_score
        }
    except Exception as e:
        print(f"❌ Critical error processing {file.filename}: {e}")
        processing_time = time.time() - start_time
        return {
            "filename": file.filename,
            "result": "ERROR",
            "confidence": 0.0,
            "duration": 0.0,
            "processing_time": processing_time,
            "rule": "error",
            "segments": [],
            "audio_id": saved_path.stem if saved_path else "",
            "max_prob": 0.0,
            "quality_score": 0.0
        }