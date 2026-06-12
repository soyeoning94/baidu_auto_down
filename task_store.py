from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any


TASK_COLUMNS = (
    "id",
    "url",
    "share_code",
    "extract_code",
    "auto_extract",
    "remark",
    "save_path",
    "local_path",
    "status",
    "file_name",
    "transfer_status",
    "progress_json",
    "error",
    "extract_status",
    "extract_target",
    "extract_error",
    "archive_files_json",
    "elapsed",
    "worker_id",
    "claimed_at",
    "heartbeat_at",
    "lease_until",
    "created_at",
    "updated_at",
)


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_baidu_text(text: str) -> dict[str, str]:
    source = text or ""
    url = ""
    share_code = ""
    extract_code = ""

    url_match = re.search(r"https?://pan\.baidu\.com/s/[^\s，,。)）]+", source)
    if url_match:
        raw_url = url_match.group(0).strip()
        pwd_match = re.search(r"[?&]pwd=([a-zA-Z0-9]{4})", raw_url)
        if pwd_match:
            share_code = pwd_match.group(1)
        url = re.sub(r"[?&]pwd=[a-zA-Z0-9]{4}", "", raw_url).rstrip("?&")

    if not share_code:
        for pattern in (
            r"提取码[：:]\s*([a-zA-Z0-9]{4})",
            r"密码[：:]\s*([a-zA-Z0-9]{4})",
            r"pwd=([a-zA-Z0-9]{4})",
        ):
            match = re.search(pattern, source)
            if match:
                share_code = match.group(1)
                break

    if not share_code and url:
        text_no_url = source.replace(url_match.group(0), "") if url_match else source
        match = re.search(r"\b([a-zA-Z0-9]{4})\b", text_no_url)
        if match:
            share_code = match.group(1)

    for pattern in (
        r"(?:解压码|解压密码|压缩密码)[：:]\s*(\S+)",
        r"\{([^}]+)\}",
    ):
        match = re.search(pattern, source)
        if match:
            extract_code = match.group(1).strip()
            break

    return {"url": url, "share_code": share_code, "extract_code": extract_code}


class TaskStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def db(self):
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    share_code TEXT NOT NULL DEFAULT '',
                    extract_code TEXT NOT NULL DEFAULT '',
                    auto_extract INTEGER NOT NULL DEFAULT 0,
                    remark TEXT NOT NULL DEFAULT '',
                    save_path TEXT NOT NULL DEFAULT '',
                    local_path TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'queued',
                    file_name TEXT NOT NULL DEFAULT '',
                    transfer_status TEXT NOT NULL DEFAULT '',
                    progress_json TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    extract_status TEXT NOT NULL DEFAULT '未处理',
                    extract_target TEXT NOT NULL DEFAULT '',
                    extract_error TEXT NOT NULL DEFAULT '',
                    archive_files_json TEXT NOT NULL DEFAULT '',
                    elapsed TEXT NOT NULL DEFAULT '',
                    worker_id TEXT NOT NULL DEFAULT '',
                    claimed_at TEXT NOT NULL DEFAULT '',
                    heartbeat_at TEXT NOT NULL DEFAULT '',
                    lease_until INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self._ensure_task_columns(
                conn,
                {
                    "auto_extract": "INTEGER NOT NULL DEFAULT 0",
                    "remark": "TEXT NOT NULL DEFAULT ''",
                },
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, lease_until)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agents (
                    id TEXT PRIMARY KEY,
                    backend_healthy INTEGER NOT NULL DEFAULT 0,
                    backend_user_text TEXT NOT NULL DEFAULT '',
                    heartbeat_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_commands (
                    id TEXT PRIMARY KEY,
                    worker_id TEXT NOT NULL,
                    command_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'queued',
                    result_json TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_agent_commands_worker_status ON agent_commands(worker_id, status, created_at)"
            )

    @staticmethod
    def _ensure_task_columns(conn: sqlite3.Connection, columns: dict[str, str]) -> None:
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {ddl}")

    def create_task(
        self,
        *,
        url: str,
        share_code: str,
        extract_code: str,
        auto_extract: bool,
        remark: str,
        save_path: str,
        local_path: str,
    ) -> dict[str, Any]:
        task_id = datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
        timestamp = now_text()
        extract_status = "待自动解压" if auto_extract else "未启用"
        with self.db() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    id, url, share_code, extract_code, auto_extract, remark, save_path, local_path,
                    status, extract_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)
                """,
                (
                    task_id,
                    url,
                    share_code,
                    extract_code,
                    1 if auto_extract else 0,
                    remark,
                    save_path,
                    local_path,
                    extract_status,
                    timestamp,
                    timestamp,
                ),
            )
        return self.get_task(task_id) or {}

    def list_tasks(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.db() as conn:
            rows = conn.execute(
                f"SELECT {', '.join(TASK_COLUMNS)} FROM tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self.row_to_task(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self.db() as conn:
            row = conn.execute(
                f"SELECT {', '.join(TASK_COLUMNS)} FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
        return self.row_to_task(row) if row else None

    def delete_task(self, task_id: str) -> tuple[bool, str]:
        task = self.get_task(task_id)
        if not task:
            return False, "任务不存在"
        if task.get("status") in {"claimed", "running"}:
            return False, "进行中的任务暂不支持删除，请等待完成或后续增加取消功能"
        with self.db() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        if cursor.rowcount <= 0:
            return False, "删除失败，任务可能已不存在"
        return True, "任务已删除"

    def claim_next(self, *, worker_id: str, lease_seconds: int = 300) -> dict[str, Any] | None:
        now_epoch = int(time.time())
        lease_until = now_epoch + lease_seconds
        timestamp = now_text()
        with self.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                UPDATE tasks
                   SET status = 'stale', updated_at = ?
                 WHERE status IN ('claimed', 'running') AND lease_until > 0 AND lease_until < ?
                """,
                (timestamp, now_epoch),
            )
            row = conn.execute(
                f"""
                SELECT {', '.join(TASK_COLUMNS)}
                  FROM tasks
                 WHERE status IN ('queued', 'stale')
                 ORDER BY created_at ASC
                 LIMIT 1
                """
            ).fetchone()
            if not row:
                return None
            task_id = row["id"]
            claim_cursor = conn.execute(
                """
                UPDATE tasks
                   SET status = 'claimed',
                       worker_id = ?,
                       claimed_at = ?,
                       heartbeat_at = ?,
                       lease_until = ?,
                       updated_at = ?
                 WHERE id = ? AND status IN ('queued', 'stale')
                """,
                (worker_id, timestamp, timestamp, lease_until, timestamp, task_id),
            )
            if claim_cursor.rowcount == 0:
                return None
        return self.get_task(task_id)

    def heartbeat(self, task_id: str, *, worker_id: str, lease_seconds: int = 300) -> None:
        timestamp = now_text()
        with self.db() as conn:
            conn.execute(
                """
                UPDATE tasks
                   SET heartbeat_at = ?, lease_until = ?, updated_at = ?
                 WHERE id = ? AND (worker_id = ? OR worker_id = '')
                """,
                (timestamp, int(time.time()) + lease_seconds, timestamp, task_id, worker_id),
            )

    def update_task(self, task_id: str, **updates: Any) -> None:
        allowed = {
            "auto_extract",
            "remark",
            "status",
            "file_name",
            "transfer_status",
            "error",
            "extract_status",
            "extract_target",
            "extract_error",
            "elapsed",
            "worker_id",
            "claimed_at",
            "heartbeat_at",
            "lease_until",
        }
        mapped: dict[str, Any] = {}
        for key, value in updates.items():
            if key == "password":
                mapped["share_code"] = value
            elif key == "auto_extract":
                mapped["auto_extract"] = 1 if value else 0
            elif key == "progress":
                mapped["progress_json"] = json.dumps(value or {}, ensure_ascii=False)
            elif key == "archive_files":
                mapped["archive_files_json"] = json.dumps(value or [], ensure_ascii=False)
            elif key == "download_done" and value:
                mapped.setdefault("status", "completed")
            elif key in allowed:
                mapped[key] = "" if value is None else value
        if not mapped:
            return
        mapped["updated_at"] = now_text()
        if any(key in updates for key in ("status", "progress", "transfer_status", "extract_status", "error")):
            mapped["heartbeat_at"] = now_text()
            mapped["lease_until"] = int(time.time()) + 300
        sets = ", ".join(f"{key} = ?" for key in mapped)
        params = list(mapped.values()) + [task_id]
        with self.db() as conn:
            conn.execute(f"UPDATE tasks SET {sets} WHERE id = ?", params)

    def update_agent(self, agent_id: str, *, backend_healthy: bool, backend_user_text: str) -> None:
        timestamp = now_text()
        with self.db() as conn:
            conn.execute(
                """
                INSERT INTO agents (id, backend_healthy, backend_user_text, heartbeat_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    backend_healthy = excluded.backend_healthy,
                    backend_user_text = excluded.backend_user_text,
                    heartbeat_at = excluded.heartbeat_at,
                    updated_at = excluded.updated_at
                """,
                (agent_id, 1 if backend_healthy else 0, backend_user_text, timestamp, timestamp),
            )

    def latest_agent(self) -> dict[str, Any] | None:
        with self.db() as conn:
            row = conn.execute(
                """
                SELECT id, backend_healthy, backend_user_text, heartbeat_at, updated_at
                  FROM agents
                 ORDER BY heartbeat_at DESC
                 LIMIT 1
                """
            ).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "backend_healthy": bool(row["backend_healthy"]),
            "backend_user_text": row["backend_user_text"],
            "heartbeat_at": row["heartbeat_at"],
            "updated_at": row["updated_at"],
        }

    def create_agent_command(self, worker_id: str, command_type: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        command_id = "cmd-" + uuid.uuid4().hex[:12]
        timestamp = now_text()
        with self.db() as conn:
            conn.execute(
                """
                INSERT INTO agent_commands (
                    id, worker_id, command_type, payload_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'queued', ?, ?)
                """,
                (command_id, worker_id, command_type, json.dumps(payload or {}, ensure_ascii=False), timestamp, timestamp),
            )
        return self.get_agent_command(command_id) or {}

    def get_agent_command(self, command_id: str) -> dict[str, Any] | None:
        with self.db() as conn:
            row = conn.execute(
                """
                SELECT id, worker_id, command_type, payload_json, status, result_json, error, created_at, updated_at
                  FROM agent_commands
                 WHERE id = ?
                """,
                (command_id,),
            ).fetchone()
        return self.row_to_agent_command(row) if row else None

    def claim_agent_command(self, worker_id: str) -> dict[str, Any] | None:
        timestamp = now_text()
        with self.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT id, worker_id, command_type, payload_json, status, result_json, error, created_at, updated_at
                  FROM agent_commands
                 WHERE worker_id = ? AND status = 'queued'
                 ORDER BY created_at ASC
                 LIMIT 1
                """,
                (worker_id,),
            ).fetchone()
            if not row:
                return None
            cursor = conn.execute(
                """
                UPDATE agent_commands
                   SET status = 'running', updated_at = ?
                 WHERE id = ? AND status = 'queued'
                """,
                (timestamp, row["id"]),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_agent_command(row["id"])

    def finish_agent_command(self, command_id: str, *, ok: bool, result: dict[str, Any] | None = None, error: str = "") -> None:
        timestamp = now_text()
        status = "completed" if ok else "failed"
        with self.db() as conn:
            conn.execute(
                """
                UPDATE agent_commands
                   SET status = ?, result_json = ?, error = ?, updated_at = ?
                 WHERE id = ?
                """,
                (status, json.dumps(result or {}, ensure_ascii=False), error, timestamp, command_id),
            )

    @staticmethod
    def row_to_task(row: sqlite3.Row) -> dict[str, Any]:
        task = {key: row[key] for key in TASK_COLUMNS}
        task["password"] = task["share_code"]
        task["auto_extract"] = bool(task.get("auto_extract"))
        for source_key, target_key, fallback in (
            ("progress_json", "progress", None),
            ("archive_files_json", "archive_files", []),
        ):
            raw = task.pop(source_key, "")
            try:
                task[target_key] = json.loads(raw) if raw else fallback
            except json.JSONDecodeError:
                task[target_key] = fallback
        return task

    @staticmethod
    def row_to_agent_command(row: sqlite3.Row) -> dict[str, Any]:
        payload_raw = row["payload_json"] or ""
        result_raw = row["result_json"] or ""
        try:
            payload = json.loads(payload_raw) if payload_raw else {}
        except json.JSONDecodeError:
            payload = {}
        try:
            result = json.loads(result_raw) if result_raw else {}
        except json.JSONDecodeError:
            result = {}
        return {
            "id": row["id"],
            "worker_id": row["worker_id"],
            "command_type": row["command_type"],
            "payload": payload,
            "status": row["status"],
            "result": result,
            "error": row["error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
