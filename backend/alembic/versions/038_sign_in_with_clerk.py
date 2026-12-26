"""Sign-in moves to Clerk: only Clerk's id of a person stays here, and what people publish is a link with a few words.

Keys, emailed links and addresses are dropped, and with them the rows nobody could open any more: an old key cannot be
turned into a Clerk account. Profiles that exist keep their name and page, and an operator can give one to a person.

Revision ID: 038
Revises: 037
"""

from typing import Sequence, Union

from alembic import op

revision: str = "038"
down_revision: Union[str, None] = "037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE profiles ADD COLUMN clerk_id TEXT")
    op.execute("UPDATE profiles SET clerk_id = 'unclaimed:' || handle")
    op.execute("ALTER TABLE profiles ALTER COLUMN clerk_id SET NOT NULL, ADD CONSTRAINT profiles_clerk_id_key UNIQUE (clerk_id), DROP COLUMN key_hash")
    op.execute("ALTER TABLE profile_entries DROP COLUMN details")
    op.execute("DELETE FROM intel_subscribers")  # known by an address only, and that no longer signs anybody in
    op.execute("""ALTER TABLE intel_subscribers DROP COLUMN email, DROP COLUMN token_hash, DROP COLUMN confirmed_at,
    ADD COLUMN clerk_id TEXT NOT NULL, ADD CONSTRAINT intel_subscribers_clerk_id_key UNIQUE (clerk_id)""")
    op.execute("DELETE FROM security_alerts")
    op.execute("ALTER TABLE security_alerts DROP COLUMN email, DROP COLUMN code_hash, DROP COLUMN tries, DROP COLUMN asked_at, DROP COLUMN confirmed_at")


def downgrade() -> None:
    op.execute("DELETE FROM security_alerts")
    op.execute("""ALTER TABLE security_alerts ADD COLUMN email TEXT NOT NULL, ADD COLUMN code_hash TEXT, ADD COLUMN tries INTEGER NOT NULL,
    ADD COLUMN asked_at TIMESTAMP WITH TIME ZONE, ADD COLUMN confirmed_at TIMESTAMP WITH TIME ZONE""")
    op.execute("DELETE FROM intel_subscribers")
    op.execute("""ALTER TABLE intel_subscribers DROP COLUMN clerk_id, ADD COLUMN email TEXT NOT NULL UNIQUE,
    ADD COLUMN token_hash TEXT NOT NULL UNIQUE, ADD COLUMN confirmed_at TIMESTAMP WITH TIME ZONE""")
    op.execute("ALTER TABLE profile_entries ADD COLUMN details TEXT NOT NULL DEFAULT ''")
    op.execute("ALTER TABLE profiles ADD COLUMN key_hash TEXT")
    op.execute("UPDATE profiles SET key_hash = 'none:' || handle")
    op.execute("ALTER TABLE profiles ALTER COLUMN key_hash SET NOT NULL, ADD CONSTRAINT profiles_key_hash_key UNIQUE (key_hash), DROP COLUMN clerk_id")
