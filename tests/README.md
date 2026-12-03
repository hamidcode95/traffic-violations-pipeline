# Tests

اجرا (توصیه‌شده، داخل Docker و با دیتابیس واقعی):

```bash
./run_pipeline.sh develop test
```

یا روی ماشین خودتان (Integrationها بدون `DB_PASSWORD` خودکار Skip می‌شوند):

```bash
pip install -r requirements.txt
python -m pytest -v                       # فقط Unit/Boundary
DB_HOST=127.0.0.1 DB_PORT=5433 DB_NAME=... DB_USER=... DB_PASSWORD=... python -m pytest -v   # + Integration
```

## پوشش

| کلاس تست | چه چیزی را می‌سنجد |
|---|---|
| `TestValidation` | هر قانون اعتبارسنجی، دلیل رد، مرزها (مختصات ±90/±180)، شناسه‌ی تکراری، «هیچ رکوردی گم نمی‌شود» |
| `TestReadingFiles` | فایل ناموجود، فایل خالی، فقط Header، ستون مفقود، ستون اضافه |
| `TestCleaning` | سیاست مقادیر گمشده، نوع داده‌ها، نرمال‌سازی متن فارسی، قطعی بودن |
| `TestAnalysis` | شاخص‌های Pandas/NumPy، Boolean Masking، چندک، تساوی‌شکنی |
| `TestConfig` | رمز الزامی، محیط نامعتبر، نبودن رمز در `repr` |
| `TestRetryAndFailures` | Retry و Back-off، توقف بعد از تعداد مجاز، عدم Retry برای رمز اشتباه، قطع دیتابیس |
| `TestCommandLine` | کدهای خروج، قطعی بودن گزارش با ورودی یکسان |
| `TestIntegration` (marker `integration`) | فایل ← دیتابیس، اجرای مجدد بدون تکرار، Rollback، Constraintها، تطابق SQL با Pandas |

Integrationها هر کدام یک Schema موقت می‌سازند و پایان کار حذفش می‌کنند؛ داده‌ی واقعی دیتابیس لمس نمی‌شود.
