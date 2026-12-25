"""Question in plain English to SQL, run through the guard in sql_tool.py

python -m src.tools.text_to_sql "how many loans were sanctioned in 2025?"
"""
import argparse

import psycopg
from pydantic import BaseModel, Field

from src.agent.llm import call
from src.config import ROOT
from src.tools.sql_tool import SQLBlocked, run_sql

PROMPT = (ROOT / "src" / "agent" / "prompts" / "sql.txt").read_text()


class SqlAnswer(BaseModel):
    sql: str = Field(max_length=1500)     # a small model can repeat itself without end


def ask_db(question, role="sql", data="synthetic", use_cache=True):
    """data says what the question holds: a private one never goes to the free api (see llm.py)

    a query that is refused or fails gets one second try with the error message.
    error is None when rows came back"""
    prompt = PROMPT.replace("{question}", question)
    out = dict(question=question, sql="", columns=[], rows=[], truncated=False, error=None, tries=0,
               model_s=0.0)
    ask = prompt
    for _ in range(2):
        reply = call(role, ask, data=data, schema=SqlAnswer, use_cache=use_cache)
        out["sql"] = reply["parsed"].sql
        out["tries"] += 1
        out["model_s"] += reply["model_s"]
        if not out["sql"].strip():      #the prompt asks for this when no table has the answer
            return {**out, "error": "the loan tables can not answer this question"}
        try:
            return {**out, **run_sql(out["sql"]), "error": None}
        except (SQLBlocked, psycopg.Error) as e:
            out["error"] = str(e).strip()
        ask = (f"{prompt}\n\nYour last query was:\n{out['sql']}\n\nIt failed: {out['error']}\n"
               "Write a corrected query")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--role", default="sql")
    a = ap.parse_args()
    r = ask_db(a.question, a.role)
    print(r["sql"])
    print(r["error"] or r["columns"])
    for row in r["rows"]:
        print(*row, sep=" | ")
    if r["truncated"]:
        print("there are more rows, only the first ones are shown")
