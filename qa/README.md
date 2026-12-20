# QA tooling

Local quality-assurance helpers. Nothing in `qa/` is used by the application at
runtime, and every tool works on an **isolated** database (`qa/qa.sqlite3`) and
media root (`qa/qa_media/`), so the real `db.sqlite3` and `media/` are never
touched. Generated files (`qa.sqlite3`, `qa_media/`, `screenshots/`) are
git-ignored and can be deleted at any time.

## Files

| File | Purpose |
|---|---|
| `settings.py` | Isolated dev settings pointing `DATABASES` to `qa/qa.sqlite3` and `MEDIA_ROOT` to `qa/qa_media/`. |
| `seo_settings.py` | Same as above with `DEBUG = False` and `ALLOWED_HOSTS = ["*"]` — used for the SEO crawl. |
| `seo_crawl.py` | Crawls public pages of a running local server and checks meta tags, canonicals, headings, JSON-LD, links and indexability (`--base`, `--json`). |
| `smoke_autosave.py` | Playwright smoke test for autosave v2 (delta payload + `client_seq`) against a running server on port 8010. |
| `ai_visual_qa.py` | Playwright visual QA for the AI studio and AI-grading panels: seeds one exam + pending essay attempt, runs live generation and grading through the UI, reports console errors/overflow and saves screenshots (`python qa/ai_visual_qa.py [base_url]`). |
| `screenshot.py` | Playwright screenshot helper (`<url> <outfile> <w> <h> [full] [dark]`); default output folder `qa/screenshots/`. |
| `authproxy.py` | Tiny local reverse proxy that injects a session cookie, for screenshots of logged-in pages (`ARIO_TARGET`, `ARIO_COOKIE`, `ARIO_PROXY_PORT`). |

## SEO crawl

```bash
python manage.py migrate --settings=qa.settings
python manage.py seed_demo --settings=qa.settings
python manage.py runserver 127.0.0.1:8010 --settings=qa.seo_settings --insecure --noreload
python qa/seo_crawl.py --base http://127.0.0.1:8010
```

## Browser smoke test

```bash
python qa/smoke_autosave.py   # expects a seeded server on http://127.0.0.1:8010
```

## AI visual QA (live provider)

```bash
python manage.py migrate --settings=qa.settings
python manage.py runserver 127.0.0.1:8013 --settings=qa.settings --noreload
python qa/ai_visual_qa.py http://127.0.0.1:8013
```

Needs a working `AI_API_KEY` in `.env` (the script exercises one real generation
and one real grading call, about 2–3K tokens). Seeded rows are removed again in
a `finally` block; screenshots go to `qa/screenshots/ai_*.png`.

`playwright` is an optional dependency (not listed in `requirements.txt`); install
it only when you need browser checks.
