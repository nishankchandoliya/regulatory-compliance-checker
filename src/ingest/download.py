# gets every RBI text listed in configs/rbi_sources.yaml into data/raw/rbi/<version_tag>/
# and keeps data/manifest.csv in step
#  - main text: the html page. we keep only the block with the direction text, because the rest
#    of the page (scripts, cookies) changes on every load and would change the hash
#  - pdfs: rbidocs answers scripts with a bot check page, so the user saves them by hand into
#    data/raw/rbi/_inbox/ and we only hash them and move them into place
# a file is never overwritten. same bytes as the manifest -> reuse. different bytes -> new dated
# file and a new manifest row (that is how a silent RBI change shows up)
import argparse
import csv
import hashlib
import sys
import time
from datetime import date
from pathlib import Path

import httpx
import yaml
from bs4 import BeautifulSoup

from src.config import ROOT

SOURCES = ROOT / "configs" / "rbi_sources.yaml"
RAW_DIR = ROOT / "data" / "raw" / "rbi"
INBOX = RAW_DIR / "_inbox"
MANIFEST = ROOT / "data" / "manifest.csv"

COLUMNS = ["file", "short", "direction", "part", "version_tag", "updated_as_on", "effective_date",
           "status", "source_url", "page_url", "download_date", "sha256", "bytes"]
OLD = {"DL", "KFS"}  # replaced by the 28 Nov 2025 directions
HEADERS = {"User-Agent": "Mozilla/5.0 (compliance-checker research script)"}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load_sources():
    with open(SOURCES) as f:
        return yaml.safe_load(f)


def read_manifest():
    if not MANIFEST.exists():
        return []
    with open(MANIFEST, newline="") as f:
        return list(csv.DictReader(f))


def write_manifest(rows):
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: (r["short"], r["version_tag"], r["part"], r["download_date"]))
    with open(MANIFEST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def status_of(doc, docs):
    if doc["short"] in OLD:
        return "withdrawn"
    tags = [d["version_tag"] for d in docs if d["short"] == doc["short"]]
    # tags end in iso dates so max() gives the newest
    return "current" if doc["version_tag"] == max(tags) else "superseded"


def text_block(page_html):
    # the direction sits in the one <tr class="tablecontent2"> cell of the page
    soup = BeautifulSoup(page_html, "lxml")
    cells = soup.select("tr.tablecontent2 > td")
    if len(cells) != 1:
        raise ValueError(f"expected 1 text cell, found {len(cells)}. did rbi change the page layout?")
    inner = "".join(str(c) for c in cells[0].contents)  # a bare <td> gets dropped by parsers, use a div
    return ('<html><body><div class="rbi-text">\n' + inner + "\n</div></body></html>\n").encode("utf-8")


def fetch_page(client, url):
    for attempt in range(4):
        try:
            r = client.get(url)
            r.raise_for_status()
            return text_block(r.text)
        except (httpx.HTTPError, ValueError) as e:
            if attempt == 3:
                raise
            print(f"  retry {attempt + 1} for {url}: {e}")
            time.sleep(2 ** attempt * 2)


def store(rows, doc, docs, part, url, folder, fname, data, today):
    # writes data to folder/fname unless the manifest already has these bytes. returns new/reused/changed
    path = folder / fname
    rel = str(path.relative_to(ROOT))
    digest = sha256_bytes(data)
    known = [r for r in rows if r["version_tag"] == doc["version_tag"] and r["part"] == part]

    if any(r["sha256"] == digest for r in known):
        hit = next(r for r in known if r["sha256"] == digest)
        hit_path = ROOT / hit["file"]
        if not hit_path.exists():  # fresh clone: same bytes as recorded, put the file back
            hit_path.parent.mkdir(parents=True, exist_ok=True)
            hit_path.write_bytes(data)
        return "reused"

    result = "new"
    if known or path.exists():
        # bytes differ from what we have: keep both, never overwrite
        path = folder / f"{path.stem}__{today}{path.suffix}"
        rel = str(path.relative_to(ROOT))
        result = "changed"
        print(f"  WARNING: {doc['version_tag']} {part} differs from the manifest, saved as {rel}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    rows.append({
        "file": rel, "short": doc["short"], "direction": doc["direction"], "part": part,
        "version_tag": doc["version_tag"], "updated_as_on": "", "effective_date": "", "status": "",
        "source_url": url, "page_url": doc["page_url"], "download_date": today,
        "sha256": digest, "bytes": len(data),
    })
    return result


def check_files(rows):
    # every file in the manifest must exist and match its hash
    bad = []
    for r in rows:
        p = ROOT / r["file"]
        if p.exists() and sha256_bytes(p.read_bytes()) != r["sha256"]:
            bad.append(r["file"])
    if bad:
        sys.exit("hash mismatch on disk (someone edited a raw file?): " + ", ".join(bad))


def main(only=None):
    cfg = load_sources()
    docs = cfg["docs"]
    need = set(cfg.get("need_pdfs", []))
    rows = read_manifest()
    check_files(rows)
    today = date.today().isoformat()
    count = {"new": 0, "reused": 0, "changed": 0}
    missing = []

    with httpx.Client(headers=HEADERS, timeout=60, follow_redirects=True) as client:
        for doc in docs:
            tag = doc["version_tag"]
            if only and tag != only:
                continue
            folder = RAW_DIR / tag

            # main text from html. reuse the local copy if it matches the manifest (no network)
            main_rel = f"data/raw/rbi/{tag}/{tag}_main.html"
            main_rows = [r for r in rows if r["file"] == main_rel]
            if main_rows and (ROOT / main_rel).exists():
                count["reused"] += 1
            else:
                print(f"get {tag} html")
                data = fetch_page(client, doc["page_url"])
                time.sleep(1)  # be gentle with rbi
                res = store(rows, doc, docs, "main", doc["page_url"], folder, f"{tag}_main.html", data, today)
                count[res] += 1

            # pdfs: only from the inbox, matched by their original file name
            for part, url in doc.get("pdfs", {}).items():
                fname = f"{tag}_{part}.pdf"
                if (folder / fname).exists() and any(r["file"].endswith(fname) for r in rows):
                    count["reused"] += 1
                    continue
                src = INBOX / Path(url).name
                if not src.exists():
                    if f"{tag}.{part}" in need:
                        missing.append((tag, part, url))
                    continue
                data = src.read_bytes()
                if not data.startswith(b"%PDF"):
                    sys.exit(f"{src} is not a pdf (bot check page saved by mistake?)")
                count[store(rows, doc, docs, part, url, folder, fname, data, today)] += 1

    # dates and status come from the yaml, so a fix there shows up on the next run
    by_tag = {d["version_tag"]: d for d in docs}
    for r in rows:
        d = by_tag.get(r["version_tag"])
        if d:
            r["updated_as_on"] = d.get("updated_as_on", "")
            r["effective_date"] = d.get("effective_date", "")
            r["status"] = status_of(d, docs)
    write_manifest(rows)
    print(f"done: {count['new']} new, {count['reused']} reused, {count['changed']} changed. "
          f"snapshot {cfg['snapshot_date']}")
    if missing:
        print(f"\n{len(missing)} needed pdfs are missing. open each link in a browser and save it into "
              f"{INBOX.relative_to(ROOT)}/")
        print("keep the file name the browser gives it, then run this again:")
        for tag, part, url in missing:
            print(f"  {tag} {part}: {url}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="one version_tag")
    main(ap.parse_args().only)
