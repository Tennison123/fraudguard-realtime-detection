from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

# ชี้ปลายทางไปยังไฟล์ฐานข้อมูล SQLite ท้องถิ่น
SQLALCHEMY_DATABASE_URL = "sqlite:///./fraudguard.db"

# ตั้งค่า engine ของ SQLite (อนุญาตให้รันข้าม Thread ได้สำหรับ FastAPI)
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# ฟังก์ชันสำหรับให้แต่ละ Endpoint ดึง session ไปใช้งานและปิดอัตโนมัติเมื่อทำรายการเสร็จ (Dependency Injection)
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
