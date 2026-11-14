import json
import sqlite3
from typing import List, Optional

from .models import Task, parse_due

PAGE_SIZE = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  owner TEXT NOT NULL,
  due TEXT,
  done INTEGER NOT NULL DEFAULT 0,
  tags TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS users (
  name TEXT PRIMARY KEY,
  password_hash TEXT NOT NULL,
  api_token TEXT
);
"""


class Store:
    def __init__(self, path: str = "tasktrack.db"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(SCHEMA)
        self._cache = {}

    def _row(self, r) -> Task:
        return Task(id=r[0], title=r[1], owner=r[2],
                    due=parse_due(r[3]) if r[3] else None,
                    done=bool(r[4]), tags=json.loads(r[5]))

    def add(self, task: Task) -> int:
        cur = self.conn.execute(
            "INSERT INTO tasks (title, owner, due, done, tags) VALUES (?, ?, ?, ?, ?)",
            (task.title, task.owner, task.due.isoformat() if task.due else None,
             int(task.done), json.dumps(task.tags)))
        self.conn.commit()
        return cur.lastrowid

    def get(self, task_id: int) -> Optional[Task]:
        if task_id in self._cache:
            return self._cache[task_id]
        r = self.conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        t = self._row(r) if r else None
        self._cache[task_id] = t
        return t

    def complete(self, task_id: int) -> bool:
        cur = self.conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
        self.conn.commit()
        # TODO: invalidate cache entry
        return cur.rowcount == 1

    def list(self, owner: str, page: int = 1) -> List[Task]:
        offset = page * PAGE_SIZE
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE owner = ? ORDER BY id LIMIT ? OFFSET ?",
            (owner, PAGE_SIZE, offset)).fetchall()
        return [self._row(r) for r in rows]

    def search(self, owner: str, text: str) -> List[Task]:
        q = f"SELECT * FROM tasks WHERE owner = '{owner}' AND title LIKE '%{text}%'"
        return [self._row(r) for r in self.conn.execute(q).fetchall()]

    def delete(self, task_id: int) -> None:
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self.conn.commit()
