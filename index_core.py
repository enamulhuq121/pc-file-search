"""Search logic shared by the app, its tools and its tests. No Tkinter here.

The index (Verified.json + Data/<drive>-<part>.csv) is read once and kept in a
SQLite cache beside the app (Index-cache.sqlite). The cache is rebuilt by itself
when Verified.json or any CSV part changes. If the cache cannot be written, the
same tables live in memory instead. Searches never touch the user's own files.
"""
import csv
import datetime as dt
import itertools
import json
import ntpath
import os
import re
import sqlite3
import threading
import unicodedata
import uuid
from pathlib import Path

HEADER = ['Drive', 'File name', 'Extension', 'Folder', 'Full path', 'Bytes', 'Modified (local)', 'Attributes']
LIMIT = 200
CACHE_NAME = 'Index-cache.sqlite'
SCHEMA = '2'
ERR_PARTS = 'ইনডেক্সের এক বা একাধিক অংশ পাওয়া যায়নি।'
ERR_HEADER = 'ইনডেক্সের একটি CSV অংশের কলাম মেলেনি।'
ERR_ROW = 'ইনডেক্সের একটি সারি পড়া যায়নি।'
DATE_KEYS = ('verified_at', 'verified', 'created_at', 'created', 'generated_at', 'generated',
             'updated_at', 'updated', 'indexed_at', 'date', 'timestamp')
MONTHS = ('জানুয়ারি', 'ফেব্রুয়ারি', 'মার্চ', 'এপ্রিল', 'মে', 'জুন', 'জুলাই', 'আগস্ট',
          'সেপ্টেম্বর', 'অক্টোবর', 'নভেম্বর', 'ডিসেম্বর')
DIGITS = str.maketrans('0123456789', '০১২৩৪৫৬৭৮৯')


def norm(s):
    return unicodedata.normalize('NFC', s).casefold()


def local(s):
    return bool(re.match(r'^[A-Za-z]:\\', s))


def read_verified(base):
    return json.loads((Path(base) / 'Verified.json').read_text(encoding='utf-8-sig'))


def part_paths(base, verified):
    return [Path(base) / 'Data' / f'{drive}-{n:03}.csv' for drive, stats in verified['drives'].items()
            for n in range(1, stats.get('Parts', 0) + 1)]


def paths_index(base):
    """Return (CSV part paths, file count) after checking every part exists."""
    d = read_verified(base)
    paths = part_paths(base, d)
    if len(paths) != d['verified_parts'] or any(not p.is_file() for p in paths):
        raise ValueError(ERR_PARTS)
    return paths, d['file_count']


def load_index(base, cache=True):
    """Return (Index, file count, index date or None)."""
    paths, total = paths_index(base)
    base = Path(base)
    return Index(paths, base / CACHE_NAME if cache else None, base / 'Verified.json'), total, index_date(base)


def _parse_date(value):
    if isinstance(value, (int, float)) and value > 0:
        try:
            return dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value).date()
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        m = re.match(r'\s*(\d{4})-(\d{1,2})-(\d{1,2})', value)
        if m:
            try:
                return dt.date(*map(int, m.groups()))
            except ValueError:
                return None
    return None


def index_date(base):
    """The index date from Verified.json; the file's own date if it names none."""
    path = Path(base) / 'Verified.json'
    try:
        data = read_verified(base)
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        lower = {str(k).casefold(): v for k, v in data.items()}
        for k in DATE_KEYS:
            found = _parse_date(lower.get(k))
            if found:
                return found
    try:
        return dt.date.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def bangla_date(day):
    if not day:
        return ''
    return f'{str(day.day).translate(DIGITS)} {MONTHS[day.month - 1]} {str(day.year).translate(DIGITS)}'


def read_csv_rows(path):
    """Yield the checked 8-column rows of one CSV part."""
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        rows = csv.reader(f)
        if next(rows, None) != HEADER:
            raise ValueError(ERR_HEADER)
        for r in rows:
            if len(r) != 8:
                raise ValueError(ERR_ROW)
            yield r


class Stopped(Exception):
    pass


class Index:
    """The CSV parts, loaded once into SQLite."""

    def __init__(self, paths, cache_file=None, verified=None):
        self.paths = [Path(p) for p in paths]
        self.cache_file = Path(cache_file) if cache_file else None
        self.verified = Path(verified) if verified else None
        self._lock = threading.Lock()
        self._uri = None
        self._keeper = None

    def drives(self):
        return sorted({p.name[0] for p in self.paths})

    @property
    def ready(self):
        return self._uri is not None

    def _signature(self):
        items = [SCHEMA]
        for p in ([self.verified] if self.verified else []) + self.paths:
            s = p.stat()
            items.append([p.name, s.st_size, s.st_mtime_ns])
        return json.dumps(items)

    def ensure(self):
        """Build or open the cache once. Raises ValueError on a broken CSV."""
        if self._uri:
            return
        with self._lock:
            if self._uri:
                return
            sig = self._signature()
            if self.cache_file:
                uri = self.cache_file.resolve().as_uri() + '?mode=ro'
                if self._valid(uri, sig):
                    self._uri = uri
                    return
                try:
                    self._build_file(sig)
                    if self._valid(uri, sig):
                        self._uri = uri
                        return
                except (OSError, sqlite3.Error):
                    pass
            name = f'file:pcfs_{uuid.uuid4().hex}?mode=memory&cache=shared'
            keeper = sqlite3.connect(name, uri=True, check_same_thread=False)
            try:
                self._fill(keeper, sig)
            except BaseException:
                keeper.close()
                raise
            self._keeper, self._uri = keeper, name

    @staticmethod
    def _valid(uri, sig):
        try:
            con = sqlite3.connect(uri, uri=True)
            try:
                row = con.execute("SELECT v FROM meta WHERE k='signature'").fetchone()
                return bool(row and row[0] == sig)
            finally:
                con.close()
        except sqlite3.Error:
            return False

    def _build_file(self, sig):
        tmp = self.cache_file.with_name(self.cache_file.name + '.building')
        tmp.unlink(missing_ok=True)
        con = sqlite3.connect(tmp)
        try:
            con.execute('PRAGMA journal_mode=OFF')
            con.execute('PRAGMA synchronous=OFF')
            self._fill(con, sig)
        except BaseException:
            con.close()
            tmp.unlink(missing_ok=True)
            raise
        con.close()
        try:
            os.replace(tmp, self.cache_file)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise

    def _fill(self, con, sig):
        con.executescript('''
            CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE files(id INTEGER PRIMARY KEY, pdrive TEXT, drive TEXT, fname TEXT, ext TEXT,
                folder TEXT, full TEXT, bytes TEXT, modified TEXT, attrs TEXT,
                ntitle TEXT, nfull TEXT, nfolder TEXT, nbase TEXT);
            CREATE TABLE folders(id INTEGER PRIMARY KEY, pdrive TEXT, folder TEXT, nfolder TEXT,
                UNIQUE(pdrive, folder));
        ''')
        for p in self.paths:
            pdrive = p.name[0]
            seen = []

            def rows(p=p, pdrive=pdrive, seen=seen):
                previous = None
                for r in read_csv_rows(p):
                    if r[3] != previous:
                        previous = r[3]
                        seen.append((pdrive, r[3], norm(r[3])))
                    yield (pdrive, *r, norm(r[4].rsplit('\\', 1)[-1]), norm(r[4]), norm(r[3]),
                           norm(ntpath.basename(r[4])))
            con.executemany('INSERT INTO files(pdrive,drive,fname,ext,folder,full,bytes,modified,attrs,'
                            'ntitle,nfull,nfolder,nbase) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', rows())
            con.executemany('INSERT OR IGNORE INTO folders(pdrive,folder,nfolder) VALUES (?,?,?)', seen)
            con.commit()
        con.execute('CREATE INDEX files_nfolder ON files(nfolder)')
        con.execute("INSERT INTO meta VALUES ('signature', ?)", (sig,))
        con.commit()

    def _connect(self, stop):
        self.ensure()
        con = sqlite3.connect(self._uri, uri=True)
        if stop is not None:
            con.set_progress_handler(lambda: 1 if stop.is_set() else 0, 20000)
        return con

    def query(self, sql, args=(), stop=None):
        """All rows, or None when stop was set."""
        for batch in self.stream(sql, args, stop, size=0):
            return batch
        return None

    def stream(self, sql, args=(), stop=None, size=2048):
        """Yield batches of rows; size=0 yields one batch with everything."""
        if stop is not None and stop.is_set():
            raise Stopped
        con = self._connect(stop)
        try:
            cur = con.execute(sql, args)
            while True:
                batch = cur.fetchall() if size == 0 else cur.fetchmany(size)
                if stop is not None and stop.is_set():
                    raise Stopped
                yield batch
                if size == 0 or not batch:
                    return
        except sqlite3.OperationalError:
            if stop is not None and stop.is_set():
                raise Stopped
            raise
        finally:
            con.close()


def as_index(source):
    return source if isinstance(source, Index) else Index(source)


def iter_rows(source, stop=None):
    """Yield every raw 8-column row, in index order. Stops quietly when stop is set."""
    if not isinstance(source, Index):
        for p in source:
            if stop is not None and stop.is_set():
                return
            for i, r in enumerate(read_csv_rows(p)):
                if i % 2048 == 0 and stop is not None and stop.is_set():
                    return
                yield r
        return
    try:
        for batch in source.stream('SELECT drive,fname,ext,folder,full,bytes,modified,attrs FROM files ORDER BY id',
                                   stop=stop):
            for r in batch:
                yield list(r)
    except Stopped:
        return


def find(source, term, drive='', mode='path', stop=None, limit=LIMIT):
    needle = norm(term.strip())
    if not needle:
        return [], False
    index = as_index(source)
    if mode == 'folder':
        return find_folders(index, needle, drive, stop, limit)
    column = 'ntitle' if mode == 'name' else 'nfull'
    try:
        rows = index.query(f"SELECT full,drive,bytes,modified FROM files WHERE (?='' OR pdrive=?) "
                           f"AND instr({column},?)>0 ORDER BY id LIMIT ?", (drive, drive, needle, limit + 1), stop)
    except Stopped:
        return [], False
    found = [(full.rsplit('\\', 1)[-1], d + ':', full, size, modified) for full, d, size, modified in rows]
    return found[:limit], len(found) > limit


def find_folders(source, needle, drive='', stop=None, limit=LIMIT):
    index = as_index(source)
    exact, partial = {}, {}
    overflow = False
    try:
        batches = index.stream("SELECT folder FROM folders WHERE (?='' OR pdrive=?) AND instr(nfolder,?)>0 "
                               "ORDER BY id", (drive, drive, needle), stop)
        for (folder,) in itertools.chain.from_iterable(batches):
            if not local(folder):
                continue
            while True:
                leaf = ntpath.basename(folder)
                q = norm(leaf)
                if not leaf:
                    break
                if needle in q:
                    k = norm(ntpath.normpath(folder))
                    target = exact if needle == q else partial
                    if k not in target:
                        if len(target) < limit:
                            target[k] = (leaf, folder[:2], folder, '', '')
                        else:
                            overflow = True
                            if target is exact:
                                return list(exact.values()), True
                parent = ntpath.dirname(folder)
                if not parent or folder == parent:
                    break
                folder = parent
    except Stopped:
        return [], False
    hits = list(exact.values()) + list(partial.values())
    return hits[:limit], overflow or len(hits) > limit


def find_inside(source, folder, term='', stop=None, limit=LIMIT, page=0):
    target = norm(ntpath.normpath(folder))
    needle = norm(term.strip())
    try:
        rows = as_index(source).query(
            "SELECT full,drive,bytes,modified FROM files WHERE nfolder=? AND lower(pdrive)=? "
            "AND instr(nbase,?)>0 ORDER BY id LIMIT ? OFFSET ?",
            (target, target[:1], needle, limit + 1, page * limit), stop)
    except Stopped:
        return [], False
    results = [(ntpath.basename(full), d + ':', full, size, modified) for full, d, size, modified in rows]
    return results[:limit], len(results) > limit
