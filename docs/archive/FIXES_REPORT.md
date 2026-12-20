# گزارش رفع اشکال و مهاجرت به PostgreSQL — پروژه «آریو»

**تاریخ اجرا:** ۲۰ دسامبر ۲۰۲۶ (۲۹ آذر ۱۴۰۵) · **نسخه‌ی گزارش:** 1.0
**مکمل:** `BENCHMARK_REPORT.md` (گزارش بنچمارک اولیه؛ شماره‌ی یافته‌ها `P0-1` تا `P2-8` از همان گزارش است)
**یادداشت انتشار:** مسیرهای محلی ویندوز در قطعه‌کدهای بازتولید صرفاً نمونه‌اند؛ روی هر سروری با `python` و PostgreSQL خودتان قابل اجرا هستند. هارنس بنچمارک و خروجی‌های خام آن (`benchmark/`) فقط محلی بوده‌اند و در مخزن قرار ندارند؛ مسیرهای `benchmark/` در این گزارش تاریخی هستند.
**محدوده:** مهاجرت پایگاه‌داده به PostgreSQL + رفع همه‌ی یافته‌های P0/P1/P2 که در کد قابل رفع بودند — **بدون هیچ فراخوانی هوش مصنوعی و با صفر توکن مصرفی.**

---

## ۰. خلاصه‌ی اجرایی

| کار | وضعیت | نتیجه‌ی کلیدی |
|---|---|---|
| راه‌اندازی PostgreSQL 17.7 و انتقال داده‌ها | ✅ انجام شد | دیتابیس `ario_exam` (۲۱ کاربر، ۲۱ آزمون، ۲۱ تلاش، ۱۵۳ پاسخ، ۹۰ سؤال، ۹۱ اعلان)؛ `db.sqlite3` دست‌نخورده |
| P0 (۴ مورد) | ✅ ۴ از ۴ | باگ ۵۰۰ production رفع شد؛ صفحه‌ی مدیریت آزمون ۵٫۵۵s → ۰٫۶۰s؛ PostgreSQL جای SQLite |
| P1 (۹ مورد) | ✅ ۸ از ۹ (P1-3 فقط مستند شد) | صفحه‌ی اصلی موبایل Lighthouse ۵۶ → ۸۴؛ axe ۷۲ تخلف → ۰؛ کنتراست ۲۴ → ۰؛ اهداف لمسی <۲۴px ۲۷۴ → ۰ |
| P2 (۸ مورد) | ✅ ۶ از ۸ (P2-1 و P2-2 باقی ماند) | کوئری صفحه‌ی اصلی ۱۱ → ۴؛ `sort=popular` ۱۸۴۲ms → ۱۶ms؛ LCP دسکتاپ کارنامه ۱۴۸۴ms → ۴۴۴ms |
| تست‌ها روی PostgreSQL | ✅ سبز | **۳۹۰ تست** (۱۵۸s با `--parallel 1 --noinput`)، یک skip مورد انتظار |
| گیت بازبینی کد `scripts/code_review.py` | ✅ PASS | ۰ خطا، ۰ اخطار (۳۹۰ تست در ۱۲۰s) |
| `manage.py check --deploy` + `verify_prod_static.py` | ✅ | تنها اخطار مورد انتظار `security.W008` (ریدایرکت SSL در تنظیمات محلی خاموش است)؛ همه‌ی صفحات با `ManifestStaticFilesStorage` کد ۲۰۰ و ۱۲۲ ارجاع استاتیک هش‌دار |

**مهم‌ترین اعداد قبل/بعد (جزئیات در بخش ۵):**

- Lighthouse موبایل صفحه‌ی اصلی: **۵۶ → ۸۴** (FCP 3.7s→2.4s، LCP 4.7s→2.9s، TBT 750→350ms، SI 3.8s→2.5s)
- بازبینی مرورگری (۱۱۶ اجرا): تخلف axe **۷۲ → ۰**؛ خطای کنتراست **۲۴ → ۰** از ۸٬۹۲۷ بررسی؛ اهداف لمسی <۲۴px **۲۷۴ → ۰**؛ میانگین LCP **۸۱۴ → ۴۴۵ms**؛ میانگین انتقال **۱۷۸٫۳ → ۱۴۴٫۹KB**؛ صفر سرریز افقی/خطای کنسول (بدون تغییر)
- اوج آزمون ۲۰۰۰ دانشجو (۹۰ ثانیه): autosave **p50 9.44s → 29.5ms، p95 23.4s → 2.65s**؛ خطای ۵۰۰ **۱۴ → ۰**؛ take_exam p95 **22.6s → 14.6s**
- ۲۰۰۰ کاربر پایدار (۹۰ ثانیه، mix): **RPS 114.6 → 128.7**، p95 **12.57s → 10.39s**، p99 **13.76s → 11.41s** (در پنجره‌ی پایدار بدون خطا)
- مدیریت آزمون ۲۰۰۰ نفره (۸ معلم هم‌زمان): **p50 19.6s → 1.40s، p95 33.7s → 2.04s**، RAM سرور **۲٫۶۴GB → ۰٫۸۰GB**
- ارسال دسته‌ای ۳۰۰ نفره: **p95 6.58s → 3.19s**، خطا **۱ → ۰**

---

## ۱. مهاجرت به PostgreSQL

### ۱.۱. وضعیت نصب و پیکربندی

| مورد | مقدار |
|---|---|
| نسخه | PostgreSQL 17.7 (x86_64-windows، 64-bit) |
| باینری‌ها | `D:\PostgreSQL\pgsql\bin` (`postgres.exe`، `psql.exe`، `pg_ctl.exe`، `pg_dump.exe`، `pg_isready.exe`) |
| پوشه‌ی داده | `D:\PostgreSQL\data` (لاگ: `D:\PostgreSQL\data\postgres.log`) |
| پورت / شنود | `5432` روی `127.0.0.1` |
| `max_connections` / `shared_buffers` | `200` / `256MB` |
| کدگذاری | `UTF8` |
| کاربر برنامه / دیتابیس | `ario` / `ario_exam` (حجم ~۱۰MB) |
| دیتابیس بنچمارک (جدا) | `ario_bench` (~۲۸MB؛ ۲۰۰۰ دانشجو + آزمون ۲۰۰۰ نفره + ۴۰٬۰۰۰ پاسخ) |
| کاربر superuser | `postgres` |

رمز کاربر `ario` در فایل `.env` پروژه و رمز `postgres` در یادداشت پروژه (`.workbuddy-ai/memory/2026-12-20.md`) ثبت شده است.

### ۱.۲. روشن و خاموش کردن سرور

```bat
D:\PostgreSQL\start-postgres.cmd     :: معادل pg_ctl -D D:\PostgreSQL\data -l D:\PostgreSQL\data\postgres.log start
D:\PostgreSQL\stop-postgres.cmd      :: معادل pg_ctl -D D:\PostgreSQL\data stop
D:\PostgreSQL\pgsql\bin\pg_isready.exe -h 127.0.0.1 -p 5432
```

یک میان‌بر در پوشه‌ی Startup ویندوز (`Ario-PostgreSQL.cmd`) هم گذاشته شده تا بعد از هر ری‌استارت، سرور خودکار بالا بیاید. **اگر سرور خاموش باشد**، سایت با خطای اتصال پایگاه‌داده بالا نمی‌آید؛ اول `start-postgres.cmd` را اجرا کنید.

### ۱.۳. تغییرات پروژه

- **`.env`** (git-ignored): `ARIO_DB_BACKEND=postgres`، `ARIO_DB_NAME=ario_exam`، `ARIO_DB_USER=ario`، `ARIO_DB_PASSWORD=…`، `ARIO_DB_HOST=127.0.0.1`، `ARIO_DB_PORT=5432`.
- **`requirements.txt`**: افزودن `psycopg[binary]==3.3.10` و `whitenoise==6.12.0` (به‌همراه نسخه‌های ثابت Django 5.2.20، jdatetime 5.2.0، Pillow 13.0.0).
- **`config/settings/base.py`**: سوییچ `ARIO_DB_BACKEND` از قبل وجود داشت؛ روی PostgreSQL `CONN_MAX_AGE=30` و `CONN_HEALTH_CHECKS=True` فعال است تا اتصال‌ها بین درخواست‌ها بازاستفاده شوند (تجربه نشان داد `CONN_MAX_AGE=0` در ۲۰۰۰ کاربر فاجعه‌بار است: ۴۷٫۸ RPS و p95 ۷۷s در برابر ۱۴۸ RPS و p95 ۱۰٫۹s).
- **`config/settings/prod.py`**: میان‌افزار `whitenoise.middleware.WhiteNoiseMiddleware` (جایگاه سوم `MIDDLEWARE`) + `WHITENOISE_MAX_AGE=86400`؛ فایل‌های هش‌دار با `max-age=315360000, immutable` و بقیه با `max-age=86400` سرو می‌شوند.
- **`config/settings/dev.py` / `benchmark/bench_settings.py`**: بدون تغییر ماهوی؛ بنچمارک حالا `BENCH_DB_BACKEND=postgres` را پشتیبانی می‌کند (بخش ۱.۵).
- **`README.md` و `.env.example`**: بخش «پایگاه‌داده‌ی PostgreSQL» (روشن/خاموش کردن، پشتیبان‌گیری، بازگشت به SQLite)، به‌روزرسانی وابستگی‌ها، تعداد تست‌ها (۳۹۰) و توضیح WhiteNoise.

### ۱.۴. انتقال داده و اعتبارسنجی

داده‌ها با `migrate` روی دیتابیس خالی PostgreSQL ساخته و سپس از SQLite منتقل شدند. شمارش رکوردها بعد از انتقال:

| جدول | تعداد | جدول | تعداد |
|---|---:|---|---:|
| `Accounts_Module_user` | ۲۱ | `Questions_Module_question` | ۹۰ |
| `Exams_Module_exam` | ۲۱ | `Attempts_Module_attempt` | ۲۱ |
| `Attempts_Module_answer` | ۱۵۳ | `Notifications_Module_notification` | ۹۱ |

- **پشتیبان‌ها:** `db.sqlite3` اصلی دست‌نخورده است؛ خروجی JSON داده‌های SQLite در `backups/sqlite_data_before_postgres_20261220.json`.
- **اسموک تست واقعی روی PostgreSQL** (`runserver` روی پورت ۸۰۰۰): `/` ۲۰۰ (۱۲۳ms)، `/exams/` ۲۰۰، `/login/` ۲۰۰، `/register/` ۲۰۰، `/dashboard/` ۳۰۲، `/teacher/` ۳۰۲، `/healthz/` ۲۰۰، `/readyz/` ۲۰۰.
- **تست‌ها:** `python manage.py test --parallel 1 --noinput` → **Ran 390 tests … OK (skipped=1)** روی PostgreSQL.
- **بازگشت به SQLite در صورت نیاز:** `ARIO_DB_BACKEND=sqlite` در `.env` (کد برای هر دو backend یکسان است و تست‌های رگرسیون هر دو مسیر را پوشش می‌دهند).

### ۱.۵. پشتیبانی PostgreSQL در هارنس بنچمارک

- `benchmark/scripts/prepare_bench_db.py`: با `BENCH_DB_BACKEND=postgres` دیتابیس `ario_bench` را می‌سازد و manifest را در `benchmark/data/seed_manifest_pg.json` می‌نویسد (`BENCH_SKIP_COPY=1` و `BENCH_MANIFEST_OUT` هم اضافه شد).
- `benchmark/scripts/start_stack.py`: استک ۶×Waitress×۸thread + پروکسی L4 را روی PostgreSQL بالا می‌آورد و تنظیمات SQLite (WAL) را در این حالت خاموش می‌کند؛ `BENCH_DB_CONN_MAX_AGE` پیش‌فرض ۳۰ است.
- `benchmark/scripts/loadtest.py`: `BENCH_MANIFEST` مسیر manifest را عوض می‌کند (برای اجرای همان سناریوها روی داده‌ی PostgreSQL).
- `benchmark/scripts/verify_prod_static.py` (جدید): `collectstatic` با `ManifestStaticFilesStorage` و بررسی ۲۰۰ بودن صفحات کلیدی و هش‌دار بودن ارجاع‌های استاتیک.

---

## ۲. رفع یافته‌های P0 (مسدودکننده‌ی آنلاین‌شدن)

| # | مسئله | اقدام | قبل → بعد | فایل‌ها |
|---|---|---|---|---|
| **P0-1** | همه‌ی صفحات در production با ۵۰۰ به‌دلیل `{% static '' %}` با `ManifestStaticFilesStorage` | جایگزینی با `{% get_static_prefix %}` در `templates/base.html`؛ افزودن میان‌افزار WhiteNoise به `prod.py`؛ تست رگرسیون `TemplateStaticPrefixRegressionTests`؛ اسکریپت `verify_prod_static.py` | `ValueError: Missing staticfiles manifest entry for ''` → همه‌ی صفحات ۲۰۰ با manifest (۱۲۲ ارجاع هش‌دار) | `templates/base.html`، `config/settings/prod.py`، `Core_Module/tests_regressions.py`، `benchmark/scripts/verify_prod_static.py` |
| **P0-2** | SQLite تک‌نویسنده در برابر نوشتن هم‌زمان | مهاجرت کامل به PostgreSQL 17 لوکال (بخش ۱)؛ `CONN_MAX_AGE=30` + `CONN_HEALTH_CHECKS`؛ `select_for_update()` روی PostgreSQL | ۲۰۰۰ کاربر پایدار: RPS ۱۱۴٫۶ → ۱۲۸٫۷، p95 ۱۲٫۵۷s → ۱۰٫۳۹s؛ اوج آزمون: autosave p95 ۲۳٫۴s → ۲٫۶۵s، خطای ۵۰۰ ۱۴ → ۰ | `.env`، `requirements.txt`، `Attempts_Module/services.py` |
| **P0-3** | سرور تک‌پروسه/توسعه برای ۲۰۰۰ کاربر | بنچمارک روی استک شش‌پروسه‌ای Waitress×۸thread پشت پروکسی (پورت ۸۰۲۲) روی PostgreSQL؛ برای استقرار واقعی: gunicorn/uvicorn چند worker پشت nginx (بخش ۶) | S1 (runserver) ۴۱–۷۵٪ خطا و S2 (تک‌Waitress) کرش در ۵۱۲ اتصال → استک چندپروسه‌ای پایدار؛ در ۲۰۰۰ کاربر پایدار پنجره‌ی steady بدون خطا | — (زیرساخت/استقرار) |
| **P0-4** | صفحه‌ی مدیریت آزمون ۲۰۰۰ نفره: ۵٫۵–۶٫۵s CPU در هر بازدید | استخراج `answer_aggregates(exam)` به `Exams_Module/views_teacher/manage_stats.py`: به‌جای ساخت ۴۰٬۰۰۰ شیء `Answer`، فقط ۵ ستون سبک با `values_list` استریم می‌شود و شمارنده‌های هر تلاش/سؤال در یک پاس ساخته می‌شوند؛ استخراج `ai_review_context` در `ai_grading.py` (کاهش اندازه‌ی `exam_manage.py` به ۶۸۶ خط)؛ تست `ExamManageStreamingStatsTests` | صفحه‌ی مدیریت (پروفایل SQLite): **۵۵۴۹ms → ۶۰۱ms** (SQL ۲۰۰ → ۴۲ms)؛ هات‌اسپات ۸ معلم هم‌زمان روی آزمون ۲۰۰۰ نفره (PostgreSQL): **p50 19.6s → 1.40s، p95 33.7s → 2.04s**، RAM سرور **۲٫۶۴GB → ۰٫۸۰GB**، CPU سرور ۴۸۷٪ → ۳۲۱٪ | `Exams_Module/views_teacher/manage_stats.py` (جدید)، `Exams_Module/views_teacher/exam_manage.py`، `Exams_Module/views_teacher/ai_grading.py` |

---

## ۳. رفع یافته‌های P1

| # | مسئله | اقدام | قبل → بعد |
|---|---|---|---|
| **P1-1** | `?sort=popular` کاتالوگ ۱٫۸s SQL | جایگزینی شمارش تکراری با `Subquery`/`OuterRef` در `Exams_Module/selectors.py` (`catalog_exams`) | `catalog_sort_popular`: **۱۸۴۲ms → ۱۶ms** (SQL ۱۸۰۲ → ۲ms)؛ `catalog_search`: **۱۱۴۸ms → ۱۳ms**؛ تست `CatalogPopularSortTests` |
| **P1-2** | نوشتن در `GET /take/` (قفل سراسری) | روی PostgreSQL: فقط `select_for_update()` روی ردیف دانشجو برای جلوگیری از دو تلاش هم‌زمان؛ حذف `UPDATE exam`؛ روی SQLite رفتار قبلی حفظ شد (`updated_at=F("updated_at")`)؛ تست `TakeExamReadPathTests` (۰ نوشتن در ادامه‌ی آزمون روی PG) | take_exam در اوج ۲۰۰۰ نفره: p95 **۲۲٫۶s → ۱۴٫۶s**؛ خطاهای ۵۰۰ take در S1 (۵۹ مورد) از بین رفت |
| **P1-3** | هزینه‌ی PBKDF2 ورود (۰٫۷۴s هر ورود) | **تغییر داده نشد** (تصمیم امنیتی؛ کاهش تکرارهای هش نیازمند تأیید صریح است). فقط مستند و اندازه‌گیری شد | ۲۰۰ ورود هم‌زمان: p50 **۱۵٫۰s → ۱۰٫۸s**، p95 **۴۲٫۸s → ۳۶٫۷s**، p99 ۵۶٫۵s، ۰ خطا، CPU سرور ۶۳۰٪ (بهبود از PostgreSQL است، نه از الگوریتم هش) |
| **P1-4** | صفحه‌ی اصلی موبایل Lighthouse ۵۰–۵۶ | `content-visibility:auto` + `contain-intrinsic-size` برای ۷ بخش پایین‌تر از fold (`.home-defer`)؛ زیرمجموعه‌سازی فونت Estedad (۱۲۰٬۹۲۴ → ۸۸٬۰۰۰ بایت؛ ۱۳۱۰ گلیف، پوشش کامل فارسی؛ نسخه‌ی اصلی در `backups/fonts/estedad-var.full.woff2`)؛ `font-display: optional` برای Markazi؛ حذف کلاس `is-ready` و `requestAnimationFrame` غیرلازم از `motion.js`؛ `srcset` دو اندازه‌ای برای تصویر هیرو (`hero-scene-768.webp`)؛ `background-attachment: scroll` در موبایل؛ حذف `.hero__glow` زیر ۶۸۰px | Lighthouse موبایل: **۵۶ → ۸۴** (FCP ۳٫۷s → ۲٫۴s، LCP ۴٫۷s → ۲٫۹s، TBT ۷۵۰ → ۳۵۰ms، SI ۳٫۸s → ۲٫۵s، CLS ۰)؛ حجم انتقال موبایل ۲۸۸KB → ۲۱۸KB؛ LCP دسکتاپ ۸۶۰ → ۴۶۴ms |
| **P1-5** | هم‌پوشانی تایمر و دکمه‌ی پالت در نوار آزمون موبایل | چیدمان جمع‌وجور نوار در ≤۶۴۰px و ≤۴۲۰px (کوچک‌تر شدن تایمر، `flex:1` برای دکمه‌ی شروع، پنهان‌شدن برند زیر ۴۲۰px) در `runner.css`؛ تست `CssRegressionGuardTests` | صفر هم‌پوشانی/سرریز در ۱۱۶ اجرا؛ صفر هدف لمسی <۲۴px |
| **P1-6** | `aria-pressed` روی `<a>` در کاتالوگ (۹ مورد critical) | تبدیل به `aria-current="true"` در `templates/pages/exams.html` | axe: `aria-allowed-attr` ۹ → ۰ |
| **P1-7** | چک‌باکس‌های بدون label و skip-link خراب در آزمون‌ساز | `aria-label` روی ۶ سوییچ؛ هدف skip-link به `#builderCanvas` (فوکوس‌پذیر)؛ تبدیل `h3` به `h2` در کارت‌های کنار و عنوان ویرایشگر؛ `sr-only` برای برچسب دکمه‌ی حساب در `base_app.html` | axe: `label` ۶ → ۰، `skip-link` ۱ → ۰، `region` ۱ → ۰، `heading-order` ۱ → ۰ |
| **P1-8** | کنتراست متن‌های کم‌رنگ (۲۵ مورد serious) | توکن‌های جدید `--c-action-ink` / `--c-action-ink-hover` (روشن `#1F4BFF` / تاریک `#8FA6FF`)، `--success-ink`، `--amber-ink`، `--danger-ink`، `--accent-soft-ink`؛ حذف `opacity` از `.faint` (استفاده از `--c-muted`)؛ کارت قفل‌شده‌ی نشان با پس‌زمینه‌ی خنثی؛ `.activity-time` با `--c-muted`؛ اصلاح انتخابگر نویسنده‌ی نقل‌قول (که آواتار را هم رنگ می‌کرد)؛ رنگ لینک‌ها/دکمه‌های ghost/soft/panel-link با توکن‌های `-ink` | کنتراست: **۲۴ خطا از ۸٬۹۴۰ → ۰ خطا از ۸٬۹۲۷ بررسی**؛ axe `color-contrast` در همه‌ی صفحات ۰ |
| **P1-9** | اهداف لمسی <۲۴px (۲۷۴ مورد) و فونت‌های ۱۰–۱۲px | چک‌باکس‌ها ۲۴×۲۴، برچسب‌ها/لینک‌ها/`panel-link`/`crumb a`/`auth-foot a`/`history-title a` حداقل ۲۴px، دکمه‌ی تم ۴۴×۴۴ و انتقالش به `components.css` (تا در آزمون‌ساز هم که `shell.css` ندارد کار کند)؛ کف اندازه‌ی فونت ۱۲px (`0.75rem`) در همه‌ی CSSها به‌جز `print.css` | اهداف <۲۴px: **۲۷۴ → ۰**؛ <۴۴px: ۲۷۷۲ → ۲۷۴۵؛ «فونت ریز» (آستانه‌ی ۱۳px ابزار): ۴۳۰۷ → ۴۲۹۵ — همه‌ی موارد باقی‌مانده دقیقاً ۱۲px هستند (کف مجاز) |

---

## ۴. رفع یافته‌های P2

| # | مسئله | وضعیت | توضیح |
|---|---|---|---|
| **P2-1** | ۶۴–۷۹٪ CSS استفاده‌نشده | ⚠️ جزئی | قوانین مرده حذف/تفکیک نشدند (نیازمند بازساخت صفحه‌محور CSS است). اثر سرعتش با `content-visibility`، زیرمجموعه‌سازی فونت و حذف JS غیرلازم تا حد زیادی جبران شد؛ پوشش قوانین همچنان ۲۱–۳۶٪ است (گام بعدی پیشنهادی: شکستن `components.css`/`public.css` به بسته‌های صفحه‌محور یا purge با Coverage) |
| **P2-2** | CLS ۰٫۰۸۷ در جزئیات آزمون (تعویض فونت h1) | ⚠️ باقی‌مانده | Markazi به `font-display: optional` تغییر کرد، اما Estedad (فونت اصلی h1) هنوز `swap` است و CLS ۰٫۰۸۷ در Lighthouse موبایل جزئیات آزمون باقی است (Perf ۹۷). گزینه‌ی بعدی: `font-display: optional` یا فونت fallback با `size-adjust`/`ascent-override` نزدیک به Estedad |
| **P2-3** | LCP ۱٫۵s در جزئیات کارنامه (دسکتاپ) | ✅ | LCP دسکتاپ **۱۴۸۴ms → ۴۴۴ms**؛ long task ۷۷۲ms → ۵۵ms؛ حجم انتقال ۱۷۳KB → ۱۴۱KB؛ Lighthouse موبایل ۱۰۰ (LCP ۱٫۱s) |
| **P2-4** | کش استاتیک ۶۰ ثانیه‌ای در حالت غیر manifest | ✅ | پس از رفع P0-1: WhiteNoise برای فایل‌های هش‌دار `max-age=315360000, immutable` و برای بقیه `max-age=86400` می‌فرستد؛ تأیید با `verify_prod_static.py` |
| **P2-5** | ۱۱ کوئری صفحه‌ی اصلی | ✅ | **۱۱ → ۴ کوئری** (تجمیع شمارنده‌ها و کارت‌ها در `Core_Module/views.py::HomeView`)؛ تست `HomeViewPerformanceTests` (≤۶ کوئری)؛ زمان سرور ۱۷٫۸ → ۱۵٫۴ms |
| **P2-6** | ۱۷ کوئری صفحه‌ی آزمون (خواندن ۳باره‌ی پاسخ‌ها) | ✅ | **۱۷ → ۱۵ کوئری**؛ پاسخ‌ها یک‌بار در `Attempts_Module/views/runner.py` خوانده می‌شوند؛ تست `TakeExamReadPathTests` (فقط ۱ SELECT روی پاسخ‌ها) |
| **P2-7** | `aside` داخل `section` در صفحه‌ی اصلی | ✅ | تبدیل به `<div>`؛ axe `landmark-complementary-is-top-level` ۰ |
| **P2-8** | نبود `h1` در آزمون‌دهی و آزمون‌ساز | ✅ (موجود بود) | هر دو قالب `h1.sr-only` دارند؛ ابزار `h1Count=0` می‌دهد چون عناصر `sr-only` را نادیده می‌گیرد — نقص واقعی نیست و تغییری لازم نبود |

---

## ۵. نتایج پس از اصلاح

### ۵.۱. Lighthouse (شبیه‌سازی موبایل ۴× کندی CPU + Slow 4G)

| صفحه | قبل (Perf / A11y) | بعد (Perf / A11y) | FCP | LCP | TBT | CLS |
|---|---|---|---|---:|---:|---:|---:|
| صفحه‌ی اصلی (موبایل) | ۵۶ / ۱۰۰ | **۸۴ / ۱۰۰** | ۲٫۴s | ۲٫۹s | ۳۵۰ms | ۰ |
| صفحه‌ی اصلی (دسکتاپ) | — | **۱۰۰ / ۱۰۰** | ۰٫۲s | ۰٫۳s | ۰ | ۰ |
| کاتالوگ | — | **۹۹ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۱۵۰ms | ۰٫۰۰۱ |
| جزئیات آزمون | ۸۸ / ۱۰۰ | **۹۷ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۱۱۰ms | ۰٫۰۸۷ |
| ورود | ۹۸ / ۱۰۰ | **۱۰۰ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۰ | ۰ |
| داشبورد دانشجو | ۹۸ / ۹۶ | **۱۰۰ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۰ | ۰ |
| جزئیات کارنامه | ۱۰۰ / ۱۰۰ | **۱۰۰ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۶۰ms | ۰٫۰۰۸ |
| آزمون‌دهی (۲۰ سؤال) | ۹۸ / ۱۰۰ | **۹۹ / ۱۰۰** | ۱٫۱s | ۲٫۰s | ۹۰ms | ۰ |
| داشبورد معلم | ۸۵ / ۹۶ | **۱۰۰ / ۱۰۰** | ۱٫۲s | ۱٫۲s | ۳۰ms | ۰ |
| آزمون‌ساز | ۹۲ / ۸۸ | **۹۹ / ۱۰۰** | ۱٫۱s | ۱٫۱s | ۱۴۰ms | ۰ |

### ۵.۲. بازبینی مرورگری (۱۱۶ اجرا: ۱۸ صفحه × ۶ ویوپورت + ۸ تم تاریک)

| شاخص | قبل | بعد |
|---|---:|---:|
| اجراهای دارای تخلف axe | ۴۸ | **۰** |
| مجموع تخلفات axe | ۷۲ | **۰** |
| خطاهای کنتراست (از کل بررسی‌شده) | ۲۴ / ۸٬۹۴۰ | **۰ / ۸٬۹۲۷** |
| اهداف لمسی < ۲۴px | ۲۷۴ | **۰** |
| اهداف لمسی < ۴۴px | ۲٬۷۷۲ | ۲٬۷۴۵ |
| متن‌های زیر ۱۳px (آستانه‌ی ابزار) | ۴٬۳۰۷ | ۴٬۲۹۵ (همه ۱۲px، کف مجاز) |
| سرریز افقی | ۰ | ۰ |
| خطای کنسول / صفحه / درخواست ناموفق | ۰ / ۰ / ۰ | ۰ / ۰ / ۰ |
| میانگین زمان بارگذاری (load) | ۱٬۹۷۳ms | **۱٬۶۰۴ms** |
| میانگین LCP | ۸۱۴ms | **۴۴۵ms** |
| میانگین حجم انتقال | ۱۷۸٫۳KB | **۱۴۴٫۹KB** |

چند صفحه‌ی کلیدی (Chromium هدلس، بدون throttle):

| صفحه | TTFB قبل → بعد | LCP قبل → بعد | حجم قبل → بعد |
|---|---|---|---|
| داشبورد معلم → مدیریت آزمون (دسکتاپ) | ۶۰۵۷ → **۷۴۴ms** | ۶۴۲۰ → **۱۱۰۰ms** | ۱۹۲٫۶ → ۱۶۰٫۱KB |
| مدیریت آزمون (موبایل) | ۶۷۹۶ → **۶۳۶ms** | ۷۲۱۲ → **۹۲۰ms** | ۱۹۲٫۵ → ۱۶۰٫۰KB |
| جزئیات کارنامه (دسکتاپ) | ۱۱۶ → **۴۹ms** | ۱۴۸۴ → **۴۴۴ms** | ۱۷۳٫۴ → ۱۴۱٫۲KB |
| صفحه‌ی اصلی (موبایل) | ۳۸ → ۶۰ms | ۴۸۸ → ۵۰۰ms | ۲۸۸٫۴ → ۲۱۷٫۷KB |

> نکته‌ی ابزار: بخش‌های `content-visibility:auto` وقتی خارج از دید هستند، Chromium برای `getComputedStyle` مقدار پیش‌فرض مرورگر برمی‌گرداند؛ اسکریپت `browser_audit.py` اصلاح شد تا قبل از اندازه‌گیری، این بخش‌ها را رندر کند (همین باعث شد اعداد واقعی فونت/هدف لمسی/کنتراست بخش‌های پایین صفحه هم سنجیده شوند).

### ۵.۳. پروفایل سرور (Django test client، SQLite bench، میانه‌ی ۳ اجرای گرم)

| Endpoint | قبل | بعد | کوئری قبل → بعد |
|---|---|---|---:|
| `/` (صفحه‌ی اصلی) | ۱۷٫۸ms | ۱۵٫۴ms | ۱۱ → **۴** |
| `/exams/?sort=popular` | ۱٬۸۴۲ms | **۱۶٫۳ms** | ۲ → ۲ (SQL ۱۸۰۲ → ۲ms) |
| `/exams/?q=ریاضی&subject=math&sort=popular` | ۱٬۱۴۸ms | **۱۳٫۲ms** | ۲ → ۲ |
| `/exams/benchmark-exam-2000/take/` | ۲۰٫۳ms | ۱۷٫۵ms | ۱۷ → **۱۵** |
| `/teacher/exams/…/manage/` (آزمون دمو) | ۵٬۵۴۹ms | **۶۰۱ms** | ۱۴ → ۱۶ (SQL ۲۰۰ → ۴۲ms) |
| autosave دلتایی / submit | ۳٫۱ / ۳٫۶ms | ۲٫۸ / ۲٫۸ms | ۷ → ۷ |
| `/teacher/exams/…/results.csv` | ۳۴۲ms | ۲۹۵ms | ۴ → ۴ |

> `teacher_manage_2000` در پروفایل SQLite کد ۴۰۴ می‌دهد (آزمون بنچمارک متعلق به معلم دمو نیست) — هم قبل و هم بعد؛ سنجش این صفحه از طریق تست هات‌اسپات بار انجام می‌شود.

### ۵.۴. تست‌های بار روی PostgreSQL در برابر SQLite (استک ۶×Waitress×۸thread + پروکسی L4، همان لپ‌تاپ ۸ هسته‌ای مشترک با مولد بار)

| سناریو | SQLite (S3، قبل) | PostgreSQL (بعد) |
|---|---|---|
| **پایدار ۲۰۰۰ کاربر، ۹۰s** — کل اجرا | ۱۲٬۰۸۴ درخواست، ۱۳۴٫۳ RPS، ۹۵۱ خطا (۷٫۸۷٪، همه در ثانیه‌ی صفر)، p50 ۹٫۷۰s، p95 ۱۵٫۱۴s | ۱۳٬۳۲۵ درخواست، ۱۴۸٫۱ RPS، ۸۲۲ خطا (۶٫۱۷٪، همه در ثانیه‌ی صفر)، p50 ۸٫۴۴s، p95 ۱۰٫۸۷s |
| **پایدار ۲۰۰۰ کاربر** — پنجره‌ی steady (بدون ۲ ثانیه‌ی اول) | ۱۱۴٫۶ RPS، p50 ۱۰٫۲۷s، p95 ۱۲٫۵۷s، p99 ۱۳٫۷۶s | **۱۲۸٫۷ RPS، p50 ۸٫۵۰s، p95 ۱۰٫۳۹s، p99 ۱۱٫۴۱s، ۰٪ خطا** |
| **اوج آزمون ۲۰۰۰ دانشجو (۹۰s، autosave هر ۱۲s)** — کل | ۸٬۷۹۴ درخواست، ۹۷٫۷ RPS، ۱۶ خطای ۵۰۰ (۰٫۱۸٪)، p95 ۲۳٫۳s | ۱۳٬۸۸۶ درخواست، **۱۵۴٫۳ RPS**، ۱۸ خطای اتصال مولد (۰٫۱۳٪؛ صفر خطای ۵۰۰)، p95 ۱۰٫۳s |
| ↳ autosave | n=۶٬۷۸۰، p50 **۹٫۴۴s**، p95 **۲۳٫۴s**، ۱۴ خطای ۵۰۰ | n=۱۱٬۸۸۶، p50 **۲۹٫۵ms**، p95 **۲٫۶۵s**، p99 ۶٫۱۲s، **۰ خطا** |
| ↳ take_exam | n=۱٬۹۹۸، p50 ۹٫۳۷s، p95 ۲۲٫۵۸s، ۲ خطای ۵۰۰ | n=۱٬۹۸۲، p50 ۸٫۵۹s، p95 **۱۴٫۵۹s** |
| **ارسال دسته‌ای ۳۰۰ نفره** | ۲۹۹/۳۰۰ موفق (۱ خطا)، p50 ۲٫۳۵s، p95 ۶٫۵۸s | **۳۰۰/۳۰۰ موفق**، p50 ۱٫۶۳s، p95 **۳٫۱۹s** |
| **مدیریت آزمون ۲۰۰۰ نفره، ۸ معلم، ۳۰s** | ۱۴ درخواست، ۰٫۵ RPS، p50 ۱۹٫۶s، p95 ۳۳٫۷s، RAM سرور ۲٫۶۴GB، CPU ۴۸۷٪ | **۱۰۲ درخواست، ۳٫۴ RPS، p50 ۱٫۴۰s، p95 ۲٫۰۴s**، ۰ خطا، RAM سرور ۰٫۸۰GB، CPU ۳۲۱٪ |
| **۲۰۰ ورود هم‌زمان (PBKDF2)** | ۶۰۰ درخواست، p50 ۱۵٫۰s، p95 ۴۲٫۸s، ۰ خطا | ۶۰۰ درخواست، p50 ۱۰٫۸s، p95 ۳۶٫۷s، p99 ۵۶٫۵s، ۰ خطا، CPU ۶۳۰٪ |

**تحلیل:** مهاجرت به PostgreSQL گلوگاه «تک‌نویسنده» را کامل برداشت (autosave از ۹–۲۳ ثانیه به ۳۰ میلی‌ثانیه‌ی میانه رسید و خطاهای ۵۰۰ صفر شد) و صفحه‌ی مدیریت آزمون با استریم تجمیع‌ها ۱۰ تا ۱۶ برابر سریع‌تر شد. سقف بعدی همچنان **ظرفیت پردازش پایتون و هسته‌های CPU** است (در ۲۰۰۰ کاربر پایدار، سرور به‌طور میانگین ۵۳۱٪ از ۸ هسته را مصرف می‌کند و مولد بار هم روی همین دستگاه است)، نه پایگاه‌داده. خطاهای `ClientConnectorError` در ثانیه‌ی صفر مربوط به صف پذیرش پروکسی محلی در لحظه‌ی هجوم ۲۰۰۰ اتصال هم‌زمان است، نه سرور (در پنجره‌ی steady صفر خطا).

---

## ۶. موارد باقی‌مانده و توصیه‌های پیش از استقرار واقعی

1. **PBKDF2 (P1-3):** هر ورود ~۰٫۷۴ ثانیه CPU می‌خواهد؛ ۲۰۰ ورود هم‌زمان p95 ~۳۷ ثانیه می‌شود. گزینه‌ها: محدودیت نرخ روی `/login/`، صف/تأخیر پلکانی، یا کاهش تکرارهای PBKDF2 (نیازمند تصمیم امنیتی شما). بدون تغییر، فقط با CPU بیشتر یا ورودهای کمتر هم‌زمان قابل مدیریت است.
2. **CLS جزئیات آزمون (P2-2):** ۰٫۰۸۷ باقی است؛ راه‌حل: `font-display: optional` برای Estedad یا فونت fallback با متریک هم‌اندازه.
3. **CSS استفاده‌نشده (P2-1):** پوشش ۲۱–۳۶٪؛ گام بعدی تفکیک CSS بر اساس صفحه یا purge با گزارش Coverage.
4. **استقرار واقعی:** استک تست‌شده (Waitress چندپروسه روی ویندوز + پروکسی) برای بنچمارک است؛ برای production روی لینوکس از **gunicorn/uvicorn با ۴–۸ worker** پشت **nginx** (TLS، سرو `/static/` و `/media/uploads/` یا ذخیره‌سازی ابری) استفاده کنید. تنظیمات `prod.py` (WhiteNoise، `ManifestStaticFilesStorage`، `CONN_MAX_AGE`) آماده است.
5. **پایگاه‌داده در مقیاس بزرگ‌تر:** `max_connections=200` برای استک فعلی کافی است؛ در چند سرور، PgBouncer و پشتیبان‌گیری زمان‌بندی‌شده (`pg_dump`) لازم می‌شود.
6. **سرویس‌های اختیاری مقیاس:** نشست‌ها/کش روی Redis و صف برای اعلان‌ها فقط در فاز آنلاین‌شدن لازم می‌شوند؛ الان اجباری نیستند.
7. **مدیریت سرور PostgreSQL:** بعد از ری‌استارت ویندوز، میان‌بر Startup سرور را بالا می‌آورد؛ در صورت خطا `D:\PostgreSQL\data\postgres.log` را ببینید.

---

## ۷. بازتولید

```bash
PY="python"
cd ario-exam

# ۰) سرور PostgreSQL باید روشن باشد: D:\PostgreSQL\start-postgres.cmd
"/d/PostgreSQL/pgsql/bin/pg_isready.exe" -h 127.0.0.1 -p 5432

# ۱) تست‌ها و گیت بازبینی روی PostgreSQL
"$PY" manage.py test --parallel 1 --noinput
"$PY" scripts/code_review.py

# ۲) بررسی استاتیک production (رفع P0-1) و چک deploy
"$PY" benchmark/scripts/verify_prod_static.py
DJANGO_SETTINGS_MODULE=benchmark.prod_check_settings "$PY" manage.py check --deploy

# ۳) پروفایل سرور (کوئری‌ها و زمان‌ها)
"$PY" benchmark/scripts/query_profile.py

# ۴) بنچمارک مرورگری/سرعت (سرور prodlike روی ۸۰۳۰)
rm -rf benchmark/staticfiles
BENCH_PROFILE=prodlike DJANGO_SETTINGS_MODULE=benchmark.bench_settings "$PY" manage.py collectstatic --noinput
BENCH_PROFILE=prodlike DJANGO_SETTINGS_MODULE=benchmark.bench_settings "$PY" benchmark/scripts/serve_waitress.py --port 8030 --threads 16 &
"$PY" benchmark/scripts/browser_audit.py http://127.0.0.1:8030
"$PY" benchmark/scripts/lighthouse_run.py http://127.0.0.1:8030

# ۵) ساخت دیتابیس بنچمارک روی PostgreSQL (ario_bench) و تست‌های بار
#    (رمز از .env خوانده می‌شود؛ در صورت نیاز BENCH_DB_PASSWORD را جدا بگذارید)
BENCH_DB_BACKEND=postgres BENCH_DB_NAME=ario_bench "$PY" benchmark/scripts/prepare_bench_db.py
BENCH_DB_BACKEND=postgres BENCH_DB_NAME=ario_bench "$PY" benchmark/scripts/start_stack.py --workers 6 --threads 8 --proxy-port 8022 &
export BENCH_MANIFEST="benchmark/data/seed_manifest_pg.json"
"$PY" benchmark/scripts/loadtest.py --profile mix --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id pg2_steady_2000 --vus 2000 --duration 90 --workers 4
"$PY" benchmark/scripts/loadtest.py --profile exam --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id pg_exam_peak --vus 2000 --duration 90 --autosave-interval 12 \
      --start-spread 5 --workers 4
```

> اگر بنچمارک روی PostgreSQL را دوباره اجرا کردید، `benchmark/data/raw/browser_audit.json` و `lighthouse_summary.json` با نسخه‌ی قبلی (قبل از رفع اشکال) در `benchmark/data/baseline_raw/` مقایسه کنید. خروجی‌های خام تست‌های بار PostgreSQL: `benchmark/data/raw/load_pg*.json` و `monitor_pg*.csv`.

---

## پیوست — فایل‌های تغییر‌یافته و جدید

**جدید:** `FIXES_REPORT.md` · `Core_Module/tests_regressions.py` (۱۲ تست رگرسیون: پیشوند استاتیک، عملکرد صفحه‌ی اصلی، مرتب‌سازی محبوب، تجمیع مدیریت آزمون، مسیر خواندن آزمون، نگهبان CSS) · `Exams_Module/views_teacher/manage_stats.py` · `benchmark/scripts/verify_prod_static.py` · `benchmark/data/seed_manifest_pg.json` · `static/img/art/hero-scene-768.webp` · `backups/fonts/estedad-var.full.woff2` · `backups/sqlite_data_before_postgres_20261220.json` · `D:\PostgreSQL\start-postgres.cmd` / `stop-postgres.cmd` · میان‌بر Startup `Ario-PostgreSQL.cmd`

**تغییر یافته:** `templates/base.html` · `templates/base_app.html` · `templates/exams/builder.html` · `templates/attempts/take_exam.html` · `templates/pages/exams.html` · `templates/pages/index.html` · `static/css/{tokens,base,components,shell,public,runner,app,auth,studio}.css` · `static/fonts/estedad-var.woff2` · `static/js/motion.js` · `config/settings/prod.py` · `requirements.txt` · `.env` · `.env.example` · `README.md` · `Core_Module/views.py` · `Exams_Module/selectors.py` · `Exams_Module/views_teacher/exam_manage.py` · `Exams_Module/views_teacher/ai_grading.py` · `Attempts_Module/views/runner.py` · `Attempts_Module/services.py` · `benchmark/bench_settings.py` · `benchmark/scripts/{prepare_bench_db,loadtest,start_stack,browser_audit}.py`

**حذف شده:** `static/js/theme-init.js` (کدش در `templates/base.html` درون‌خطی شد تا یک درخواست بلاک‌کننده‌ی رندر کمتر شود و دارایی بی‌استفاده نماند)
