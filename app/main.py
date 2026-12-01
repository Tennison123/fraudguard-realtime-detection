import time
import uuid
from typing import Dict, List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field

app = FastAPI(
    title="FraudGuard - Mini Bank API",
    description="ระบบธนาคารจำลองขนาดเล็ก พร้อม API การโอนเงินและระบบตรวจสอบความเสี่ยง",
    version="1.0.0"
)

# --- 1. MODEL / SCHEMAS ---
class TransferRequest(BaseModel):
    from_account: str = Field(..., description="หมายเลขบัญชีผู้โอน (เช่น สมชาย: ACC-001)", example="ACC-001")
    to_account: str = Field(..., description="หมายเลขบัญชีผู้รับเงิน", example="ACC-999")
    amount: float = Field(..., gt=0, description="จำนวนเงินโอน (บาท)", example=9999.0)
    device_id: str = Field("DEV-DEFAULT", description="รหัสอุปกรณ์ที่ใช้ทำรายการ", example="DEV-SMARTPHONE-X")

class TransactionResponse(BaseModel):
    transaction_id: str
    from_account: str
    to_account: str
    amount: float
    status: str  # APPROVED, ON_HOLD, DECLINED
    risk_score: float
    explanation: Optional[str] = None
    timestamp: float

# --- 2. IN-MEMORY DATABASE (จำลองฐานข้อมูลเบื้องต้น) ---
# บัญชีจำลองเริ่มต้น
accounts_db: Dict[str, Dict] = {
    "ACC-001": {"name": "Somchai (สมชาย)", "balance": 50000.0, "trusted_devices": {"DEV-SMARTPHONE-X"}},
    "ACC-002": {"name": "Somsri (สมศรี)", "balance": 15000.0, "trusted_devices": {"DEV-TABLET-Y"}},
    "ACC-999": {"name": "Mule Account (บัญชีม้าต้องสงสัย)", "balance": 150.0, "trusted_devices": {"DEV-UNKNOWN"}},
}

# เก็บประวัติธุรกรรมทั้งหมด
transactions_db: Dict[str, dict] = {}

# --- 3. BASIC RULE ENGINE (ตัวจับพิรุธเบื้องต้น) ---
def evaluate_transaction_rules(tx: TransferRequest) -> tuple[float, str, str]:
    """
    ตรวจจับความเสี่ยง 3 ชั้นเบื้องต้น (W1-04)
    ส่งกลับ: (Risk Score 0.0-1.0, Status, Explanation)
    """
    risk_score = 0.0
    rules_triggered = []
    
    # ดึงประวัติธุรกรรมล่าสุดของผู้โอนคนนี้ (เพื่อดูพฤติกรรมย้อนหลังเบื้องต้น)
    user_txs = [t for t in transactions_db.values() if t["from_account"] == tx.from_account]
    
    # 💥 กฎข้อที่ 1: ตรวจสอบบัญชีปลายทางที่เป็น บัญชีม้าต้องสงสัย
    if tx.to_account == "ACC-999":
        risk_score += 0.50
        rules_triggered.append("โอนเงินเข้าบัญชีต้องสงสัย (Mule Account)")
        
    # 💥 กฎข้อที่ 2: ตรวจจับพฤติกรรมโอนเงินยอดใหญ่กะทันหัน (เปรียบเทียบกับยอดเฉลี่ยเดิม)
    if tx.amount >= 9000.0:
        risk_score += 0.35
        rules_triggered.append("ยอดเงินโอนสูงผิดปกติในรายการเดียว (>= 9,000 บาท)")

    # 💥 กฎข้อที่ 3: ตรวจสอบการใช้อุปกรณ์แปลกปลอม (Device ID ใหม่)
    sender_account = accounts_db.get(tx.from_account)
    if sender_account and tx.device_id not in sender_account.get("trusted_devices", set()):
        risk_score += 0.25
        rules_triggered.append(f"ทำรายการจากอุปกรณ์ใหม่ที่ไม่คุ้นเคย ({tx.device_id})")

    # จำกัดคะแนนไม่ให้เกิน 1.0
    risk_score = min(risk_score, 1.0)
    
    # กำหนดสถานะตามคะแนนความเสี่ยง
    if risk_score >= 0.70:
        status = "ON_HOLD"  # ระงับไว้ตรวจสอบ
        explanation = f"🚨 แจ้งเตือนความเสี่ยงระดับสูง: ตรวจพบ {', '.join(rules_triggered)}"
    elif risk_score >= 0.40:
        status = "APPROVED"  # ผ่านแต่เฝ้าระวัง (หรือขึ้นสีเหลือง)
        explanation = f"⚠️ เฝ้าระวังความเสี่ยงระดับปานกลาง: ตรวจพบ {', '.join(rules_triggered)}"
    else:
        status = "APPROVED"
        explanation = "✅ ปลอดภัย: ธุรกรรมปกติตามพฤติกรรมทั่วไป"
        
    return risk_score, status, explanation

# --- 4. DISCORD NOTIFICATION SCRIPT (W1-05) ---
# แนะนำให้ใช้ Discord Webhook เพื่อทดสอบส่งเข้าแอปพลิเคชันจริงได้ง่ายมากครับ
# (หากยังไม่มี Discord Webhook สามารถรันผ่านไปก่อนได้ โค้ดจะไม่พัง)
DISCORD_WEBHOOK_URL = "" 

def send_alert_to_discord(tx_data: dict):
    if not DISCORD_WEBHOOK_URL:
        print("[Log] Discord Webhook URL ยังไม่ถูกตั้งค่า ข้ามการส่งแจ้งเตือน")
        return
    import requests
    try:
        payload = {
            "content": (
                f"🚨 **[FraudGuard Alerts] พบธุรกรรมน่าสงสัย**\n"
                f"• **เลขธุรกรรม:** `{tx_data['transaction_id']}`\n"
                f"• **ผู้โอน:** `{tx_data['from_account']}` -> **ผู้รับ:** `{tx_data['to_account']}`\n"
                f"• **จำนวนเงิน:** `{tx_data['amount']:,} บาท`\n"
                f"• **คะแนนความเสี่ยง:** `{tx_data['risk_score'] * 100:.0f}%`\n"
                f"• **สถานะรายการ:** **{tx_data['status']}**\n"
                f"• **เหตุผลอ้างอิง:** {tx_data['explanation']}"
            )
        }
        requests.post(DISCORD_WEBHOOK_URL, json=payload, timeout=5)
    except Exception as e:
        print(f"[Error] ส่งแจ้งเตือนเข้า Discord ล้มเหลว: {e}")

# --- 5. ENDPOINTS ---
@app.get("/")
def read_root():
    return {
        "message": "ยินดีต้อนรับสู่ระบบจำลอง Mini Bank ของโปรเจกต์ FraudGuard 🏦",
        "endpoints": {
            "โอนเงิน": "POST /transfer",
            "ดูรายการทั้งหมด": "GET /transactions",
            "ดูยอดคงเหลือบัญชี": "GET /accounts"
        }
    }

@app.get("/accounts")
def get_accounts():
    return accounts_db

@app.get("/transactions", response_model=List[TransactionResponse])
def get_transactions():
    return list(transactions_db.values())

@app.post("/transfer", response_model=TransactionResponse)
def transfer_money(request: TransferRequest, background_tasks: BackgroundTasks):
    start_time = time.time()
    
    # 1. ตรวจสอบว่าบัญชีต้นทางและปลายทางมีจริงในระบบหรือไม่
    if request.from_account not in accounts_db:
        raise HTTPException(status_code=404, detail="ไม่พบรหัสบัญชีผู้โอนเงิน")
    if request.to_account not in accounts_db:
        raise HTTPException(status_code=404, detail="ไม่พบรหัสบัญชีผู้รับเงิน")
        
    sender = accounts_db[request.from_account]
    receiver = accounts_db[request.to_account]
    
    # 2. ตรวจสอบเงินในบัญชีว่าพอโอนไหม
    if sender["balance"] < request.amount:
        raise HTTPException(status_code=400, detail="ยอดเงินในบัญชีไม่เพียงพอสำหรับการโอน")
        
    # 3. รัน Rule Engine ค้นหาพฤติกรรมทุจริตทันที
    risk_score, status, explanation = evaluate_transaction_rules(request)
    
    # 4. บันทึกและดำเนินธุรกรรมตามสถานะความเสี่ยง
    tx_id = f"TXN-{uuid.uuid4().hex[:8].upper()}"
    
    if status == "APPROVED":
        # ตัด-ยอดเงินจริงเฉพาะกรณีที่อนุมัติ (APPROVED) เท่านั้น
        sender["balance"] -= request.amount
        receiver["balance"] += request.amount
        
    tx_record = {
        "transaction_id": tx_id,
        "from_account": request.from_account,
        "to_account": request.to_account,
        "amount": request.amount,
        "status": status,
        "risk_score": risk_score,
        "explanation": explanation,
        "timestamp": time.time()
    }
    
    # บันทึกลง "Database จำลอง"
    transactions_db[tx_id] = tx_record
    
    # 5. ถ้าตรวจเจอสถานะความเสี่ยงสูง (ON_HOLD) ให้ส่งแจ้งเตือนเข้า Discord เป็นเบื้องหลัง (Background Task)
    if status == "ON_HOLD":
        background_tasks.add_task(send_alert_to_discord, tx_record)
        
    latency_ms = (time.time() - start_time) * 1000
    print(f"[Metrics] ประมวลผลธุรกรรมเสร็จใน: {latency_ms:.2f} ms | สถานะ: {status}")
    
    return tx_record
