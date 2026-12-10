import pytest

import api.redis_store as rs


def test_rate_limit_and_cache(monkeypatch):
    fakeredis = pytest.importorskip("fakeredis")
    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(rs, "REDIS_URL", "redis://fake")
    monkeypatch.setattr(rs, "_client", fake)

    assert rs.rate_allow_redis("k", 2, 60) is True
    assert rs.rate_allow_redis("k", 2, 60) is True
    assert rs.rate_allow_redis("k", 2, 60) is False

    rs.cache_set("answer", {"ok": True}, 60)
    assert rs.cache_get("answer") == {"ok": True}
    assert rs.cache_get("missing") is None
