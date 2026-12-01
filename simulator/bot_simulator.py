import time
import random
import requests

API_URL = "http://127.0.0.1:8000/transfer"
ACCOUNTS = ["ACC-001", "ACC-002"]
WATCHLIST_ACCOUNT = "ACC-999"

TRUSTED_DEVICE = "DEV-MOBILE-01"
NEW_DEVICE = "DEV-MOBILE-99"

def execute_transfer(from_acc: str, to_acc: str, amount: float, device: str):
    payload = {
        "from_account": from_acc,
        "to_account": to_acc,
        "amount": amount,
        "device_id": device
    }
    try:
        res = requests.post(API_URL, json=payload, timeout=3)
        if res.status_code == 200:
            data = res.json()
            badge = "[APPROVED]" if data["status"] == "APPROVED" else "[SUSPICIOUS]"
            print(f"{badge} {from_acc} -> {to_acc} | {amount:,.2f} THB | Status: {data['status']} | Risk: {data['risk_score']*100:.0f}%")
        else:
            print(f"[REJECTED] {res.status_code}: {res.text}")
    except Exception as err:
        print(f"[ERROR] Connection failure: {err}")

def start_simulation():
    print("[INIT] Starting Transaction Generator...")
    while True:
        event = random.choices(["NORMAL", "ANOMALY"], weights=[85, 15], k=1)[0]

        if event == "NORMAL":
            from_acc = random.choice(ACCOUNTS)
            to_acc = "ACC-002" if from_acc == "ACC-001" else "ACC-001"
            amount = round(random.uniform(100, 1200), 2)
            execute_transfer(from_acc, to_acc, amount, TRUSTED_DEVICE)
        else:
            print("\n[INFO] Emulating elevated risk transaction...")
            execute_transfer("ACC-001", WATCHLIST_ACCOUNT, round(random.uniform(9200, 12000), 2), NEW_DEVICE)

        time.sleep(random.randint(6, 12))

if __name__ == "__main__":
    start_simulation()
