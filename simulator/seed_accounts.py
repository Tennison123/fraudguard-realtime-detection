import random
from faker import Faker
from app.database import SessionLocal, engine
from app import models

# มั่นใจว่าตารางทั้งหมดถูกสร้างขึ้นใน SQLite ก่อนรันสคริปต์
models.Base.metadata.create_all(bind=engine)

fake = Faker()

def seed_sample_accounts(total: int = 100):
    db = SessionLocal()
    try:
        created_count = 0
        
        # 1. จำลองข้อมูลบัญชีทั่วไป ACC-0001 ถึง ACC-0100
        for i in range(1, total + 1):
            acc_id = f"ACC-{i:04d}"
            
            # ตรวจสอบเพื่อป้องกันการสร้างบัญชีซ้ำ
            exists = db.query(models.Account).filter(models.Account.account_id == acc_id).first()
            if exists:
                continue

            account = models.Account(
                account_id=acc_id,
                name=fake.name(),
                balance=round(random.uniform(5000.0, 100000.0), 2),
                devices=f"DEV-MOBILE-{random.randint(10, 99)}"
            )
            db.add(account)
            created_count += 1

        # 2. จำลองสร้างบัญชีเฝ้าระวังส่วนกลาง (ACC-999) สำหรับทดสอบระบบการไหลของข้อมูลผิดปกติ
        watchlist_exists = db.query(models.Account).filter(models.Account.account_id == "ACC-999").first()
        if not watchlist_exists:
            watchlist_acc = models.Account(
                account_id="ACC-999",
                name="Watchlist Account (Mule)",
                balance=1000.0,
                devices="DEV-WATCHLIST"
            )
            db.add(watchlist_acc)
            print("[INIT] Registered central watchlist account (ACC-999).")

        db.commit()
        print(f"[INIT] Successfully seeded {created_count} standard accounts into SQLite.")
        
    except Exception as e:
        db.rollback()
        print(f"[ERROR] Database seeding failed: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed_sample_accounts(100)

