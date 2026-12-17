"""Tiny document store on SQLite: one table per SID entity (collection), JSON body.
Each service owns its own database file (database-per-microservice pattern)."""
import json, os, sqlite3, threading
from .config import DATA_DIR
from .util import now_iso, new_id


class Store:
    def __init__(self, service: str):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.path = os.path.join(DATA_DIR, f"{service}.db")
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.lock = threading.RLock()
        self.known: set[str] = set()

    def _ensure(self, coll: str):
        if coll not in self.known:
            with self.lock:
                self.conn.execute(f'CREATE TABLE IF NOT EXISTS "{coll}" (id TEXT PRIMARY KEY, data TEXT NOT NULL, created TEXT, updated TEXT)')
                self.conn.commit()
            self.known.add(coll)

    def insert(self, coll: str, obj: dict, prefix: str | None = None) -> dict:
        self._ensure(coll)
        obj = dict(obj)
        obj.setdefault("id", new_id(prefix or coll[:3].upper()))
        ts = now_iso()
        obj.setdefault("createdDate", ts)
        obj["lastUpdate"] = ts
        with self.lock:
            self.conn.execute(f'INSERT OR REPLACE INTO "{coll}" VALUES (?,?,?,?)', (obj["id"], json.dumps(obj), ts, ts))
            self.conn.commit()
        return obj

    def get(self, coll: str, id: str) -> dict | None:
        self._ensure(coll)
        with self.lock:
            row = self.conn.execute(f'SELECT data FROM "{coll}" WHERE id=?', (id,)).fetchone()
        return json.loads(row[0]) if row else None

    def update(self, coll: str, id: str, patch: dict) -> dict | None:
        with self.lock:
            obj = self.get(coll, id)
            if obj is None:
                return None
            obj.update(patch)
            obj["lastUpdate"] = now_iso()
            self.conn.execute(f'UPDATE "{coll}" SET data=?, updated=? WHERE id=?', (json.dumps(obj), obj["lastUpdate"], id))
            self.conn.commit()
            return obj

    def save(self, coll: str, obj: dict) -> dict:
        return self.update(coll, obj["id"], obj) or self.insert(coll, obj)

    def list(self, coll: str, **filters) -> list[dict]:
        self._ensure(coll)
        with self.lock:
            rows = self.conn.execute(f'SELECT data FROM "{coll}" ORDER BY created').fetchall()
        out = [json.loads(r[0]) for r in rows]
        for k, v in filters.items():
            if v is None:
                continue
            vals = set(v.split(",")) if isinstance(v, str) else {v}
            out = [o for o in out if str(o.get(k)) in {str(x) for x in vals}]
        return out

    def count(self, coll: str) -> int:
        self._ensure(coll)
        return self.conn.execute(f'SELECT COUNT(*) FROM "{coll}"').fetchone()[0]

    def reset(self):
        with self.lock:
            for (name,) in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                self.conn.execute(f'DROP TABLE "{name}"')
            self.conn.commit()
        self.known.clear()
