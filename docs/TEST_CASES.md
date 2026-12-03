# کاتالوگ موارد تست (Test Cases)

هر ردیف یک سناریوی قابل‌سنجش است: **Given** (ورودی/وضعیت) ← **When** (عمل) ← **Then** (نتیجه‌ی مورد انتظار). ستون آخر نام تست خودکاری است که همان سناریو را ثابت می‌کند (`کلاس::تابع` در `tests/test_pipeline.py`). این جدول «ماتریس ردیابی» هم هست: هر ردیف باید یک تست داشته باشد و هر تست باید یک ردیف.

## الف) اعتبارسنجی (`data_validation`)

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-V01 | داده‌ی سالم | سه رکورد کاملاً معتبر | `validate` | هیچ رکوردی رد نمی‌شود | `TestValidation::test_clean_data_has_no_rejects` |
| TC-V02 | Null در ستون اجباری | `fine_amount` خالی / `violation_type` فقط فاصله | `validate` | رد با `null_fine_amount` / `null_violation_type` | `TestValidation::test_null_required_field_is_rejected` |
| TC-V03 | تاریخ نامعتبر | «تاریخ نامعتبر» و `2025-13-45 99:99:99` | `validate` | هر دو رد با `invalid_date` | `TestValidation::test_invalid_date_is_rejected` |
| TC-V04 | فرمت‌های ISO | `2025-03-10` و `2025-03-10T08:30:00` | `validate` | پذیرفته می‌شوند | `TestValidation::test_iso_date_variants_are_accepted` |
| TC-V05 | جریمه‌ی منفی | `-250000` | `validate` | رد با `negative_fine_amount` | `TestValidation::test_negative_fine_is_rejected` |
| TC-V06 | جریمه‌ی غیرعددی | `abc` | `validate` | رد با `invalid_fine_amount` | `TestValidation::test_non_numeric_fine_is_rejected` |
| TC-V07 | جریمه‌ی صفر | `0` | `validate` | مجاز است | `TestValidation::test_zero_fine_is_allowed` |
| TC-V08 | مختصات نامعتبر | عرض 95 / ‑90.5 / «north»، طول 210 / ‑181، فقط یکی خالی | `validate` | رد با `invalid_latitude` / `invalid_longitude` / `incomplete_coordinates` | `TestValidation::test_bad_coordinates_are_rejected` |
| TC-V09 | مرز مختصات | عرض 90 و ‑90، طول ‑180 و 180 | `validate` | معتبر | `TestValidation::test_boundary_coordinates_are_valid` |
| TC-V10 | مختصات اختیاری | هر دو خالی | `validate` | معتبر | `TestValidation::test_missing_coordinates_pair_is_valid` |
| TC-V11 | بولین نامعتبر | `maybe` و مقدار خالی | `validate` | `maybe` رد با `invalid_is_repeat_offender`؛ خالی مجاز | `TestValidation::test_invalid_boolean_is_rejected` |
| TC-V12 | شناسه‌ی تکراری | یک شناسه در دو سطر | `validate` | اولی نگه داشته؛ دومی رد با `duplicate_violation_id` و شماره‌ی سطر درست | `TestValidation::test_duplicate_id_keeps_first_and_rejects_rest` |
| TC-V13 | تکراریِ یک سطر نامعتبر | سطر اول نامعتبر، سطر دوم معتبر با همان شناسه | `validate` | سطر معتبر نگه داشته می‌شود | `TestValidation::test_duplicate_of_an_invalid_row_keeps_the_valid_one` |
| TC-V14 | چند دلیل هم‌زمان | جریمه‌ی منفی + تاریخ بد | `validate` | هر دو دلیل ثبت می‌شود | `TestValidation::test_row_with_several_problems_lists_all_reasons` |
| TC-V15 | هیچ رکوردی گم نمی‌شود | ترکیب سالم و خراب | `validate` | معتبر + ردشده = کل ورودی | `TestValidation::test_nothing_is_lost` |
| TC-V16 | DataFrame خالی | فقط ستون‌ها | `validate` | بدون خطا، ۰ و ۰ | `TestValidation::test_empty_dataframe_is_handled` |
| TC-V17 | ستون مفقود | ستون `fine_amount` حذف شده | `validate` | `SchemaError` با نام ستون | `TestValidation::test_missing_column_raises_schema_error` |
| TC-V18 | پروفایل | دو سطر، یک Null، یک شناسه‌ی تکراری | `profile_dataframe` | تعداد ردیف، Null و تکراری درست | `TestValidation::test_profile_reports_counts` |
| TC-V19 | فایل ردشده | یک رکورد منفی | `write_rejected_csv` | فایل شامل دلیل و شماره‌ی سطر | `TestValidation::test_rejected_csv_contains_reasons` |

## ب) خواندن فایل

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-R01 | فایل ناموجود | مسیر اشتباه | `read_raw_csv` | `DataValidationError` («not found») | `TestReadingFiles::test_missing_file` |
| TC-R02 | فایل خالی | فایل ۰ بایتی | `read_raw_csv` | `DataValidationError` («empty») | `TestReadingFiles::test_empty_file` |
| TC-R03 | فقط Header | فایل بدون داده | `read_raw_csv` | ۰ ردیف، بدون خطا | `TestReadingFiles::test_header_only_file_gives_zero_rows` |
| TC-R04 | ستون مفقود در فایل | فایل بدون `city` | `read_raw_csv` | `SchemaError` | `TestReadingFiles::test_missing_column_in_file` |
| TC-R05 | ستون اضافه | ستون ناشناخته | `clean` | نادیده گرفته می‌شود | `TestReadingFiles::test_extra_column_is_ignored_by_clean` |

## ج) پاک‌سازی

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-C01 | نوع داده‌ها | رکوردهای معتبر | `clean` | `datetime`، `float64`، `boolean` | `TestCleaning::test_types_after_cleaning` |
| TC-C02 | «نامشخص» | Placeholderهای شهر/وسیله و Null منطقه | `clean` | برچسب «نامشخص» | `TestCleaning::test_placeholders_and_nulls_become_unknown_label` |
| TC-C03 | سابقه‌ی تکرار خالی | `is_repeat_offender` خالی | `clean` | `NULL` می‌ماند، نه False | `TestCleaning::test_unknown_repeat_offender_stays_null_not_false` |
| TC-C04 | نرمال‌سازی متن | «  منطقه   ۹ » و «علي» | `normalize_text` | «منطقه 9» و «علی» | `TestCleaning::test_text_is_normalised` |
| TC-C05 | ترتیب خروجی | ورودی برعکس | `clean` | مرتب بر اساس شناسه | `TestCleaning::test_output_is_sorted_by_id` |
| TC-C06 | قطعی بودن | ورودی یکسان دو بار | `clean` | خروجی دقیقاً یکسان | `TestCleaning::test_cleaning_is_deterministic` |
| TC-C07 | جداسازی مختصات | معتبر، خارج بازه، نیمه‌پر، هر دو خالی | `split_invalid_coordinates` | دو سطر می‌مانند، دو سطر جدا می‌شوند | `TestCleaning::test_split_invalid_coordinates` |

## د) شاخص‌ها (Pandas / NumPy)

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-A01 | شمارش کل | ۴ رکورد | `total_violations` | 4 | `TestAnalysis::test_total` |
| TC-A02 | آمار جریمه با NumPy | ۱، ۲، ۳، ۴ میلیون | `fine_summary` | میانگین و میانه 2.5M، کمینه 1M، بیشینه 4M | `TestAnalysis::test_fine_summary_numpy` |
| TC-A03 | جریمه‌ی داده‌ی خالی | بدون رکورد | `fine_summary` | `NaN`، بدون خطا | `TestAnalysis::test_fine_summary_of_empty_frame` |
| TC-A04 | تساوی‌شکنی | دو نوع با تعداد برابر | `counts_by` | ترتیب الفبایی | `TestAnalysis::test_counts_by_type_tie_is_alphabetical` |
| TC-A05 | کلید منطقه | «منطقه 1» در دو شهر | `counts_by_district` | سه گروه جدا | `TestAnalysis::test_district_key_includes_city` |
| TC-A06 | روند ماهانه | دو ماه | `monthly_counts` | ماه‌ها مرتب با شمارش درست | `TestAnalysis::test_monthly_counts` |
| TC-A07 | سهم وسیله | چند نوع | `vehicle_share` | جمع سهم‌ها 100 | `TestAnalysis::test_vehicle_share_sums_to_100` |
| TC-A08 | Boolean Masking | آستانه 2.5M | `high_fine_mask` | دو رکورد (3M و 4M) | `TestAnalysis::test_boolean_masking_threshold` |
| TC-A09 | ۱۰٪ بالا | ۴ رکورد | `top_percent_fines` | آستانه = چندک پیوسته‌ی 0.9، یک رکورد | `TestAnalysis::test_top_percent_uses_continuous_quantile` |
| TC-A10 | متخلف تکراری | تکراری/غیرتکراری/نامشخص | `repeat_offender_comparison` | سه گروه، میانگین درست | `TestAnalysis::test_repeat_offender_groups` |
| TC-A11 | پرتکرارترین تخلف منطقه | دو نوع در یک منطقه | `top_violation_per_district` | نوع A با ۲ مورد | `TestAnalysis::test_top_violation_per_district` |
| TC-A12 | Queryهای پیشرفته | فایل SQL | `load_queries` | حداقل یک CTE و دو Window Function | `TestAnalysis::test_queries_file_has_cte_and_two_window_functions` |

## هـ) تنظیمات

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-K01 | رمز الزامی | بدون `DB_PASSWORD` | `Settings.from_env` | `ConfigError` | `TestConfig::test_missing_password_is_a_clear_error` |
| TC-K02 | رمز در حالت بدون DB | `require_db=False` | `Settings.from_env` | بدون خطا | `TestConfig::test_password_not_required_when_db_is_skipped` |
| TC-K03 | محیط ناشناخته | `APP_ENV=qa` | `Settings.from_env` | `ConfigError` | `TestConfig::test_unknown_environment_is_rejected` |
| TC-K04 | سه محیط معتبر | develop / stage / production | `Settings.from_env` | پذیرفته می‌شوند | `TestConfig::test_all_environments_are_accepted` |
| TC-K05 | عدد نامعتبر | `DB_PORT=abc` | `Settings.from_env` | `ConfigError` | `TestConfig::test_invalid_number_is_rejected` |
| TC-K06 | رمز در لاگ نمی‌آید | رمز مشخص | `repr` و `describe_database` | رمز در خروجی نیست | `TestConfig::test_password_is_never_in_repr_or_description` |
| TC-K07 | نام Schema ناامن | `public"; DROP TABLE x;--` | `Settings.from_env` | `ConfigError` | `TestConfig::test_unsafe_schema_name_is_rejected` |

## و) Retry و قطع دیتابیس (بدون نیاز به دیتابیس)

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-F01 | خطای موقت، بعد موفق | دو بار «connection refused» سپس موفق | `retry_call` | بار سوم موفق، دقیقاً ۳ تلاش | `TestRetryAndFailures::test_transient_error_is_retried_then_succeeds` |
| TC-F02 | قطع دائمی | همیشه «connection refused» | `retry_call` | بعد از ۳ تلاش `DatabaseConnectionError` | `TestRetryAndFailures::test_gives_up_after_limited_attempts` |
| TC-F03 | رمز اشتباه | «password authentication failed» | `retry_call` | فقط ۱ تلاش (Retry بی‌فایده است) | `TestRetryAndFailures::test_wrong_password_is_not_retried` |
| TC-F04 | Back-off نمایی | تأخیر پایه ۱ ثانیه، ۴ تلاش | `retry_call` | انتظارها 1، 2، 4 ثانیه | `TestRetryAndFailures::test_backoff_doubles` |
| TC-F05 | تشخیص خطای موقت | پیام «starting up» و «does not exist» | `is_transient` | اولی True، دومی False | `TestRetryAndFailures::test_transient_detection` |
| TC-F06 | دیتابیس واقعاً در دسترس نیست | پورت 1، رمز مشخص | `wait_for_database` | پیام شامل Host:Port و `DB_HOST`، **بدون رمز** | `TestRetryAndFailures::test_unreachable_database_gives_friendly_error_without_password` |
| TC-F07 | راهنمای نام سرویس | خطای اتصال | `friendly_message` | شامل راهنمای «service name 'db'» | `TestRetryAndFailures::test_friendly_message_mentions_service_name_hint` |

## ز) خط فرمان و کد خروج

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-L01 | اجرای موفق بدون DB | فایل با یک رکورد معتبر و یک نامعتبر | `main --skip-db` | کد 0 و ۴ خروجی ساخته می‌شود | `TestCommandLine::test_success_with_skip_db` |
| TC-L02 | فایل ناموجود | مسیر اشتباه | `main` | کد 2 | `TestCommandLine::test_missing_file_exit_code` |
| TC-L03 | فایل خالی | ۰ بایت | `main` | کد 2 | `TestCommandLine::test_empty_file_exit_code` |
| TC-L04 | ستون مفقود | فایل بدون `district` | `main` | کد 2 | `TestCommandLine::test_missing_column_exit_code` |
| TC-L05 | فقط Header | فایل بدون داده | `main` | کد 0 (خطا نیست) | `TestCommandLine::test_header_only_file_is_not_an_error` |
| TC-L06 | رمز تنظیم نشده | حذف `DB_PASSWORD` | `main` | کد 2 | `TestCommandLine::test_missing_password_exit_code` |
| TC-L07 | قطعی بودن گزارش | ورودی یکسان دو بار | `main` | گزارش JSON دقیقاً یکسان | `TestCommandLine::test_same_input_gives_same_report` |

## ح) Integration (نیازمند PostgreSQL؛ هر تست Schema موقت دارد)

| ID | سناریو | Given | When | Then | تست خودکار |
|---|---|---|---|---|---|
| TC-I01 | فایل تا دیتابیس | ۷ ردیف: ۳ معتبر، ۴ نامعتبر | اجرای کامل | خوانده 7، معتبر 3، ردشده 4، وارد‌شده 3 | `TestIntegration::test_file_to_database_end_to_end` |
| TC-I02 | اجرای مجدد | همان فایل دو بار | اجرای دوم | وارد‌شده 0، قبلاً موجود 3، جمع ردیف‌ها ثابت، دو ردیف Audit | `TestIntegration::test_rerun_does_not_create_duplicates` |
| TC-I03 | فایل دوم با همپوشانی | دو شناسه‌ی قبلی + دو شناسه‌ی جدید | اجرای فایل دوم | 2 جدید، 2 قبلاً موجود | `TestIntegration::test_new_rows_in_a_second_file_are_added_once` |
| TC-I04 | دلیل‌ها در دیتابیس | رکوردهای ردشده | Query روی `rejected_records` | چهار دلیل مورد انتظار | `TestIntegration::test_reject_reasons_are_stored_and_queryable` |
| TC-I05 | محافظت دیتابیس | درج شناسه‌ی تکراری / جریمه‌ی منفی | INSERT مستقیم | هر دو با Constraint رد می‌شوند | `TestIntegration::test_database_constraints_protect_the_table` |
| TC-I06 | SQL = Pandas | داده‌ی بارگذاری‌شده | `compare_sql_with_pandas` | همه‌ی مقایسه‌ها یکسان | `TestIntegration::test_sql_results_match_pandas` |
| TC-I07 | Schema تکراری | اجرای دوباره‌ی `schema.sql` | `apply_schema` ×2 | بدون خطا | `TestIntegration::test_apply_schema_twice_is_safe` |
| TC-I08 | Rollback | یک رکورد که Constraint را می‌شکند | `load_to_database` | هیچ جدولی تغییر نمی‌کند (Atomic) | `TestIntegration::test_failed_load_rolls_back_everything` |

## ردیابی (هر تست ← یک ردیف)

بعد از نوشتن تست‌ها، با این دستور مطمئن شوید هر تستِ فایل در این جدول آمده است (خروجی خالی = همه‌چیز پوشش داده شده):

```bash
python3 - <<'PY'
import re
tests = open("tests/test_pipeline.py", encoding="utf-8").read()
doc = open("docs/TEST_CASES.md", encoding="utf-8").read()
cls = None
for line in tests.splitlines():
    m = re.match(r"class (Test\w+)", line)
    if m: cls = m.group(1)
    m = re.match(r"\s+def (test_\w+)", line)
    if m and f"{cls}::{m.group(1)}" not in doc:
        print("missing in catalog:", f"{cls}::{m.group(1)}")
PY
```
