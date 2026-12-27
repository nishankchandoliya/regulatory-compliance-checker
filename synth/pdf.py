"""Prints the html documents to pdf with the chromium that playwright brings

The browser lives in data/cache/playwright (make synth-setup). Its version belongs to the playwright version,
so the same command gives the same files. The only thing that changes is the time inside the pdf, it is
replaced by a fixed one
"""
import hashlib
import os
import re

from src.config import ROOT

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / "data" / "cache" / "playwright"))

def fixed_time(pdf):
    # same length as before, the positions inside a pdf must not move
    return re.sub(rb"(/(?:Creation|Mod)Date \(D:)\d{14}", rb"\g<1>20260101000000", pdf)


def make_pdfs(rows, out):
    from playwright.sync_api import sync_playwright
    folder = out / "pdf"
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for r in rows:
            page.goto((out / "html" / f"{r['doc_id']}.html").as_uri())
            pdf = fixed_time(page.pdf(prefer_css_page_size=True))
            path = folder / f"{r['doc_id']}.pdf"
            path.write_bytes(pdf)
            r["file"], r["sha256"] = str(path.relative_to(ROOT)), hashlib.sha256(pdf).hexdigest()
        browser.close()
