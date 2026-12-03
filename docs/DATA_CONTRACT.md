# قرارداد داده (Data Contract) - نسخه ۱

این سند مشخص می‌کند فایل ورودی چه شکلی باید داشته باشد، هر ستون چطور اعتبارسنجی/پاک‌سازی می‌شود و در دیتابیس به چه نوعی می‌رسد. منبع حقیقت در کد: `EXPECTED_COLUMNS` و `REQUIRED_NOT_NULL` در `src/data_validation.py` و `sql/schema.sql`.

## ستون‌ها

| ستون | نوع در فایل | الزامی | اعتبارسنجی | پاک‌سازی | نوع در PostgreSQL |
|---|---|---|---|---|---|
| `violation_id` | متن | بله | خالی نباشد، یکتا باشد | Trim | `VARCHAR(20) PRIMARY KEY` |
| `violation_date` | `YYYY-MM-DD HH:MM:SS` | بله | قابل‌تبدیل به تاریخ (ISO-8601 هم پذیرفته می‌شود) | `datetime` بدون Time Zone | `TIMESTAMP NOT NULL` |
| `city` | متن | بله | خالی نباشد | Trim، یکسان‌سازی حروف؛ Placeholder ← «نامشخص» | `VARCHAR(50) NOT NULL` |
| `district` | متن | خیر | — | خالی/Placeholder ← «نامشخص» | `VARCHAR(50) NOT NULL` |
| `vehicle_type` | متن | خیر | — | خالی/Placeholder ← «نامشخص» | `VARCHAR(50) NOT NULL` |
| `violation_type` | متن | بله | خالی نباشد | Trim | `VARCHAR(100) NOT NULL` |
| `fine_amount` | عدد | بله | عددی، متناهی، `>= 0` | `float64`، گرد به ۲ رقم | `NUMERIC(14,2) NOT NULL CHECK (>= 0)` |
| `is_repeat_offender` | `True/False` (یا `1/0`, `yes/no`) | خیر | اگر پر است باید بولین باشد | `boolean`؛ خالی = `NULL` | `BOOLEAN` (NULL = نامشخص) |
| `latitude` | عدد | خیر | بین ‑۹۰ و ۹۰ | `float64` | `DOUBLE PRECISION CHECK` |
| `longitude` | عدد | خیر | بین ‑۱۸۰ و ۱۸۰ | `float64` | `DOUBLE PRECISION CHECK` |

قید اضافه در دیتابیس: `latitude` و `longitude` یا هر دو `NULL` یا هر دو مقدار دارند.
ستون‌های Lineage که خود پایپ‌لاین اضافه می‌کند: `source_file`، `ingested_at`.

## سیاست مقادیر گمشده (برای هر ستون متفاوت، با دلیل)

| دسته | ستون‌ها | تصمیم | چرا |
|---|---|---|---|
| هویت و اندازه‌گیری | `violation_id`، `violation_date`، `fine_amount`، `violation_type`، `city` | رد رکورد | مقدار جعل‌شده تحلیل را خراب می‌کند؛ بدون این‌ها رکورد بی‌معناست |
| توصیفی | `district`، `vehicle_type` | برچسب «نامشخص» | رکورد در شمارش کل حفظ می‌شود و نامشخص‌ها قابل‌مشاهده می‌مانند |
| وضعیت | `is_repeat_offender` | `NULL` | «نمی‌دانیم» با «خیر» فرق دارد؛ تبدیل به False تحلیل متخلفان تکراری را سوگیر می‌کند |
| مکانی | `latitude`، `longitude` | `NULL` اگر هر دو خالی؛ رد اگر فقط یکی خالی | موقعیت اختیاری است ولی نصفه‌کاره بی‌ارزش و گمراه‌کننده است |

## کاتالوگ دلیل‌های رد (`reject_reasons`)

| دلیل | معنی |
|---|---|
| `null_violation_id` / `null_violation_date` / `null_city` / `null_violation_type` / `null_fine_amount` | مقدار ستون اجباری خالی است |
| `invalid_date` | تاریخ پر است ولی قابل‌خواندن نیست |
| `invalid_fine_amount` | جریمه عدد نیست (یا بی‌نهایت است) |
| `negative_fine_amount` | جریمه منفی است |
| `invalid_latitude` / `invalid_longitude` | غیرعددی یا خارج از محدوده |
| `incomplete_coordinates` | فقط یکی از دو مختصات پر است |
| `invalid_is_repeat_offender` | مقدار پر است ولی بولین نیست |
| `duplicate_violation_id` | دومین (و بعدی) رکورد معتبر با همان شناسه |

یک رکورد می‌تواند چند دلیل هم‌زمان داشته باشد.

## مشاهدات روی فایل واقعی (`traffic_violations.csv`، ۱۲۰۰ ردیف)

رکوردهای ردشده (۸ مورد، شماره‌ی سطر = خط فایل CSV با احتساب Header):

| `violation_id` | سطر | دلیل |
|---|---|---|
| TV000092 | 93 | `null_fine_amount` |
| TV000212 | 213 | `incomplete_coordinates` (عرض خالی) |
| TV000306 | 307 | `null_violation_type` |
| TV000400 | 402 | `duplicate_violation_id` (دو رکورد کاملاً متفاوت با یک شناسه؛ اولی نگه داشته شد) |
| TV000502 | 503 | `negative_fine_amount` (‑250000) |
| TV000603 | 604 | `invalid_date` (مقدار «تاریخ نامعتبر») |
| TV000704 | 705 | `invalid_latitude` (۹۵) |
| TV000805 | 806 | `invalid_longitude` (۲۱۰) |

نگه‌داشته‌شده با برچسب «نامشخص»/`NULL`: TV000013 (منطقه خالی)، TV000058 (نوع وسیله خالی)، TV000144 (سابقه‌ی تکرار خالی)، TV000906 (شهر «شهر نامشخص»)، TV001007 (نوع وسیله «نوع نامشخص»).

## داده‌ی واقعی در برابر داده‌ی ساختگی

- `data/raw/traffic_violations.csv` فقط داده‌ی واقعیِ ارائه‌شده است و دست‌کاری نمی‌شود.
- داده‌ی ساختگی فقط در تست‌ها (حافظه یا پوشه‌ی موقت `tmp_path`) ساخته می‌شود و هرگز در `data/raw` قرار نمی‌گیرد.
- خروجی‌های تولیدشده در `data/processed/` هستند و در Git ثبت نمی‌شوند.

## نسخه‌بندی و اثر تغییر Schema

نسخه‌ی فعلی: **v1** (۱۰ ستون). هر تغییر در قرارداد باید با افزایش نسخه، به‌روزرسانی همین سند، `EXPECTED_COLUMNS`، `schema.sql` و تست‌ها همراه باشد.

### اگر یک ستون جدید به CSV اضافه شود (مثلاً `weather`)

| مرحله‌ی Pipeline | اثر |
|---|---|
| خواندن | ستون ناشناخته **نادیده گرفته می‌شود** و هشدار در لاگ می‌آید؛ اجرا خراب نمی‌شود |
| اعتبارسنجی / پاک‌سازی | ستون وارد خروجی نمی‌شود (چون در `EXPECTED_COLUMNS` نیست) |
| دیتابیس | هیچ تغییری نمی‌کند |

برای **استفاده** از ستون جدید:
1. این سند را به‌روز کنید (نوع، اجباری بودن، سیاست مقدار گمشده) و نسخه را `v2` کنید.
2. نام را به `EXPECTED_COLUMNS` (و در صورت لزوم `REQUIRED_NOT_NULL`) اضافه کنید و قانون اعتبارسنجی/پاک‌سازی بنویسید.
3. Migration: `ALTER TABLE traffic_violations ADD COLUMN IF NOT EXISTS weather VARCHAR(30);` در `schema.sql` (برای رکوردهای قبلی `NULL` می‌ماند؛ ستون جدید را `NOT NULL` نکنید مگر Default بدهید).
4. تست‌های Unit و Integration را اضافه کنید و با همان فایل قدیمی هم اجرا کنید (سازگاری عقب‌رو).

### اگر ستونی حذف یا تغییر نام داده شود

`SchemaError` ← پیام «missing required column(s)» با Exit code 2 و **بدون لمس دیتابیس**؛ یعنی تغییر ناسازگار بی‌صدا داده‌ی خراب نمی‌سازد.

### اگر نوع یا فرمت ستون عوض شود (مثلاً تاریخ شمسی)

مقادیر ناخوانا با دلیل `invalid_date` ردّ می‌شوند و شمارش `rows_rejected` ناگهان بالا می‌رود؛ هشدار اولیه برای تیم.
