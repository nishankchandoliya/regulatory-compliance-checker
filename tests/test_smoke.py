import psycopg

from src.config import database_url, settings


def test_settings_load():
    assert settings["agent"]["concurrency"] == 8
    roles = settings["llm"]["roles"]
    free = settings["llm"]["free_models"]
    # every role must point to a model on the free list with price 0
    for role in roles.values():
        assert role["model"] in free
        assert free[role["model"]]["price_in"] == 0 and free[role["model"]]["price_out"] == 0


def test_db_reachable_and_vector_extension():
    with psycopg.connect(database_url(), connect_timeout=5) as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1
        names = [r[0] for r in conn.execute("SELECT extname FROM pg_extension").fetchall()]
    assert "vector" in names
