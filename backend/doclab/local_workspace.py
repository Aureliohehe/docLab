import secrets

from sqlalchemy import select, union_all

from .models import Document, Folder, LocalWorkspace, Note, ResearchRun, Task, Workspace, WorkspaceModel, WorkspaceSettings


def existing_workspace(db):
    activity = union_all(
        select(Document.workspace_id, Document.created_at.label("activity_at")),
        select(Note.workspace_id, Note.updated_at),
        select(ResearchRun.workspace_id, ResearchRun.created_at),
        select(Task.workspace_id, Task.created_at),
    ).subquery()
    workspace_id = db.scalar(select(activity.c.workspace_id).order_by(
        activity.c.activity_at.desc(), activity.c.workspace_id,
    ).limit(1))
    if workspace_id:
        return workspace_id
    for model in (Folder, WorkspaceModel, WorkspaceSettings):
        workspace_id = db.scalar(select(model.workspace_id).order_by(model.workspace_id).limit(1))
        if workspace_id:
            return workspace_id
    return db.scalar(select(Workspace.id).order_by(Workspace.id).limit(1))


def load_local_workspace(db, preferred_id=None):
    selected = db.get(LocalWorkspace, 1)
    if preferred_id:
        if db.get(Workspace, preferred_id) is None:
            raise RuntimeError("DOCLAB_LOCAL_WORKSPACE_ID does not identify a workspace in this data directory.")
        workspace_id = preferred_id
    elif selected is not None:
        return selected.workspace_id
    else:
        workspace_id = existing_workspace(db)
        if workspace_id is None:
            workspace_id = secrets.token_hex(32)
            db.add(Workspace(id=workspace_id))
            db.flush()

    if selected is None:
        db.add(LocalWorkspace(id=1, workspace_id=workspace_id))
    else:
        selected.workspace_id = workspace_id
    return workspace_id
