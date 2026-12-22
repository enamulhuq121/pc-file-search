"""Headless checks with fictitious paths only."""
import csv
import json
import runpy
import tempfile
from pathlib import Path
from threading import Event
from folder_advisor import analyze, protect
from folder_map import compare
from project_view import load_catalog, save_catalog

app = runpy.run_path(str(Path(__file__).with_name("PC-File-Search.py")))
with tempfile.TemporaryDirectory() as scratch:
    base = Path(scratch)
    (base / "Data").mkdir()
    (base / "Verified.json").write_text(json.dumps({
        "drives": {"D": {"Parts": 1}}, "verified_parts": 1, "file_count": 2
    }))
    with (base / "Data" / "D-001.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Drive", "File name", "Extension", "Folder", "Full path", "Bytes", "Modified (local)", "Attributes"])
        for name in ("কোর্স নোট.txt", "Sample Story.docx"):
            writer.writerow(["D", name, Path(name).suffix, r"D:\Demo", "D:\\Demo\\" + name, 12, "2026-01-01", ""])
    paths, count = app["paths_index"](base)
    assert count == 2
    assert len(app["find"](paths, "নোট", "D", "name")[0]) == 1
    assert len(app["find"](paths, "sample story", "D", "name")[0]) == 1
    assert not app["find"](paths, "sample story", "C", "name")[0]
    assert len(app["find"](paths, "demo", "D", "folder")[0]) == 1
    assert len(app["find_inside"](paths, r"D:\Demo")[0]) == 2
    assert analyze(paths, r"D:\Demo", Event())[0] == 2
    catalog = base / "Project-Folders.json"
    assert load_catalog(catalog) == {}
    save_catalog(catalog, {"Demo": [r"D:\Demo"]})
    assert load_catalog(catalog) == {"Demo": [r"D:\Demo"]}
    assert protect(r"D:\Demo\Work", (), (r"d:\demo",))
    assert callable(compare)
print("PASS: synthetic index, English/Bangla search, drive filter, folder search, advisor and project catalogue")
