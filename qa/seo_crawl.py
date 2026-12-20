"""Local SEO crawl for Ario Exam (run against a local server, e.g. port 8010).

Usage:
    python qa/seo_crawl.py [--base http://127.0.0.1:8010] [--json out.json]
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup

PUBLIC_PAGES = [
    "/",
    "/exams/",
    "/exams/?page=2",
    "/exams/?subject=math",
    "/exams/?sort=popular",
    "/exams/?q=python",
    "/exams/riazi-omomi-2-moshtaq/",
    "/exams/amar-va-ehtemal-karbordi/",
    "/exams/zaban-takhasosi-term-gozashte/",
    "/exams/?saved=1",
    "/verify/",
    "/verify/?code=ABCDEFGHJK",
    "/login/",
    "/register/",
    "/forgot-password/",
    "/this-page-does-not-exist-404/",
]
NON_HTML = ["/robots.txt", "/sitemap.xml", "/site.webmanifest", "/healthz/", "/readyz/"]
PRIVATE_EXPECT_NOINDEX = ["/login/", "/register/", "/forgot-password/", "/verify/?code=ABCDEFGHJK", "/exams/zaban-takhasosi-term-gozashte/", "/exams/?q=python", "/exams/?saved=1", "/this-page-does-not-exist-404/"]


def analyze_page(base, path):
    url = base + path
    resp = requests.get(url, timeout=20, allow_redirects=False)
    info = {
        "path": path,
        "status": resp.status_code,
        "location": resp.headers.get("Location"),
        "content_type": resp.headers.get("Content-Type", ""),
        "bytes": len(resp.content),
        "issues": [],
    }
    if "html" not in info["content_type"]:
        return info, None
    soup = BeautifulSoup(resp.text, "html.parser")
    issues = info["issues"]

    def text_of(sel, attr="content"):
        el = soup.select_one(sel)
        return (el.get(attr) or "").strip() if el else ""

    info["title"] = text_of("title", None) if soup.title else ""
    info["title"] = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    info["description"] = text_of('meta[name="description"]')
    info["robots"] = text_of('meta[name="robots"]')
    canonical = soup.select_one('link[rel="canonical"]')
    info["canonical"] = canonical.get("href", "") if canonical else ""
    info["lang"] = soup.html.get("lang") if soup.html else ""
    info["dir"] = soup.html.get("dir") if soup.html else ""
    info["viewport"] = bool(soup.select_one('meta[name="viewport"]'))
    info["og"] = {
        "title": text_of('meta[property="og:title"]'),
        "description": text_of('meta[property="og:description"]'),
        "url": text_of('meta[property="og:url"]'),
        "image": text_of('meta[property="og:image"]'),
        "type": text_of('meta[property="og:type"]'),
        "locale": text_of('meta[property="og:locale"]'),
    }
    info["twitter"] = {
        "card": text_of('meta[name="twitter:card"]'),
        "title": text_of('meta[name="twitter:title"]'),
        "description": text_of('meta[name="twitter:description"]'),
        "image": text_of('meta[name="twitter:image"]'),
    }
    info["x_robots"] = resp.headers.get("X-Robots-Tag", "")

    headings = [(h.name, h.get_text(" ", strip=True)) for h in soup.find_all(re.compile(r"^h[1-6]$"))]
    info["headings"] = headings
    info["h1_count"] = sum(1 for tag, _ in headings if tag == "h1")
    if info["h1_count"] != 1:
        issues.append(f"h1 count = {info['h1_count']}")
    if headings and headings[0][0] != "h1":
        issues.append(f"first heading is <{headings[0][0]}> before <h1>")
    levels = [int(tag[1]) for tag, _ in headings]
    for prev, cur in zip(levels, levels[1:]):
        if cur > prev + 1:
            issues.append(f"heading level jump h{prev} -> h{cur}")

    imgs = soup.find_all("img")
    info["img_count"] = len(imgs)
    info["img_missing_alt"] = [str(i.get("src")) for i in imgs if i.get("alt") is None]
    info["img_missing_dims"] = [str(i.get("src")) for i in imgs if not (i.get("width") and i.get("height"))]
    for src in info["img_missing_alt"]:
        issues.append(f"img missing alt: {src}")
    for src in info["img_missing_dims"]:
        issues.append(f"img missing width/height: {src}")

    ld_blocks = soup.find_all("script", attrs={"type": "application/ld+json"})
    info["jsonld"] = []
    for block in ld_blocks:
        raw = block.string or block.get_text() or ""
        try:
            data = json.loads(raw)
            def types(node):
                out = []
                if isinstance(node, dict):
                    t = node.get("@type")
                    if isinstance(t, list):
                        out.extend(t)
                    elif t:
                        out.append(t)
                    for key in ("@graph", "mainEntity", "breadcrumb", "itemListElement", "item", "author", "provider"):
                        if key in node:
                            out.extend(types(node[key]))
                elif isinstance(node, list):
                    for item in node:
                        out.extend(types(item))
                return out
            info["jsonld"].append({"ok": True, "types": sorted(set(types(data))), "top": (data.get("@type") if isinstance(data, dict) else "list")})
        except Exception as error:
            info["jsonld"].append({"ok": False, "error": str(error)})
            issues.append(f"invalid JSON-LD: {error}")

    if info["robots"] and "noindex" in info["robots"]:
        if path not in PRIVATE_EXPECT_NOINDEX:
            issues.append(f"unexpected noindex on {path}: {info['robots']}")
    elif path in PRIVATE_EXPECT_NOINDEX:
        issues.append(f"missing noindex on private page {path} (robots='{info['robots']}')")

    # Unlabelled form controls (accessibility / semantic quality)
    labels_for = {l.get("for") for l in soup.find_all("label") if l.get("for")}
    unlabeled = []
    for control in soup.find_all(["input", "select", "textarea"]):
        if control.get("type") in {"hidden", "submit", "button", "image"}:
            continue
        if control.get("aria-label") or control.get("aria-labelledby") or control.get("title"):
            continue
        if control.get("id") and control.get("id") in labels_for:
            continue
        if control.find_parent("label"):
            continue
        unlabeled.append(control.get("name") or control.get("id") or str(control)[:40])
    info["unlabeled_controls"] = unlabeled
    for item in unlabeled:
        issues.append(f"form control without label: {item}")

    # Links
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = urljoin(url, href)
        if urlparse(absolute).netloc == urlparse(base).netloc:
            links.append(urldefrag(absolute)[0])
    info["internal_links"] = sorted(set(links))
    return info, soup


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8010")
    parser.add_argument("--json", default="")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    results = {}
    all_links = set()
    for path in PUBLIC_PAGES:
        info, _ = analyze_page(base, path)
        results[path] = info
        for link in info.get("internal_links", []):
            all_links.add(link)

    print("=" * 78)
    print("PAGE META SUMMARY")
    print("=" * 78)
    for path in PUBLIC_PAGES:
        info = results[path]
        print(f"\n{path}  ->  {info['status']}")
        if "title" not in info:
            if info.get("location"):
                print(f"  redirect -> {info['location']}")
            continue
        print(f"  title ({len(info['title'])}): {info['title']}")
        print(f"  desc  ({len(info['description'])}): {info['description'][:110]}")
        print(f"  robots: {info['robots']!r}  |  canonical: {info['canonical'] or '-'}")
        print(f"  og: {info['og']['type']} | locale={info['og']['locale'] or '-'} | image={info['og']['image'] or '-'}")
        print(f"  twitter: card={info['twitter']['card'] or '-'} title={'yes' if info['twitter']['title'] else 'no'} image={'yes' if info['twitter']['image'] else 'no'}")
        print(f"  headings: {[t for t, _ in info['headings'][:6]]} (h1={info['h1_count']})")
        print(f"  jsonld: {info['jsonld']}")
        print(f"  imgs={info['img_count']} missing_alt={len(info['img_missing_alt'])} missing_dims={len(info['img_missing_dims'])}")
        if info["issues"]:
            print("  ISSUES:")
            for issue in info["issues"]:
                print(f"    - {issue}")

    # Duplicate title/description across canonical indexable pages
    # (pages canonicalised to another URL are variants, not separate pages).
    print("\n" + "=" * 78)
    print("DUPLICATES (self-canonical indexable pages)")
    print("=" * 78)
    indexable = {}
    variants = []
    for path, info in results.items():
        if info.get("status") != 200 or "noindex" in info.get("robots", ""):
            continue
        canonical = info.get("canonical", "")
        if canonical and not canonical.endswith(path):
            variants.append((path, canonical))
            continue
        indexable[path] = info
    for path, canonical in variants:
        print(f"  canonicalised variant: {path} -> {canonical}")
    for key in ("title", "description"):
        counter = Counter(i.get(key, "") for i in indexable.values())
        for value, count in counter.items():
            if count > 1 and value:
                pages = [p for p, i in indexable.items() if i.get(key) == value]
                print(f"  duplicate {key} x{count}: {pages} -> {value[:70]}")

    print("\n" + "=" * 78)
    print("NON-HTML ENDPOINTS")
    print("=" * 78)
    for path in NON_HTML:
        resp = requests.get(base + path, timeout=20)
        print(f"  {path}: {resp.status_code} {resp.headers.get('Content-Type')} {len(resp.content)} bytes X-Robots={resp.headers.get('X-Robots-Tag','-')}")

    print("\n" + "=" * 78)
    print("INTERNAL LINK CHECK")
    print("=" * 78)
    broken = []
    redirects = []
    checked = {}
    for link in sorted(all_links):
        path = link[len(base):] if link.startswith(base) else link
        if path.startswith(("/static/", "/media/")):
            continue
        try:
            r = requests.get(link, timeout=15, allow_redirects=False)
        except Exception as error:
            broken.append((link, str(error)))
            continue
        checked[link] = r.status_code
        if r.status_code >= 400:
            broken.append((link, r.status_code))
        elif r.status_code in (301, 302, 303, 307, 308):
            target = urljoin(link, r.headers.get("Location", ""))
            final = requests.get(target, timeout=15, allow_redirects=False)
            redirects.append((path, r.status_code, target.replace(base, ""), final.status_code))
    print(f"  unique internal links: {len(checked)} | broken: {len(broken)} | redirects: {len(redirects)}")
    for link, code in broken:
        print(f"  BROKEN {code}: {link}")
    for path, code, target, final in redirects:
        print(f"  REDIRECT {code}: {path} -> {target} ({final})")

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=2)
        print("\nJSON written to", args.json)


if __name__ == "__main__":
    main()
