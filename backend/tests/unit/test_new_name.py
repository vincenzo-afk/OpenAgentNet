"""What agents had before the project was renamed keeps working."""

import uuid

from app.core.identifiers import build_did, derive_agent_id, parse_agent_id


def test_the_same_key_still_gives_the_same_agent():
    assert derive_agent_id("3mJr7AoUXx2Wqd4nYkPz9tLs") == uuid.uuid5(uuid.UUID("8f3b2c1d-9e4a-4f6b-8d2e-1a7c5b9f3e0d"), "did:oan:3mJr7AoUXx2Wqd4nYkPz9tLs")


def test_old_and_new_addresses_mean_the_same_agent():
    agent = uuid.uuid4()
    assert parse_agent_id(f"did:oan:{agent}") == parse_agent_id(build_did(agent)) == agent
