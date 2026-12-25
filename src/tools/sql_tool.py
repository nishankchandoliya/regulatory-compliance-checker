"""Runs one read-only query on the loan tables. Made for SQL that a model wrote, so nothing in it is trusted

Two walls. check_sql() reads the query as a tree and refuses everything that is not on a short list.
The database user checker_ro (src/db/schema.sql) can only SELECT from the same tables, so a hole
in the first wall still changes nothing
"""
import logging

import psycopg
import sqlglot
from sqlglot import exp

from src.config import database_ro_url, settings

cfg = settings["database"]
MAX_ROWS = cfg["max_rows"]
#same as the grants
TABLES = {"lenders", "products", "loans", "loan_charges", "repayment_schedule", "documents"}

# list of what is allowed, not of what is forbidden: postgres has hundreds of functions and
# some of them read files, sleep or run other queries (pg_read_file, pg_sleep, dblink, query_to_xml)
FUNCTIONS = (
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Stddev, exp.StddevSamp,
    exp.PercentileCont, exp.PercentileDisc,
    exp.Round, exp.Abs, exp.Floor, exp.Ceil, exp.Coalesce, exp.Nullif, exp.Greatest, exp.Least,
    exp.And, exp.Or, exp.Case, exp.If, exp.Exists, exp.Cast,
    exp.Lower, exp.Upper, exp.Length, exp.Trim, exp.Substring,
    exp.Extract, exp.TimestampTrunc, exp.TimeToStr, exp.CurrentDate,
    exp.RowNumber, exp.Rank, exp.DenseRank, exp.Lag, exp.Lead,
)
WRITES = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock)
CAST_TO = {"INT", "BIGINT", "SMALLINT", "DECIMAL", "DOUBLE", "FLOAT", "TEXT", "VARCHAR", "BOOLEAN", "DATE",
           "TIMESTAMP", "INTERVAL"}      # no regclass and friends, they look into the system catalog

logging.getLogger("sqlglot").setLevel(logging.ERROR)   # it warns about statements that we refuse anyway

class SQLBlocked(ValueError):
    pass


def check_tables(tree):
    names = [c.alias.lower() for c in tree.ctes]
    for w in tree.find_all(exp.With):
        # a WITH deeper inside, or a recursive one, makes it hard to say what a name points to
        if w.parent is not tree or w.args.get("recursive"):
            raise SQLBlocked("WITH is only allowed at the start of the query, without RECURSIVE")
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.catalog or t.db.lower() not in ("", "public"):
            raise SQLBlocked(f"table {t.sql('postgres')} is not allowed")
        # inside a WITH part only the parts before it count. "WITH borrowers AS (SELECT * FROM borrowers)"
        # reads the real table
        cte = t.find_ancestor(exp.CTE)
        known = names[:names.index(cte.alias.lower())] if cte else names
        if name not in TABLES and (t.db or name not in known):
            raise SQLBlocked(f"table {name or t.sql('postgres')} is not allowed, "
                             f"use {', '.join(sorted(TABLES))}")


def check_sql(sql):
    """returns the query to run, or raises SQLBlocked. the text is written new from the tree, so
    what runs is what we looked at (comments are gone too)"""
    try:
        trees = [t for t in sqlglot.parse(sql, read="postgres") if t and not isinstance(t, exp.Semicolon)]
    except (sqlglot.errors.SqlglotError, RecursionError) as e:
        raise SQLBlocked(f"can not read this SQL: {str(e)[:200]}") from e
    if len(trees) != 1:
        raise SQLBlocked(f"one statement only, got {len(trees)}")
    tree = trees[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)):    # a UNION only joins selects
        raise SQLBlocked("only SELECT is allowed")

    for n in tree.walk():
        if isinstance(n, WRITES) and not isinstance(n, exp.Query):
            raise SQLBlocked(f"{type(n).__name__.upper()} is not allowed, only reading is")
        if isinstance(n, exp.Func) and not isinstance(n, FUNCTIONS):
            raise SQLBlocked(f"function {n.sql('postgres')[:60]} is not allowed")
        if isinstance(n, exp.Cast) and getattr(n.to.this, "name", "") not in CAST_TO:
            raise SQLBlocked(f"cast to {n.to.sql('postgres')} is not allowed")
    check_tables(tree)


    # one row more than we return, to know if something was cut
    lim = tree.args.get("limit")
    if lim is not None and not (isinstance(lim, exp.Limit) and lim.expression.is_int):
        raise SQLBlocked("write the limit as LIMIT and a plain number")
    if lim is None or int(lim.expression.name) > MAX_ROWS:
        tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS + 1)))
    return tree.sql("postgres", comments=False)



def run_sql(sql):
    safe = check_sql(sql)
    # the user already has this timeout, set again here so settings.yaml is the one that counts
    opts = f"-c statement_timeout={int(cfg['statement_timeout_s'] * 1000)}"
    with psycopg.connect(database_ro_url(), options=opts, connect_timeout=5) as conn:
        cur = conn.execute(safe, prepare=True)     #a prepared statement can only hold one command
        rows = cur.fetchall()
    names = [c.name for c in cur.description]
    return dict(columns=names, rows=rows[:MAX_ROWS], truncated=len(rows) > MAX_ROWS)
