"""Two computers of one person join with a click, on a real PostgreSQL. Skipped when there is none; nothing is kept."""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.core.database import close_connections
from app.core.dependencies import get_current_subject, get_db_session
from app.main import app
from app.security import engine
from tests.integration.test_catalogue_filters import db  # noqa: F401 - the fixture
from tests.people import as_person, clerk_knows_everyone

spec = importlib.util.spec_from_file_location("oan_identity", Path(__file__).parents[3] / "mcp-server/oan_mcp/identity.py")
program = importlib.util.module_from_spec(spec)
__import__("sys").modules["oan_identity"] = program
spec.loader.exec_module(program)


async def test_two_computers_of_one_person(db, monkeypatch):  # noqa: F811
    clerk_knows_everyone(monkeypatch)
    me = f"pc-{uuid.uuid4().hex[:8]}"
    app.dependency_overrides[get_db_session] = lambda: db
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t/v1") as site:
            assert (await site.post("/profiles", json={"handle": me, "name": "Test"}, headers=as_person(me))).status_code == 201

            async def join(name):
                key = Ed25519PrivateKey.generate()
                given = (await site.post("/computers/pass", json={"key": program.public_key_string(key)}, headers=as_person(me))).json()["pass"]
                manifest = program.build_manifest(key, name=f"{me}-{name}", display_name=name, description="A computer that does jobs.", endpoint="inbox:",
                                                  capabilities=[{"name": "do-task", "description": "Does a job"}])
                other = Ed25519PrivateKey.generate()
                stolen = program.build_manifest(other, name="thief", description="Uses the pass of another.", endpoint="inbox:", capabilities=[{"name": "x1", "description": "x"}])
                for identity, by, status in ((stolen, other, 401), (manifest, key, 201)):
                    r = await site.post("/agents/register", json={"identity": identity, "proof": program.registration_proof(by, identity)}, headers={"Authorization": f"Bearer {given}"})
                    assert r.status_code == status, r.text
                return r.json()["agent_id"]

            mac, pc = await join("mac"), await join("pc")
            app.dependency_overrides[get_current_subject] = lambda: {"agent_id": pc}
            seen = {c["name"]: c for c in (await site.get("/computers")).json()["items"]}
            assert seen["pc"]["this"] and seen["pc"]["online"] and not seen["mac"]["online"] and seen["mac"]["can"] == ["do-task"]
            a, b = (await engine.facts(db, [uuid.UUID(pc), uuid.UUID(mac)])).values()
            assert a.handle == b.handle == me and a.access == b.access == "approved"
            assert (await site.get(f"/public/agents/{mac}")).status_code == 404  # others do not see it
    finally:
        app.dependency_overrides.clear()
        await close_connections()  # they belong to this test's loop
