"""Read-only folder comparison logic (no Tkinter). Never writes, moves or deletes files."""
import hashlib
import ntpath
import os
import stat
from pathlib import Path
from index_core import norm

REPARSE = 0x400
PLACEHOLDER = 0x1000 | 0x40000 | 0x400000
LINK_TAGS = {0xA0000003, 0xA000000C}
MATCH = "নাম ও সাইজ মিলে; যাচাই হয়নি"
LIMIT = 5000
HASH_LIMIT = 64 * 1024 * 1024


def path_key(s):
    return ntpath.normcase(ntpath.normpath(s))


name_key = norm


def local_path(p):
    if os.name != "nt":
        return Path(p).is_absolute()
    drive, tail = ntpath.splitdrive(p)
    if len(drive) != 2 or drive[1] != ":" or not tail.startswith("\\"):
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") in (2, 3, 6)


def is_link(s):
    return stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) in LINK_TAGS


def verified_relation(a, b):
    if not local_path(a) or not local_path(b) or path_key(a) == path_key(b):
        return False
    try:
        sa, sb = os.lstat(a), os.lstat(b)
        if not (is_link(sa) or is_link(sb)):
            return False
        return os.path.isdir(a) and os.path.isdir(b) and os.path.samefile(a, b)
    except OSError:
        return False


def root_link_target(p):
    if not local_path(p):
        return None
    try:
        if not is_link(os.lstat(p)):
            return None
        result = str(Path(p).resolve(strict=True))
        return result if verified_relation(p, result) else None
    except (OSError, RuntimeError):
        return None


def manifest(root, stop=None, limit=LIMIT):
    files, notes = {}, []
    if not local_path(root):
        return files, ["লোকাল ড্রাইভ নয় বা এখন পাওয়া যাচ্ছে না"]
    try:
        st = os.lstat(root)
        resolved = str(Path(root).resolve(strict=True))
        if path_key(resolved) != path_key(root) or getattr(st, "st_file_attributes", 0) & (REPARSE | PLACEHOLDER) or is_link(st):
            return files, ["লিংক বা অনলাইন ফোল্ডার অনুসরণ করা হয়নি"]
        if not stat.S_ISDIR(st.st_mode):
            return files, ["ফোল্ডারটি পাওয়া যায়নি"]
    except (OSError, RuntimeError):
        return files, ["ফোল্ডারটি পড়া যায়নি"]
    todo, skipped, seen = [(root, "")], 0, 0
    while todo:
        if stop and stop.is_set():
            return files, ["তুলনা থামানো হয়েছে"]
        folder, prefix = todo.pop()
        try:
            with os.scandir(folder) as it:
                for item in it:
                    seen += 1
                    if stop and stop.is_set():
                        return files, ["তুলনা থামানো হয়েছে"]
                    if seen > limit:
                        notes.append(f"প্রথম {limit:,}টি এন্ট্রি পর্যন্ত দেখা হয়েছে")
                        todo.clear()
                        break
                    rel = os.path.join(prefix, item.name)
                    try:
                        st = item.stat(follow_symlinks=False)
                    except OSError:
                        skipped += 1
                        continue
                    if getattr(st, "st_file_attributes", 0) & (REPARSE | PLACEHOLDER) or is_link(st):
                        skipped += 1
                    elif stat.S_ISDIR(st.st_mode):
                        todo.append((item.path, rel))
                    elif stat.S_ISREG(st.st_mode):
                        files.setdefault(name_key(rel), []).append((rel, item.path, st.st_size, st.st_mtime_ns))
                    else:
                        skipped += 1
        except OSError:
            skipped += 1
    if skipped:
        notes.append(f"{skipped}টি লিংক, অনলাইন বা অপাঠ্য এন্ট্রি বাদ")
    return files, notes


def compare(a, b, stop=None):
    if verified_relation(a, b):
        return True, [], [], None
    left, ln = manifest(a, stop)
    right, rn = manifest(b, stop)
    rows = []
    for k in sorted(left.keys() | right.keys()):
        l, r = left.get(k, []), right.get(k, [])
        if len(l) > 1 or len(r) > 1:
            rows.append((l[0][0] if l else r[0][0], "একই নামে একাধিক পাথ; আলাদা করে দেখুন", None, None))
            continue
        x, y = (l or [None])[0], (r or [None])[0]
        status = ("শুধু বামে" if y is None else "শুধু ডানে" if x is None
                  else "একই পাথে সাইজ আলাদা" if x[2] != y[2] else MATCH)
        rows.append(((x or y)[0], status, x, y))
    totals = tuple((sum(map(len, side.values())), sum(f[2] for group in side.values() for f in group)) for side in (left, right))
    return False, [f"বামে: {n}" for n in ln]+[f"ডানে: {n}" for n in rn], rows, totals


def file_hash(record, stop=None):
    _, p, size, modified = record
    if size > HASH_LIMIT:
        raise ValueError("একবারে প্রতি ফাইল সর্বোচ্চ ৬৪ MiB যাচাই করা যাবে।")
    def validate(s):
        if (not stat.S_ISREG(s.st_mode) or is_link(s)
                or getattr(s, "st_file_attributes", 0) & (REPARSE | PLACEHOLDER)
                or (s.st_size, s.st_mtime_ns) != (size, modified)):
            raise ValueError("ফাইল বদলেছে বা লোকাল নয়; আবার তুলনা করুন।")
    if not local_path(p) or path_key(str(Path(p).resolve(strict=True))) != path_key(p):
        raise ValueError("লিংক বা লোকাল নয় এমন ফাইল পড়া হবে না।")
    validate(os.lstat(p))
    h = hashlib.sha256()
    with open(p, "rb") as f:
        validate(os.fstat(f.fileno()))
        while chunk := f.read(1024 * 1024):
            if stop and stop.is_set():
                raise ValueError("যাচাই থামানো হয়েছে।")
            h.update(chunk)
        validate(os.fstat(f.fileno()))
    validate(os.lstat(p))
    return h.digest()


