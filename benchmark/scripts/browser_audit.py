"""Browser-based audit: design/UI/UX, responsiveness, accessibility and speed.

Runs headless Chromium (Playwright) against a running benchmark server and
writes ``benchmark/data/raw/browser_audit.json`` plus screenshots under
``benchmark/data/screenshots/``.

Usage:
    python benchmark/scripts/browser_audit.py [base_url] [--quick] [--no-axe]
"""

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BENCH_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BENCH_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
SHOT_DIR = DATA_DIR / "screenshots"
AXE_PATH = BENCH_DIR / "tools" / "axe.min.js"

VIEWPORTS = {
    "mobile_s": {"width": 360, "height": 740, "dpr": 2, "mobile": True},
    "mobile_m": {"width": 390, "height": 844, "dpr": 2, "mobile": True},
    "tablet": {"width": 768, "height": 1024, "dpr": 2, "mobile": True},
    "laptop": {"width": 1366, "height": 768, "dpr": 1, "mobile": False},
    "desktop": {"width": 1440, "height": 900, "dpr": 1, "mobile": False},
    "wide": {"width": 1920, "height": 1080, "dpr": 1, "mobile": False},
}

INIT_SCRIPT = r"""
(() => {
  window.__perf = { lcp: 0, lcpTag: '', lcpUrl: '', cls: 0, longTasks: 0, longTaskTime: 0 };
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        window.__perf.lcp = e.startTime;
        window.__perf.lcpTag = e.element ? (e.element.tagName + (e.element.className && typeof e.element.className === 'string' ? '.' + e.element.className.split(/\s+/).slice(0,2).join('.') : '')) : '';
        window.__perf.lcpUrl = e.url || '';
      }
    }).observe({ type: 'largest-contentful-paint', buffered: true });
  } catch (e) {}
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        if (!e.hadRecentInput) window.__perf.cls += e.value;
      }
    }).observe({ type: 'layout-shift', buffered: true });
  } catch (e) {}
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        window.__perf.longTasks += 1;
        window.__perf.longTaskTime += e.duration;
      }
    }).observe({ type: 'longtask', buffered: true });
  } catch (e) {}
})();
"""

AUDIT_JS = r"""
() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const doc = document.documentElement, body = document.body;
  const out = { viewport: { w: vw, h: vh } };

  const isVisible = (el) => {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return false;
    if (el.closest('.sr-only, .visually-hidden, [hidden]')) return false;
    return true;
  };
  const clsOf = (el) => {
    const c = el.className;
    if (c && typeof c === 'object' && c.baseVal !== undefined) return String(c.baseVal).slice(0, 80);
    return String(c || '').slice(0, 80);
  };
  const desc = (el) => ({
    tag: el.tagName.toLowerCase(),
    cls: clsOf(el),
    id: el.id || '',
    text: (el.getAttribute('aria-label') || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 48),
  });

  // ---------- horizontal overflow ----------
  const scrollW = Math.max(doc.scrollWidth, body ? body.scrollWidth : 0);
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    if (!isVisible(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed') continue;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) {
      let p = el.parentElement, clipped = false;
      while (p && p !== body) {
        const pcs = getComputedStyle(p);
        if (['auto', 'scroll', 'hidden', 'clip'].includes(pcs.overflowX)) { clipped = true; break; }
        p = p.parentElement;
      }
      if (clipped) continue;
      offenders.push(Object.assign(desc(el), { left: Math.round(r.left), right: Math.round(r.right), w: Math.round(r.width) }));
    }
  }
  out.overflow = { scrollWidth: scrollW, delta: scrollW - vw, offenderCount: offenders.length, offenders: offenders.slice(0, 10) };

  // ---------- tap targets ----------
  const sel = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [role="button"], [role="link"], [role="tab"], [role="menuitem"], label[for]';
  const targets = [];
  for (const el of document.querySelectorAll(sel)) {
    if (!isVisible(el)) continue;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const inlineLink = el.tagName === 'A' && el.closest('p, li, .prose, .rich-text') && cs.display === 'inline';
    targets.push({ w: Math.round(r.width), h: Math.round(r.height), min: Math.round(Math.min(r.width, r.height)), inline: !!inlineLink, d: desc(el) });
  }
  const under44 = targets.filter(t => !t.inline && t.min < 44);
  const under24 = targets.filter(t => !t.inline && t.min < 24);
  out.tapTargets = {
    total: targets.length,
    under44: under44.length,
    under24: under24.length,
    worst: under44.sort((a, b) => a.min - b.min).slice(0, 12).map(t => ({ min: t.min, w: t.w, h: t.h, tag: t.d.tag, cls: t.d.cls, text: t.d.text })),
  };

  // ---------- tiny fonts ----------
  const parseRgb = (s) => {
    const m = String(s).match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s\/]+/).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const contrast = (a, b) => { const l1 = lum(a), l2 = lum(b); const hi = Math.max(l1, l2), lo = Math.min(l1, l2); return (hi + 0.05) / (lo + 0.05); };
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });

  const bgCache = new Map();
  const effectiveBg = (el) => {
    if (bgCache.has(el)) return bgCache.get(el);
    let node = el, complex = false;
    let acc = { r: 0, g: 0, b: 0, a: 0 };  // accumulated overlay from the element upward
    let opaque = null;
    while (node && node.nodeType === 1) {
      const cs = getComputedStyle(node);
      const c = parseRgb(cs.backgroundColor);
      // An image on this layer is only relevant if nothing opaque covers it yet.
      if (cs.backgroundImage && cs.backgroundImage !== 'none') { complex = true; break; }
      if (c && c.a > 0) {
        // composite the accumulated overlay on top of this layer
        const under = { r: c.r, g: c.g, b: c.b, a: 1 };
        const aTop = acc.a;
        acc = {
          r: acc.r * aTop + under.r * (1 - aTop),
          g: acc.g * aTop + under.g * (1 - aTop),
          b: acc.b * aTop + under.b * (1 - aTop),
          a: aTop + (1 - aTop) * c.a,
        };
        if (c.a >= 0.99) { opaque = { r: acc.r, g: acc.g, b: acc.b, a: 1 }; break; }
      }
      node = node.parentElement;
    }
    let res;
    if (complex) res = { bg: { r: 255, g: 255, b: 255, a: 1 }, complex: true };
    else if (opaque) res = { bg: opaque, complex: false };
    else {
      // nothing opaque: composite what we have over white
      const aTop = acc.a;
      res = { bg: { r: acc.r * aTop + 255 * (1 - aTop), g: acc.g * aTop + 255 * (1 - aTop), b: acc.b * aTop + 255 * (1 - aTop), a: 1 }, complex: false };
    }
    bgCache.set(el, res);
    return res;
  };

  const textEls = [];
  for (const el of document.querySelectorAll('body *')) {
    if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'OPTION', 'SVG', 'PATH', 'TITLE'].includes(el.tagName)) continue;
    if (!isVisible(el)) continue;
    const hasText = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    if (hasText) textEls.push(el);
  }
  const tiny = [], contrastFails = [];
  let contrastChecked = 0, contrastSkipped = 0;
  for (const el of textEls) {
    const cs = getComputedStyle(el);
    const fs = parseFloat(cs.fontSize);
    const txt = Array.from(el.childNodes).filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join(' ').replace(/\s+/g, ' ').slice(0, 40);
    if (fs < 13) tiny.push({ px: Math.round(fs * 10) / 10, tag: el.tagName.toLowerCase(), cls: clsOf(el), text: txt });
    const fg = parseRgb(cs.color);
    const { bg, complex } = effectiveBg(el);
    if (!fg || complex) { contrastSkipped++; continue; }
    const eff = fg.a < 1 ? blend(fg, bg) : fg;
    const ratio = contrast(eff, bg);
    const bold = parseInt(cs.fontWeight, 10) >= 700;
    const large = fs >= 24 || (fs >= 18.66 && bold);
    const need = large ? 3 : 4.5;
    contrastChecked++;
    if (ratio + 0.02 < need) {
      contrastFails.push({ ratio: Math.round(ratio * 100) / 100, need, px: Math.round(fs * 10) / 10, fg: cs.color, bg: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})`, tag: el.tagName.toLowerCase(), cls: clsOf(el), text: txt });
    }
  }
  out.fonts = { tinyCount: tiny.length, tiny: tiny.slice(0, 10), sizes: Array.from(new Set(textEls.map(e => Math.round(parseFloat(getComputedStyle(e).fontSize) * 10) / 10))).sort((a, b) => a - b) };
  out.contrast = { checked: contrastChecked, skippedComplexBg: contrastSkipped, failCount: contrastFails.length, fails: contrastFails.sort((a, b) => a.ratio - b.ratio).slice(0, 12) };

  // ---------- static accessibility checks ----------
  const imgs = Array.from(document.querySelectorAll('img'));
  const noAlt = imgs.filter(i => !i.hasAttribute('alt')).map(i => ({ src: i.getAttribute('src'), cls: clsOf(i) }));
  const emptyAlt = imgs.filter(i => i.getAttribute('alt') === '').length;
  const inputs = Array.from(document.querySelectorAll('input:not([type="hidden"]), select, textarea')).filter(isVisible);
  const unlabeled = inputs.filter(el => {
    if (el.labels && el.labels.length) return false;
    if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.getAttribute('title')) return false;
    return true;
  }).map(el => ({ tag: el.tagName.toLowerCase(), type: el.type || '', name: el.name || '', id: el.id || '', ph: el.placeholder || '' }));
  const clickables = Array.from(document.querySelectorAll('a[href], button, [role="button"]')).filter(isVisible);
  const nameless = clickables.filter(el => {
    const t = (el.textContent || '').trim();
    if (t) return false;
    if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.getAttribute('title')) return false;
    if (el.querySelector('img[alt]:not([alt=""])')) return false;
    return true;
  }).map(el => desc(el));
  const headings = Array.from(document.querySelectorAll('h1,h2,h3,h4,h5,h6')).filter(isVisible).map(h => ({ lvl: parseInt(h.tagName[1], 10), text: (h.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 50) }));
  const skips = [];
  for (let i = 1; i < headings.length; i++) if (headings[i].lvl - headings[i - 1].lvl > 1) skips.push(`${headings[i - 1].lvl}->${headings[i].lvl} (${headings[i].text})`);
  const ids = Array.from(document.querySelectorAll('[id]')).map(e => e.id);
  const dupIds = ids.filter((id, i) => ids.indexOf(id) !== i);
  const viewportMeta = document.querySelector('meta[name="viewport"]');
  out.a11y = {
    lang: doc.getAttribute('lang'), dir: doc.getAttribute('dir'),
    title: document.title, titleLength: document.title.length,
    skipLink: !!document.querySelector('.skip-link, a[href="#main"]'),
    mainLandmark: !!document.querySelector('main'),
    h1Count: headings.filter(h => h.lvl === 1).length,
    headings: headings.slice(0, 14), headingSkips: skips,
    images: { total: imgs.length, missingAlt: noAlt.length, missingAltSamples: noAlt.slice(0, 5), decorativeAlt: emptyAlt },
    inputs: { total: inputs.length, unlabeled: unlabeled.length, unlabeledSamples: unlabeled.slice(0, 6) },
    clickables: { total: clickables.length, nameless: nameless.length, namelessSamples: nameless.slice(0, 6) },
    duplicateIds: Array.from(new Set(dupIds)).slice(0, 8),
    viewportMeta: viewportMeta ? viewportMeta.getAttribute('content') : null,
    zoomBlocked: viewportMeta ? /user-scalable\s*=\s*no|maximum-scale\s*=\s*1(\.0)?\b/.test(viewportMeta.getAttribute('content') || '') : false,
    ariaLiveCount: document.querySelectorAll('[aria-live], [role="alert"], [role="status"]').length,
  };

  // ---------- performance ----------
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const paints = performance.getEntriesByType('paint');
  const fcp = (paints.find(p => p.name === 'first-contentful-paint') || {}).startTime || 0;
  const resources = performance.getEntriesByType('resource');
  const byType = {};
  const big = [];
  let totalTransfer = 0, totalDecoded = 0;
  for (const r of resources) {
    const t = r.initiatorType || 'other';
    if (!byType[t]) byType[t] = { count: 0, transfer: 0, decoded: 0 };
    byType[t].count += 1; byType[t].transfer += r.transferSize || 0; byType[t].decoded += r.decodedBodySize || 0;
    totalTransfer += r.transferSize || 0; totalDecoded += r.decodedBodySize || 0;
    big.push({ name: r.name.replace(location.origin, ''), type: t, transfer: r.transferSize || 0, decoded: r.decodedBodySize || 0, ms: Math.round(r.duration), enc: r.contentEncoding || (r.responseStatus ? '' : '') });
  }
  big.sort((a, b) => b.transfer - a.transfer);
  const navTransfer = nav.transferSize || 0, navDecoded = nav.decodedBodySize || 0;
  const fontsLoaded = resources.filter(r => /\/fonts\/|\.woff2?(\?|$)/.test(r.name)).map(r => r.name.split('/').pop().split('?')[0]);
  out.perf = {
    ttfb: Math.round((nav.responseStart || 0) - (nav.startTime || 0)),
    dns: Math.round((nav.domainLookupEnd || 0) - (nav.domainLookupStart || 0)),
    domContentLoaded: Math.round(nav.domContentLoadedEventEnd || 0),
    load: Math.round(nav.loadEventEnd || 0),
    fcp: Math.round(fcp),
    lcp: Math.round((window.__perf && window.__perf.lcp) || 0),
    lcpTag: (window.__perf && window.__perf.lcpTag) || '',
    cls: Math.round(((window.__perf && window.__perf.cls) || 0) * 1000) / 1000,
    longTasks: (window.__perf && window.__perf.longTasks) || 0,
    longTaskTime: Math.round((window.__perf && window.__perf.longTaskTime) || 0),
    docTransfer: navTransfer, docDecoded: navDecoded,
    resources: resources.length, totalTransfer: totalTransfer + navTransfer, totalDecoded: totalDecoded + navDecoded,
    byType, largest: big.slice(0, 10), fontsLoaded,
    stylesheets: document.querySelectorAll('link[rel="stylesheet"]').length,
    scripts: document.querySelectorAll('script[src]').length,
    domNodes: document.getElementsByTagName('*').length,
  };

  // ---------- design tokens actually used ----------
  const csBody = getComputedStyle(body);
  const csHtml = getComputedStyle(doc);
  out.design = {
    bodyFont: csBody.fontFamily.slice(0, 120),
    bodyFontSize: csBody.fontSize,
    bodyBg: csBody.backgroundColor,
    bodyColor: csBody.color,
    htmlBg: csHtml.backgroundColor,
    theme: doc.getAttribute('data-theme') || '',
    borderRadiusSamples: Array.from(document.querySelectorAll('.btn, .card, .input')).slice(0, 4).map(e => getComputedStyle(e).borderRadius),
  };
  return out;
}
"""

PAGES = [
    # key, path template, role
    ("home", "/", "anon"),
    ("catalog", "/exams/", "anon"),
    ("exam_detail", "/exams/riazi-omomi-2-moshtaq/", "anon"),
    ("login", "/login/", "anon"),
    ("register", "/register/", "anon"),
    ("verify", "/verify/", "anon"),
    ("dashboard", "/dashboard/", "student0"),
    ("results", "/results/", "student0"),
    ("result_detail", "/results/{student0_result}/", "student0"),
    ("notifications", "/notifications/", "student0"),
    ("settings", "/settings/", "student0"),
    ("take_exam", "/exams/benchmark-exam-2000/take/", "student0"),
    ("take_exam_full", "/exams/{full_exam_slug}/take/", "student1"),
    ("teacher_dashboard", "/teacher/", "teacher"),
    ("teacher_builder", "/teacher/exams/new/", "teacher"),
    ("teacher_manage", "/teacher/exams/riazi-omomi-2-moshtaq/manage/", "teacher"),
    ("teacher_questions", "/teacher/questions/", "teacher"),
    ("teacher_classes", "/teacher/classes/", "teacher"),
]

DARK_PAGES = {"home", "catalog", "exam_detail", "dashboard", "result_detail", "take_exam_full", "teacher_dashboard", "teacher_builder"}
CSS_COVERAGE_PAGES = {"home", "catalog", "exam_detail", "dashboard", "take_exam_full", "teacher_dashboard", "teacher_builder"}


def load_sessions():
    manifest = json.loads((DATA_DIR / "seed_manifest.json").read_text(encoding="utf-8"))
    return {
        "anon": None,
        "student0": manifest["students"][0]["session"],
        "student1": manifest["students"][1]["session"],
        "teacher": manifest["demo"]["teacher_session"],
        "student0_result": manifest["students"][0]["result_attempt"],
        "full_exam_slug": manifest["full_exam_slug"],
    }


def run_audit(base_url, quick=False, use_axe=True, only=None, merge=False):
    sessions = load_sessions()
    axe_source = AXE_PATH.read_text(encoding="utf-8") if (use_axe and AXE_PATH.exists()) else None
    runs = []
    started = time.time()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-gpu", "--disable-dev-shm-usage", "--no-first-run"],
        )

        def make_context(vp_name, theme, role):
            vp = VIEWPORTS[vp_name]
            ctx = browser.new_context(
                viewport={"width": vp["width"], "height": vp["height"]},
                device_scale_factor=1,
                is_mobile=vp["mobile"],
                has_touch=vp["mobile"],
                locale="fa-IR",
                timezone_id="Asia/Tehran",
                color_scheme="dark" if theme == "dark" else "light",
            )
            ctx.add_init_script("try{localStorage.setItem('ario-theme','%s')}catch(e){}" % theme)
            ctx.add_init_script(INIT_SCRIPT)
            session = sessions.get(role)
            if session:
                ctx.add_cookies([
                    {"name": "sessionid", "value": session, "domain": "127.0.0.1", "path": "/", "httpOnly": True},
                ])
            return ctx

        def audit_one(key, path, role, vp_name, theme, shot=False, coverage=False, axe=True):
            ctx = make_context(vp_name, theme, role)
            page = ctx.new_page()
            console_errors, page_errors, failed = [], [], []
            page.on("console", lambda m: console_errors.append(m.text[:300]) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)[:300]))
            page.on("requestfailed", lambda r: failed.append({"url": r.url.replace(base_url, ""), "err": str(r.failure)[:120]}))

            cdp = ctx.new_cdp_session(page) if coverage else None
            if coverage:
                cdp.send("DOM.enable")
                cdp.send("CSS.enable")
                cdp.send("CSS.startRuleUsageTracking")

            t0 = time.time()
            resp = page.goto(base_url + path, wait_until="load", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            page.wait_for_timeout(700)
            wall_ms = round((time.time() - t0) * 1000)

            rec = {
                "page": key, "path": path, "role": role, "viewport": vp_name, "theme": theme,
                "status": resp.status if resp else None, "wall_ms": wall_ms,
                "headers": {},
                "console_errors": console_errors[:8], "page_errors": page_errors[:8], "failed_requests": failed[:8],
            }
            if resp:
                h = resp.headers
                rec["headers"] = {k: h.get(k) for k in ("content-encoding", "cache-control", "content-type", "server", "content-security-policy", "strict-transport-security", "x-frame-options") if h.get(k) is not None}
            # Scroll through the page once so sections deferred with content-visibility:auto
            # are rendered before styles are measured (Chromium returns UA defaults for skipped
            # subtrees). The override keeps them rendered while the audit script measures styles.
            try:
                page.add_style_tag(content=".home-defer{content-visibility:visible !important;}")
                page.evaluate(
                    """async () => {
                        const step = Math.max(300, window.innerHeight * 0.9);
                        const h = document.documentElement.scrollHeight;
                        for (let y = 0; y <= h; y += step) {
                            window.scrollTo(0, y);
                            await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        }
                        window.scrollTo(0, 0);
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                    }"""
                )
            except Exception:
                pass
            try:
                rec["audit"] = page.evaluate(AUDIT_JS)
            except Exception as e:
                rec["audit_error"] = str(e)[:300]

            if coverage and cdp:
                try:
                    usage = cdp.send("CSS.stopRuleUsageTracking").get("ruleUsage", [])
                    by_sheet = {}
                    for u in usage:
                        sid = u["styleSheetId"]
                        entry = by_sheet.setdefault(sid, {"used": 0, "total": 0, "ranges": []})
                        entry["ranges"].append((u["startOffset"], u["endOffset"], u["used"]))
                    total_chars = used_chars = 0
                    for sid, entry in by_sheet.items():
                        try:
                            text = cdp.send("CSS.getStyleSheetText", {"styleSheetId": sid})["text"]
                        except Exception:
                            continue
                        entry["total"] = len(text)
                        merged = []
                        for s, e, used in sorted(entry["ranges"]):
                            if not used:
                                continue
                            if merged and s <= merged[-1][1]:
                                merged[-1][1] = max(merged[-1][1], e)
                            else:
                                merged.append([s, e])
                        entry["used"] = sum(e - s for s, e in merged)
                        total_chars += entry["total"]
                        used_chars += entry["used"]
                    rec["css_coverage"] = {"sheets": len(by_sheet), "total_chars": total_chars, "used_chars": used_chars,
                                           "used_pct": round(used_chars / total_chars * 100, 1) if total_chars else None}
                except Exception as e:
                    rec["css_coverage_error"] = str(e)[:200]

            if axe and axe_source:
                try:
                    page.add_script_tag(content=axe_source)
                    res = page.evaluate(
                        """async () => {
                          const r = await axe.run(document, {
                            runOnly: { type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice'] },
                            resultTypes: ['violations']
                          });
                          return r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, count: v.nodes.length,
                            targets: v.nodes.slice(0, 3).map(n => n.target.join(' ')) }));
                        }"""
                    )
                    rec["axe"] = res
                except Exception as e:
                    rec["axe_error"] = str(e)[:200]

            if shot:
                theme_suffix = "" if theme == "light" else f"_{theme}"
                name = f"{key}_{vp_name}{theme_suffix}.png"
                try:
                    page.screenshot(path=str(SHOT_DIR / name), full_page=True)
                    rec["screenshot"] = name
                except Exception as e:
                    rec["screenshot_error"] = str(e)[:200]
            ctx.close()
            return rec

        selected = [pg for pg in PAGES if (only is None or pg[0] in only)]
        total = 0
        for key, path_tpl, role in selected:
            path = path_tpl.format(student0_result=sessions["student0_result"], full_exam_slug=sessions["full_exam_slug"])
            for vp_name in VIEWPORTS:
                if quick and vp_name not in {"mobile_m", "desktop"}:
                    continue
                shot = vp_name in {"mobile_m", "desktop"} or (vp_name == "tablet" and key in {"home", "catalog", "exam_detail", "dashboard", "take_exam_full", "teacher_dashboard"})
                rec = audit_one(key, path, role, vp_name, "light", shot=shot, coverage=(vp_name == "desktop" and key in CSS_COVERAGE_PAGES), axe=True)
                runs.append(rec)
                total += 1
                print(f"[{total}] {key} @ {vp_name} -> {rec['status']} load={rec.get('audit', {}).get('perf', {}).get('load')}ms "
                      f"overflow={rec.get('audit', {}).get('overflow', {}).get('delta')} axe={len(rec.get('axe', []))} "
                      f"console_err={len(rec['console_errors'])} page_err={len(rec['page_errors'])}", flush=True)

            # dark theme at desktop for key pages
            if key in DARK_PAGES and not quick:
                rec = audit_one(key, path, role, "desktop", "dark", shot=True, axe=False)
                runs.append(rec)
                total += 1
                print(f"[{total}] {key} @ desktop/dark -> {rec['status']}", flush=True)

        browser.close()

    out_path = RAW_DIR / "browser_audit.json"
    if merge and out_path.exists():
        old = json.loads(out_path.read_text(encoding="utf-8"))
        fresh_keys = {(r["page"], r["viewport"], r["theme"]) for r in runs}
        merged = [r for r in old.get("runs", []) if (r["page"], r["viewport"], r["theme"]) not in fresh_keys]
        runs = merged + runs
        runs.sort(key=lambda r: ([pg[0] for pg in PAGES].index(r["page"]) if r["page"] in [pg[0] for pg in PAGES] else 99, list(VIEWPORTS).index(r["viewport"]) if r["viewport"] in VIEWPORTS else 99, r["theme"]))
    out = {"meta": {"base_url": base_url, "started": started, "duration_s": round(time.time() - started, 1), "runs": len(runs)}, "runs": runs}
    out_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"saved {out_path} ({out_path.stat().st_size / 1e6:.2f} MB), {len(runs)} runs in {out['meta']['duration_s']}s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", nargs="?", default="http://127.0.0.1:8030")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--no-axe", action="store_true")
    parser.add_argument("--only", default="")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    only = set(args.only.split(",")) if args.only else None
    run_audit(args.base_url.rstrip("/"), quick=args.quick, use_axe=not args.no_axe, only=only, merge=args.merge)
