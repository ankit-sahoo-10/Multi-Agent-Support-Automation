import fakeredis
import pytest

from app.memory import InMemoryMemory, RedisMemory, format_history


@pytest.fixture(params=["redis", "inmemory"])
def memory(request):
    if request.param == "redis":
        return RedisMemory(fakeredis.FakeAsyncRedis(decode_responses=True), max_turns=3)
    return InMemoryMemory(max_turns=3)


@pytest.mark.anyio
async def test_history_keeps_last_turns(memory):
    for i in range(5):
        await memory.append("s1", "customer", f"msg {i}")
    turns = await memory.history("s1")
    assert [t["text"] for t in turns] == ["msg 2", "msg 3", "msg 4"]
    assert await memory.history("other") == []


@pytest.mark.anyio
async def test_redis_sets_ttl():
    r = fakeredis.FakeAsyncRedis(decode_responses=True)
    mem = RedisMemory(r, ttl=60)
    await mem.append("s1", "agent", "hello")
    assert 0 < await r.ttl("session:s1") <= 60


def test_format_history():
    assert format_history([{"role": "customer", "text": "hi"}, {"role": "agent", "text": "hello"}]) == "customer: hi\nagent: hello"
