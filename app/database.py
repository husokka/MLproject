import os
from sqlalchemy import create_engine, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, JSON
from datetime import datetime


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/classifier.db")

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL, connect_args={"check_same_thread": False}
    )
else:
    engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class AudioRecord(Base):
    __tablename__ = "audio_records"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, index=True)
    file_path = Column(String)
    audio_id = Column(String, unique=True, index=True)
    result = Column(String)  # "GOOD"/"BAD"
    confidence = Column(Float)
    model_version = Column(String, default="v1.0")
    rule_triggered = Column(String)
    is_uncertain = Column(Boolean, default=False)
    feedback = Column(String(20), nullable=True)
    feedback_comment = Column(Text, nullable=True)
    duration = Column(Float, nullable=True)
    processing_time = Column(Float)
    created_at = Column(DateTime, default=datetime.utcnow)
    task_id = Column(String, index=True, nullable=True)
    segments_probs = Column(JSON, nullable=True)
    max_bad_prob = Column(Float, nullable=True)
    quality_score = Column(Float, nullable=True)

class BatchTask(Base):
    __tablename__ = "batch_tasks"

    id = Column(String, primary_key=True, index=True)
    status = Column(String)
    total_files = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()