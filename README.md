# آریو — پلتفرم رایگان ساخت و شرکت در آزمون

پلتفرم کامل آزمون آنلاین با **Django 5.2 LTS**: معلم آزمون می‌سازد و منتشر می‌کند، دانشجو در مرورگر شرکت می‌کند، سؤال‌های بسته خودکار و سؤال‌های تشریحی با تصحیح دستی یا هوش مصنوعی نمره می‌گیرند و کارنامه، گواهی و اعلان ساخته می‌شود. رابط کاربری کاملاً فارسی و راست‌به‌چپ با دو تم روشن/تاریک است. **هیچ درگاه پرداختی وجود ندارد — سایت کاملاً رایگان است.**

## فهرست

- [قابلیت‌ها](#قابلیتها)
- [پشته‌ی فناوری](#پشتهی-فناوری)
- [راه‌اندازی سریع (لوکال)](#راهاندازی-سریع-لوکال)
- [پایگاه‌داده‌ی PostgreSQL (اختیاری)](#پایگاهدادهی-postgresql-اختیاری)
- [حساب‌های دمو](#حسابهای-دمو)
- [مسیرهای اصلی](#مسیرهای-اصلی)
- [ساختار پوشه‌ها](#ساختار-پوشهها)
- [دستورهای مدیریتی](#دستورهای-مدیریتی)
- [انواع سؤال](#انواع-سؤال)
- [هوش مصنوعی (اختیاری)](#هوش-مصنوعی-اختیاری)
- [تست‌ها و کیفیت کد](#تستها-و-کیفیت-کد)
- [استقرار روی هاست](#استقرار-روی-هاست)
- [مستندات](#مستندات)
- [امنیت](#امنیت)

## قابلیت‌ها

- **آزمون‌سازی:** ۱۰ نوع سؤال، سازنده‌ی آزمون با ذخیره‌ی خودکار، پیش‌نمایش، انتشار/بایگانی/بازگردانی/تکثیر، نسخه‌ی چاپی دفترچه + کلید پاسخ، آزمون خصوصی با کد ورود، دفعه‌ی اضافه و تمدید مهلت برای یک دانشجو، نمره‌ی قبولی و جریمه‌ی پاسخ غلط.
- **آزمون‌دهی:** ذخیره‌ی خودکار دلتایی پاسخ‌ها (`client_seq`)، مهلت اعتبارسنجی‌شده در سرور، پالت سؤال و علامت‌گذاری، پایش یکپارچگی (خروج از تب/کپی، اختیاری)، تحویل و تصحیح دسته‌ای.
- **کارنامه و گواهی:** کارنامه‌ی تحلیلی (نمره، مبحث، نوع سؤال)، کارنامه‌ی چاپی، گواهی پایان دوره با کد یکتا و صفحه‌ی عمومی استعلام، تمرین اشتباهات با بازخورد فوری، نشان‌ها و دستاوردها.
- **معلم:** داشبورد، مدیریت آزمون (شرکت‌کنندگان، تصحیح دستی، نتایج، پایش زنده)، خروجی CSV، بانک سؤال با ورود گروهی از CSV/Excel، کلاس‌ها و گروه‌ها (کد عضویت، اختصاص آزمون، پیام گروهی، گزارش کلاس).
- **هوش مصنوعی (اختیاری):** استودیوی طراحی آزمون از توضیح معلم و تصحیح خودکار پاسخ‌های تشریحی با نمره، بازخورد و درصد اطمینان — با مصرف کمینه‌ی توکن، سقف مصرف و امکان اصلاح دستی توسط معلم.
- **زیرساخت:** دو نقش معلم/دانشجو با کنترل دسترسی مالکیت‌محور، پنل ادمین کاملاً اختصاصی و ریسپانسیو، SEO (sitemap، robots، JSON-LD، canonical)، صفحات ۴۰۳/۴۰۴/۵۰۰، بررسی سلامت `/healthz/` و `/readyz/`، استاتیک production با WhiteNoise و فایل‌های هش‌دار.

## پشته‌ی فناوری

- Python 3.10 تا 3.14 (توسعه با Python 3.14 و Django 5.2.20 LTS)
- SQLite (پیش‌فرض لوکال) یا PostgreSQL 14+ (`psycopg[binary]`)
- قالب‌های Django، CSS/JS خالص و لوکال، فونت‌های Estedad/Markazi/Vazirmatn — بدون CDN و بدون کتابخانه‌ی فرانت‌اند
- `jdatetime` برای تاریخ شمسی، `Pillow` برای تصاویر، `whitenoise` برای سرو استاتیک در production
- کلاینت هوش مصنوعی فقط با `urllib` استاندارد (بدون وابستگی اضافه)

## راه‌اندازی سریع (لوکال)

همه‌ی دستورها را در ریشه‌ی پروژه (همان‌جا که `manage.py` است) اجرا کنید.

```bash
git clone https://github.com/Ario0325/ario-exam.git
cd ario-exam

# ۱) محیط مجازی و وابستگی‌ها
python -m venv .venv
# ویندوز:  .venv\Scripts\activate
# لینوکس:   source .venv/bin/activate
pip install -r requirements.txt

# ۲) (اختیاری) فایل تنظیمات محلی؛ بدون آن هم با SQLite و مقادیر امن لوکال اجرا می‌شود
cp .env.example .env

# ۳) ساخت جداول و داده‌ی نمایشی
python manage.py migrate
python manage.py seed_demo

# ۴) اجرای سرور
python manage.py runserver 127.0.0.1:8000
```

سپس در مرورگر باز کنید: `http://127.0.0.1:8000`

> در حالت توسعه، آدرس فایل‌های استاتیک با `?v=<زمان ویرایش>` نسخه‌دار می‌شود و پاسخ آن‌ها `Cache-Control: no-store` دارد؛ بعد از تغییر CSS/JS فقط یک رفرش معمولی کافی است و نیازی به Ctrl+F5 نیست.

> اگر در خروجی فارسی ویندوز متن به‌هم‌ریخته دیدید، پیش از دستورها `set PYTHONIOENCODING=utf-8` (CMD) یا `$env:PYTHONIOENCODING="utf-8"` (PowerShell) را اجرا کنید.

## پایگاه‌داده‌ی PostgreSQL (اختیاری)

پروژه به‌صورت پیش‌فرض با SQLite کار می‌کند. برای PostgreSQL (توصیه‌شده برای استفاده‌ی واقعی و همزمانی بالا):

```sql
CREATE USER ario WITH PASSWORD 'your-password';
CREATE DATABASE ario_exam OWNER ario;
```

سپس در `.env`:

```ini
ARIO_DB_BACKEND=postgres
ARIO_DB_NAME=ario_exam
ARIO_DB_USER=ario
ARIO_DB_PASSWORD=your-password
ARIO_DB_HOST=127.0.0.1
ARIO_DB_PORT=5432
```

و `python manage.py migrate` را اجرا کنید. تست‌ها روی PostgreSQL با `python manage.py test --parallel 1 --noinput` اجرا می‌شوند (پایگاه‌داده‌ی تست موقت ساخته و در پایان حذف می‌شود).

## حساب‌های دمو

ساخته‌شده توسط `python manage.py seed_demo` (فقط برای توسعه‌ی لوکال — روی پایگاه‌داده‌ی عمومی اجرا نکنید):

| نقش | ایمیل | رمز عبور |
|---|---|---|
| معلم | `azade.nouri@ario.example` | `ArioDemo1404!` |
| دانشجو | `sara.rezaei@ario.example` | `ArioDemo1404!` |

چند دانشجوی دیگر (مبینا، علی، رضا، ندا...) هم با همان رمز ساخته می‌شوند؛ یک آزمون در حال برگزاری برای ندا وجود دارد تا جریان «ادامه‌ی آزمون» تست شود. برای ساخت سوپرپروایزر: `python manage.py createsuperuser`.

## مسیرهای اصلی

| مسیر | توضیح |
|---|---|
| `/` | صفحه‌ی اصلی عمومی (ایندکس برای سئو) |
| `/register/`، `/login/`، `/forgot-password/` | احراز هویت |
| `/exams/` | کاتالوگ عمومی آزمون‌ها (فیلتر + جست‌وجو + صفحه‌بندی) |
| `/exams/<slug>/` | جزئیات آزمون + شروع شرکت (یا دروازه‌ی آزمون خصوصی) |
| `/dashboard/` | داشبورد دانشجو |
| `/results/`، `/results/<uuid>/` | کارنامه‌ها و جزئیات نتیجه |
| `/results/<uuid>/report/` | کارنامه‌ی چاپی |
| `/results/<uuid>/certificate/` | گواهی پایان دوره با کد استعلام یکتا |
| `/results/<uuid>/practice/` | تمرین اشتباهات همان آزمون |
| `/verify/`، `/verify/<code>/` | استعلام عمومی اصالت گواهی |
| `/classes/join/`، `/classes/<id>/` | کلاس‌های دانشجو (عضویت با کد) |
| `/notifications/`، `/settings/` | اعلان‌ها و تنظیمات حساب |
| `/teacher/` | داشبورد معلم |
| `/teacher/exams/new/`، `/teacher/exams/<slug>/edit/` | سازنده‌ی آزمون |
| `/teacher/ai/` | استودیوی هوش مصنوعی (تولید سؤال و ساخت پیش‌نویس) |
| `/teacher/exams/<slug>/manage/` | مدیریت آزمون: شرکت‌کنندگان، تصحیح، نتایج، پایش زنده |
| `/teacher/exams/<slug>/ai-grade/` | تصحیح خودکار پاسخ‌های در انتظار بررسی با هوش مصنوعی |
| `/teacher/exams/<slug>/print/` | نسخه‌ی چاپی دفترچه + کلید پاسخ |
| `/teacher/classes/`، `/teacher/questions/` | کلاس‌ها و بانک سؤال |
| `/teacher/exams/<slug>/{publish,archive,restore,delete}/` | چرخه‌ی عمر آزمون |
| `/teacher/exams/<slug>/results.csv` | خروجی CSV نمرات |
| `/admin/` | پنل مدیریت آریو |
| `/healthz/`، `/readyz/` | بررسی زنده‌بودن و آمادگی (اتصال پایگاه‌داده) |

## ساختار پوشه‌ها

```
AI_Module/            هوش مصنوعی (کلاینت FreeModel، پرامپت فشرده، نرمال‌سازی، تولید آزمون، تصحیح خودکار، AIUsageLog)
Accounts_Module/      حساب‌های کاربری (User، فرم‌ها، احراز هویت، تنظیمات)
Attempts_Module/      شرکت در آزمون (Attempt/Answer، autosave، submit، کارنامه، تمرین، گواهی، پایش)
Classes_Module/       کلاس‌ها و گروه‌ها (کد عضویت، اعضا، اختصاص آزمون، پیام و گزارش)
Core_Module/          هسته (صفحه‌ی اصلی، SEO، sitemap/robots، seed_demo، templatetags، برندینگ ادمین)
Exams_Module/         آزمون‌ها (کاتالوگ عمومی، داشبورد و مدیریت معلم، بوکمارک)
Notifications_Module/ اعلان‌ها (مدل + خواندن/خوانده‌شدن با AJAX)
Questions_Module/     سؤال‌ها (۱۰ نوع، اعتبارسنجی payload، تصحیح خودکار، ورود CSV)
config/               تنظیمات جنگو (settings/base.py، dev.py، prod.py)، urls.py، wsgi.py، asgi.py
templates/            قالب‌های HTML (base + partials + صفحات + قالب‌های ادمین اختصاصی)
static/               CSS / JS / فونت / تصویر (منبع توسعه؛ خروجی collectstatic در staticfiles/)
docs/                 همه‌ی مستندات و گزارش‌ها (فهرست در بخش «مستندات»)
qa/                   ابزارهای QA (تنظیمات ایزوله، خزش سئو، اسموک مرورگر، بررسی بصری AI)
benchmark/            هارنس بنچمارک و تست بار (ایزوله؛ خروجی‌ها در زمان اجرا ساخته می‌شوند)
scripts/              ابزارهای توسعه (code_review.py: گیت خودکار بازبینی کد)
requirements.txt      وابستگی‌های اجرای برنامه
requirements-dev.txt  ابزارهای اختیاری بازبینی کد (ruff، vulture)
pyproject.toml        قواعد lint پروژه (ruff)
.env.example          نمونه‌ی متغیرهای محیطی
```

پوشه‌ها و فایل‌های تولیدی/محلی (`staticfiles/`، `media/`، `_test_media/`، `db.sqlite3`، `.env`، `backups/`، `qa/screenshots/`، `qa/qa.sqlite3`، `benchmark/data/`، `benchmark/_vendor/`، `benchmark/tools/node_modules/`) در `.gitignore` هستند و در مخزن نگهداری نمی‌شوند. نقشه‌ی کامل ساختار و گزارش حجم در `docs/PROJECT_STRUCTURE.md` است.

## دستورهای مدیریتی

```bash
python manage.py seed_demo          # داده‌ی نمایشی (حساب‌ها، آزمون‌ها، کارنامه، اعلان)
python manage.py notify_reminders   # یادآوری برای آزمون‌هایی که امروز بسته می‌شوند
python manage.py expire_attempts    # بستن تلاش‌های رهاشده‌ی قدیمی (پیش‌فرض: ۲۴ ساعت پس از پایان مهلت)
python manage.py collectstatic      # جمع‌آوری استاتیک برای production
```

## انواع سؤال

تک‌گزینه‌ای، چندگزینه‌ای، درست/نادرست، جای خالی، عددی (با بازه‌ی خطا)، پاسخ کوتاه، تشریحی، تطبیق، مرتب‌سازی، بارگذاری فایل.

تشریحی و آپلود همیشه نیازمند تصحیح دستی (یا هوش مصنوعی) هستند؛ پاسخ کوتاه اگر کلید پاسخ نداشته باشد هم دستی تصحیح می‌شود. **کلید پاسخ هرگز به سمت دانشجو فرستاده نمی‌شود** (تست خودکار این موضوع را پوشش می‌دهد).

## هوش مصنوعی (اختیاری)

معلم در `/teacher/ai/` به زبان خودش می‌نویسد چه آزمونی می‌خواهد؛ هوش مصنوعی سؤال‌ها را می‌سازد، نتیجه پیش‌نمایش داده می‌شود و معلم سؤال‌های دلخواه را در آزمون پیش‌نویس قرار می‌دهد. در صفحه‌ی مدیریت آزمون هم دکمه‌ی «تصحیح خودکار با هوش مصنوعی» پاسخ‌های دستی در انتظار بررسی را نمره و بازخورد می‌دهد.

- ارائه‌دهنده‌ی پیش‌فرض: FreeModel (سازگار با OpenAI) — `https://freemodel.in/v1`؛ تنظیمات با `AI_API_KEY`، `AI_BASE_URL` و `AI_MODEL` در `.env`.
- بدون کلید همه‌ی بخش‌ها کار می‌کنند و فقط دکمه‌های هوش مصنوعی با پیام «پیکربندی نشده» غیرفعال می‌مانند (`AI_ENABLED=0` هم همان رفتار را می‌دهد).
- کنترل مصرف: پرامپت فشرده با طرح‌واره‌ی فقط انواع انتخاب‌شده، دسته‌بندی پاسخ‌ها در تصحیح، سقف فراخوانی در بازه‌ی زمانی، سقف توکن روزانه و ثبت هر فراخوانی در `AIUsageLog`.
- جزئیات کامل معماری، محدودیت‌ها و لایه‌های ایمنی در `docs/PRODUCT.md`، `docs/ARCHITECTURE.md` و `docs/FIXES_REPORT.md` آمده است.

## تست‌ها و کیفیت کد

```bash
python manage.py check                       # بررسی تنظیمات — باید 0 issue بدهد
python manage.py makemigrations --check      # نباید مهاجرت جامانده‌ای باشد
python manage.py test                        # ۳۹۰ تست (روی PostgreSQL: --parallel 1 --noinput)
python scripts/code_review.py                # گیت کامل: check، مهاجرت‌ها، کد/دارایی بی‌استفاده، بودجه‌ی خطوط، ruff و تست‌ها
python scripts/code_review.py --skip-tests   # بررسی سریع در حین توسعه
```

تست‌ها احراز هویت، نقش‌ها، سازنده، مهلت، تصحیح، autosave دلتایی، تحویل دسته‌ای، انقضای تلاش‌ها، health، SEO، امنیت، هوش مصنوعی، ادمین اختصاصی و رگرسیون‌های عملکرد/قالب/استاتیک را پوشش می‌دهند.

ابزارهای اختیاری: `pip install -r requirements-dev.txt` و سپس `ruff check .`؛ برای کد مرده `vulture` (نمونه در `docs/CODE_REVIEW.md`).

## استقرار روی هاست

راهنمای گام‌به‌گام production (تنظیمات `.env`، PostgreSQL، `collectstatic`، Gunicorn/Waitress، Nginx و رسانه‌ها، HTTPS، پشتیبان‌گیری و چک‌لیست امنیتی) در **`docs/DEPLOYMENT.md`** آمده است. خلاصه:

```bash
pip install -r requirements.txt gunicorn
cp .env.example .env   # DJANGO_SECRET_KEY، DJANGO_ALLOWED_HOSTS، ARIO_SITE_URL، CSRF و پایگاه‌داده را تنظیم کنید
python manage.py migrate --settings=config.settings.prod
python manage.py collectstatic --noinput --settings=config.settings.prod
gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
```

## مستندات

همه‌ی مستندات در `docs/` هستند:

| سند | موضوع |
|---|---|
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | راهنمای استقرار روی هاست (production) |
| [`docs/PROJECT_STRUCTURE.md`](docs/PROJECT_STRUCTURE.md) | نقشه‌ی ساختار، قراردادها و گزارش حجم |
| [`docs/PRODUCT.md`](docs/PRODUCT.md) | سند محصول و قابلیت‌ها |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | معماری بک‌اند و مسیر مقیاس‌پذیری |
| [`docs/DESIGN.md`](docs/DESIGN.md) | سیستم طراحی «دقتِ آرام» |
| [`docs/REDESIGN_PLAN.md`](docs/REDESIGN_PLAN.md) و [`docs/design-board.html`](docs/design-board.html) | طرح بازطراحی رابط |
| [`docs/CODE_REVIEW.md`](docs/CODE_REVIEW.md) | استانداردها و چک‌لیست بازبینی کد |
| [`docs/CODE_REVIEW_REPORT_2026-12-16.md`](docs/CODE_REVIEW_REPORT_2026-12-16.md) | گزارش بازبینی کد |
| [`docs/SECURITY_AUDIT_2026-12-16.md`](docs/SECURITY_AUDIT_2026-12-16.md) | ممیزی امنیت |
| [`docs/SEO_AUDIT_2026-12-16.md`](docs/SEO_AUDIT_2026-12-16.md) | ممیزی سئو |
| [`docs/BENCHMARK_REPORT.md`](docs/BENCHMARK_REPORT.md) | بنچمارک UI/UX/سرعت و شبیه‌سازی ۲۰۰۰ کاربر همزمان |
| [`docs/FIXES_REPORT.md`](docs/FIXES_REPORT.md) | مهاجرت به PostgreSQL، رفع یافته‌های بنچمارک و نتایج پس از اصلاح |
| [`qa/README.md`](qa/README.md) | ابزارهای QA |
| [`benchmark/README.md`](benchmark/README.md) | هارنس بنچمارک و تست بار |

## امنیت

- CSRF روی همه‌ی فرم‌ها و endpointهای POST؛ ورود با ایمیل و هش استاندارد جنگو؛ جداسازی کامل نقش‌ها و مالکیت.
- مهلت آزمون در سرور اعتبارسنجی می‌شود؛ کلید پاسخ هرگز به دانشجو نمی‌رسد؛ فایل‌های آپلودی فقط از مسیر کنترل‌شده‌ی مالکیت سرو می‌شوند.
- محدودیت نرخ برای کد ورود آزمون/کلاس و بازیابی رمز؛ سفیدلیست پسوند و سقف حجم آپلود؛ بی‌اثر کردن فرمول در خروجی CSV؛ انقضای لینک بازیابی رمز (۱ ساعت).
- `config/settings/prod.py` کلید محرمانه‌ی کوتاه/پیش‌فرض را رد می‌کند و هدرهای امنیتی (HSTS، کوکی‌های Secure، SSL redirect) را فعال می‌کند.
- پیش از آنلاین‌شدن: `DJANGO_SECRET_KEY` تصادفی، `DJANGO_DEBUG=0`، `seed_demo` روی پایگاه‌داده‌ی عمومی اجرا نشود و `/media/uploads/` توسط وب‌سرور سرو نشود (جزئیات در `docs/DEPLOYMENT.md`).
