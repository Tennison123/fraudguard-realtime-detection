import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health_check():
    """ทดสอบ Task 1.1: GET /health"""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "online"

def test_create_and_get_account():
    """ทดสอบ Task 1.3: POST /accounts และ GET /accounts/{id}"""
    account_payload = {
        "account_id": "ACC-TEST-01",
        "name": "Test User",
        "balance": 10000.0,
        "devices": "DEV-TEST-01"
    }
    # สร้างบัญชี
    res_create = client.post("/accounts", json=account_payload)
    assert res_create.status_code in [201, 400]  # 400 หากมีอยู่แล้วจากการรันซ้ำ

    # ดึงดูข้อมูลบัญชี
    res_get = client.get("/accounts/ACC-TEST-01")
    assert res_get.status_code == 200
    data = res_get.json()
    assert data["account_id"] == "ACC-TEST-01"
    assert data["name"] == "Test User"

def test_transfer_insufficient_funds():
    """ทดสอบ Task 1.4: โอนเงินเกินยอดที่มี ต้องปฏิเสธ"""
    # สร้างบัญชีปลายทาง
    client.post("/accounts", json={
        "account_id": "ACC-TEST-02",
        "name": "Receiver",
        "balance": 100.0,
        "devices": "DEV-TEST-02"
    })

    transfer_payload = {
        "from_account": "ACC-TEST-01",
        "to_account": "ACC-TEST-02",
        "amount": 9999999.0,  # ยอดเกินเงินในบัญชี
        "device_id": "DEV-TEST-01"
    }
    response = client.post("/transfer", json=transfer_payload)
    assert response.status_code == 400
    assert "Insufficient funds" in response.json()["detail"]

def test_get_transactions():
    """ทดสอบ Task 1.5: GET /transactions"""
    response = client.get("/transactions")
    assert response.status_code == 200
    assert isinstance(response.json(), list)
