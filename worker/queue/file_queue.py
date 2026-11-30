# worker/queue/file_queue.py
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from .base import Task, TaskQueue


class FileTaskQueue(TaskQueue):
    """
    Простая JSON-очередь для отладки.
    ВНИМАНИЕ: не предназначена для нескольких одновременных Worker'ов.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = asyncio.Lock()

    async def _read(self) -> list[dict]:
        async with self._lock:
            if not self._path.exists():
                return []
            text = await asyncio.to_thread(self._path.read_text, encoding="utf-8")
            return json.loads(text) if text.strip() else []

    async def _write(self, tasks: list[dict]) -> None:
        async with self._lock:
            text = json.dumps(tasks, ensure_ascii=False, indent=2)
            await asyncio.to_thread(self._path.write_text, text, encoding="utf-8")

    async def get_next_task(self) -> Task | None:
        tasks = await self._read()
        for item in tasks:
            if item.get("status", "pending") == "pending":
                item["status"] = "processing"
                await self._write(tasks)
                return Task(**item)
        return None

    async def mark_done(self, task: Task) -> None:
        await self._set_status(task.id, "done")

    async def mark_failed(self, task: Task, error: Exception) -> None:
        await self._set_status(task.id, "failed")

    async def _set_status(self, task_id: str, status: str) -> None:
        tasks = await self._read()
        for item in tasks:
            if item["id"] == task_id:
                item["status"] = status
                break
        await self._write(tasks)