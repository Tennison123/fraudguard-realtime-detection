import time
import random
import argparse
import requests

API_URL = "http://127.0.0.1:8000/transfer"

# Anomaly types for evaluation (Tasks 2.3)
ANOMALY_TYPES = ["STRUCTURING", "UNUSUAL_DEVICE", "HIGH_RATIO", "WATCHLIST"]

def dispatch_transaction(from_acc: str, to_acc: str, amount: float, device: str, is_anomaly: int):
    payload = {
        "from_account": from_acc,
        "to_account": to_acc,
        "amount": amount,
        "device_id": device
    }
    try:
        response = requests.post(API_URL, json=payload, timeout=3)
        if response.status_code == 200:
            res_data = response.json()
            label = "ANOMALY" if is_anomaly else "NORMAL"
            print(f"[{label}] {from_acc} -> {to_acc} | {amount:,.2f} THB | Status: {res_data['status']} | Risk: {res_data['risk_score']*100:.1f}%")
        else:
            print(f"[REJECTED] {response.status_code}: {response.text}")
    except Exception as exc:
        print(f"[CONNECTION_ERROR] {exc}")

def start_generator(rate_per_sec: float = 1.0):
    delay = 1.0 / max(rate_per_sec, 0.1)
    print(f"[INFO] Streaming transactions at rate: {rate_per_sec} tx/s (Interval: {delay:.2f}s)")

    while True:
        # 85% baseline traffic, 15% statistical anomalies
        is_anomaly = 1 if random.random() < 0.15 else 0

        sender_idx = random.randint(1, 100)
        receiver_idx = random.randint(1, 100)
        while receiver_idx == sender_idx:
            receiver_idx = random.randint(1, 100)

        from_acc = f"ACC-{sender_idx:04d}"
        to_acc = f"ACC-{receiver_idx:04d}"

        if not is_anomaly:
            amount = round(random.uniform(50.0, 2500.0), 2)
            device = "DEV-MOBILE-01"
        else:
            scenario = random.choice(ANOMALY_TYPES)
            if scenario == "STRUCTURING":
                amount = round(random.uniform(9100.0, 9950.0), 2)
                device = "DEV-UNKNOWN-99"
            elif scenario == "HIGH_RATIO":
                amount = round(random.uniform(20000.0, 45000.0), 2)
                device = "DEV-MOBILE-01"
            else:
                to_acc = "ACC-999"
                amount = round(random.uniform(500.0, 5000.0), 2)
                device = "DEV-NEW-88"

        dispatch_transaction(from_acc, to_acc, amount, device, is_anomaly)
        time.sleep(delay)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Transaction Stream Generator")
    parser.add_argument("--rate", type=float, default=1.0, help="Transactions per second (default: 1.0)")
    args = parser.parse_args()

    start_generator(args.rate)
