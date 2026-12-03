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

