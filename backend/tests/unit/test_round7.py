from types import SimpleNamespace

import pytest

from app.catalogue import exec_check
from app.intel import announcements, leaderboard, pricing, push


def test_pricing_map_and_change_detection():
    m = pricing.map_model({"id": "a/b", "name": "B", "context_length": 8192, "hugging_face_id": "a/b-hf",
                           "pricing": {"prompt": "0.0000015", "completion": "-1"}})
    assert m["prompt_usd_per_mtok"] == 1.5 and m["completion_usd_per_mtok"] is None and m["hf_id"] == "a/b-hf"
    prev = SimpleNamespace(available=True, prompt_usd_per_mtok=1.5, completion_usd_per_mtok=None,
                           context_length=8192, name="B")
    assert not pricing.changed(prev, m)
    assert pricing.changed(prev, {**m, "prompt_usd_per_mtok": 1.0})
    assert pricing.changed(None, m) and pricing.changed(SimpleNamespace(**{**vars(prev), "available": False}), m)


def test_leaderboard_row():
    name, data = leaderboard.map_row({"fullname": "org/m", "Average ⬆️": 30.123, "IFEval": 50.0, "BBH": 20.555,
                                      "Flagged": False, "Submission Date": "2025-01-01"})
    assert name == "org/m" and data["average"] == 30.12 and data["scores"] == {"IFEval": 50.0, "BBH": 20.55}
    assert "archived" in data["source"]
    assert leaderboard.map_row({"fullname": "org/m", "IFEval": 1, "Flagged": True}) is None


def test_feed_parsing_rss_atom_and_entity_refusal():
    rss = """<?xml version="1.0"?><rss><channel><item><title>Model X</title><link>https://p.org/x</link>
    <pubDate>Wed, 16 Dec 2026 10:00:00 GMT</pubDate></item><item><title>No link</title></item></channel></rss>"""
    e = announcements.parse_feed(rss)
    assert e == [{"title": "Model X", "url": "https://p.org/x", "published_at": e[0]["published_at"]}]
    assert e[0]["published_at"].year == 2026
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Y</title>
    <link rel="alternate" href="https://p.org/y"/><published>2026-12-01T00:00:00Z</published></entry></feed>"""
    assert announcements.parse_feed(atom)[0]["url"] == "https://p.org/y"
    with pytest.raises(ValueError):
        announcements.parse_feed('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss/>')


def test_push_subscription_validation_and_keys():
    good = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "k" * 87, "auth": "a" * 22}}
    assert push.valid_subscription(good)["endpoint"] == "https://fcm.googleapis.com/fcm/send/abc"
    assert push.valid_subscription({**good, "endpoint": "http://insecure"}) is None
    assert push.valid_subscription({"endpoint": "https://x"}) is None
    # Only the browsers' own push services: this server posts to whatever address is stored here.
    for elsewhere in ("https://169.254.169.254/latest", "https://push.example/abc", "https://fcm.googleapis.com.evil.example/x",
                      "https://fcm.googleapis.com@evil.example/x", "https://fcm.googleapis.com:8443/x"):
        assert push.valid_subscription({**good, "endpoint": elsewhere}) is None
    keys = push.generate_keys()
    assert len(keys["VAPID_PUBLIC_KEY"]) == 87 and len(keys["VAPID_PRIVATE_KEY"]) == 43


def test_exec_check_test_container_is_isolated():
    cmd = exec_check.test_cmd("docker", "pypi", "six", "vol")
    joined = " ".join(cmd)
    assert "--network none" in joined and "vol:/pkgs:ro" in joined and "--read-only" in joined
    assert "--cap-drop ALL" in joined and "no-new-privileges" in joined
    inst = exec_check.install_cmd("docker", "npm", "left-pad", "vol")
    assert "--ignore-scripts" in inst and "--network" not in inst


def test_exec_check_refuses_without_docker(monkeypatch):
    import asyncio

    monkeypatch.setattr(exec_check.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError):
        asyncio.run(exec_check.test_package("pypi", "six"))
    assert asyncio.run(exec_check.test_package("pypi", "bad name"))[0] is False
