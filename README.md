# Traffic Violations Pipeline

پایپ‌لاین End-to-End برای **دریافت، اعتبارسنجی، پاک‌سازی، ذخیره‌سازی و تحلیل** داده‌های تخلفات رانندگی:

```
CSV خام ──► اعتبارسنجی ──► پاک‌سازی ──► PostgreSQL ──► SQL / Pandas ──► گزارش
              │                                  ▲
              └── رکوردهای ردشده + دلیل ─────────┘ (فایل CSV و جدول rejected_records)
```

هدف فقط چند Query نیست؛ هدف یک جریان داده **قابل‌اعتماد** است که در برابر داده نامعتبر، اجرای مجدد و قطع دیتابیس رفتار مشخص و قابل‌توضیح دارد.

## پیش‌نیازها

| ابزار | برای | نسخه |
|---|---|---|
| Linux (یا VM اوبونتو) | اجرای برنامه | هر توزیع جدید |
| Docker + Docker Compose v2 | اجرای اصلی (`docker compose`) | Docker 24+ |
| Python 3.10+ و `pip` | فقط برای حالت `local` (بدون Docker) | 3.10+ |
| Git | مدیریت کد | هر نسخه |

## اجرای سریع (سه دستور)

```bash
./run_pipeline.sh develop init     # ساخت env/develop.env با رمز تصادفی دیتابیس
./run_pipeline.sh develop up       # build + بالا آوردن دیتابیس + اجرای پایپ‌لاین
./run_pipeline.sh develop queries  # اجرای Queryهای تحلیلی روی دیتابیس
```

خروجی‌ها در `data/processed/` و لاگ‌ها در `logs/` ساخته می‌شوند. برای تست: `./run_pipeline.sh develop test`.
راهنمای کامل دستورات: [USAGE.md](USAGE.md).

## سوییچ بین محیط‌ها (develop / stage / production)

تغییر محیط = تغییر **کلمه‌ی اول** دستور. هر محیط فایل تنظیمات، پروژه‌ی Compose، شبکه، کانتینرها و Volume دیتابیس **جدا** دارد، پس هر سه می‌توانند هم‌زمان روی یک ماشین کار کنند.

| | develop | stage | production |
|---|---|---|---|
| دستور | `./run_pipeline.sh develop up` | `./run_pipeline.sh stage up` | `./run_pipeline.sh production up` |
| فایل تنظیمات | `env/develop.env` | `env/stage.env` | `env/production.env` |
| نام پروژه Compose | `tvp-develop` | `tvp-stage` | `tvp-production` |
| پورت دیتابیس روی هاست | 5433 | 5434 | 5435 |
| سطح لاگ | DEBUG | INFO | WARNING |
| Restart دیتابیس | no | on-failure | unless-stopped |
| تلاش مجدد اتصال | 3 بار | 5 بار | 8 بار |
| تأیید دستی | — | — | بله (باید `production` تایپ شود) |

فایل‌های `env/*.env` **هرگز** در Git ثبت نمی‌شوند؛ فقط الگوهای `env/*.env.example` (بدون رمز) در مخزن هستند.

## ساختار پوشه‌ها

```
traffic-violations-pipeline/
├── run_pipeline.sh          # ورودی واحد برای همه‌ی محیط‌ها
├── docker-compose.yml       # سرویس‌های db، pipeline و tests
├── Dockerfile
├── .env.example             # مرجع همه‌ی متغیرها
├── env/                     # الگوی تنظیمات هر محیط (*.env.example)
├── data/raw/                # ورودی: traffic_violations.csv
├── data/processed/          # خروجی‌ها (در Git نیست)
├── src/
│   ├── config.py            # تنظیمات از Environment Variable + Logging
│   ├── data_validation.py   # خواندن، پروفایل، قوانین اعتبارسنجی
│   ├── data_cleaning.py     # سیاست مقادیر گمشده + تبدیل نوع
│   ├── database_loader.py   # بارگذاری Idempotent + Retry + خطای قابل‌فهم
│   ├── analysis.py          # شاخص‌های Pandas/NumPy + مقایسه با SQL
│   └── pipeline.py          # هماهنگ‌کننده‌ی مراحل (python -m src.pipeline)
├── sql/schema.sql           # Schema و Constraintها
├── sql/analysis_queries.sql # پاسخ سؤال‌های ۱ تا ۱۱ (CTE + Window Function)
├── tests/                   # Unit، Boundary، Integration
└── docs/                    # قرارداد داده، برنامه‌ی تیم (Scrum)
```

هر ماژول یک مسئولیت دارد؛ تغییر در منبع داده (فقط `data_validation`)، منطق پاک‌سازی (فقط `data_cleaning`) یا مقصد ذخیره‌سازی (فقط `database_loader` + `schema.sql`) روی بقیه اثر جانبی ندارد.

## خروجی‌های هر اجرا (`data/processed/`)

| فایل | محتوا |
|---|---|
| `traffic_violations_clean.csv` | رکوردهای معتبر و تمیز |
| `rejected_records.csv` | رکوردهای ردشده + شماره‌ی سطر + **دلیل رد** |
| `analysis_report.md` / `.json` | شاخص‌های اصلی (تعداد، میانگین، روند ماهانه، …) |
| `run_summary.json` | تعداد خوانده‌شده، معتبر، نامعتبر، وارد‌شده، قبلاً موجود |

## تنظیمات (Environment Variable)

همه‌ی مقادیر از محیط خوانده می‌شوند؛ فهرست کامل با توضیح در [`.env.example`](.env.example). مهم‌ترین‌ها:

| متغیر | پیش‌فرض | توضیح |
|---|---|---|
| `APP_ENV` | `develop` | `develop` / `stage` / `production` |
| `DB_HOST` | `localhost` | داخل Compose همیشه `db` (نام سرویس) است |
| `DB_NAME` `DB_USER` | — | نام دیتابیس و کاربر |
| `DB_PASSWORD` | **الزامی** | فقط در `env/<env>.env`؛ هرگز در کد یا Git |
| `INPUT_CSV` | `data/raw/traffic_violations.csv` | مسیر ورودی (قابل تنظیم) |
| `OUTPUT_DIR` / `LOG_DIR` | `data/processed` / `logs` | مسیر خروجی و لاگ |
| `FINE_THRESHOLD` | `2000000` | آستانه‌ی «جریمه بالا» در Boolean Masking |
| `DB_RETRY_ATTEMPTS` / `DB_RETRY_DELAY_SEC` | `5` / `2` | Retry محدود با Back-off نمایی |

مسیر ورودی و خروجی را می‌توان از خط فرمان هم داد: `python -m src.pipeline --input FILE --output-dir DIR [--skip-db]`.

## فرضیات داده و پاک‌سازی

جزئیات کامل در [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md). خلاصه:

1. فایل واقعی همان `traffic_violations.csv` ارائه‌شده است (۱۲۰۰ ردیف، ۱۰ ستون مطابق قرارداد). داده‌ی ساختگی فقط داخل تست‌ها و به‌صورت موقت ساخته می‌شود، هرگز در `data/raw`.
2. ستون‌های **اجباری**: `violation_id`، `violation_date`، `city`، `violation_type`، `fine_amount`. مقدار خالی یعنی رد رکورد؛ هیچ مقداری جعل نمی‌شود.
3. `district` و `vehicle_type` خالی یا Placeholder (مثل «نوع نامشخص») ← برچسب واحد **«نامشخص»** (رکورد حفظ می‌شود و گروه «نامشخص» دیده می‌شود).
4. `is_repeat_offender` خالی ← `NULL` (نامشخص ≠ False).
5. مختصات: محدوده‌ی معتبر عرض ‑۹۰ تا ۹۰ و طول ‑۱۸۰ تا ۱۸۰. مختصات خارج از محدوده یا **نیمه‌پر** (فقط یکی از دو مقدار) ← رد رکورد با دلیل.
6. شناسه‌ی تکراری ← **اولین رکورد معتبر** نگه داشته می‌شود، بقیه با دلیل `duplicate_violation_id` رد می‌شوند.
7. نام منطقه (مثل «منطقه 9») بین شهرها تکراری است؛ همه‌ی تحلیل‌های «منطقه» روی ترکیب **(شهر، منطقه)** انجام می‌شود.
8. تاریخ‌ها بدون Time Zone هستند (مطابق فایل ورودی).

## رفتار سیستم در برابر هر خطا

| وضعیت | رفتار مورد انتظار | Exit code |
|---|---|---|
| فایل ورودی وجود ندارد / خالی (۰ بایت) / UTF-8 معتبر نیست | پیام واضح در لاگ؛ دیتابیس لمس نمی‌شود | 2 |
| ستون مورد نیاز در فایل نیست | `SchemaError` با فهرست ستون‌های گمشده | 2 |
| ستون اضافه در فایل هست | نادیده گرفته می‌شود + هشدار در لاگ | 0 |
| فایل فقط Header دارد | هشدار «داده‌ای نیست»، چیزی بارگذاری نمی‌شود | 0 |
| مقدار Null در ستون اجباری | رکورد رد می‌شود (`null_<column>`) و ادامه می‌دهد | 0 |
| تاریخ نامعتبر | رد با `invalid_date` | 0 |
| جریمه‌ی منفی / غیرعددی | رد با `negative_fine_amount` / `invalid_fine_amount` | 0 |
| مختصات خارج از محدوده یا نیمه‌پر | رد با `invalid_latitude` / `invalid_longitude` / `incomplete_coordinates` | 0 |
| شناسه‌ی تکراری | اولین معتبر نگه داشته می‌شود؛ بقیه `duplicate_violation_id` | 0 |
| `DB_PASSWORD` تنظیم نشده | پیام تنظیمات؛ بدون اجرا | 2 |
| دیتابیس هنوز بالا نیامده / قطع شده | حداکثر `DB_RETRY_ATTEMPTS` تلاش با فاصله‌ی ۲، ۴، ۸، … ثانیه، سپس پیام خطای قابل‌فهم (Host، Port، راهنما؛ بدون رمز) | 3 |
| رمز یا نام کاربری اشتباه | **بدون Retry** (بی‌فایده است) و پیام راهنما | 3 |
| خطا وسط بارگذاری | Transaction کامل Rollback می‌شود؛ هیچ داده‌ی نیمه‌کاره‌ای نمی‌ماند | 3 |
| اجرای دوباره‌ی همان فایل | هیچ رکورد تکراری ساخته نمی‌شود (`rows_inserted = 0`) | 0 |
| پوشه‌ی لاگ قابل‌نوشتن نیست | فقط روی Console لاگ می‌شود + هشدار | 0 |
| خطای پیش‌بینی‌نشده | Traceback کامل در لاگ | 1 |

## قابلیت اطمینان

- **Idempotent**: کلید اصلی `violation_id` + `INSERT … ON CONFLICT DO NOTHING`. جدول `pipeline_runs` برای هر اجرا تعداد خوانده/معتبر/ردشده/وارد‌شده/قبلاً‌موجود را ثبت می‌کند.
- **Atomic**: رکوردهای معتبر، ردشده و ردیف Audit در **یک Transaction** نوشته می‌شوند.
- **Retry کنترل‌شده**: فقط برای خطاهای موقت (Connection refused، دیتابیس در حال بالا آمدن، …).
- **ردیابی**: هر رکورد ردشده با دلیلش هم در CSV و هم در جدول `rejected_records` (به‌همراه مقدار خام) می‌ماند.

## شبکه و Docker

- سرویس‌ها فقط با **نام سرویس** (`DB_HOST=db`) با هم حرف می‌زنند؛ `localhost` داخل کانتینر به خود کانتینر اشاره می‌کند.
- پورت دیتابیس فقط روی `127.0.0.1` هاست منتشر می‌شود (برای `psql` / DBeaver)، نه روی شبکه.
- کانتینر با کاربر غیر root و با uid/gid خودِ شما اجرا می‌شود تا فایل‌های خروجی مال شما باشند.
- دسترسی‌ها: `data/processed` و `logs` ← `750`، فایل `env/*.env` ← `600` (اعمال: `./run_pipeline.sh <env> perms`).

## تست و کنترل کیفیت

```bash
./run_pipeline.sh develop test      # داخل Docker، با دیتابیس واقعی
```

۸۰ تست: قوانین اعتبارسنجی، پاک‌سازی، شاخص‌ها، تنظیمات، Retry، کدهای خروج، و Integration (فایل ← دیتابیس، اجرای مجدد، Rollback، تطابق SQL با Pandas). جزئیات: [tests/README.md](tests/README.md).

## محدودیت‌ها

- فایل به‌صورت کامل در حافظه پردازش می‌شود (برای ۱۲۰۰ ردیف مناسب است؛ برای میلیون‌ها ردیف باید Chunk شود).
- `DO NOTHING` یعنی اگر مقدار یک `violation_id` موجود در فایل جدید اصلاح شده باشد، رکورد قبلی به‌روز نمی‌شود (برای به‌روزرسانی باید Upsert پیاده شود).
- فقط PostgreSQL پشتیبانی می‌شود؛ زمان‌بندی خودکار (Cron/Airflow)، TLS و Secret Manager در محدوده‌ی این پروژه نیست.
- نتایج و محدودیت‌های کیفیت داده: [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md).

## کار تیمی

برنامه‌ی Scrum، تقسیم وظایف و روش کار با Git: [docs/TEAM_PLAN.md](docs/TEAM_PLAN.md).
