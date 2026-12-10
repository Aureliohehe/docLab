"""Store task execution timestamps and results."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tasks", sa.Column("started_at", sa.String(40), nullable=True))
    op.add_column("tasks", sa.Column("finished_at", sa.String(40), nullable=True))
    op.add_column("tasks", sa.Column("result", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("tasks", "result")
    op.drop_column("tasks", "finished_at")
    op.drop_column("tasks", "started_at")
