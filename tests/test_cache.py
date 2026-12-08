from app.llm.cache import LLMCache


def test_cache_set_get(tmp_path):
    c = LLMCache(path=str(tmp_path / "c.db"), ttl=100)
    c.set("k1", "hello")
    assert c.get("k1") == "hello"


def test_cache_ttl(tmp_path):
    c = LLMCache(path=str(tmp_path / "c2.db"), ttl=0)
    c.set("k2", "v")
    import time
    time.sleep(0.05)
    assert c.get("k2") is None
