# worker/queue/base.py
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

TaskType = Literal["deploy", "scale", "update", "delete"]
TaskStatus = Literal["pending", "processing", "done", "failed"]


@dataclass
class Task:
    id: str
    type: TaskType
    tenant_id: str
    payload: dict[str, Any]
    status: TaskStatus = "pending"


class TaskQueue(ABC):
    """Контракт очереди. Реализации могут быть файловыми, PostgreSQL и т.д."""

    @abstractmethod
    async def get_next_task(self) -> Task | None:
        """Возвращает следующую задачу в статусе pending или None."""

    @abstractmethod
    async def mark_done(self, task: Task) -> None:
        """Помечает задачу выполненной."""

    @abstractmethod
    async def mark_failed(self, task: Task, error: Exception) -> None:
        """Помечает задачу проваленной."""