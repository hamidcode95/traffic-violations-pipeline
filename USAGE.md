# راهنمای استفاده (USAGE)

همه‌ی دستورها از ریشه‌ی پروژه اجرا می‌شوند. قالب کلی:

```bash
./run_pipeline.sh <develop|stage|production> <command>
```

## ۱) نصب پیش‌نیازها روی اوبونتو

```bash
sudo apt update
sudo apt install -y git
# Docker Engine + Compose plugin: مراحل رسمی https://docs.docker.com/engine/install/ubuntu/
sudo usermod -aG docker "$USER"      # بعد از این یک بار Log out / Log in کنید
docker run --rm hello-world           # تست نصب
```

## ۲) اولین اجرا

```bash
git clone <repo-url> traffic-violations-pipeline
cd traffic-violations-pipeline

./run_pipeline.sh develop init        # env/develop.env با رمز تصادفی
./run_pipeline.sh develop up          # build + دیتابیس + اجرای پایپ‌لاین
```

آخرین خط‌های لاگ باید شبیه این باشد:

```
Load finished: 1192 inserted, 0 already present (skipped), 8 rejected rows stored
Pipeline finished | read=1200 valid=1192 rejected=8 inserted=1192 already_present=0
```

## ۳) دیدن نتایج

```bash
cat data/processed/analysis_report.md        # گزارش شاخص‌ها
cat data/processed/rejected_records.csv      # رکوردهای ردشده + دلیل
cat data/processed/run_summary.json          # شمارش‌ها
./run_pipeline.sh develop queries            # پاسخ سؤال‌های ۱ تا ۱۱ با SQL
./run_pipeline.sh develop psql               # شل تعاملی psql
```

## ۴) اثبات Idempotent بودن

```bash
./run_pipeline.sh develop run
```

این بار باید ببینید: `inserted=0 already_present=1192`. در دیتابیس هم:

```sql
SELECT COUNT(*) FROM traffic_violations;   -- همچنان 1192
SELECT run_id, rows_inserted, rows_already_present FROM pipeline_runs;
```

## ۵) سوییچ بین محیط‌ها

```bash
./run_pipeline.sh stage init && ./run_pipeline.sh stage up
./run_pipeline.sh production init && ./run_pipeline.sh production up   # تأیید دستی لازم است
```

هر محیط دیتابیس، شبکه و Volume مستقل دارد (پورت‌های ۵۴۳۳ / ۵۴۳۴ / ۵۴۳۵). برای تغییر یک تنظیم (مثلاً `LOG_LEVEL` یا `FINE_THRESHOLD`) فقط فایل `env/<env>.env` را ویرایش کنید.

## ۶) تست‌ها

```bash
./run_pipeline.sh develop test
```

## ۷) اجرا بدون Docker (حالت local)

دیتابیس باید از قبل بالا باشد (`./run_pipeline.sh develop up`).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./run_pipeline.sh develop local                       # یا:
python -m src.pipeline --input data/raw/traffic_violations.csv --skip-db   # بدون دیتابیس
```

## ۸) خاموش کردن و پاک‌سازی

```bash
./run_pipeline.sh develop down        # توقف؛ داده‌ی دیتابیس می‌ماند
./run_pipeline.sh develop destroy     # توقف + حذف Volume دیتابیس (تأیید لازم است)
```

## عیب‌یابی

| علامت | علت | راه‌حل |
|---|---|---|
| `permission denied ... docker.sock` | کاربر عضو گروه docker نیست | `sudo usermod -aG docker $USER` و ورود دوباره |
| `Cannot connect to the Docker daemon ... desktop/docker.sock` | Context روی Docker Desktop مانده | `docker context use default` |
| `DB_PASSWORD is not set` | فایل `env/<env>.env` ساخته نشده | `./run_pipeline.sh <env> init` |
| `port is already allocated` | پورت `DB_HOST_PORT` اشغال است | عدد را در `env/<env>.env` عوض کنید |
| `password authentication failed` بعد از تغییر رمز | Volume دیتابیس رمز **اولین اجرا** را نگه می‌دارد | رمز را برگردانید یا `destroy` + `up` |
| `Could not connect to PostgreSQL ... Connection refused` | دیتابیس هنوز بالا نیامده / خاموش است | `./run_pipeline.sh <env> ps`؛ داخل Compose `DB_HOST` باید `db` باشد |
| `KVM is not enabled` (Docker Desktop روی VM) | مجازی‌سازی تو در تو فعال نیست | در VMware گزینه‌ی Virtualize Intel VT-x/EPT را روشن کنید؛ یا از Docker Engine استفاده کنید |
| فایل‌های خروجی مال root است | کانتینر با uid دیگری اجرا شده | از `run_pipeline.sh` استفاده کنید (uid شما را پاس می‌دهد) |
