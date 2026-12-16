"""Store the workspace selected for this local data directory."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "local_workspace",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_local_workspace_singleton"),
    )


def downgrade():
    op.drop_table("local_workspace")
