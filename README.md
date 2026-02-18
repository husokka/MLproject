# 🎤 Audio Classifier

Классификация аудиозвонков на OK (технически нормальные) и NOT OK (со сбоями).

## 🚀 Быстрый старт

### Локально

```bash
# 1. Клонировать репозиторий
git clone <your-repo>
cd audio-classifier

# 2. Установить зависимости
pip install -r requirements.txt

# 3. Запустить
uvicorn app.main:app --reload