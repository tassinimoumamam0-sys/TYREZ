"""Cache SQLite des réponses LLM."""
import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Optional

from app.config import data_dir


class LLMCache:
    def __init__(self, path: str = None, ttl: int = 86400):
        self.path = Path(path) if path else data_dir() / "llm_cache.db"
        self.ttl = ttl
        self._init()

    def _conn(self):
        c = sqlite3.connect(str(self.path))
        c.execute("""CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            created_at REAL NOT NULL
        )""")
        c.commit()
        return c

    def _init(self):
        c = self._conn()
        c.close()

    @staticmethod
    def make_key(model: str, messages, temperature, max_tokens) -> str:
        payload = json.dumps({"m": model, "msgs": messages, "t": temperature,
                              "mt": max_tokens}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> Optional[str]:
        c = sqlite3.connect(str(self.path))
        row = c.execute("SELECT value, created_at FROM cache WHERE key=?", (key,)).fetchone()
        c.close()
        if not row:
            return None
        if time.time() - row[1] > self.ttl:
            self.delete(key)
            return None
        return row[0]

    def set(self, key: str, value: str):
        c = sqlite3.connect(str(self.path))
        c.execute("INSERT OR REPLACE INTO cache(key,value,created_at) VALUES(?,?,?)",
                  (key, value, time.time()))
        c.commit()
        c.close()

    def delete(self, key: str):
        c = sqlite3.connect(str(self.path))
        c.execute("DELETE FROM cache WHERE key=?", (key,))
        c.commit()
        c.close()
