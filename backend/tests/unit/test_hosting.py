"""What changes on a host with no disk, no Redis, and nothing running between requests."""

from __future__ import annotations

import gzip
import json
from types import SimpleNamespace

import pytest

from app.core import database, rate_limit, workers
from app.core.config import Settings
from app.local import share


def test_the_address_a_host_gives_works_with_our_driver():
    url = Settings(_env_file=None, database_url="postgres://u:p%40x@ep-1-pooler.example.net/db?sslmode=require&channel_binding=require").database_url
    assert url == "postgresql+asyncpg://u:p%40x@ep-1-pooler.example.net/db?ssl=require"
    ours = "postgresql+asyncpg://u:p@localhost:5432/db"
    assert Settings(_env_file=None, database_url=ours).database_url == ours


def test_keys_can_come_from_settings_or_files(tmp_path):
    (tmp_path / "k").write_text("from a file")
    assert Settings(_env_file=None, jwt_private_key_path=str(tmp_path / "k")).jwt_private_key == "from a file"
    assert Settings(_env_file=None, jwt_private_key_pem="a\\nb").jwt_private_key == "a\nb"


def test_a_pooler_or_a_sleeping_host_gets_few_connections_and_no_fixed_names():
    assert database.engine_options("postgresql+asyncpg://u@db/x", False) == {"pool_size": 20, "max_overflow": 10}
    for url, serverless in (("postgresql+asyncpg://u@db/x", True), ("postgresql+asyncpg://u@ep-pooler.x/x", False)):
        o = database.engine_options(url, serverless)
        name = o["connect_args"]["prepared_statement_name_func"]
        assert o["pool_size"] < 5 and o["connect_args"]["statement_cache_size"] == 0 and name() != name()


async def test_without_redis_every_process_still_counts(monkeypatch):
    async def none():
        raise database.NoRedis

    for place in ("app.core.rate_limit.get_redis", "app.core.anomaly.get_redis"):
        monkeypatch.setattr(place, none)
    monkeypatch.setattr(rate_limit, "_here", {})
    limiter = rate_limit.RateLimitMiddleware.__new__(rate_limit.RateLimitMiddleware)
    limit = rate_limit.WRITE_LIMIT_MAP["/v1/profiles"][0]

    async def ok(_):
        return rate_limit.Response("ok")

    def call(host):
        return limiter.dispatch(SimpleNamespace(url=SimpleNamespace(path="/v1/profiles"), method="POST", headers={}, client=SimpleNamespace(host=host)), ok)

    assert [(await call("1.1.1.1")).status_code for _ in range(limit + 1)] == [200] * limit + [429]
    assert (await call("2.2.2.2")).status_code == 200


def test_counts_start_again_and_do_not_pile_up(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(rate_limit, "_here", {})
    monkeypatch.setattr(rate_limit, "MOST_HERE", 10)
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: clock[0])
    assert [rate_limit._count_here("a", 60)[0] for _ in range(3)] == [1, 2, 3]
    clock[0] = 61
    assert rate_limit._count_here("a", 60) == (1, 60)
    for n in range(50):
        rate_limit._count_here(str(n), 60)
    assert len(rate_limit._here) <= 10


@pytest.mark.parametrize(("headers", "serverless", "expected"), [
    ({}, True, "9.9.9.9"),
    ({"X-Vercel-Forwarded-For": "1.2.3.4"}, True, "1.2.3.4"),
    ({"X-Vercel-Forwarded-For": "1.2.3.4"}, False, "9.9.9.9"),  # elsewhere anyone could write it
    ({"X-Iap-Visitor": "5.5.5.5", "X-Iap-Site": "right"}, True, "5.5.5.5"),
    ({"X-Iap-Visitor": "5.5.5.5", "X-Iap-Site": "wrong"}, False, "9.9.9.9"),
])
def test_who_is_calling(monkeypatch, headers, serverless, expected):
    monkeypatch.setattr(rate_limit, "get_settings", lambda: SimpleNamespace(oan_site_secret="right", serverless=serverless))
    assert rate_limit.caller_address(SimpleNamespace(headers=headers, client=SimpleNamespace(host="9.9.9.9"))) == expected


async def test_one_failing_step_does_not_stop_the_others(monkeypatch):
    seen = []

    async def good(_):
        seen.append("good")

    async def bad(_):
        raise RuntimeError

    for name in ("run_workflows", "read_some_sources"):
        monkeypatch.setattr(workers, name, good)
    monkeypatch.setattr(workers, "STEPS", ((1, bad), (1, good)))
    assert await workers.run_due(object()) == {"bad": "RuntimeError", "good": "ok"} and len(seen) == 3


def test_every_source_comes_round_and_the_news_every_time():
    plan = [("announcements", True, None), *((f"q{n}", True, None) for n in range(3)), *((f"s{n}", False, None) for n in range(5))]
    turns = [[s[0] for s in workers.due_sources(plan, 1800 * n)] for n in range(15)]
    assert all(t[0] == "announcements" and len(t) == 3 for t in turns) and {n for t in turns for n in t} == {s[0] for s in plan}
    assert [s[0] for s in workers.due_sources(plan[1:4], 0)] == ["q0"]


async def test_the_schedule_needs_its_secret(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.api.v1 import internal
    from app.main import app

    async def done():
        return {"x": "ok"}

    monkeypatch.setattr(internal, "run_due", done)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        for secret, sent, code in (("", "Bearer ", 404), ("s3", "", 404), ("s3", "Bearer no", 404), ("s3", "Bearer s3", 200)):
            monkeypatch.setattr(internal, "get_settings", lambda secret=secret: SimpleNamespace(cron_secret=secret))
            assert (await http.get("/v1/internal/run-due", headers={"Authorization": sent})).status_code == code


def test_a_share_keeps_every_category_and_leaves_out_what_visitors_did(tmp_path, monkeypatch):
    def listing(kind, n, **more):
        return {"name": f"{kind} {n}", "resource_type": kind, "categories": [kind], "source": "github", "popularity": n, "id": "x", **more}

    data = {"resources": {f"m{n}": listing("models", n) for n in range(100)} | {f"t{n}": listing("tools", n) for n in range(3)} | {"old": listing("models", 0, attributes={"free_gpu": "free"})},
            "relations": [{"from": "m1", "to": "t0"}], "releases": {"a": {"slug": "m99"}, "b": {"slug": "m2"}}, "snapshots": {"m2": {}}, "clicks": [{"slug": "m1"}], "places": {"x": "y"}}
    out = share.pick(data, 20)
    kept = set(out["resources"])
    assert len(kept) == 20 and {"t0", "t1", "t2", "m1", "m99", "old"} <= kept and "m2" not in kept
    assert list(out["releases"]) == ["a"] and out["snapshots"] == {} and "clicks" not in out and "places" not in out

    with gzip.open(tmp_path / "s.gz", "wt") as f:
        json.dump(out | {"arena": {"runs": {}, "records": {}}}, f)
    again = share.read(tmp_path / "s.gz")
    assert len(again["resources"]) == 20 and again["arena"] == {"runs": {}, "records": {}}


async def test_copies_of_the_server_count_what_matters_together(monkeypatch):
    asked = []

    async def together(who, bucket, window):
        asked.append(who)
        return 9, 30

    monkeypatch.setattr(rate_limit, "_here", {})
    monkeypatch.setattr(rate_limit, "_count_together", together)
    monkeypatch.setattr(rate_limit, "get_settings", lambda: SimpleNamespace(serverless=True))
    assert await rate_limit._count("a", "b", 5, 60, True) == (9, 30)
    assert (await rate_limit._count("r", "b", 5, 60, False))[0] == 1 and asked == ["a"]  # plain reading stays here
    for _ in range(5):
        last = await rate_limit._count("a", "b", 5, 60, True)
    assert last[0] == 6 and len(asked) == 5  # over the limit already: nothing to ask

    async def broken(*_):
        raise OSError("no database")

    monkeypatch.setattr(rate_limit, "_count_together", broken)
    assert (await rate_limit._count("c", "b", 5, 60, True))[0] == 1
    monkeypatch.setattr(rate_limit, "get_settings", lambda: SimpleNamespace(serverless=False))
    monkeypatch.setattr(rate_limit, "_count_together", together)
    assert (await rate_limit._count("d", "b", 5, 60, True))[0] == 1
