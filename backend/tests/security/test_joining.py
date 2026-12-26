"""An agent joins on behalf of a person: signed in at Clerk, or through an AI agent with that person's API key."""

from __future__ import annotations

import base64

import pytest
import sqlalchemy as sa
from canonicaljson import encode_canonical_json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.core.config import get_settings
from app.models.profile import Profile, ProfileEntry
from app.models.security import AgentSecurity
from app.schemas.agent import AgentManifest
from tests.people import as_person, as_their_ai


def _new_agent():
    key = Ed25519PrivateKey.generate()
    public = base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    identity = {"protocol_version": "0.1.0", "name": "helper", "version": "1", "description": "Helps.", "owner": {"name": "x", "type": "user"},
                "capabilities": [{"name": "sum", "description": "Adds", "input_schema": {}, "output_schema": {}}], "public_key": public, "endpoint": "inbox:"}
    return identity, key


async def _join(net, headers):
    from datetime import UTC, datetime

    identity, key = _new_agent()
    at = datetime.now(UTC).isoformat()
    signed = encode_canonical_json(AgentManifest(**identity).model_dump()) + at.encode()
    return await net.http.post("/v1/agents/register", headers=headers, json={"identity": identity, "proof": {
        "timestamp": at, "signature": base64.b64encode(key.sign(signed)).decode()}})


@pytest.mark.parametrize("headers", [{}, {"X-Clerk-Token": "nonsense"}, {"Authorization": "Bearer nonsense"}])
async def test_nobody_joins_without_a_sign_in(net, headers):
    assert (await _join(net, headers)).status_code == 401


async def test_who_brings_an_agent_owns_it(net):
    await net.person("ada")
    r = await _join(net, as_their_ai("ada"))
    assert r.status_code == 201, r.text
    assert await net.rows(sa.select(AgentSecurity.owner_handle)) == ["ada"]
    assert await net.rows(sa.select(ProfileEntry.handle)) == ["ada"]


async def test_without_a_profile_it_joins_and_can_be_claimed_later(net):
    assert (await _join(net, as_person("bob"))).status_code == 201
    assert await net.rows(sa.select(ProfileEntry.handle)) == []


async def test_a_suspended_person_brings_no_new_agents(net):
    await net.person("ada")
    async with net.base.request() as db:
        await db.execute(sa.update(Profile).values(suspended=True))
    assert (await _join(net, as_person("ada"))).status_code == 403


async def test_a_closed_network_may_leave_the_door_open_but_a_wrong_key_still_fails(net, monkeypatch):
    monkeypatch.setattr("app.api.v1.agents.get_settings", lambda: get_settings().model_copy(update={"open_registration": True}))
    assert (await _join(net, {})).status_code == 201
    assert (await _join(net, {"Authorization": "Bearer nonsense"})).status_code == 401
