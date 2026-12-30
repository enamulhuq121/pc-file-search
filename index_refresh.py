"""Rebuild the index for chosen drives so new files show up in search.

Run Update-Index.bat, or:  python index_refresh.py D E

What it does:
  * Lists folders and files on the chosen drives (names, sizes, dates only).
    It never opens, moves, renames or deletes any of your files.
  * Does not follow links or junctions, and skips cloud-only (online) folders,
    $Recycle.Bin and System Volume Information.
  * Writes the new index to Index-new/ first and checks it. Only then does it
    swap it in. The old Data folder and Verified.json are kept in
    Index-backup-<date-time>/ (delete that folder yourself when happy).
  * Drives you do not name keep their existing CSV parts unchanged.
"""
import csv
import datetime as dt
import json
import os
import shutil
import stat
import sys
from pathlib import Path

from index_core import HEADER, CACHE_NAME, read_csv_rows, read_verified, part_paths, paths_index

BASE = Path(__file__).resolve().parent
PART_ROWS = 200_000
SKIP_DIRS = {'$recycle.bin', 'system volume information'}
REPARSE = 0x400
ONLINE = 0x1000 | 0x40000 | 0x400000
ATTR_NAMES = [(0x1, 'ReadOnly'), (0x2, 'Hidden'), (0x4, 'System'), (0x20, 'Archive'), (0x80, 'Normal'),
              (0x100, 'Temporary'), (0x200, 'SparseFile'), (0x400, 'ReparsePoint'), (0x800, 'Compressed'),
              (0x1000, 'Offline'), (0x2000, 'NotContentIndexed'), (0x4000, 'Encrypted')]


def attributes(st):
    bits = getattr(st, 'st_file_attributes', 0)
    return ', '.join(name for bit, name in ATTR_NAMES if bits & bit)


def scan(root, label, report=lambda kind, value: None):
    """Yield index rows for every file under root. label is the Windows root, e.g. 'D:\\'.

    Read-only: only directory listings and file metadata are read.
    """
    drive = label[0].upper()
    todo = [(str(root), label.rstrip('\\'))]
    while todo:
        real, shown = todo.pop()
        try:
            with os.scandir(real) as it:
                entries = sorted(it, key=lambda e: e.name.casefold())
        except OSError:
            report('skipped', shown)
            continue
        subdirs = []
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                report('skipped', shown + '\\' + e.name)
                continue
            attrs = getattr(st, 'st_file_attributes', 0)
            if stat.S_ISDIR(st.st_mode):
                if e.name.casefold() in SKIP_DIRS or attrs & (REPARSE | ONLINE) or e.is_symlink():
                    report('skipped', shown + '\\' + e.name)
                else:
                    subdirs.append((e.path, shown + '\\' + e.name))
            elif stat.S_ISREG(st.st_mode):
                modified = dt.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
                folder = shown if len(shown) > 2 else shown + '\\'
                ext = os.path.splitext(e.name)[1]
                yield [drive, e.name, ext, folder, shown + '\\' + e.name, str(st.st_size), modified, attributes(st)]
            else:
                report('skipped', shown + '\\' + e.name)
        report('folder', shown)
        todo.extend(reversed(subdirs))


def write_parts(rows, data_dir, drive):
    """Write rows into <drive>-001.csv, <drive>-002.csv ... Returns (parts, files)."""
    parts = files = 0
    out = writer = None
    try:
        for row in rows:
            if files % PART_ROWS == 0:
                if out:
                    out.close()
                parts += 1
                out = (data_dir / f'{drive}-{parts:03}.csv').open('w', encoding='utf-8-sig', newline='')
                writer = csv.writer(out)
                writer.writerow(HEADER)
            writer.writerow(row)
            files += 1
    finally:
        if out:
            out.close()
    return parts, files


def count_rows(paths):
    return sum(1 for p in paths for _ in read_csv_rows(p))


def refresh(base, drives, roots=None, report=lambda kind, value: None, now=None):
    """Rescan drives (e.g. ['D']) into base's index. roots maps a drive to the folder to scan
    (used by tests); by default the drive root, e.g. D:\\. Returns the backup folder or None."""
    base = Path(base)
    drives = [d.upper() for d in drives]
    roots = roots or {}
    for d in drives:
        if len(d) != 1 or not d.isalpha():
            raise ValueError(f'"{d}" ড্রাইভের অক্ষর নয়।')
        root = Path(roots.get(d, f'{d}:\\'))
        if not root.is_dir():
            raise ValueError(f'{d}: ড্রাইভ পাওয়া যাচ্ছে না।')
    verified_file = base / 'Verified.json'
    old = read_verified(base) if verified_file.exists() else {'drives': {}, 'verified_parts': 0, 'file_count': 0}
    if old.get('drives'):
        paths_index(base)  # the current index must be whole before we build on it
    stage = base / 'Index-new'
    if stage.exists():
        shutil.rmtree(stage)  # our own unfinished work from an earlier run
    (stage / 'Data').mkdir(parents=True)
    new = {k: v for k, v in old.items()}
    new_drives = {}
    for d, stats in old.get('drives', {}).items():
        if d.upper() in drives:
            continue
        kept = part_paths(base, {'drives': {d: stats}})
        for p in kept:
            shutil.copy2(p, stage / 'Data' / p.name)
        new_drives[d] = {**stats, 'Files': count_rows(kept)}
    for d in drives:
        old_key = next((k for k in old.get('drives', {}) if k.upper() == d), d)
        report('drive', d)
        parts, files = write_parts(scan(roots.get(d, f'{d}:\\'), f'{d}:\\', report), stage / 'Data', old_key)
        new_drives[old_key] = {**old.get('drives', {}).get(old_key, {}), 'Parts': parts, 'Files': files}
    new['drives'] = dict(sorted(new_drives.items()))
    new['verified_parts'] = sum(s.get('Parts', 0) for s in new_drives.values())
    new['file_count'] = sum(s['Files'] for s in new_drives.values())
    new['verified_at'] = (now or dt.datetime.now()).isoformat(timespec='seconds')
    (stage / 'Verified.json').write_text(json.dumps(new, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Check the new index completely before touching the old one.
    staged, total = paths_index(stage)
    if count_rows(staged) != total:
        raise ValueError('নতুন ইনডেক্স যাচাইয়ে মেলেনি; পুরোনো ইনডেক্স যেমন ছিল তেমনই আছে।')
    backup = None
    if verified_file.exists() or (base / 'Data').exists():
        backup = base / f"Index-backup-{(now or dt.datetime.now()).strftime('%Y%m%d-%H%M%S')}"
        backup.mkdir()
    moved = []
    try:
        for name in ('Data', 'Verified.json'):
            if (base / name).exists():
                os.replace(base / name, backup / name)
                moved.append(name)
        for name in ('Data', 'Verified.json'):
            os.replace(stage / name, base / name)
    except OSError:
        for name in ('Data', 'Verified.json'):
            if name in moved and not (base / name).exists():
                os.replace(backup / name, base / name)
            elif name in moved:
                # The new copy got in; put the old one back.
                os.replace(base / name, stage / name)
                os.replace(backup / name, base / name)
        raise
    shutil.rmtree(stage, ignore_errors=True)
    (base / CACHE_NAME).unlink(missing_ok=True)  # the app rebuilds it on next start
    return backup


def main(argv):
    drives = [a.strip(':\\ ').upper() for a in argv if a.strip(':\\ ')]
    if not drives:
        print('কোন ড্রাইভগুলো নতুন করে ইনডেক্স করবেন? (যেমন: D E)')
        drives = [a.strip(':\\ ').upper() for a in input('> ').replace(',', ' ').split() if a.strip(':\\ ')]
    if not drives:
        print('কোনো ড্রাইভ দেওয়া হয়নি। কিছুই বদলানো হয়নি।')
        return 0
    print('শুরুর আগে PC File Search অ্যাপটি বন্ধ রাখুন।')
    print('আপনার কোনো ফাইল সরানো, বদলানো বা মোছা হবে না; শুধু নাম ও সাইজের তালিকা পড়া হবে।')
    count = {'folder': 0, 'skipped': 0}

    def report(kind, value):
        if kind == 'drive':
            print(f'{value}: ড্রাইভ পড়ছি…')
        else:
            count[kind] += 1
            if kind == 'folder' and count['folder'] % 2000 == 0:
                print(f"  {count['folder']:,}টি ফোল্ডার দেখা হয়েছে…")
    try:
        backup = refresh(BASE, drives, report=report)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        print('ইনডেক্স হালনাগাদ হয়নি:', exc)
        return 1
    _, total = paths_index(BASE)
    print(f'হয়ে গেছে। এখন ইনডেক্সে {total:,}টি ফাইল।')
    if count['skipped']:
        print(f"{count['skipped']:,}টি লিংক, অনলাইন বা পড়া যায়নি এমন ফোল্ডার/ফাইল বাদ গেছে।")
    if backup:
        print(f'পুরোনো ইনডেক্স রাখা আছে: {backup.name}')
    print('এখন PC File Search চালু করুন। প্রথম খোঁজে একটু সময় লাগবে।')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
