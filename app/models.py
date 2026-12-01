import time
from sqlalchemy import Column, String, Float
from app.database import Base

class Account(Base):
    __tablename__ = "accounts"

    account_id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    balance = Column(Float, default=0.0)
    devices = Column(String, default="")  # บันทึกอุปกรณ์ที่เชื่อถือ คั่นด้วยจุลภาค (,) เช่น "DEV-01,DEV-02"

class Transaction(Base):
    __tablename__ = "transactions"

    transaction_id = Column(String, primary_key=True, index=True)
    from_account = Column(String, nullable=False, index=True)
    to_account = Column(String, nullable=False, index=True)
    amount = Column(Float, nullable=False)
    status = Column(String, default="PENDING")  # PENDING, APPROVED, ON_HOLD
    risk_score = Column(Float, default=0.0)
    reason = Column(String, nullable=True)
    created_at = Column(Float, default=time.time)
