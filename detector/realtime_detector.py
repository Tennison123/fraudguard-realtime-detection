import json
import time
import os
import sys
import requests
from kafka import KafkaConsumer
import redis
from dotenv import load_dotenv  # นำเข้าตัวโหลดไฟล์ .env

# เชื่อมโยง path ไปยัง app
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# โหลดค่าจากไฟล์ .env ในโฟลเดอร์หลัก
load_dotenv()

from app.database import SessionLocal
from app import models

# Configuration (ดึงค่าอย่างปลอดภัยผ่าน os.getenv)
KAFKA_BOOTSTRAP_SERVERS = "localhost:9092"
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")  
ALERT_COOLDOWN_SECONDS = 30
last_alert_time = 0.0

# Connect to Redis
redis_client = redis.Redis(host="localhost", port=6379, db=0)

try:
    consumer = KafkaConsumer(
        "transactions",
        bootstrap_servers=KAFKA_BOOTSTRAP_SERVERS,
        group_id="detector-service-group",
        auto_offset_reset="earliest",
        value_deserializer=lambda m: json.loads(m.decode("utf-8"))
    )
    print("[INIT] Connected to Redpanda/Kafka Consumer successfully.")
except Exception as e:
    print(f"[ERROR] Failed to init Kafka Consumer: {e}")
    consumer = None

def send_alert_notification(tx_data: dict):
    global last_alert_time
    current_time = time.time()
    
    if current_time - last_alert_time < ALERT_COOLDOWN_SECONDS:
        return

    if not DISCORD_WEBHOOK_URL:
        return

    payload = {
        "content": (
            "```yaml\n"
            "[FRAUDGUARD REALTIME EXCEPTION]\n"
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
            print("[INFO] Alert dispatched to Discord.")
    except Exception as err:
        print(f"[ERROR] Alert dispatch failed: {err}")

def evaluate_and_update_tx(tx_payload: dict):
    db = SessionLocal()
    try:
        tx_id = tx_payload["transaction_id"]
        from_acc = tx_payload["from_account"]
        to_acc = tx_payload["to_account"]
        amount = tx_payload["amount"]
        device_id = tx_payload["device_id"]

        score = 0.0
        flags = []

        # 1. ตรวจสอบบัญชีเฝ้าระวัง
        if to_acc == "ACC-999":
            score += 0.50
            flags.append("FLAG_WATCHLIST_DESTINATION")

        # 2. ยอดโอนขนาดใหญ่
        if amount >= 9000.0:
            score += 0.35
            flags.append("FLAG_HIGH_AMOUNT")

        # 3. อุปกรณ์แปลกปลอม
        sender = db.query(models.Account).filter(models.Account.account_id == from_acc).first()
        if sender:
            trusted_devices = [d.strip() for d in sender.devices.split(",") if d.strip()]
            if device_id not in trusted_devices:
                score += 0.25
                flags.append("FLAG_UNREGISTERED_DEVICE")

        # 4. ตรวจสอบความถี่ของการทำธุรกรรมผ่าน Redis
        redis_key = f"tx_history:{from_acc}"
        current_time = time.time()
        
        # ล้างข้อมูลสถิติที่เก่าเกิน 5 นาที (300 วินาที)
        redis_client.zremrangebyscore(redis_key, "-inf", current_time - 300)
        recent_txs_count = redis_client.zcard(redis_key)

        if recent_txs_count >= 3:
            score += 0.40
            flags.append("FLAG_RAPID_TRANSFER_FREQUENCY")

        # บันทึกธุรกรรมล่าสุดลง Redis
        redis_client.zadd(redis_key, {str(current_time): current_time})
        redis_client.expire(redis_key, 300)

        # สรุปผล
        score = min(score, 1.0)
        status = "ON_HOLD" if score >= 0.70 else "APPROVED"
        reason = " | ".join(flags) if flags else "NORMAL"

        # อัปเดตข้อมูลและตัดยอดเงินใน SQLite จริง
        db_tx = db.query(models.Transaction).filter(models.Transaction.transaction_id == tx_id).first()
        if db_tx:
            db_tx.status = status
            db_tx.risk_score = score
            db_tx.reason = reason
            
            if status == "APPROVED" and sender:
                receiver = db.query(models.Account).filter(models.Account.account_id == to_acc).first()
                if receiver:
                    sender.balance -= amount
                    receiver.balance += amount
                    
            db.commit()
            latency = (time.time() - tx_payload["created_at"]) * 1000
            print(f"[DETECTOR] Evaluated {tx_id} | Status: {status} | Score: {score*100:.0f}% | Latency: {latency:.2f} ms")

            if status == "ON_HOLD":
                tx_payload["risk_score"] = score
                tx_payload["status"] = status
                tx_payload["reason"] = reason
                send_alert_notification(tx_payload)

    except Exception as e:
        db.rollback()
        print(f"[ERROR] Real-time evaluation failed: {e}")
    finally:
        db.close()

def main():
    if not consumer:
        print("[ERROR] Kafka Consumer is not active. Exiting...")
        return
        
    print("[INIT] Real-Time Anomaly Detector started. Listening to Kafka stream...")
    try:
        for msg in consumer:
            tx_payload = msg.value
            evaluate_and_update_tx(tx_payload)
    except KeyboardInterrupt:
        pass
    finally:
        consumer.close()

if __name__ == "__main__":
    main()
