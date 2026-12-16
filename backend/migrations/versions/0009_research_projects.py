"""Persist long-lived research projects and backfill existing runs."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_projects",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("workspace_id", sa.String(64), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("folder_id", sa.String(32), sa.ForeignKey("folders.id", ondelete="SET NULL")),
        sa.Column("guide_id", sa.String(32), sa.ForeignKey("notes.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_research_projects_workspace_updated", "research_projects", ["workspace_id", "updated_at"])
    op.add_column("research_runs", sa.Column("request_id", sa.String(32)))
    op.add_column("research_runs", sa.Column("changes", sa.JSON()))
    # Inline the nullable FK via native SQLite ALTER ADD COLUMN; avoid copying the run
    # table, which is referenced by existing per-run snapshots.
    op.execute("ALTER TABLE research_runs ADD COLUMN project_id VARCHAR(32) REFERENCES research_projects(id) ON DELETE SET NULL")
    op.create_index("ix_research_runs_project_created", "research_runs", ["project_id", "created_at"])
    op.create_index("uq_research_runs_workspace_request", "research_runs", ["workspace_id", "request_id"], unique=True)
    op.create_table(
        "research_memberships",
        sa.Column("project_id", sa.String(32), sa.ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("work_id", sa.String(32), sa.ForeignKey("scholarly_works.id"), primary_key=True),
        sa.Column("first_run_id", sa.String(32), sa.ForeignKey("research_runs.id"), nullable=False),
        sa.Column("latest_run_id", sa.String(32), sa.ForeignKey("research_runs.id"), nullable=False),
        sa.Column("overrides", sa.JSON(), nullable=False),
        sa.Column("reading_state", sa.String(8), nullable=False),
    )
    op.create_table(
        "research_project_notes",
        sa.Column("project_id", sa.String(32), sa.ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("note_id", sa.String(32), sa.ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_table(
        "research_discoveries",
        sa.Column("project_id", sa.String(32), sa.ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("identity", sa.String(300), primary_key=True),
        sa.Column("first_run_id", sa.String(32), sa.ForeignKey("research_runs.id"), nullable=False),
    )
    op.execute("""
        INSERT INTO research_projects (id, workspace_id, scope, folder_id, guide_id, created_at, updated_at)
        SELECT r.id, r.workspace_id, r.scope, r.folder_id, r.note_id, r.created_at, coalesce(t.finished_at, r.created_at)
          FROM research_runs r JOIN tasks t ON t.id = r.task_id AND t.workspace_id = r.workspace_id
    """)
    op.execute("UPDATE research_runs SET project_id = id WHERE id IN (SELECT id FROM research_projects)")
    op.execute("""
        INSERT INTO research_discoveries (project_id, identity, first_run_id)
        SELECT r.project_id, w.identity, r.id FROM research_papers p
          JOIN research_runs r ON r.id = p.run_id AND r.project_id IS NOT NULL
          JOIN scholarly_works w ON w.id = p.work_id AND w.workspace_id = r.workspace_id
    """)
    op.execute("""
        INSERT INTO research_memberships (project_id, work_id, first_run_id, latest_run_id, overrides, reading_state)
        SELECT r.project_id, p.work_id, r.id, r.id, p.overrides, 'unread' FROM research_papers p
          JOIN research_runs r ON r.id = p.run_id AND r.project_id IS NOT NULL
          JOIN scholarly_works w ON w.id = p.work_id AND w.workspace_id = r.workspace_id
    """)


def downgrade():
    op.drop_table("research_discoveries")
    op.drop_table("research_project_notes")
    op.drop_table("research_memberships")
    op.drop_index("uq_research_runs_workspace_request", table_name="research_runs")
    op.drop_index("ix_research_runs_project_created", table_name="research_runs")
    op.execute("ALTER TABLE research_runs DROP COLUMN project_id")
    op.execute("ALTER TABLE research_runs DROP COLUMN request_id")
    op.execute("ALTER TABLE research_runs DROP COLUMN changes")
    op.drop_table("research_projects")
