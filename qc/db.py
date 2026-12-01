import json, sqlite3, threading, time
from .config import DATA

_lock = threading.RLock()
_con = sqlite3.connect(DATA / "steelsight.db", check_same_thread=False, timeout=30)
_con.row_factory = sqlite3.Row
_con.executescript("""
PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
CREATE TABLE IF NOT EXISTS inspections(
  id INTEGER PRIMARY KEY, ts REAL, station TEXT, operator TEXT, batch TEXT,
  verdict TEXT, final TEXT, severity TEXT, latency_ms REAL, model TEXT,
  image TEXT, defects TEXT, note TEXT DEFAULT '', reviewed_at REAL);
CREATE INDEX IF NOT EXISTS i_ts ON inspections(ts);
CREATE TABLE IF NOT EXISTS images(
  id INTEGER PRIMARY KEY, file TEXT UNIQUE, sha TEXT UNIQUE, width INT, height INT,
  status TEXT DEFAULT 'unlabeled', split TEXT, source TEXT, boxes TEXT DEFAULT '[]',
  blur REAL, added REAL, labeled REAL);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, started REAL, ended REAL, status TEXT, trigger TEXT,
  images INT, metrics TEXT, baseline TEXT, model TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, note TEXT, counts TEXT);
""")
for table, col in (("images", "reviewed REAL"), ("images", "reviewer TEXT"), ("images", "review_note TEXT DEFAULT ''"),
                   ("images", "parent_id INT"), ("images", "inspection_id INT"), ("runs", "version INT")):
    if col.split()[0] not in [r[1] for r in _con.execute(f"PRAGMA table_info({table})")]:
        _con.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
_con.commit()


def run(sql, args=()):
    with _lock:
        cur = _con.execute(sql, args)
        _con.commit()
        return cur.lastrowid


def rows(sql, args=()):
    with _lock:
        out = [dict(r) for r in _con.execute(sql, args).fetchall()]
    for r in out:
        for k in ("defects", "boxes", "metrics", "baseline", "counts"):
            if r.get(k):
                r[k] = json.loads(r[k])
    return out


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


def now():
    return time.time()
