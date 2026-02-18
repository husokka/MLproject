from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

# Создаём папку для БД если нет
os.makedirs("data", exist_ok=True)

SQLALCHEMY_DATABASE_URL = "sqlite:///./data/classifier.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

class AudioRecord(Base):
    __tablename__ = "audio_records"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, index=True)
    file_path = Column(String)
    result = Column(String)  # "OK" или "NOT OK"
    confidence = Column(Float)
    duration = Column(Float, nullable=True)
    processing_time = Column(Float)
    created_at = Column(DateTime, default=datetime.utcnow)
    task_id = Column(String, index=True, nullable=True)  # для группировки

class BatchTask(Base):
    __tablename__ = "batch_tasks"

    id = Column(String, primary_key=True, index=True)
    status = Column(String)  # "processing", "completed", "failed"
    total_files = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

# Создаём таблицы
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()