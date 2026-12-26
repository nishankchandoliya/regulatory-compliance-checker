import pytest

from src.agent import tracing


@pytest.fixture(autouse=True)
def no_real_traces(monkeypatch, tmp_path):
    # tests with a fake model must not fill the langfuse project or our own trace folder
    monkeypatch.setitem(tracing.cfg, "langfuse", False)
    monkeypatch.setattr(tracing, "DIR", tmp_path / "traces")
