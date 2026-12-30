"""Local, explicit project-to-folder catalog (no Tkinter). Never alters mapped folders."""
import json
import ntpath
import os
import tempfile
from pathlib import Path

SEEDS = {}


def folder_key(path):
    return ntpath.normcase(ntpath.normpath(path))


def project_names(projects, query):
    query = query.strip().casefold()
    return sorted((n for n in projects if query in n.casefold()), key=str.casefold)


def folder_rows(paths, query):
    query = query.strip().casefold()
    rows = {}
    for path in paths:
        name = ntpath.basename(ntpath.normpath(path)) or path
        if query in path.casefold() or query in name.casefold():
            rows.setdefault(folder_key(path), (name, path))
    return sorted(rows.values(), key=lambda row: (row[0].casefold(), folder_key(row[1])))


def load_catalog(path):
    try:
        projects = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {name: list(folders) for name, folders in SEEDS.items()}
    if not isinstance(projects, dict) or any(
        not name.strip() or not isinstance(folders, list)
        or any(not isinstance(p, str) or not ntpath.isabs(p) for p in folders)
        for name, folders in projects.items()
    ):
        raise ValueError("Invalid project catalog")
    return projects


def save_catalog(path, projects):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False, suffix=".tmp") as out:
        temp = Path(out.name)
        try:
            json.dump(projects, out, ensure_ascii=False, indent=2)
            out.write("\n")
        except BaseException:
            out.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
