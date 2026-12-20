# راهنمای استقرار روی هاست (Production)

این سند گام‌های لازم برای clone کردن پروژه روی سرور/هاست، تنظیم production و آنلاین‌کردن آن را به‌ترتیب توضیح می‌دهد. تنظیمات production در `config/settings/prod.py` قرار دارد و `config/wsgi.py` به‌صورت پیش‌فرض از همان استفاده می‌کند.

## ۱. پیش‌نیازها

- Python 3.10 تا 3.14
- پایگاه‌داده: **PostgreSQL 14+** (توصیه‌شده برای استفاده‌ی واقعی؛ SQLite فقط برای آزمون‌های کوچک/تک‌کاربره مناسب است)
- دامنه‌ای که به سرور اشاره کند + گواهی HTTPS (مثلاً Let's Encrypt)
- یک وب‌سرور WSGI مثل Gunicorn (لینوکس) یا Waitress (ویندوز/لینوکس) و در صورت نیاز Nginx به‌عنوان Reverse Proxy

## ۲. دریافت کد و نصب وابستگی‌ها

```bash
git clone https://github.com/Ario0325/ario-exam.git
cd ario-exam

python -m venv .venv
source .venv/bin/activate        # ویندوز: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
pip install gunicorn             # یا: pip install waitress
```

## ۳. تنظیمات محیطی (`.env`)

```bash
cp .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

سپس `.env` را ویرایش کنید. حداقل مقادیر لازم:

```ini
DJANGO_SECRET_KEY=<کلید تصادفی حداقل ۵۰ نویسه>
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=example.ir,www.example.ir
DJANGO_CSRF_TRUSTED_ORIGINS=https://example.ir,https://www.example.ir
ARIO_SITE_URL=https://example.ir

ARIO_DB_BACKEND=postgres
ARIO_DB_NAME=ario_exam
ARIO_DB_USER=ario
ARIO_DB_PASSWORD=<رمز قوی>
ARIO_DB_HOST=127.0.0.1
ARIO_DB_PORT=5432

# ایمیل واقعی (برای بازیابی رمز عبور)
DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.ir
EMAIL_PORT=587
EMAIL_USE_TLS=1
EMAIL_HOST_USER=no-reply@example.ir
EMAIL_HOST_PASSWORD=<رمز ایمیل>
DJANGO_DEFAULT_FROM_EMAIL="آریو <no-reply@example.ir>"

# اختیاری — بدون کلید هم همه‌چیز به‌جز دکمه‌های هوش مصنوعی کار می‌کند
AI_API_KEY=
```

نکات:

- `config/settings/prod.py` اگر `DJANGO_SECRET_KEY` خالی/پیش‌فرض/کوتاه‌تر از ۵۰ نویسه باشد یا `DJANGO_ALLOWED_HOSTS` خالی باشد، برنامه را بالا نمی‌آورد.
- `DEBUG` در production همیشه `False` است (حتی اگر `DJANGO_DEBUG=1` بگذارید).
- اگر SSL را خود هاست/پروکسی مدیریت می‌کند و درخواست‌ها با `X-Forwarded-Proto: https` نمی‌آیند، `DJANGO_SECURE_SSL_REDIRECT=0` بگذارید تا حلقه‌ی ریدایرکت ایجاد نشود. در غیر این صورت پیش‌فرض (`1`) درست است.
- `ARIO_SITE_URL` باید آدرس عمومی نهایی با `https` و بدون اسلش انتهایی باشد؛ canonical، sitemap، OG و JSON-LD از آن ساخته می‌شوند.

## ۴. پایگاه‌داده

```sql
CREATE USER ario WITH PASSWORD 'your-password';
CREATE DATABASE ario_exam OWNER ario;
```

```bash
python manage.py migrate --settings=config.settings.prod
```

- **داده‌ی نمایشی (`seed_demo`) را روی پایگاه‌داده‌ی عمومی اجرا نکنید** (حساب‌های دمو با رمز شناخته‌شده می‌سازد). برای ساخت حساب مدیر:

```bash
python manage.py createsuperuser --settings=config.settings.prod
```

## ۵. استاتیک و بررسی تنظیمات

```bash
python manage.py collectstatic --noinput --settings=config.settings.prod
python manage.py check --deploy --settings=config.settings.prod
```

- خروجی `collectstatic` در `staticfiles/` ساخته می‌شود (در `.gitignore` است و باید روی سرور یک‌بار پس از هر تغییر دارایی اجرا شود).
- `config/settings/prod.py` میان‌افزار **WhiteNoise** را فعال می‌کند؛ فایل‌های هش‌دار را با `Cache-Control: public, max-age=315360000, immutable` و بقیه را با `max-age=86400` سرو می‌کند. پس برای استاتیک نیازی به تنظیم جداگانه‌ی Nginx نیست.
- `check --deploy` ممکن است فقط هشدار `W008` (نبود `SECURE_HSTS_*` در حالت بدون HTTPS) یا هشدارهای مربوط به دامنه بدهد؛ با دامنه و HTTPS واقعی باید بدون خطا باشد.

## ۶. اجرای برنامه

### لینوکس (Gunicorn)

```bash
gunicorn config.wsgi:application \
  --bind 127.0.0.1:8000 \
  --workers 3 \
  --threads 2 \
  --timeout 60 \
  --access-logfile - \
  --error-logfile -
```

- تعداد workerها را متناسب با CPU و حافظه تنظیم کنید (قاعده‌ی سرانگشتی: `2×CPU+1`؛ برای همزمانی بالای آزمون، workerهای بیشتر با `--threads` بهتر از workerهای زیادِ تک‌رشته‌ای است).
- برای اجرای دائمی یک systemd service بسازید (نمونه‌ی حداقلی):

```ini
[Unit]
Description=Ario Exam
After=network.target postgresql.service

[Service]
User=ario
WorkingDirectory=/srv/ario-exam
EnvironmentFile=/srv/ario-exam/.env
ExecStart=/srv/ario-exam/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3 --threads 2 --timeout 60
Restart=always

[Install]
WantedBy=multi-user.target
```

### ویندوز / بدون Gunicorn (Waitress)

```bash
pip install waitress
waitress-serve --listen=127.0.0.1:8000 config.wsgi:application
```

### Nginx (Reverse Proxy + رسانه‌ها)

استاتیک را WhiteNoise سرو می‌کند؛ Nginx فقط درخواست‌های برنامه را به Gunicorn می‌دهد و **رسانه‌های عمومی (آواتار)** را سرو می‌کند. فایل‌های آپلودی پاسخ‌ها (`/media/uploads/`) هرگز نباید مستقیم سرو شوند؛ دسترسی به آن‌ها فقط از مسیر کنترل‌شده‌ی `attempts:file` انجام می‌شود.

```nginx
server {
    listen 80;
    server_name example.ir www.example.ir;
    return 301 https://example.ir$request_uri;
}

server {
    listen 443 ssl http2;
    server_name example.ir;

    ssl_certificate     /etc/letsencrypt/live/example.ir/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.ir/privkey.pem;

    client_max_body_size 25m;   # سقف آپلود پاسخ/تصویر

    # فقط آواتارها عمومی هستند
    location /media/avatars/ {
        alias /srv/ario-exam/media/avatars/;
        expires 30d;
        access_log off;
    }
    location /media/ {
        return 403;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

- اگر نمی‌خواهید آواتارها را از Nginx سرو کنید، می‌توانید در تنظیمات هاست، `/media/avatars/` را به پوشه‌ی `media/avatars/` نگاشت کنید؛ در غیر این صورت تصویر پروفایل در production نمایش داده نمی‌شود (Django در `DEBUG=False` فایل‌های `media` را سرو نمی‌کند).
- پوشه‌ی `media/` باید روی دیسک پایدار باشد و در پشتیبان‌گیری لحاظ شود.

## ۷. هاست‌های اشتراکی (مثلاً PythonAnywhere)

1. در Bash Console پروژه را clone و virtualenv بسازید و `pip install -r requirements.txt` را اجرا کنید.
2. در بخش **Web → Environment variables** همان مقادیر `.env` را وارد کنید (یا فایل `.env` را در ریشه‌ی پروژه بسازید).
3. در فایل WSGI هاست، مسیر پروژه را به `sys.path` اضافه کنید و `DJANGO_SETTINGS_MODULE=config.settings.prod` را تنظیم کنید (فایل `config/wsgi.py` را می‌توانید مستقیم استفاده کنید).
4. در بخش **Static files** این نگاشت‌ها را اضافه کنید:
   - `/static/` → `/srv/ario-exam/staticfiles/` (پس از `collectstatic`)
   - `/media/avatars/` → `/srv/ario-exam/media/avatars/`
5. دستورهای `migrate` و `collectstatic` را در Console با `--settings=config.settings.prod` اجرا کنید و سپس Reload کنید.

## ۸. کارهای دوره‌ای (Cron)

```cron
# بستن تلاش‌های رهاشده (هر ۱۵ دقیقه)
*/15 * * * * cd /srv/ario-exam && .venv/bin/python manage.py expire_attempts --settings=config.settings.prod >> /var/log/ario-cron.log 2>&1
# یادآوری آزمون‌هایی که امروز بسته می‌شوند (هر روز ۸ صبح)
0 8 * * * cd /srv/ario-exam && .venv/bin/python manage.py notify_reminders --settings=config.settings.prod >> /var/log/ario-cron.log 2>&1
```

## ۹. پشتیبان‌گیری

```bash
# پایگاه‌داده
pg_dump -h 127.0.0.1 -U ario -Fc ario_exam > /backups/ario_exam_$(date +%F).dump
# رسانه‌ها و تنظیمات
tar -czf /backups/ario_media_$(date +%F).tar.gz media/ .env
```

بازگردانی پایگاه‌داده: `pg_restore -h 127.0.0.1 -U ario -d ario_exam --clean /backups/<file>.dump`

## ۱۰. چک‌لیست پیش از انتشار

- [ ] `DJANGO_SECRET_KEY` تصادفی و حداقل ۵۰ نویسه؛ `DJANGO_DEBUG=0`
- [ ] `DJANGO_ALLOWED_HOSTS`، `DJANGO_CSRF_TRUSTED_ORIGINS` و `ARIO_SITE_URL` روی دامنه‌ی نهایی
- [ ] PostgreSQL فعال و `migrate` اجراشده؛ `seed_demo` اجرا نشده است
- [ ] `collectstatic --noinput` با تنظیمات prod اجراشده و `check --deploy` تمیز است
- [ ] HTTPS فعال است (گواهی معتبر، ریدایرکت 301 از http به https و یکسان‌سازی www/بدون www)
- [ ] `/media/avatars/` در دسترس و `/media/uploads/` مسدود است
- [ ] `python manage.py test` (روی PostgreSQL: `--parallel 1 --noinput`) سبز است
- [ ] Cronهای `expire_attempts` و `notify_reminders` فعال‌اند
- [ ] پشتیبان‌گیری خودکار پایگاه‌داده و `media/` برقرار است
- [ ] `/healthz/` و `/readyz/` پاسخ ۲۰۰ می‌دهند و `robots.txt`/`sitemap.xml` با دامنه‌ی نهایی درست‌اند
- [ ] پس از انتشار، `https://<domain>/sitemap.xml` را در Google Search Console و Bing ثبت کنید

## ۱۱. به‌روزرسانی نسخه

```bash
git pull
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate --settings=config.settings.prod
python manage.py collectstatic --noinput --settings=config.settings.prod
sudo systemctl restart ario-exam
```
