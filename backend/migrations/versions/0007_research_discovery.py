"""Add research runs, scholarly works, and collection memberships."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("sha256", sa.String(64), nullable=True))
    op.create_index("ix_documents_workspace_sha256", "documents", ["workspace_id", "sha256"])
    op.create_table(
        "research_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("task_id", sa.String(32), sa.ForeignKey("tasks.id"), nullable=False, unique=True),
        sa.Column("folder_id", sa.String(32), sa.ForeignKey("folders.id", ondelete="SET NULL")),
        sa.Column("note_id", sa.String(32), sa.ForeignKey("notes.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("scope", sa.JSON, nullable=False),
        sa.Column("checkpoint", sa.JSON, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
    )
    op.create_index("ix_research_runs_workspace_created", "research_runs", ["workspace_id", "created_at"])
    op.create_table(
        "scholarly_works",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("identity", sa.String(300), nullable=False),
        sa.Column("metadata_record", sa.JSON, nullable=False),
        sa.Column("document_id", sa.String(32), sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.UniqueConstraint("workspace_id", "identity"),
    )
    op.create_table(
        "research_papers",
        sa.Column("run_id", sa.String(32), sa.ForeignKey("research_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("work_id", sa.String(32), sa.ForeignKey("scholarly_works.id"), primary_key=True),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("assessment", sa.JSON, nullable=False),
        sa.Column("acquisition", sa.JSON, nullable=False),
        sa.Column("overrides", sa.JSON, nullable=False),
        sa.Column("snapshot", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("research_papers")
    op.drop_table("scholarly_works")
    op.drop_index("ix_research_runs_workspace_created", table_name="research_runs")
    op.drop_table("research_runs")
    op.drop_index("ix_documents_workspace_sha256", table_name="documents")
    op.drop_column("documents", "sha256")
