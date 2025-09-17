import aiosqlite
import asyncio
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
import json
import sqlite3


class TaskDatabase:
    def __init__(self, db_path: str = "celmon.db"):
        self.db_path = db_path

    async def init_db(self):
        """Initialize the database with required tables."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    uuid TEXT NOT NULL,
                    name TEXT NOT NULL,
                    args TEXT,
                    kwargs TEXT,
                    state TEXT NOT NULL,
                    timestamp DATETIME NOT NULL,
                    eta DATETIME,
                    exception TEXT,
                    traceback TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Create indexes separately
            await db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_uuid ON tasks(uuid)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_state ON tasks(state)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_timestamp ON tasks(timestamp)")
            await db.commit()

    async def add_task(self, task_data: Dict[str, Any]) -> None:
        """Add a new task to the database."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO tasks (uuid, name, args, kwargs, state, timestamp, eta, exception, traceback)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                task_data.get('uuid'),
                task_data.get('name'),
                json.dumps(task_data.get('args')) if task_data.get('args') else None,
                json.dumps(task_data.get('kwargs')) if task_data.get('kwargs') else None,
                task_data.get('state'),
                datetime.fromtimestamp(task_data.get('timestamp', datetime.now().timestamp())),
                datetime.fromisoformat(task_data['eta']) if task_data.get('eta') else None,
                task_data.get('exception'),
                task_data.get('traceback')
            ))
            await db.commit()

    async def get_recent_tasks(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Get recent tasks, grouped by UUID with latest status."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            # Get tasks from the last 30 days
            thirty_days_ago = datetime.now() - timedelta(days=30)

            cursor = await db.execute("""
                WITH latest_tasks AS (
                    SELECT uuid, MAX(timestamp) as latest_timestamp
                    FROM tasks
                    WHERE timestamp > ?
                    GROUP BY uuid
                ),
                task_details AS (
                    SELECT t.*, lt.latest_timestamp
                    FROM tasks t
                    JOIN latest_tasks lt ON t.uuid = lt.uuid AND t.timestamp = lt.latest_timestamp
                )
                SELECT * FROM task_details
                ORDER BY timestamp DESC
                LIMIT ?
            """, (thirty_days_ago, limit))

            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def get_task_history(self, uuid: str) -> List[Dict[str, Any]]:
        """Get all history for a specific task UUID."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("""
                SELECT * FROM tasks WHERE uuid = ? ORDER BY timestamp ASC
            """, (uuid,))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def cleanup_old_tasks(self, days: int = 30) -> None:
        """Remove tasks older than specified days."""
        cutoff_date = datetime.now() - timedelta(days=days)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM tasks WHERE timestamp < ?", (cutoff_date,))
            await db.commit()

    async def get_failed_tasks(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get recent failed tasks."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("""
                SELECT * FROM tasks
                WHERE state = 'FAILURE'
                ORDER BY timestamp DESC
                LIMIT ?
            """, (limit,))
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]