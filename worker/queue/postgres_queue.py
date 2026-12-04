# worker/queue/postgres_queue.py
from __future__ import annotations

import json
from typing import Any

import asyncpg

from ..utils import log
from .base import Task, TaskQueue

_CLAIM_SQL = """
WITH next_task AS (
    SELECT id
    FROM tasks
    WHERE tenant_id = $1 AND status = 'pending'
    ORDER BY created_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED
)
UPDATE tasks
SET status = 'processing'
FROM next_task
WHERE tasks.id = next_task.id
RETURNING tasks.*;
"""


class PostgresTaskQueue(TaskQueue):
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get_tenant_ids(self) -> list[str]:
        """Возвращает список tenant_id, у которых есть pending-задачи."""
        rows = await self._pool.fetch(
            "SELECT DISTINCT tenant_id FROM tasks WHERE status = 'pending'"
        )
        return [r["tenant_id"] for r in rows]

    async def get_next_task_for_tenant(self, tenant_id: str) -> Task | None:
        """
        Атомарно забирает одну pending-задачу для указанного tenant_id.
        Благодаря FOR UPDATE SKIP LOCKED параллельные Worker'ы не мешают друг другу.
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(_CLAIM_SQL, tenant_id)
        if row is None:
            return None
        return Task(
            id=str(row["id"]),
            type=row["type"],  # type: ignore[arg-type]
            tenant_id=row["tenant_id"],
            payload=json.loads(row["payload"]) if isinstance(row["payload"], str) else row["payload"],
            status="processing",
        )

    async def get_next_task(self) -> Task | None:
        """
        Абстрактный метод из TaskQueue. В этой реализации не используется напрямую:
        Worker вызывает get_next_task_for_tenant в справедливом цикле.
        Возвращает None, чтобы Worker не полагался на него.
        """
        return None

    async def mark_done(self, task: Task) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "UPDATE tasks SET status = 'done' WHERE id = $1::uuid", task.id
                )
                # Отправляем уведомление об изменении статуса
                payload = json.dumps({
                    "kind": "task",
                    "tenant_id": task.tenant_id,
                    "task_id": task.id,
                    "status": "done"
                })
                await conn.execute("SELECT pg_notify('task_events', $1)", payload)

    async def mark_failed(self, task: Task, error: Exception) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "UPDATE tasks SET status = 'failed' WHERE id = $1::uuid", task.id
                )
                payload = json.dumps({
                    "kind": "task",
                    "tenant_id": task.tenant_id,
                    "task_id": task.id,
                    "status": "failed"
                })
                await conn.execute("SELECT pg_notify('task_events', $1)", payload)
        log.warning("Task %s marked failed: %s", task.id, error)

    async def enqueue(self, task: Task) -> str:
        """Добавляет новую задачу. Возвращает её UUID."""
        row = await self._pool.fetchrow(
            """
            INSERT INTO tasks (tenant_id, type, payload)
            VALUES ($1, $2, $3::jsonb)
            RETURNING id
            """,
            task.tenant_id,
            task.type,
            json.dumps(task.payload),
        )
        return str(row["id"])