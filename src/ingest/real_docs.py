# gets the public lender documents listed in data/real_docs.csv into data/raw/real/ (never committed)
# a row without a sha256 is new: the hash is filled in. later runs must get the same bytes, if a
# lender changed its file we say so and keep going, the row is not touched
import csv
import sys
import time
from datetime import date

import httpx

from src.config import ROOT
from src.ingest.download import sha256_bytes

LIST = ROOT / "data" / "real_docs.csv"
RAW = ROOT / "data" / "raw" / "real"
COLUMNS = ["doc_id", "lender", "lender_type", "doc_type", "product", "template", "state", "digital",
           "loan_id", "url", "download_date", "sha256", "bytes"]


def read_list():
    with open(LIST, newline="") as f:
        return list(csv.DictReader(f))

def write_list(rows):
    with open(LIST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)



def pdf_path(row):
    return RAW / f"{row['doc_id']}.pdf"

def main():
    rows = read_list()
    RAW.mkdir(parents=True, exist_ok=True)
    problems = []
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}, timeout=60, follow_redirects=True) as client:
        for r in rows:
            path = pdf_path(r)
            if not path.exists():
                try:
                    data = client.get(r["url"]).raise_for_status().content
                except httpx.HTTPError as e:
                    problems.append(f"{r['doc_id']}: {e!r}")
                    continue
                time.sleep(1)      #be gentle with the lender's site
                if not data.startswith(b"%PDF"):
                    problems.append(f"{r['doc_id']}: the link does not give a pdf")
                    continue
                if r["sha256"] and sha256_bytes(data) != r["sha256"]:
                    problems.append(f"{r['doc_id']}: the lender changed the file, hash is different")
                    continue
                path.write_bytes(data)
                if not r["sha256"]:
                    r["download_date"] = date.today().isoformat()
            data = path.read_bytes()
            digest = sha256_bytes(data)
            if r["sha256"] and r["sha256"] != digest:
                problems.append(f"{r['doc_id']}: the file on disk does not match its hash")
                continue
            r["sha256"], r["bytes"] = digest, len(data)

    write_list(rows)
    print(f"{len(rows) - len(problems)} of {len(rows)} documents ok")
    if problems:
        sys.exit("\n".join(problems))

if __name__ == "__main__":
    main()
