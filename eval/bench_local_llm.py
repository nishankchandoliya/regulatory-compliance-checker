# measures the local model on this mac: prompt reading speed, writing speed and peak memory
# at 8K and 16K context. also checks how ollama reports prompt_eval_count (the day 6 context guard needs it)
# run: python -m eval.bench_local_llm [model]   (ollama must be running, close heavy apps first)
import json
import platform
import random
import subprocess
import sys
import threading
import time

import httpx

from src.config import ROOT, settings

OLLAMA = settings["llm"]["ollama"]["base_url"]
MODEL = sys.argv[1] if len(sys.argv) > 1 else settings["llm"]["roles"]["extract"]["model"]
OUT = ROOT / "reports" / f"bench_local_llm_{MODEL.replace(':', '_')}.json"

# small vocab to build fake loan-document text, so the prompt looks a bit like real input
SUBJ = ["The lender", "The borrower", "The regulated entity", "The lending service provider", "The bank"]
VERB = ["shall disclose", "must provide", "will charge", "may recover", "has to show"]
OBJ = ["the annual percentage rate", "a processing fee", "the penal charges", "the key fact statement",
       "the cooling-off period", "the repayment schedule", "the grievance officer details", "the EMI amount"]
TAIL = ["before signing the loan agreement", "in the sanction letter", "on the first page",
        "within three working days", "as per the annex", "to the customer in writing"]


def make_text(n_sent, seed):
    rnd = random.Random(seed)
    out = []
    for _ in range(n_sent):
        amt = rnd.randint(100, 99999)
        out.append(f"{rnd.choice(SUBJ)} {rnd.choice(VERB)} {rnd.choice(OBJ)} of Rs {amt} {rnd.choice(TAIL)}.")
    return " ".join(out)


def mem_used_mb():
    # memory macOS is really using: wired + active + compressed pages (same idea as activity monitor)
    # ollama process RSS is useless here, metal/mlx model memory does not show up in it
    out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
    page = int(out.split("page size of ")[1].split()[0])
    pages = {}
    for line in out.splitlines()[1:]:
        k, _, v = line.partition(":")
        pages[k.strip()] = int(v.strip().rstrip(".") or 0)
    used = pages["Pages wired down"] + pages["Pages active"] + pages["Pages occupied by compressor"]
    return used * page / 2**20


def swap_used_mb():
    s = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    # looks like: total = 2048.00M  used = 1234.50M  free = ...
    used = s.split("used =")[1].split()[0]
    return float(used.rstrip("M"))


class PeakSampler:
    def __init__(self):
        self.peak_used = 0.0
        self.swap_start = swap_used_mb()
        self.peak_swap = self.swap_start
        self._stop = False

    def run(self):
        while not self._stop:
            self.peak_used = max(self.peak_used, mem_used_mb())
            self.peak_swap = max(self.peak_swap, swap_used_mb())
            time.sleep(0.25)

    def __enter__(self):
        self.t = threading.Thread(target=self.run, daemon=True)
        self.t.start()
        return self

    def __exit__(self, *a):
        self._stop = True
        self.t.join()


def chat(prompt, num_ctx, num_predict, client):
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "options": {"num_ctx": num_ctx, "num_predict": num_predict, "temperature": 0, "seed": 42},
    }
    r = client.post(f"{OLLAMA}/api/chat", json=body)
    r.raise_for_status()
    return r.json()


def loaded_size_mb(client):
    models = client.get(f"{OLLAMA}/api/ps").json().get("models", [])
    if not models:
        return None, None
    m = models[0]
    return m["size"] / 2**20, m.get("size_vram", 0) / 2**20


RAM_MB = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 2**20


def ask(text):
    q = "Write a long, detailed summary of the text above in plain English. Use at least 300 words."
    return text + "\n\n" + q


def main():
    client = httpx.Client(timeout=900)
    ver = client.get(f"{OLLAMA}/api/version").json()["version"]
    used0 = mem_used_mb()
    print("ollama", ver, "model", MODEL, f"mac used at start {used0:.0f} MB, swap {swap_used_mb():.0f} MB")

    # tokens per sentence: one cheap call to calibrate
    cal = chat(make_text(200, seed=1), 8192, 1, client)
    base = chat("hi", 8192, 1, client)["prompt_eval_count"]  # template overhead
    tok_per_sent = (cal["prompt_eval_count"] - base) / 200
    print(f"calibration: {tok_per_sent:.2f} tokens per sentence, template overhead {base}")

    plan = [(8192, [2000, 6000]), (16384, [2000, 6000, 12000])]
    rows = []
    seed = 100
    for num_ctx, sizes in plan:
        chat("hi", num_ctx, 1, client)  # loads the model with this context size, not timed
        for target in sizes:
            for rep in range(1 if target > 8000 else 2):  # 12K is slow, one run
                seed += 1  # new text every time so the prompt cache cannot help
                prompt = ask(make_text(int(target / tok_per_sent), seed))
                with PeakSampler() as ps:
                    t0 = time.time()
                    r = chat(prompt, num_ctx, 300, client)
                    wall = time.time() - t0
                size, vram = loaded_size_mb(client)
                row = {
                    "num_ctx": num_ctx, "target_tokens": target, "rep": rep,
                    "prompt_tokens": r["prompt_eval_count"],
                    "prompt_tok_s": r["prompt_eval_count"] / (r["prompt_eval_duration"] / 1e9),
                    "out_tokens": r["eval_count"],
                    "write_tok_s": r["eval_count"] / (r["eval_duration"] / 1e9),
                    "wall_s": wall,
                    "peak_mac_used_mb": ps.peak_used, "swap_growth_mb": ps.peak_swap - ps.swap_start,
                    "loaded_size_mb": size, "loaded_vram_mb": vram,
                }
                rows.append(row)
                print(json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in row.items()}))

    # count check 1: same long prompt twice, does prompt_eval_count stay the same?
    long_prompt = ask(make_text(int(6000 / tok_per_sent), 999))
    a = chat(long_prompt, 8192, 20, client)["prompt_eval_count"]
    b = chat(long_prompt, 8192, 20, client)["prompt_eval_count"]
    # count check 2: prompt longer than num_ctx, is the count capped near num_ctx?
    small_ctx = 2048
    try:
        over = chat(long_prompt, small_ctx, 20, client)["prompt_eval_count"]
    except httpx.HTTPStatusError as e:
        over = f"error {e.response.status_code}: {e.response.text[:200]}"  #an error is fine too
    checks = {
        "same_prompt_counts": [a, b], "same_prompt_equal": a == b,
        "over_long_num_ctx": small_ctx, "over_long_count": over,
        "over_long_capped": isinstance(over, int) and over <= small_ctx,
    }
    print("count checks:", checks)

    result = {
        "date": time.strftime("%Y-%m-%d"), "ollama_version": ver, "model": MODEL,
        "machine": platform.machine(), "macos": platform.mac_ver()[0],
        "tokens_per_sentence": tok_per_sent, "ram_total_mb": RAM_MB, "mac_used_at_start_mb": used0,
        "runs": rows, "count_checks": checks,
    }
    OUT.write_text(json.dumps(result, indent=2))
    print("saved", OUT)


if __name__ == "__main__":
    main()
