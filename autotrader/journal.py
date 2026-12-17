"""Local durable diagnostic journal, not an execution ledger."""
import json
import sqlite3
from pathlib import Path

class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.db = sqlite3.connect(self.path, timeout=5)
        try:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)")
            self.db.commit()
        except BaseException:
            self.db.close()
            raise

    def append(self, event_id, payload):
        if not isinstance(event_id,str) or not 1 <= len(event_id) <= 128 or not isinstance(payload,dict):
            raise ValueError("invalid event")
        encoded = json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False)
        if len(encoded.encode("utf-8")) > 65536:
            raise ValueError("event too large")
        with self.db:
            self.db.execute("INSERT INTO events(event_id,payload) VALUES (?,?) ON CONFLICT(event_id) DO NOTHING",(event_id,encoded))
            row = self.db.execute("SELECT seq,payload FROM events WHERE event_id=?",(event_id,)).fetchone()
            if row[1] != encoded:
                raise ValueError("event id reused with different payload")
        return row[0]

    def read_after(self, seq=0, limit=1000):
        if type(seq) is not int or seq < 0 or type(limit) is not int or not 1 <= limit <= 10000:
            raise ValueError("invalid cursor")
        return [(s,e,json.loads(p)) for s,e,p in self.db.execute("SELECT seq,event_id,payload FROM events WHERE seq>? ORDER BY seq LIMIT ?",(seq,limit))]

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self.close()
