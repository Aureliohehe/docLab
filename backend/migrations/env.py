import os
from pathlib import Path

from alembic import context

from doclab.db import make_engine
from doclab.models import Base

if context.is_offline_mode():
    raise RuntimeError("DocLab migrations require a SQLite connection.")

connection = context.config.attributes.get("connection")
if connection is None:
    root = Path(os.environ.get("DOCLAB_DATA_DIR", "data")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with make_engine(root / "doclab.sqlite3").connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
else:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
