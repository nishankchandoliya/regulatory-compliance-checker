"""Saved model answers and parsed documents, so others can rebuild the numbers without any model

python -m eval.export_cache                 writes data/release/cache.tar.gz and its hash
python -m eval.export_cache --unpack FILE   puts it into data/ and checks the hash (make reproduce)

Only things from the synthetic documents, the red-team set, the golden questions, the sql questions and the
RBI texts go in. The 30 documents of real lenders stay out: neither their text nor a prompt with a piece of
it. That is checked by comparing the texts and not by trusting a label
"""
import argparse
import csv
import gzip
import hashlib
import json
import re
import tarfile
from collections import Counter
from pathlib import Path

from src.agent import llm
from src.agent.extract import PARSED
from src.config import ROOT
from src.ingest.real_docs import read_list

DATA = ROOT / "data"
OUT = DATA / "release" / "cache.tar.gz"
HASH = ROOT / "eval" / "release.sha256"
RUNS = DATA / "processed" / "runs"
WORDS = 12       # so many words in a row from a real document are too many to be there by chance


PUBLIC = ("You write test questions", "You answer questions about RBI rules", "You write one PostgreSQL")

def words(text):
    return re.findall(r"\w+", text.lower())

def runs_of(text, n=WORDS):
    w = words(text)
    return {hash(tuple(w[i:i + n])) for i in range(len(w) - n + 1)}

def real_text(parsed=PARSED):
    """(hashes of the real files, word runs of their text without what stands in the RBI texts too)"""
    from src.agent.rules import load_paragraphs
    shas, seen = {d["sha256"] for d in read_list()}, set()
    for sha in shas:
        p = parsed / f"{sha}.json"
        if not p.exists():
            raise SystemExit(f"{sha[:12]} was never parsed, run make extract-real first. Without its text "
                             "nobody can say that a prompt is free of it")
        doc = json.loads(p.read_text())
        for t in (" ".join(b["text"] for b in doc["blocks"]), doc["raw"]):
            seen |= runs_of(t)
    # forms copy sentences of the RBI format. those are public anyway
    for c in load_paragraphs().values():
        seen -= runs_of(c["text"])
    return shas, seen

def own_words():
    """word runs of our own prompts and synthetic documents. they follow the RBI format, so a real form can
    have the same ones"""
    out = set()
    for p in [*(ROOT / "src" / "agent" / "prompts").glob("*.txt"), *(ROOT / "eval" / "prompts").glob("*.txt"),
              ROOT / "configs" / "rules.yaml"]:
        out |= runs_of(p.read_text())
    for sha in known_hashes():
        if (p := PARSED / f"{sha}.json").exists():
            doc = json.loads(p.read_text())
            out |= runs_of(" ".join(b["text"] for b in doc["blocks"])) | runs_of(doc["raw"])
    return out


def why_not(entry, real, own):
    """None when a saved answer may go out, else the reason"""
    req = entry["request"]
    if entry["data"] not in ("synthetic", "public"):
        return "private"
    # the real documents were read as "public". short parts of them have no 12 words in a row that give them
    # away, so of the public calls only questions about the RBI texts and the loan data may go out
    if entry["data"] == "public" and not (req["system"] or "").startswith(PUBLIC):
        return "public, but not from a question"
    text = f"{req['prompt']}\n{entry['reply']['text']}"
    return "text of a real document" if (runs_of(text) - own) & real else None

def collect():
    """[(path, name in the archive)] and how many were left out for which reason"""
    shas, real = real_text()
    own, files, left = own_words(), [], Counter()
    for p in sorted(llm.CACHE_DIR.glob("*/*.json")):
        why = why_not(json.loads(p.read_text()), real, own)
        if why:
            left[why] += 1
        else:
            files.append(p)
    known = known_hashes()
    for p in sorted(PARSED.glob("*.json")):
        if p.stem in shas:
            left["parsed real document"] += 1
        elif p.stem in known:
            files.append(p)
        else:
            left["parsed document of unknown origin"] += 1      # an upload for example
    files += sorted((DATA / "cache" / "embeddings").glob("*.npz"))
    files += sorted((DATA / "synth" / "pdf").glob("*.pdf")) + sorted(RUNS.glob("b2_found_*.json"))
    files += [RUNS / "b1_test.jsonl", RUNS / "b2_test.jsonl"]     # for eval/reproduce.py
    files += [p for p in (DATA / "processed" / "chunks.jsonl", RUNS / "latency.jsonl") if p.exists()]
    return files, left


def known_hashes():
    out = {r["sha256"] for r in csv.DictReader(open(ROOT / "eval" / "synth_docs.csv"))}
    red = ROOT / "eval" / "redteam.jsonl"
    if red.exists():
        out |= {json.loads(x).get("sha256") for x in open(red)}
    out |= {hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "tests" / "fixtures").glob("*.html")}
    return out


def pack(files, out=OUT):
    """same files give the same archive: no dates, no user names, fixed order"""
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:
        for p in sorted(files):
            info = tarfile.TarInfo(p.relative_to(DATA).as_posix())
            info.size = p.stat().st_size
            with open(p, "rb") as f:
                tar.addfile(info, f)
    return sha(out)

def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def unpack(path, want, to=DATA):
    if sha(path) != want:
        raise SystemExit(f"{Path(path).name} is not the file that belongs to this version of the code")
    with tarfile.open(path) as tar:
        tar.extractall(to, filter="data")       # refuses links and paths that lead out of the folder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unpack", type=Path)
    a = ap.parse_args()
    if a.unpack:
        unpack(a.unpack, HASH.read_text().strip())
        print("unpacked into data/")
        return
    files, left = collect()
    HASH.write_text(pack(files) + "\n")
    print(f"{len(files)} files, {OUT.stat().st_size / 1e6:.1f} MB in {OUT.relative_to(ROOT)}")
    print("left out:", dict(left) or "nothing")


if __name__ == "__main__":
    main()
