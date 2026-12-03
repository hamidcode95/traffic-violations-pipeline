# قرارداد داده (Data Contract) - نسخه ۱

این سند مشخص می‌کند فایل ورودی چه شکلی باید داشته باشد، هر ستون چطور اعتبارسنجی/پاک‌سازی می‌شود و در دیتابیس به چه نوعی می‌رسد. منبع حقیقت در کد: `EXPECTED_COLUMNS` و `REQUIRED_NOT_NULL` در `src/data_validation.py` و `sql/schema.sql`.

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

