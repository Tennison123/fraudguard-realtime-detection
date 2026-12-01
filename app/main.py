import json
import time
import uuid
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from kafka import KafkaProducer

from app import models
from app.database import engine, get_db

# สร้างตารางในระบบฐานข้อมูล SQLite อัตโนมัติ
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="FraudGuard Banking API",
    description="Transaction Entrypoint acting as a Kafka Producer",
    version="1.1.0"
)

# --- KAFKA PRODUCER CONFIG ---
KAFKA_BOOTSTRAP_SERVERS = "localhost:9092"

try:
    producer = KafkaProducer(
        bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
        value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        key_serializer=lambda k: k.encode("utf-8") if k else None
    )
    print("[INIT] Connected to Redpanda/Kafka successfully.")
except Exception as e:
    print(f"[ERROR] Failed to init Kafka Producer: {e}")
    producer = None

# --- PYDANTIC SCHEMAS ---
class AccountCreate(BaseModel):
    account_id: str = Field(..., example="ACC-001")
    name: str = Field(..., example="Somchai")
    balance: float = Field(0.0, ge=0.0)
    devices: str = Field("DEV-MOBILE-01")

class AccountResponse(BaseModel):
    account_id: str
    name: str
    balance: float
    devices: str
    class Config:
        from_attributes = True

class TransferRequest(BaseModel):
    from_account: str = Field(...)
    to_account: str = Field(...)
    amount: float = Field(..., gt=0)
    device_id: str = Field("DEV-DEFAULT")

class TransactionResponse(BaseModel):
    transaction_id: str
    from_account: str
    to_account: str
    amount: float
    status: str
    risk_score: float
    reason: Optional[str] = None
    created_at: float
    class Config:
        from_attributes = True

# --- API ENDPOINTS ---

@app.get("/health")
def health_check():
    return {"service": "FraudGuard API", "status": "online"}

@app.post("/accounts", response_model=AccountResponse, status_code=201)
def create_account(account: AccountCreate, db: Session = Depends(get_db)):
    db_account = db.query(models.Account).filter(models.Account.account_id == account.account_id).first()
    if db_account:
        raise HTTPException(status_code=400, detail="Account ID already registered")
    
    new_account = models.Account(
        account_id=account.account_id,
        name=account.name,
        balance=account.balance,
        devices=account.devices
    )
    db.add(new_account)
    db.commit()
    db.refresh(new_account)
    return new_account

@app.get("/accounts/{account_id}", response_model=AccountResponse)
def get_account_detail(account_id: str, db: Session = Depends(get_db)):
    account = db.query(models.Account).filter(models.Account.account_id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account

# Task 3.3: ผลักดันข้อมูลเข้า Kafka ทันทีเมื่อสั่งโอนเงิน
@app.post("/transfer", response_model=TransactionResponse)
def process_transfer(request: TransferRequest, db: Session = Depends(get_db)):
    sender = db.query(models.Account).filter(models.Account.account_id == request.from_account).first()
    receiver = db.query(models.Account).filter(models.Account.account_id == request.to_account).first()

    if not sender:
        raise HTTPException(status_code=404, detail="Source account not found")
    if not receiver:
        raise HTTPException(status_code=404, detail="Destination account not found")

    if sender.balance < request.amount:
        raise HTTPException(status_code=400, detail="Insufficient funds")

    tx_id = f"TXN-{uuid.uuid4().hex[:8].upper()}"
    created_time = time.time()

    # บันทึกสถานะเริ่มต้นเป็น PENDING เสมอ
    db_transaction = models.Transaction(
        transaction_id=tx_id,
        from_account=request.from_account,
        to_account=request.to_account,
        amount=request.amount,
        status="PENDING",
        risk_score=0.0,
        reason="QUEUED",
        created_at=created_time
    )
    db.add(db_transaction)
    db.commit()
    db.refresh(db_transaction)

    # แปลงโครงสร้างส่งเข้าสู่ระบบสายพาน (Kafka Message)
    payload = {
        "transaction_id": tx_id,
        "from_account": request.from_account,
        "to_account": request.to_account,
        "amount": request.amount,
        "device_id": request.device_id,
        "created_at": created_time
    }

    if producer:
        try:
            # แก้ไขจาก producer.produce() เป็น producer.send() ให้ตรงตามมาตรฐานของ kafka-python-ng บน Windows ครับ
            producer.send("transactions", key=tx_id, value=payload)
            producer.flush()
        except Exception as err:
            print(f"[ERROR] Failed to stream into Kafka: {err}")

    return db_transaction

@app.get("/transactions", response_model=List[TransactionResponse])
def list_transactions(db: Session = Depends(get_db)):
    return db.query(models.Transaction).order_by(models.Transaction.created_at.desc()).all()
