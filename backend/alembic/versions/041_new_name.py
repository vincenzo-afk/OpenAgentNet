"""The project's new name in the addresses of agents and in its own two listings.

Revision ID: 041
Revises: 040
"""

from typing import Sequence, Union

from alembic import op

revision: str = "041"
down_revision: Union[str, None] = "040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OURS = "('openagentnet', 'openagentnet-mcp-server')"
OURS_NOW = "('interagent-protocol', 'interagent-protocol-mcp-server')"


def _listings(changes: list[tuple[str, str]], slugs: str, slug: tuple[str, str]) -> None:
    for column in ("name", "publisher", "summary", "description", "repo_url", "website_url", "install", "search_text"):
        value = column
        for old, new in changes:
            value = f"replace({value}, '{old}', '{new}')"
        op.execute(f"UPDATE catalogue_resources SET {column} = {value} WHERE slug IN {slugs}")
    # last, because the rows are found by it
    op.execute(f"UPDATE catalogue_resources SET slug = replace(slug, '{slug[0]}', '{slug[1]}') WHERE slug IN {slugs}")


CHANGES = [("vincenzo-afk/OpenAgentNet", "vincenzo-afk/InterAgent-Protocol"), ("vincenzo-afk/openagentnet", "vincenzo-afk/interagent-protocol"),
           ("OpenAgentNet", "InterAgent Protocol"), ("openagentnet", "interagentprotocol")]


def upgrade() -> None:
    op.execute("UPDATE agents SET did = 'did:iap:' || substr(did, 9) WHERE did LIKE 'did:oan:%'")
    _listings(CHANGES, OURS, ("openagentnet", "interagent-protocol"))


def downgrade() -> None:
    _listings([(new, old) for old, new in CHANGES], OURS_NOW, ("interagent-protocol", "openagentnet"))
    op.execute("UPDATE agents SET did = 'did:oan:' || substr(did, 9) WHERE did LIKE 'did:iap:%'")
