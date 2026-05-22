"""
SQLite 客户端封装
提供简单的 get/set 接口，支持 JSON 序列化
"""
import sqlite3
import json
import uuid
from pathlib import Path
from typing import Any, Optional
from contextlib import contextmanager


class SQLiteClient:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._ensure_db()

    def _ensure_db(self):
        """确保数据库和表结构存在"""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self.get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_created_at ON tasks(created_at)
            """)

    @contextmanager
    def get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def insert(self, task_id: str, data: dict) -> str:
        """插入新记录"""
        import datetime
        now = datetime.datetime.utcnow().isoformat()
        with self.get_conn() as conn:
            conn.execute(
                "INSERT INTO tasks (task_id, data, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (task_id, json.dumps(data, ensure_ascii=False), now, now)
            )
        return task_id

    def update(self, task_id: str, data: dict) -> bool:
        """更新记录，返回是否成功"""
        import datetime
        now = datetime.datetime.utcnow().isoformat()
        with self.get_conn() as conn:
            cur = conn.execute(
                "UPDATE tasks SET data = ?, updated_at = ? WHERE task_id = ?",
                (json.dumps(data, ensure_ascii=False), now, task_id)
            )
            return cur.rowcount > 0

    def get(self, task_id: str) -> Optional[dict]:
        """获取单条记录"""
        with self.get_conn() as conn:
            row = conn.execute(
                "SELECT data FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if row:
                return json.loads(row["data"])
            return None

    def get_all(self) -> list[dict]:
        """获取所有记录"""
        with self.get_conn() as conn:
            rows = conn.execute(
                "SELECT data, created_at FROM tasks ORDER BY created_at DESC"
            ).fetchall()
            return [json.loads(row["data"]) for row in rows]

    def delete(self, task_id: str) -> bool:
        """删除记录"""
        with self.get_conn() as conn:
            cur = conn.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))
            return cur.rowcount > 0

    def search(self, query: str, field: str | None = None) -> list[dict]:
        """
        简单模糊搜索
        query: 搜索关键词
        field: 要搜索的字段名（data JSON 里的键）
        """
        all_tasks = self.get_all()
        results = []
        query_lower = query.lower()
        for task in all_tasks:
            if field is None:
                haystack = json.dumps(task, ensure_ascii=False).lower()
            else:
                haystack = str(task.get(field, "")).lower()
            if query_lower in haystack:
                results.append(task)
        return results

    @staticmethod
    def new_id() -> str:
        """生成新的 UUID"""
        return str(uuid.uuid4())
