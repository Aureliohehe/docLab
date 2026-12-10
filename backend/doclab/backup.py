"""Copy a stopped workspace to a new data directory."""
import argparse
import fcntl
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from .workspace_models import MODEL_KEY_FILE


def snapshot(source: Path, destination: Path):
    source = source.resolve(strict=True)
    database = source / "doclab.sqlite3"
    if not database.is_file():
        raise ValueError("Source must be a DocLab data directory.")
    if source == destination.resolve() or source in destination.resolve().parents:
        raise ValueError("Choose a destination outside the source directory.")

    with (source / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Stop the source backend before taking a snapshot.") from error
        destination.mkdir(mode=0o700)
        try:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as original, closing(
                sqlite3.connect(destination / database.name)
            ) as backup:
                if original.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError("The source SQLite integrity check failed.")
                original.backup(backup)
                model_key = source / MODEL_KEY_FILE
                if model_key.is_file():
                    target = destination / MODEL_KEY_FILE
                    shutil.copyfile(model_key, target)
                    target.chmod(0o600)
                for table, directory in (("documents", "originals"), ("artifacts", "artifacts")):
                    folder = destination / directory
                    folder.mkdir()
                    for (identifier,) in original.execute(f"SELECT id FROM {table}"):
                        if not re.fullmatch("[0-9a-f]{32}", identifier):
                            raise ValueError("A database file identifier is invalid.")
                        shutil.copyfile(source / directory / identifier, folder / identifier)
        except BaseException:
            shutil.rmtree(destination)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        snapshot(args.source, args.destination)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(f"Workspace snapshot written to {args.destination}")


if __name__ == "__main__":
    main()
