"""Headless checks with fictitious paths only. Needs no Tkinter."""
import csv
import datetime as dt
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from threading import Event

from advisor_core import analyze, protect
from catalog import load_catalog, save_catalog
from folder_compare import compare
from index_core import (CACHE_NAME, HEADER, Index, bangla_date, find, find_inside, index_date,
                        iter_rows, load_index, paths_index)
from index_refresh import refresh


def write_part(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)


def row(drive, folder, name, size=12):
    return [drive, name, Path(name).suffix, folder, folder + "\\" + name, size, "2026-01-01", ""]


def snapshot(root):
    """Every file and folder under root with its size, date and content."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            out[os.path.join(dirpath, d)] = ("dir", os.stat(os.path.join(dirpath, d)).st_mtime_ns)
        for f in filenames:
            p = os.path.join(dirpath, f)
            out[p] = (os.stat(p).st_size, os.stat(p).st_mtime_ns, Path(p).read_bytes())
    return out


with tempfile.TemporaryDirectory() as scratch:
    base = Path(scratch)
    (base / "Data").mkdir()
    (base / "Verified.json").write_text(json.dumps({
        "drives": {"D": {"Parts": 1}, "E": {"Parts": 1}}, "verified_parts": 2, "file_count": 5,
        "verified_at": "2026-12-21T10:00:00"}))
    write_part(base / "Data" / "D-001.csv", [
        row("D", r"D:\Demo", "কোর্স নোট.txt"), row("D", r"D:\Demo", "Sample Story.docx"),
        row("D", r"D:\Demo\Sub", "inner.txt"), row("D", r"D:\Other\Demo", "x.txt")])
    write_part(base / "Data" / "E-001.csv", [row("E", r"E:\Demo", "Sample Story.docx")])

    # Old list-of-paths API still works.
    paths, count = paths_index(base)
    assert count == 5
    assert len(find(paths, "নোট", "D", "name")[0]) == 1
    assert len(find(paths, "sample story", "D", "name")[0]) == 1
    assert len(find(paths, "sample story", "", "name")[0]) == 2
    assert not find(paths, "sample story", "C", "name")[0]
    assert len(find_inside(paths, r"D:\Demo")[0]) == 2
    assert find_inside(paths, r"d:\demo", "story")[0][0][0] == "Sample Story.docx"

    # Index loaded once, cached in SQLite beside the app.
    index, total, day = load_index(base)
    assert total == 5 and day == dt.date(2026, 12, 21) and not index.ready
    assert bangla_date(day) == "২১ ডিসেম্বর ২০২৬"
    hits, more = find(index, "demo", "D", "path")
    assert len(hits) == 4 and not more and index.ready and (base / CACHE_NAME).is_file()
    assert hits[0] == ("কোর্স নোট.txt", "D:", r"D:\Demo\কোর্স নোট.txt", "12", "2026-01-01")
    assert find(index, "demo", "D", "path", limit=3) == (hits[:3], True)
    assert find(index, "demo", "D", "path", limit=4) == (hits, False)
    folders = find(index, "demo", "D", "folder")[0]
    assert [f[2] for f in folders] == [r"D:\Demo", r"D:\Other\Demo"]
    assert [f[2] for f in find(index, "dem", "", "folder")[0]] == [r"D:\Demo", r"D:\Other\Demo", r"E:\Demo"]
    assert len(find(index, "sub", "D", "folder")[0]) == 1
    assert find_inside(index, r"D:\Demo", limit=1) == ([("কোর্স নোট.txt", "D:", r"D:\Demo\কোর্স নোট.txt", "12", "2026-01-01")], True)
    assert find_inside(index, r"D:\Demo", limit=1, page=1)[0][0][0] == "Sample Story.docx"
    assert not find_inside(index, r"D:\Demo", limit=1, page=1)[1]
    assert len(list(iter_rows(index))) == 5 and list(iter_rows(index))[0] == list(map(str, row("D", r"D:\Demo", "কোর্স নোট.txt")))

    # A stopped search returns nothing.
    stopped = Event()
    stopped.set()
    assert find(index, "demo", stop=stopped) == ([], False)
    assert list(iter_rows(index, stopped)) == []

    # The cache is reused, and rebuilt when a CSV part changes.
    second, _, _ = load_index(base)
    second.ensure()
    con = sqlite3.connect(base / CACHE_NAME)
    con.execute("UPDATE files SET full='D:\\Demo\\changed.txt', nfull='d:\\demo\\changed.txt' WHERE id=1")
    con.commit()
    con.close()
    assert find(load_index(base)[0], "changed", "D")[0]
    write_part(base / "Data" / "D-001.csv", [row("D", r"D:\Demo", "নতুন ফাইল.txt")])
    os.utime(base / "Data" / "D-001.csv", ns=(1, 1))
    fresh = load_index(base)[0]
    assert len(find(fresh, "নতুন", "D")[0]) == 1 and not find(fresh, "changed", "D")[0]

    # A broken cache file falls back to a rebuild; an unwritable one to memory.
    (base / CACHE_NAME).write_bytes(b"not a database")
    assert len(find(load_index(base)[0], "নতুন", "D")[0]) == 1
    mem = Index(paths, base / "missing-folder" / CACHE_NAME)
    assert len(find(mem, "নতুন", "D")[0]) == 1 and not (base / "missing-folder").exists()

    # A broken CSV is reported, as before.
    (base / "Data" / "E-001.csv").write_text("bad,header\n", encoding="utf-8")
    try:
        find(load_index(base)[0], "x")
        raise AssertionError("bad CSV header was accepted")
    except ValueError:
        pass
    write_part(base / "Data" / "E-001.csv", [row("E", r"E:\Demo", "Sample Story.docx")])

    # Date falls back to Verified.json's own date when it names none.
    (base / "Verified.json").write_text(json.dumps({
        "drives": {"D": {"Parts": 1}, "E": {"Parts": 1}}, "verified_parts": 2, "file_count": 2}))
    os.utime(base / "Verified.json", (dt.datetime(2026, 3, 5, 12).timestamp(),) * 2)
    assert index_date(base) == dt.date(2026, 3, 5)

    # Advisor and catalogue (no Tkinter).
    assert analyze(paths, r"D:\Demo", Event())[0] == 1
    assert analyze(load_index(base)[0], r"D:\Demo", Event())[0] == 1
    catalog = base / "Project-Folders.json"
    assert load_catalog(catalog) == {}
    save_catalog(catalog, {"Demo": [r"D:\Demo"]})
    assert load_catalog(catalog) == {"Demo": [r"D:\Demo"]}
    assert protect(r"D:\Demo\Work", (), (r"d:\demo",))
    assert callable(compare)

    # Index refresh: rescans one drive, keeps the other, never changes scanned files.
    disk = base / "fake-D"
    (disk / "ক্লাস" / "নতুন").mkdir(parents=True)
    (disk / "ক্লাস" / "নতুন" / "lesson 5.mp4").write_bytes(b"12345")
    (disk / "top.txt").write_text("hi", encoding="utf-8")
    (disk / "$RECYCLE.BIN").mkdir()
    (disk / "$RECYCLE.BIN" / "trash.txt").write_text("no", encoding="utf-8")
    try:
        os.symlink(disk / "ক্লাস", disk / "loop", target_is_directory=True)
    except OSError:
        pass
    before = snapshot(disk)
    catalog_before = catalog.read_bytes()
    backup = refresh(base, ["d"], roots={"D": disk}, now=dt.datetime(2026, 12, 30, 9, 15))
    assert snapshot(disk) == before, "refresh changed the user's files"
    assert catalog.read_bytes() == catalog_before
    assert backup.name == "Index-backup-20261230-091500"
    assert (backup / "Verified.json").is_file() and (backup / "Data" / "D-001.csv").is_file()
    assert not (base / "Index-new").exists()
    refreshed, total, day = load_index(base)
    assert total == 3 and day == dt.date(2026, 12, 30)
    got = find(refreshed, "lesson", "D", "name")[0]
    assert got and got[0][2] == r"D:\ক্লাস\নতুন\lesson 5.mp4" and got[0][3] == "5"
    assert find(refreshed, "top.txt", "D")[0][0][2] == r"D:\top.txt"
    assert not find(refreshed, "trash", "D")[0] and not find(refreshed, "loop", "D")[0]
    assert len(find(refreshed, "sample story", "E", "name")[0]) == 1
    verified = json.loads((base / "Verified.json").read_text(encoding="utf-8"))
    assert verified["drives"]["E"]["Parts"] == 1 and verified["verified_parts"] == 2
    assert find_inside(refreshed, r"D:\ক্লাস\নতুন")[0][0][0] == "lesson 5.mp4"
    try:
        refresh(base, ["Q"], roots={})
        raise AssertionError("missing drive was accepted")
    except ValueError:
        pass
    assert load_index(base)[1] == 3

print("PASS: index cache, English/Bangla search, drive filter, folder search, paging, stop, "
      "cache rebuild, index date, advisor, project catalogue, read-only index refresh")
