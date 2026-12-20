"""Playwright screenshot helper for manual visual QA.

Usage:
    python qa/screenshot.py <url> <outfile> <width> <height> [full] [dark]

Relative output names are written to ``qa/screenshots/`` (git-ignored).
Requires the optional ``playwright`` package and a local server on the given URL.
"""
import os
import sys

from playwright.sync_api import sync_playwright

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")


def main():
    if len(sys.argv) < 5:
        print(__doc__.strip())
        return 1
    url, out, width, height = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    flags = sys.argv[5:]
    full = "full" in flags
    dark = "dark" in flags
    if not os.path.isabs(out) and not out.startswith("qa/"):
        os.makedirs(OUT_DIR, exist_ok=True)
        out = os.path.join(OUT_DIR, out)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(
            viewport={"width": width, "height": height},
            locale="fa-IR",
            reduced_motion="reduce",
            color_scheme="dark" if dark else "light",
        )
        ctx.add_init_script(
            "try{localStorage.setItem('ario-theme','%s')}catch(e){}"
            % ("dark" if dark else "light")
        )
        page = ctx.new_page()
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(350)
        page.screenshot(path=out, full_page=full)
        browser.close()
    print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
