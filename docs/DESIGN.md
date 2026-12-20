# DESIGN.md — سیستم طراحی «دقتِ آرام»

> مرجع واحد طراحی آریو. هر تغییر بصری باید از توکن‌های `static/css/tokens.css` بیاید.

## ۱. ایده
آریو مثل یک میز مطالعه‌ی مرتب است: نور کافی، کاغذ تمیز، و یک خودکار نارنجی که چشم را به سمت اقدام می‌برد.
- **کبالت** = اعتماد، دقت، کنش.
- **کهربایی** = لحظه‌های انسانی، برجسته‌سازی، هرگز سطح بزرگ.
- **کاغذ خنک** = سطح آرام برای مطالعه‌ی طولانی.

## ۲. رنگ
| توکن | روشن | تاریک |
|---|---|---|
| `--c-bg` | `#F5F7FC` | `#070C18` |
| `--c-surface` | `#FFFFFF` | `#0E1527` |
| `--c-surface-2` | `#EDF1FA` | `#151F37` |
| `--c-ink` | `#0C1322` | `#EDF1FB` |
| `--c-ink-2` | `#39445B` | `#B4BFD8` |
| `--c-muted` | `#5B6780` | `#8794B2` |
| `--c-line` | `#E2E7F1` | `rgba(255,255,255,.08)` |
| `--c-line-strong` | `#C8D2E3` | `rgba(255,255,255,.16)` |
| `--c-action` | `#1F4BFF` | `#3D63FF` |
| `--c-action-hover` | `#1A3FE2` | `#5476FF` |
| `--c-action-press` | `#1432BE` | `#2C4DE0` |
| `--c-action-soft` | `#EAF0FF` | `rgba(77,112,255,.16)` |
| `--c-accent` | `#FF6B35` | `#FF8A5B` |
| `--c-accent-strong` | `#C2410C` | `#FFB08F` |
| `--c-accent-soft` | `#FFF1E8` | `rgba(255,138,91,.14)` |
| `--c-ok` / soft | `#0E9F6E` / `#E6F7F0` | `#34D399` / `rgba(52,211,153,.14)` |
| `--c-warn` / soft | `#D97706` / `#FEF3E2` | `#FBBF24` / `rgba(251,191,36,.14)` |
| `--c-danger` / soft | `#DC2626` / `#FDECEC` | `#F87171` / `rgba(248,113,113,.14)` |

گرادیان برند: `linear-gradient(135deg,#1F4BFF 0%,#4C6FFF 52%,#FF8A5B 125%)` — فقط هیرو، CTA و نشان.

## ۳. تایپوگرافی
Estedad متغیر برای همه‌چیز؛ Markazi فقط برای نقل‌قول و اعداد درشت (`.font-display`).
مقیاس: display `clamp(2.25rem,1.55rem+3.1vw,4.25rem)`/800/1.18 · h1 `clamp(2rem,1.5rem+2.2vw,3.25rem)`/800/1.22 · h2 `clamp(1.5rem,1.2rem+1.4vw,2.25rem)`/700/1.3 · h3 `clamp(1.125rem,1.05rem+.4vw,1.375rem)`/700/1.45 · lead `clamp(1rem,.96rem+.3vw,1.1875rem)`/1.95 · body `1rem`/1.85 · small `.875rem` · caption `.8125rem`.
قواعد: بدون letter-spacing روی فارسی؛ حداقل ۱۳px؛ طول سطر ۶۰–۷۵ کاراکتر.

## ۴. فاصله، شعاع، سایه
- فاصله: ۴px پایه → 4/8/12/16/20/24/32/40/48/64/80/96/128.
- شعاع: `--r-xs 8` `--r-sm 12` `--r-btn 14` `--r-md 18` `--r-lg 24` `--r-xl 32` `--r-full 999`.
- سایه: `--shadow-sm`, `--shadow-md`, `--shadow-lg`, `--shadow-glow` (فقط CTA و کارت هیرو).
- کانتینر: `--w-container 1200px`، عریض `1320px`، متن `720px`.

## ۵. حرکت
`--ease-out cubic-bezier(0.23,1,0.32,1)` · `--ease-in-out cubic-bezier(0.77,0,0.175,1)` · `--ease-drawer cubic-bezier(0.32,0.72,0,1)` · `--ease-enter cubic-bezier(0.16,1,0.3,1)`.
مدت‌ها: فشار ۱۲۰ms، هاور ۱۸۰ms، UI ۲۲۰ms، پاپ‌اور ۲۸۰ms، شیت ۳۸۰ms، ورود هیرو ۷۰۰ms، استگر ۷۰ms.
قواعد: فقط `transform/opacity`؛ بدون `transition: all`؛ بدون `ease-in`؛ هاور در `@media (hover:hover) and (pointer:fine)`؛ `prefers-reduced-motion` در هر فایل CSS دقیقاً یک بلوک؛ ورود هیرو یک‌بار؛ بدون fade-in روی همه‌ی بخش‌ها؛ بدون carousel/تب زمان‌دار.

## ۶. آیکون و تصویر
- آیکون: Sprite محلی، ۲۴px، استروک ۱٫۷۵، `currentColor`، کلاس `.icon` (۲۰px)، `.icon--sm` (۱۶)، `.icon--lg` (۲۴).
- تصاویر: `static/img/art/*.webp` با کارگردانی «شیشه، کاغذ، نور»؛ بدون متن داخل تصویر؛ ابعاد مشخص و `alt` مناسب (یا `alt=""` تزئینی).

## ۷. کامپوننت‌ها
`.btn` (`--primary/--secondary/--ghost/--accent/--danger`, `--sm/--lg/--block`)، `.icon-btn`، `.card`، `.panel`، `.badge`، `.chip`، `.field`، `.input`، `.select`، `.textarea`، `.alert`، `.empty-state`، `.avatar`، `.switch`، `.tabs`/`.tab`، `.modal`، `.dropdown`، `.toast`، `.skeleton`، `.progress`، `.exam-card`، `.stat-card`.

## ۸. صفحات
لندینگ Persuade (هیرو تنها در اسکرین اول، یک لحظه‌ی تعاملی انواع سؤال) · کاتالوگ/جزئیات Persuade · احراز هویت دوپنلی · اپ‌ها Operate با اسکن‌پذیری بالا · کارنامه Read با حلقه‌ی نمره.

## ۹. دسترس‌پذیری
کنتراست ≥ ۴٫۵:۱، فوکوس ۲px کبالت با offset ۲px، اسکیپ‌لینک، هدف لمسی ≥ ۴۴px، `aria-live` برای ذخیره‌ی خودکار/توست، مدیریت فوکوس در دیالوگ/منو/شیت، آیکون تزئینی `aria-hidden="true"`.

## ۱۰. فایل‌های CSS
`tokens.css` → `base.css` → `components.css` → `shell.css` → `public.css` / `auth.css` / `app.css` / `runner.css` / `studio.css`.
