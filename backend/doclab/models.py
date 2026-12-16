from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, JSON, String, Table, Column, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def identifier():
    return uuid4().hex


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)


class LocalWorkspace(Base):
    __tablename__ = "local_workspace"
    __table_args__ = (CheckConstraint("id = 1", name="ck_local_workspace_singleton"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))


class Folder(Base):
    __tablename__ = "folders"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    name: Mapped[str] = mapped_column(String(60))


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    name: Mapped[str] = mapped_column(String(32))


document_tags = Table(
    "document_tags",
    Base.metadata,
    Column("document_id", ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_workspace_created", "workspace_id", "created_at"),
                      Index("ix_documents_workspace_sha256", "workspace_id", "sha256"))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("folders.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(180))
    size: Mapped[int] = mapped_column(Integer)
    pages: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)
    tags: Mapped[list[Tag]] = relationship(secondary=document_tags, lazy="selectin", order_by=Tag.name)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_workspace_created", "workspace_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    operation: Mapped[str] = mapped_column(String(10))
    parameters: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    error: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)
    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))
    result: Mapped[dict | None] = mapped_column(JSON)
    artifacts: Mapped[list["Artifact"]] = relationship(lazy="selectin", order_by="Artifact.position")


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("task_id", "position"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(180))
    position: Mapped[int] = mapped_column(Integer)
    size: Mapped[int] = mapped_column(Integer)


class DocumentIndex(Base):
    __tablename__ = "document_indexes"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    indexed_at: Mapped[str | None] = mapped_column(String(40))
    method: Mapped[str | None] = mapped_column(String(10))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    task: Mapped[Task] = relationship()


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "page_number", "position"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(String)
    vector: Mapped[dict[str, int]] = mapped_column(JSON)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversations_document_updated", "document_id", "updated_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    updated_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (Index("ix_answers_conversation_created", "conversation_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    question: Mapped[str] = mapped_column(String(1000))
    mode: Mapped[str] = mapped_column(String(12))
    page: Mapped[int | None] = mapped_column(Integer)
    selected_text: Mapped[str | None] = mapped_column(String(500))
    parts: Mapped[list] = mapped_column(JSON)
    sent_chunks: Mapped[int] = mapped_column(Integer)
    total_chunks: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (Index("ix_notes_workspace_updated", "workspace_id", "updated_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    answer_id: Mapped[str | None] = mapped_column(ForeignKey("answers.id", ondelete="SET NULL"), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String)
    updated_at: Mapped[str] = mapped_column(String(40), default=timestamp)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    tags: Mapped[list | None] = mapped_column(JSON)
    sources: Mapped[list | None] = mapped_column(JSON)
    origin: Mapped[str | None] = mapped_column(String(12))


class WorkspaceSettings(Base):
    __tablename__ = "workspace_settings"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    ocr_language: Mapped[str] = mapped_column(String(16))


class WorkspaceModel(Base):
    __tablename__ = "workspace_models"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[str] = mapped_column(String(32), default=identifier)
    base_url: Mapped[str | None] = mapped_column(String(500))
    model: Mapped[str | None] = mapped_column(String(160))
    encrypted_key: Mapped[str | None] = mapped_column(String)


class ResearchProject(Base):
    __tablename__ = "research_projects"
    __table_args__ = (Index("ix_research_projects_workspace_updated", "workspace_id", "updated_at"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    scope: Mapped[dict] = mapped_column(JSON)
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("folders.id", ondelete="SET NULL"))
    guide_id: Mapped[str | None] = mapped_column(ForeignKey("notes.id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)
    updated_at: Mapped[str] = mapped_column(String(40), default=timestamp)


class ResearchRun(Base):
    __tablename__ = "research_runs"
    __table_args__ = (Index("ix_research_runs_workspace_created", "workspace_id", "created_at"),
                      Index("ix_research_runs_project_created", "project_id", "created_at"),
                      Index("uq_research_runs_workspace_request", "workspace_id", "request_id", unique=True))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), unique=True)
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("folders.id", ondelete="SET NULL"))
    note_id: Mapped[str | None] = mapped_column(ForeignKey("notes.id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String(40), default=timestamp)
    scope: Mapped[dict] = mapped_column(JSON)
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("research_projects.id", ondelete="SET NULL"))
    request_id: Mapped[str | None] = mapped_column(String(32))
    changes: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class ScholarlyWork(Base):
    __tablename__ = "scholarly_works"
    __table_args__ = (UniqueConstraint("workspace_id", "identity"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=identifier)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    identity: Mapped[str] = mapped_column(String(300))
    metadata_record: Mapped[dict] = mapped_column(JSON)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))


class ResearchPaper(Base):
    __tablename__ = "research_papers"
    run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id", ondelete="CASCADE"), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey("scholarly_works.id"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    assessment: Mapped[dict] = mapped_column(JSON)
    acquisition: Mapped[dict] = mapped_column(JSON)
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    snapshot: Mapped[dict] = mapped_column(JSON)


class ResearchMembership(Base):
    __tablename__ = "research_memberships"
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey("scholarly_works.id"), primary_key=True)
    first_run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id"))
    latest_run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id"))
    overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    reading_state: Mapped[str] = mapped_column(String(8), default="unread")


class ResearchProjectNote(Base):
    __tablename__ = "research_project_notes"
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True)


class ResearchDiscovery(Base):
    __tablename__ = "research_discoveries"
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), primary_key=True)
    identity: Mapped[str] = mapped_column(String(300), primary_key=True)
    first_run_id: Mapped[str] = mapped_column(ForeignKey("research_runs.id"))
