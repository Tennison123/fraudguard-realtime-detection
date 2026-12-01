import time
import uuid
import requests
from typing import List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models
from app.database import engine, get_db

# สร้างตารางในระบบฐานข้อมูล SQLite อัตโนมัติหากยังไม่มีอยู่
models.Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="FraudGuard Banking API",
    description="Transaction processing and anomaly detection service powered by SQLite & SQLAlchemy",
    version="1.0.0"
)

# Configuration & Alert settings
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1577341750106919033/nCM7LYm93Xx5dRicl2XZbhCkUwnzWrzC9T7AjeMATJViXMtIlW36nfCty4l8jKcXGD1A"  # ใส่ URL Webhook ของคุณที่นี่
ALERT_COOLDOWN_SECONDS = 30
last_alert_time = 0.0

# --- PYDANTIC SCHEMAS ---
class AccountCreate(BaseModel):
    account_id: str = Field(..., description="Custom account ID", example="ACC-001")
    name: str = Field(..., description="Account owner name", example="Somchai")
    balance: float = Field(0.0, ge=0.0, description="Starting balance", example=50000.0)
    devices: str = Field("DEV-MOBILE-01", description="Comma-separated trusted devices", example="DEV-MOBILE-01")

class AccountResponse(BaseModel):
    account_id: str
    name: str
    balance: float
    devices: str

    class Config:
        from_attributes = True

class TransferRequest(BaseModel):
    from_account: str = Field(..., description="Source account ID", example="ACC-001")
    to_account: str = Field(..., description="Destination account ID", example="ACC-002")
    amount: float = Field(..., gt=0, description="Transfer amount (THB)", example=1500.0)
    device_id: str = Field("DEV-DEFAULT", description="Device identifier", example="DEV-MOBILE-01")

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

# --- RULE ENGINE ---
def evaluate_risk(tx: TransferRequest, db: Session) -> tuple[float, str, str]:
    score = 0.0
    flags = []

    # 1. ตรวจสอบเงื่อนไขบัญชีปลายทางที่เป็น บัญชีเฝ้าระวัง
    if tx.to_account == "ACC-999":
        score += 0.50
        flags.append("FLAG_WATCHLIST_DESTINATION")

    # 2. ตรวจสอบยอดโอนขนาดใหญ่
    if tx.amount >= 9000.0:
        score += 0.35
        flags.append("FLAG_HIGH_AMOUNT")

    # 3. ตรวจสอบอุปกรณ์ที่ทำรายการว่าแปลกปลอมหรือไม่
    sender = db.query(models.Account).filter(models.Account.account_id == tx.from_account).first()
    if sender:
        trusted_devices = [d.strip() for d in sender.devices.split(",") if d.strip()]
        if tx.device_id not in trusted_devices:
            score += 0.25
            flags.append("FLAG_UNREGISTERED_DEVICE")

    score = min(score, 1.0)

    if score >= 0.70:
        status = "ON_HOLD"
        reason = " | ".join(flags)
    elif score >= 0.40:
        status = "APPROVED"
        reason = "MONITOR: " + " | ".join(flags)
    else:
        status = "APPROVED"
        reason = "NORMAL"

    return score, status, reason

# --- DISCORD SENDER ---
def send_alert_notification(tx_data: dict):
    global last_alert_time
    current_time = time.time()

    # ควบคุมความถี่ (Throttling Cooldown)
    if current_time - last_alert_time < ALERT_COOLDOWN_SECONDS:
        print("[INFO] Alert throttled (cooldown active)")
        return

    if not DISCORD_WEBHOOK_URL:
        print("[INFO] Webhook URL not configured")
        return

    payload = {
        "content": (
            "```yaml\n"
            "[FRAUDGUARD RISK ALERT]\n"
            f"TX_ID      : {tx_data['transaction_id']}\n"
            f"TIMESTAMP  : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(tx_data['created_at']))}\n"
            f"FROM       : {tx_data['from_account']}\n"
            f"TO         : {tx_data['to_account']}\n"
            f"AMOUNT     : {tx_data['amount']:,.2f} THB\n"
            f"RISK_SCORE : {tx_data['risk_score'] * 100:.1f}%\n"
            f"STATUS     : {tx_data['status']}\n"
            f"INDICATORS : {tx_data['reason']}\n"
            "```"
        )
    }

    try:
        res = requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=3)
        if res.status_code == 204:
            last_alert_time = current_time
            print("[INFO] Alert sent successfully")
    except Exception as err:
        print(f"[ERROR] Failed to dispatch alert: {err}")

# --- API ENDPOINTS ---

# Task 1.1: GET /health
@app.get("/health")
def health_check():
    return {"service": "FraudGuard API", "status": "online"}

# Task 1.3: POST /accounts (เปิดบัญชีใหม่)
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

# Task 1.3: GET /accounts/{id} (ดูรายละเอียดและยอดคงเหลือ)
@app.get("/accounts/{account_id}", response_model=AccountResponse)
def get_account_detail(account_id: str, db: Session = Depends(get_db)):
    account = db.query(models.Account).filter(models.Account.account_id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account

# Task 1.4: POST /transfer (ประมวลผลการโอนเงิน)
@app.post("/transfer", response_model=TransactionResponse)
def process_transfer(request: TransferRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    sender = db.query(models.Account).filter(models.Account.account_id == request.from_account).first()
    receiver = db.query(models.Account).filter(models.Account.account_id == request.to_account).first()

    if not sender:
        raise HTTPException(status_code=404, detail="Source account not found")
    if not receiver:
        raise HTTPException(status_code=404, detail="Destination account not found")

    if sender.balance < request.amount:
        raise HTTPException(status_code=400, detail="Insufficient funds")

    # ประเมินคะแนนความเสี่ยง
    risk_score, status, reason = evaluate_risk(request, db)
    tx_id = f"TXN-{uuid.uuid4().hex[:8].upper()}"

    # ถ้าทำรายการปกติ ให้ทำรายการตัดและเพิ่มยอดเงินในฐานข้อมูลทันที
    if status == "APPROVED":
        sender.balance -= request.amount
        receiver.balance += request.amount

    # บันทึกสถิติและประวัติการโอนลงใน SQLite
    db_transaction = models.Transaction(
        transaction_id=tx_id,
        from_account=request.from_account,
        to_account=request.to_account,
        amount=request.amount,
        status=status,
        risk_score=risk_score,
        reason=reason
    )
    db.add(db_transaction)
    db.commit()
    db.refresh(db_transaction)

    # ส่งสัญญาณแจ้งเตือนเฉพาะรายการน่าสงสัยเบื้องหลัง
    if status == "ON_HOLD":
        tx_data_dict = {
            "transaction_id": db_transaction.transaction_id,
            "created_at": db_transaction.created_at,
            "from_account": db_transaction.from_account,
            "to_account": db_transaction.to_account,
            "amount": db_transaction.amount,
            "risk_score": db_transaction.risk_score,
            "status": db_transaction.status,
            "reason": db_transaction.reason
        }
        background_tasks.add_task(send_alert_notification, tx_data_dict)

    return db_transaction

# Task 1.5: GET /transactions (ดึงประวัติ)
@app.get("/transactions", response_model=List[TransactionResponse])
def list_transactions(db: Session = Depends(get_db)):
    return db.query(models.Transaction).order_by(models.Transaction.created_at.desc()).all()
