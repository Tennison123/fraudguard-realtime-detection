import time
import uuid
from typing import Dict, List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
import requests

app = FastAPI(
    title="FraudGuard Banking API",
    description="Transaction processing and anomaly detection service",
    version="1.0.0"
)

# Configuration
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1577341750106919033/nCM7LYm93Xx5dRicl2XZbhCkUwnzWrzC9T7AjeMATJViXMtIlW36nfCty4l8jKcXGD1A"  # ใส่ URL Webhook ของคุณที่นี่
ALERT_COOLDOWN_SECONDS = 30  # หน่วงเวลาไม่ให้เตือนซ้ำถี่เกินไป
last_alert_time = 0.0

# Schemas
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
    timestamp: float

# Database Simulation
accounts_db: Dict[str, Dict] = {
    "ACC-001": {"name": "Account 001", "balance": 50000.0, "devices": {"DEV-MOBILE-01"}},
    "ACC-002": {"name": "Account 002", "balance": 25000.0, "devices": {"DEV-MOBILE-02"}},
    "ACC-999": {"name": "Watchlist Account", "balance": 1000.0, "devices": set()},
}

transactions_db: Dict[str, dict] = {}

def evaluate_risk(tx: TransferRequest) -> tuple[float, str, str]:
    score = 0.0
    flags = []

    # Rule 1: Watchlist destination
    if tx.to_account == "ACC-999":
        score += 0.50
        flags.append("FLAG_WATCHLIST_DESTINATION")

    # Rule 2: High value transfer
    if tx.amount >= 9000.0:
        score += 0.35
        flags.append("FLAG_HIGH_AMOUNT")

    # Rule 3: Unregistered device
    sender = accounts_db.get(tx.from_account)
    if sender and tx.device_id not in sender.get("devices", set()):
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

def send_alert_notification(tx_data: dict):
    global last_alert_time
    current_time = time.time()

    # Rate Limiting: ไม่แจ้งเตือนซ้ำหากยังไม่ครบระยะ Cooldown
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
            f"TIMESTAMP  : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(tx_data['timestamp']))}\n"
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

@app.get("/")
def health_check():
    return {"service": "FraudGuard API", "status": "online"}

@app.get("/accounts")
def list_accounts():
    return accounts_db

@app.get("/transactions", response_model=List[TransactionResponse])
def list_transactions():
    return list(transactions_db.values())

@app.post("/transfer", response_model=TransactionResponse)
def process_transfer(request: TransferRequest, background_tasks: BackgroundTasks):
    if request.from_account not in accounts_db:
        raise HTTPException(status_code=404, detail="Source account not found")
    if request.to_account not in accounts_db:
        raise HTTPException(status_code=404, detail="Destination account not found")

    sender = accounts_db[request.from_account]
    receiver = accounts_db[request.to_account]

    if sender["balance"] < request.amount:
        raise HTTPException(status_code=400, detail="Insufficient funds")

    risk_score, status, reason = evaluate_risk(request)
    tx_id = f"TXN-{uuid.uuid4().hex[:8].upper()}"

    if status == "APPROVED":
        sender["balance"] -= request.amount
        receiver["balance"] += request.amount

    record = {
        "transaction_id": tx_id,
        "from_account": request.from_account,
        "to_account": request.to_account,
        "amount": request.amount,
        "status": status,
        "risk_score": risk_score,
        "reason": reason,
        "timestamp": time.time()
    }

    transactions_db[tx_id] = record

    if status == "ON_HOLD":
        background_tasks.add_task(send_alert_notification, record)

    return record
