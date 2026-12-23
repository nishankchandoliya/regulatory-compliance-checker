# live check of the llm client, run it by hand (it is not a unit test):
#   python -m eval.check_llm ollama     how far our token count is from ollama's on real rbi text
#   python -m eval.check_llm gemini     does the free api accept our json schema, a few public calls
# writes reports/llm_check_<name>.json
import json
import sys
import time
from typing import Literal

import httpx
from pydantic import BaseModel

from src.agent import llm
from src.agent.rules import load_paragraphs, load_rules, source_text
from src.config import ROOT


class Verdict(BaseModel):
    decision: Literal["yes", "no", "not_stated"]
    days: int | None
    quote: str


SYSTEM = "You read Indian lending rules"
ASK = "Does this text set a minimum period in days? Give the number of days if stated, and a short quote\n\n"


def passages():
    paras = load_paragraphs()
    out = {}
    for r in load_rules():
        out[r.source.para_id] = source_text(r, paras)
    return list(out.items())     # 11 different paragraphs, tables and rupee signs included


def check_ollama():
    rows = []
    for pid, text in passages():
        o = llm.call("extract", ASK + text, data="public", system=SYSTEM, schema=Verdict,
                     max_tokens=300, use_cache=False)
        rows.append({"para_id": pid, "ours": o["counted"], "ollama": o["tokens_in"],
                     "gap": o["counted"] - o["tokens_in"],
                     "out": o["tokens_out"], "model_s": round(o["model_s"], 1)})
        print(rows[-1], o["parsed"].decision, o["parsed"].days)
    return {"rows": rows, "max_gap": max(abs(r["gap"]) for r in rows)}


def check_gemini():
    g = llm.cfg["gemini_free"]
    res = {}
    for mode in ("schema", "prompt"):
        g["structured"] = mode
        rows = []
        for pid, text in passages()[:3]:
            try:
                o = llm.call("judge", ASK + text, data="public", system=SYSTEM, schema=Verdict,
                             max_tokens=400, use_cache=False)
                rows.append({"para_id": pid, "ok": True, "tokens_in": o["tokens_in"],
                             "tokens_out": o["tokens_out"],
                             "model_s": round(o["model_s"], 1), "answer": o["parsed"].model_dump(),
                             "raw": o["text"][:300]})
            except llm.LLMError as e:
                rows.append({"para_id": pid, "ok": False, "error": str(e)[:400]})
            print(mode, rows[-1])
        res[mode] = rows
    return res


if __name__ == "__main__":
    which = sys.argv[1]
    res = {"ollama": check_ollama, "gemini": check_gemini}[which]()
    role = "extract" if which == "ollama" else "judge"
    res = {"date": time.strftime("%Y-%m-%d"), "model": llm.cfg["roles"][role]["model"], **res}
    if which == "ollama":
        res["ollama_version"] = httpx.get(f"{llm.cfg['ollama']['base_url']}/api/version").json()["version"]
    out = ROOT / "reports" / f"llm_check_{which}.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print("saved", out)
