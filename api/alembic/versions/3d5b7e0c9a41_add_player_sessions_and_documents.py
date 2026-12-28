"""Add player sessions and documents

Revision ID: 3d5b7e0c9a41
Revises: 684f2e4cbdc5
Create Date: 2026-12-28 22:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3d5b7e0c9a41"
down_revision: str | None = "684f2e4cbdc5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "player_sessions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("sub", sa.String(), nullable=False),
        sa.Column("username", sa.String(), nullable=True),
        sa.Column("expires_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_player_sessions_expires_at", "player_sessions", ["expires_at"])
    op.create_table(
        "documents",
        sa.Column("game", sa.String(), nullable=False),
        sa.Column("collection", sa.String(length=64), nullable=False),
        sa.Column("owner", sa.String(), nullable=False),
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_name", sa.String(), nullable=True),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("public", sa.Boolean(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("game", "collection", "owner", "id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("documents")
    op.drop_table("player_sessions")
