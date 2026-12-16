"""Project membership changes are committed together with the finished discovery run."""

from sqlalchemy import and_, select

from ..models import (Note, ResearchDiscovery, ResearchMembership, ResearchPaper, ResearchProject,
                      ResearchProjectNote, ResearchRun, ScholarlyWork, timestamp)

METADATA_FIELDS = ("title", "authors", "abstract", "date", "venue", "doi", "arxiv", "kind", "pdfs")


def memberships(db, project):
    return list(db.execute(
        select(ResearchMembership, ResearchPaper, ScholarlyWork)
        .join(ResearchPaper, and_(ResearchPaper.run_id == ResearchMembership.latest_run_id,
                                  ResearchPaper.work_id == ResearchMembership.work_id))
        .join(ResearchRun, ResearchRun.id == ResearchPaper.run_id)
        .join(ScholarlyWork, ScholarlyWork.id == ResearchMembership.work_id)
        .where(ResearchMembership.project_id == project.id, ResearchRun.project_id == project.id,
               ResearchRun.workspace_id == project.workspace_id, ScholarlyWork.workspace_id == project.workspace_id)
        .order_by(ResearchMembership.first_run_id, ResearchPaper.position, ScholarlyWork.id)
    ))


def add_full_text(run, work, paper):
    if run.changes is None:
        return
    entry = {"work_id": work.id, "title": paper.snapshot["title"]}
    if not any(item["work_id"] == work.id for item in run.changes["new_full_text"]):
        run.changes = {**run.changes, "new_full_text": [*run.changes["new_full_text"], entry]}


def finish_project(db, run, rows, checkpoint):
    if not run.project_id:
        return
    project = db.get(ResearchProject, run.project_id)
    if project is None or project.workspace_id != run.workspace_id:
        return
    project.updated_at = timestamp()
    if run.note_id and not project.guide_id:
        project.guide_id = run.note_id
    if run.changes is not None:
        for paper, work in rows:
            if paper.acquisition.get("status") == "imported":
                add_full_text(run, work, paper)
        return

    previous = {work.id: (member, paper) for member, paper, work in memberships(db, project)}
    seen_categories = {paper.assessment["category"] for _, paper in previous.values()}
    changes = {"new_papers": [], "new_important": [], "new_full_text": [], "new_discoveries": [],
               "metadata": [], "priorities": [], "directions": [], "versions": [],
               "coverage": {"queries": checkpoint["plan"]["queries"], "year_from": run.scope["year_from"],
                            "year_to": run.scope["year_to"], "since": checkpoint.get("since"),
                            "candidates": checkpoint["usage"]["candidates"],
                            "normalized": checkpoint.get("normalized"), "relevant": checkpoint.get("relevant"),
                            "warnings": checkpoint["warnings"], "rule": checkpoint["rule"]}}
    candidates = {entry["identity"]: entry for entry in checkpoint.get("discovered", [])}
    if candidates:
        seen = set(db.scalars(select(ResearchDiscovery.identity).where(
            ResearchDiscovery.project_id == project.id, ResearchDiscovery.identity.in_(candidates))))
        for identity, entry in candidates.items():
            if identity not in seen:
                db.add(ResearchDiscovery(project_id=project.id, identity=identity, first_run_id=run.id))
                changes["new_discoveries"].append(entry)
    for paper, work in rows:
        entry = {"work_id": work.id, "title": paper.snapshot["title"]}
        prior = previous.get(work.id)
        recommended = paper.assessment
        if prior is None:
            db.add(ResearchMembership(project_id=project.id, work_id=work.id, first_run_id=run.id,
                                      latest_run_id=run.id, overrides=dict(paper.overrides)))
            changes["new_papers"].append(entry)
            if recommended["priority"] == "优先阅读":
                changes["new_important"].append(entry)
        else:
            member, older = prior
            member.latest_run_id = run.id
            fields = [field for field in METADATA_FIELDS if older.snapshot.get(field) != paper.snapshot.get(field)]
            if fields:
                changes["metadata"].append({**entry, "fields": fields})
            if older.assessment["priority"] != recommended["priority"]:
                changes["priorities"].append({**entry, "from": older.assessment["priority"], "to": recommended["priority"]})
        if paper.acquisition.get("status") == "imported":
            changes["new_full_text"].append(entry)
        category = recommended["category"]
        if category not in seen_categories:
            changes["directions"].append(category)
            seen_categories.add(category)
        publication = paper.snapshot.get("publication")
        old_publication = prior[1].snapshot.get("publication") if prior else None
        if publication and (not old_publication or publication["doi"] != old_publication["doi"]):
            changes["versions"].append({**entry, "doi": publication["doi"]})
    run.changes = changes


def project_notes(db, project):
    return list(db.scalars(select(Note).join(ResearchProjectNote, ResearchProjectNote.note_id == Note.id)
                           .where(ResearchProjectNote.project_id == project.id, Note.workspace_id == project.workspace_id)
                           .order_by(Note.updated_at.desc(), Note.id)))
