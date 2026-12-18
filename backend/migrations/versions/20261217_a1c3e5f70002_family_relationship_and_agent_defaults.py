"""resident_relationship on family links; agent configs follow the global provider by default

Revision ID: a1c3e5f70002
Revises: 07f5726b5359
Create Date: 2026-12-17
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c3e5f70002"
down_revision: str | None = "07f5726b5359"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "resident_family_links",
        sa.Column("resident_relationship", sa.String(length=50), nullable=True),
    )
    # Phase 1 seeded every agent with a hard-coded mock provider. From Phase 2, "default" means
    # "use LLM_PROVIDER / the provider's default model", so the env var can switch providers.
    op.execute(
        "UPDATE agent_configs SET provider = 'default', model = 'default' "
        "WHERE provider = 'mock' AND model = 'mock-deterministic'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE agent_configs SET provider = 'mock', model = 'mock-deterministic' "
        "WHERE provider = 'default' AND model = 'default'"
    )
    op.drop_column("resident_family_links", "resident_relationship")
