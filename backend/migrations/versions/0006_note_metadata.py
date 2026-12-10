"""Store note organization and PDF references."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("notes", sa.Column("favorite", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("notes", sa.Column("tags", sa.JSON(), nullable=True))
    op.add_column("notes", sa.Column("sources", sa.JSON(), nullable=True))
    op.add_column("notes", sa.Column("origin", sa.String(12), nullable=True))
    op.execute("UPDATE notes SET origin = 'assistant' WHERE answer_id IS NOT NULL")


def downgrade():
    for column in ("origin", "sources", "tags", "favorite"):
        op.drop_column("notes", column)
