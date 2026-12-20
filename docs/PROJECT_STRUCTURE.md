# ساختار پروژه و گزارش حجم

> بازبینی ساختار و حجم: آذر ۱۴۰۵ (۲۰۲۶-۱۲-۱۶) و بازبینی نهایی برای انتشار در GitHub (۲۰۲۶-۱۲-۲۰).
> این سند نقشه‌ی نهایی پوشه‌ها، قراردادهای نام‌گذاری، فهرست حذف‌شده‌ها و قواعد نگهداری حجم را ثبت می‌کند.

## ۱. نقشه‌ی پوشه‌ها

```
Ario Exam/
├── manage.py, requirements*.txt, pyproject.toml, .env.example, .editorconfig, .gitignore
├── README.md                  نقطه‌ی ورود مستندات
├── AI_Module/                 هوش مصنوعی (کلاینت FreeModel، پرامپت فشرده، نرمال‌سازی خروجی، تولید آزمون، تصحیح خودکار، AIUsageLog)
├── Accounts_Module/           حساب‌های کاربری (User، فرم‌ها، احراز هویت، تنظیمات)
├── Attempts_Module/           شرکت در آزمون (Attempt/Answer، autosave، submit، کارنامه، تمرین، گواهی، پایش)
├── Classes_Module/            کلاس‌ها و گروه‌ها (کد عضویت، اعضا، اختصاص آزمون، پیام و گزارش)
├── Core_Module/               هسته (صفحه‌ی اصلی، SEO، sitemap/robots، seed_demo، templatetags، برندینگ ادمین در admin.py)
├── Exams_Module/              آزمون‌ها (کاتالوگ عمومی، داشبورد/مدیریت معلم، بوکمارک)
├── Notifications_Module/      اعلان‌ها (مدل + خواندن با AJAX)
├── Questions_Module/          سؤال‌ها (۱۰ نوع، اعتبارسنجی payload، تصحیح، ورود CSV)
├── config/                    تنظیمات جنگو (settings/base.py، dev.py، prod.py) و urls.py/wsgi.py/asgi.py
├── templates/                 قالب‌های HTML (base + partials + صفحات)
│   └── admin/                 قالب‌های بازنویسی‌شده‌ی پنل ادمین (base، login، index، change_list، change_form، حذف، تاریخچه، پیام‌ها)
├── static/                    CSS / JS / فونت / تصویر (منبع توسعه)
│   └── admin/                 تم اختصاصی پنل ادمین: css/ario-admin.css و js/ario-admin.js (جایگزین کامل استایل پیش‌فرض جنگو)
├── media/                     آپلودهای کاربران (در زمان اجرا؛ در git نیست)
├── docs/                      همه‌ی مستندات
│   ├── DEPLOYMENT.md          راهنمای استقرار روی هاست (production)
│   ├── ARCHITECTURE.md        معماری بک‌اند و مسیر مقیاس‌پذیری
│   ├── DESIGN.md              سیستم طراحی «دقتِ آرام»
│   ├── PRODUCT.md             سند محصول و قابلیت‌ها
│   ├── REDESIGN_PLAN.md       طرح بازطراحی رابط (تکمیل‌شده)
│   ├── design-board.html      برد بصری طرح
│   ├── CODE_REVIEW.md         استانداردها و چک‌لیست بازبینی کد
│   ├── CODE_REVIEW_REPORT_2026-12-16.md
│   ├── SECURITY_AUDIT_2026-12-16.md
│   ├── SEO_AUDIT_2026-12-16.md
│   ├── BENCHMARK_REPORT.md    گزارش بنچمارک UI/UX/سرعت و بار
│   ├── FIXES_REPORT.md        گزارش رفع یافته‌ها و نتایج پس از اصلاح
│   ├── PROJECT_STRUCTURE.md   همین سند
│   └── images/benchmark/      نمودارها و تصاویر ارجاع‌شده در گزارش‌ها
├── qa/                        ابزارهای QA (تنظیمات ایزوله، خزش سئو، اسموک/اسکرین‌شات مرورگر)
│   ├── README.md, settings.py, seo_settings.py
│   ├── seo_crawl.py, smoke_autosave.py, ai_visual_qa.py, screenshot.py, authproxy.py
│   └── qa.sqlite3، qa_media/، screenshots/  (فقط زمان اجرا؛ در git نیست)
├── benchmark/                 هارنس ایزوله‌ی بنچمارک و تست بار
│   ├── README.md, bench_settings.py, prod_check_settings.py
│   ├── scripts/               prepare_bench_db، browser_audit، lighthouse_run، loadtest، analyze، start_stack، ...
│   ├── tools/                 axe.min.js و package.json (Lighthouse/node_modules در زمان اجرا نصب می‌شود)
│   └── data/                  خروجی‌های خام، نمودارها، seed manifest (در زمان اجرا؛ در git نیست)
├── scripts/
│   └── code_review.py         گیت خودکار بازبینی کد (check، مهاجرت، کد مرده، دارایی بی‌استفاده، بودجه‌ی خطوط، تست‌ها)
├── backups/                   نسخه‌های پشتیبان محلی دیتابیس (در git نیست)
└── .workbuddy-ai/             داده‌ی فضای کاری عامل (حافظه‌ی پروژه) — جزو برنامه نیست
```

آرتیفکت‌های تولیدی که **در پروژه نگهداری نمی‌شوند** (در `.gitignore` هستند):

| مسیر | سازنده | بازتولید |
|---|---|---|
| `staticfiles/` | `python manage.py collectstatic` | `collectstatic --noinput` (پیش از استقرار) |
| `_test_media/` | `python manage.py test` | خودکار در اجرای تست‌ها |
| `qa/qa.sqlite3`، `qa/qa_media/`، `qa/screenshots/` | `qa.settings` / ابزارهای QA | `migrate` + `seed_demo --settings=qa.settings` |
| `benchmark/bench.sqlite3`، `benchmark/data/` | `benchmark/scripts/prepare_bench_db.py` و اجرای بنچمارک | خودکار در اولین اجرا |
| `benchmark/_vendor/`، `benchmark/tools/node_modules/`، `benchmark/staticfiles/`، `benchmark/prod_staticfiles/` | نصب محلی وابستگی‌های هارنس | `pip install --target benchmark/_vendor ...` / `npm install` در `benchmark/tools` |
| `.ruff_cache/`، `__pycache__/` | ruff / پایتون | خودکار |

## ۲. قراردادهای نام‌گذاری

- **پوشه‌های سطح ریشه:** همه با حروف کوچک و نام‌های روشن: `config/`, `docs/`, `qa/`,
  `scripts/`, `templates/`, `static/`, `media/`, `benchmark/`, `backups/`. پیشوند زیرخط
  فقط برای پوشه‌ی تولیدی موقت `_test_media` باقی مانده است.
- **اپ‌های جنگو:** نام‌های `*_Module` عمداً حفظ شدند. این نام‌ها فقط اسم پوشه نیستند؛
  برچسب اپ (`app_label`)، نام جدول‌های دیتابیس (`Accounts_Module_user` و ...)، رکوردهای
  جدول `django_migrations`، ارجاع‌های رشته‌ای مدل‌ها (`"Exams_Module.Exam"`)،
  `AUTH_USER_MODEL` و `INSTALLED_APPS` به آن‌ها گره خورده‌اند. تغییرشان بدون مهاجرت
  جدول‌ها و برچسب‌ها ریسک بالایی دارد و سود عملی ندارد؛ بنابراین الگوی فعلی (یکسان در
  هر ۸ اپ) به‌عنوان قرارداد پروژه تثبیت شد.
- **فایل‌های مستندات:** نام‌های `UPPER_SNAKE_CASE.md`؛ گزارش‌های تاریخ‌دار با پسوند
  `_YYYY-MM-DD.md`.
- **بسته‌های بزرگ:** `Attempts_Module/views/` و `Exams_Module/views_teacher/` بر اساس
  گردش‌کار به بسته تقسیم شده‌اند و `__init__.py` هر بسته همان API عمومی قبلی را می‌دهد.

## ۳. گزارش حجم

### پاک‌سازی اول (آذر ۱۴۰۵ — پیش از بنچمارک)

| بخش | قبل | بعد | توضیح |
|---|---:|---:|---|
| `skill/` (مخزن‌های مرجع طراحی) | ۲۴۶٫۳ MB | ۰ | فقط مرجع طراحی بودند؛ در کد استفاده نمی‌شدند |
| `_qa/` (اسکریپت‌های یک‌بارمصرف و اسکرین‌شات‌ها) | ۴۵٫۳ MB | ۰ | فقط ابزارهای قابل‌استفاده به `qa/` منتقل شدند |
| `design/` (از جمله `art_src/` با PNGهای خام) | ۲۵٫۶ MB | ۰ | تصاویر نهایی WebP در `static/img/art/` هستند |
| `_backups/` | ۱۵٫۴ MB | ۱٫۱ MB | فقط snapshotهای اخیر دیتابیس نگه داشته شد |
| `staticfiles/`، `.ruff_cache/`، `__pycache__/` | ~۲٫۵ MB | ۰ | تولیدی و در `.gitignore` |

### پاک‌سازی نهایی برای GitHub (۲۰۲۶-۱۲-۲۰)

| بخش | قبل | بعد | توضیح |
|---|---:|---:|---|
| `benchmark/tools/node_modules/` | ۹۳ MB | ۰ | وابستگی‌های npm برای Lighthouse؛ با `npm install` در `benchmark/tools` بازساخته می‌شود |
| `benchmark/data/` (اسکرین‌شات‌ها، خروجی خام، لاگ‌ها) | ۳۹ MB | ۰ | فقط ۸ نمودار و ۷ تصویر ارجاع‌شده در گزارش به `docs/images/benchmark/` منتقل شد (۱٫۹ MB) |
| `benchmark/bench.sqlite3` | ۱۴ MB | ۰ | دیتابیس موقت بنچمارک؛ با `prepare_bench_db.py` بازساخته می‌شود |
| `benchmark/staticfiles/` و `benchmark/prod_staticfiles/` | ۱۵٫۳ MB | ۰ | خروجی collectstatic هارنس |
| `benchmark/_vendor/` | ۶٫۳ MB | ۰ | بسته‌های waitress/aiohttp نصب‌شده به‌صورت محلی |
| `qa/screenshots/` و `qa/qa.sqlite3` | ۳۷ MB | ۰ | خروجی ابزارهای QA؛ در زمان اجرا ساخته می‌شود |
| `staticfiles/`، `_test_media/`، `__pycache__/` | ~۳٫۵ MB | ۰ | آرتیفکت‌های تولیدی |
| `docs/images/benchmark/` | — | ۱٫۹ MB | تصاویر و نمودارهای گزارش‌های بنچمارک (منتقل‌شده از `benchmark/data/`) |
| کد برنامه، قالب‌ها، دارایی‌ها، مستندات، ابزارها | ~۸ MB | ~۸ MB | بدون تغییر محتوایی (محتوای قابل انتشار در git) |
| `backups/` (پشتیبان محلی دیتابیس) | ۲ MB | ۲ MB | فقط روی همین دستگاه می‌ماند؛ در git نیست |
| `.workbuddy-ai/` (فضای کاری عامل) | ۴ MB | ۴ MB | حافظه‌ی پروژه؛ در git نیست |
| **جمع کل پوشه‌ی پروژه** | **~۲۱۶ MB** | **~۱۳ MB** | حدود ۹۴٪ کاهش؛ محتوای قابل انتشار در GitHub حدود ۸ MB |

## ۴. فهرست حذف‌شده‌ها

### پاک‌سازی اول (آذر ۱۴۰۵)

- `skill/` — هشت مخزن شخص ثالث (impeccable، taste-skill، ui-ux-pro-max-skill،
  awesome-design-skills، anthropics، unslop، emilkowalski، playwright-cli). در زمان
  بازطراحی رابط به‌عنوان مرجع استفاده شده بودند و هیچ ارجاع اجرایی/تستی به آن‌ها نبود.
- `design/art_src/` — ۱۸ فایل PNG خام (حدود ۲۶ MB) و نسخه‌های `_originals/`. نسخه‌ی
  بهینه‌ی WebP همه‌ی تصاویر در `static/img/art/` قرار دارد.
- `_qa/` — اسکریپت‌های probe/debug/crop/cobalt، اسکرین‌شات‌ها، `qa.sqlite3`، `server.log`،
  فایل‌های cookie و خروجی‌های HTML/متنی. شش فایل قابل‌استفاده به `qa/` منتقل شدند:
  `seo_crawl.py`، `seo_settings.py`، `settings.py`، `smoke_autosave.py`،
  `screenshot.py`، `authproxy.py`.
- `_backups/` — snapshotهای قدیمی دیتابیس، بایگانی‌های قالب/JS مراحل قبلی بازطراحی،
  `design_reference_20261112.tar.gz` و `og_original.png`.

### پاک‌سازی نهایی (۲۰۲۶-۱۲-۲۰ — آماده‌سازی GitHub)

- `benchmark/tools/node_modules/`، `benchmark/_vendor/`، `benchmark/staticfiles/`،
  `benchmark/prod_staticfiles/`، `benchmark/bench.sqlite3` — وابستگی‌ها و خروجی‌های
  قابل بازتولید هارنس بنچمارک (دستور بازسازی در `benchmark/README.md`).
- `benchmark/data/` — خروجی‌های خام بنچمارک، لاگ‌ها، ۶۲ اسکرین‌شات و seed manifestها.
  تصاویر و نمودارهای ارجاع‌شده در گزارش‌ها به `docs/images/benchmark/` منتقل شدند تا
  گزارش‌ها در GitHub کامل نمایش داده شوند.
- `qa/screenshots/` و `qa/qa.sqlite3` — خروجی ابزارهای QA.
- `staticfiles/`، `_test_media/`، `__pycache__/` — آرتیفکت‌های تولیدی.
- گزارش‌های `BENCHMARK_REPORT.md` و `FIXES_REPORT.md` از ریشه به `docs/` منتقل شدند.

## ۵. قواعد نگهداری

1. آرتیفکت تولیدی (build/cache/DB تست/اسکرین‌شات/خروجی بنچمارک) در ریشه‌ی پروژه
   نگهداری نمی‌شود؛ مسیر آن به `.gitignore` اضافه می‌شود.
2. ابزار QA جدید فقط وقتی به `qa/` اضافه می‌شود که عمومی و قابل‌استفاده‌ی مجدد باشد؛
   اسکریپت‌های یک‌بارمصرف پس از پایان کار حذف می‌شوند.
3. `qa/` هرگز به `db.sqlite3` یا `media/` واقعی دست نمی‌زند (تنظیمات ایزوله).
4. از `backups/` فقط snapshotهای اخیر و مرتبط نگه داشته می‌شوند و هرگز در git قرار
   نمی‌گیرند.
5. هر دارایی جدید در `static/` باید در قالب‌ها/استایل‌ها استفاده شود؛ گیت
   `scripts/code_review.py` دارایی‌ها و قالب‌های بی‌استفاده را گزارش می‌کند.
6. اسناد در `docs/` به‌روز نگه داشته می‌شوند و مسیرهای ارجاع‌داده‌شده در آن‌ها باید با
   ساختار فعلی بخوانند.
7. پنل ادمین کاملاً اختصاصی است: استایل پیش‌فرض جنگو بارگذاری نمی‌شود. قالب‌های
   بازنویسی‌شده در `templates/admin/` و دارایی‌ها در `static/admin/` هستند؛ فهرست
   قالب‌های بازنویسی‌شده در `Core_Module/admin.py::OVERRIDDEN_ADMIN_TEMPLATES` ثبت شده و
   تست `Core_Module/tests_admin.py` وجود آن‌ها و نشانگرهای ساختاری پنل را تضمین می‌کند.
   ماژول‌های JS خود جنگو (widgets، filters، change_form، SelectFilter2 و …) همچنان برای
   عملکرد فرم‌ها استفاده می‌شوند و نباید حذف شوند.
8. هیچ‌وقت `.env`، کلیدهای API، `db.sqlite3`، `media/`، `backups/` یا خروجی‌های
   شخصی در git قرار نمی‌گیرند؛ پیش از هر push، `git status` و `git diff --cached` را
   بررسی کنید.
