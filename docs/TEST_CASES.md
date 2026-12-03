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

