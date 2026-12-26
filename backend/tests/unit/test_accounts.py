"""Follows and digests. The sign-in itself is Clerk's: tests/unit/test_clerk.py."""

from types import SimpleNamespace

from app.core import clerk
from app.intel import accounts
from app.models.intel import Subscriber
from app.models.profile import Profile
from app.models.security import SecurityAlert


def test_clean_follows_drops_unknown_kinds_and_duplicates():
    f = accounts.clean_follows({"resource": ["a", "a", " ", "b"], "evil": ["x"], "topic": "notalist"})
    assert f == {"resource": ["a", "b"]}


def test_render_lists_only_recorded_items():
    d = {"releases": [{"name": "Ollama", "tag": "v1", "url": "https://x/r", "resource": "ollama"}],
         "resources": [], "papers": [{"slug": "arxiv-1", "title": "T", "url": "u"}], "hackathons": []}
    body = accounts.render(d, "http://site/account")
    assert "Ollama v1  https://x/r" in body and "/research/arxiv-1" in body and "http://site/account" in body
    assert accounts.render({"releases": [], "resources": [], "papers": [], "hackathons": []}, "u") is None


class DB:
    """Rows that are due, as send_digests reads them."""

    def __init__(self, *rows):
        self.rows, self.gone = list(rows), []

    async def execute(self, *_):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self.rows))

    async def commit(self):
        pass

    async def delete(self, row):
        self.gone.append(row.clerk_id)


async def test_digests_go_to_the_address_clerk_gives_at_that_moment(monkeypatch):
    sent = []

    async def send(to, subject, body):
        sent.append(to)

    async def news(*_, **__):
        return {"releases": [{"name": "Ollama", "tag": "v1", "url": "https://x/r", "resource": "ollama"}]}

    async def email_of(user):
        if user == "user_gone":
            raise clerk.Gone(user)
        if user == "user_later":
            raise clerk.Unavailable
        return {"user_ada": "ada@example.org"}.get(user)

    monkeypatch.setattr(accounts, "email_configured", lambda: True)
    monkeypatch.setattr(accounts, "send_email", send)
    monkeypatch.setattr(accounts, "digest", news)
    monkeypatch.setattr(clerk, "email_of", email_of)
    rows = [Subscriber(clerk_id=f"user_{n}", follows={"resource": ["ollama"]}, frequency="daily") for n in ("ada", "gone", "later", "nomail")]
    db = DB(*rows)
    done = await accounts.send_digests(db)
    assert sent == ["ada@example.org"] and db.gone == ["user_gone"] and done["accounts_gone"] == 1
    assert rows[0].last_sent_at and rows[2].last_sent_at is None  # tried again next time


def test_nothing_about_signing_in_has_a_place_in_the_database():
    for table in (Subscriber.__table__, Profile.__table__, SecurityAlert.__table__):
        assert not {"email", "password", "token_hash", "key_hash", "code_hash"} & {c.name for c in table.columns}, table.name


def test_notify_categories_and_new_sections():
    assert accounts.clean_notify(None) == accounts.DEFAULT_NOTIFY
    assert accounts.clean_notify(["trends", "bogus", "releases"]) == ["releases", "trends"]
    assert "hackathon" in accounts.clean_follows({"hackathon": ["devpost-x"]})
    d = {k: [] for k in accounts.EMPTY_DIGEST}
    d["deadlines"] = [{"slug": "h1", "name": "Jam", "kind": "submission", "at": "2026-12-22T23:59:00+00:00"}]
    d["activity"] = [{"slug": "old", "name": "Old", "status": "archived"}]
    d["trends"] = [{"slug": "rise", "name": "Rise", "delta": 1234}]
    d["discoveries"] = [{"released": 3, "listed": 9}]
    body = accounts.render(d, "http://s/account")
    assert "Jam: submission closes 2026-12-22 23:59 UTC" in body
    assert "Old is now marked archived" in body and "Rise (+1,234)" in body
    assert "3 released and 9 newly listed" in body
