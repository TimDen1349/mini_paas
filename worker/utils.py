# worker/utils.py
from __future__ import annotations

import functools
import logging
from typing import Awaitable, Callable, TypeVar

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# httpx/httpcore пишут КАЖДЫЙ HTTP-запрос на INFO — в т.ч. все discovery-запросы kr8s
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# На случай, если где-то используется requests/urllib3
logging.getLogger("urllib3").setLevel(logging.WARNING)

log = logging.getLogger("worker")

class WorkerError(Exception):
    """Базовая ошибка Worker'а."""

class InvalidTaskError(WorkerError):
    """Задача содержит недопустимые параметры."""


class K8sOperationError(WorkerError):
    """Ошибка при выполнении операции в Kubernetes."""

class DockerOperationError(WorkerError):
    """Ошибка при работе с Docker."""

F = TypeVar("F", bound=Callable[..., Awaitable[None]])


def with_error_handling(func: F) -> F:
    """Оборачивает handler: логирует ошибки и пробрасывает их дальше."""

    @functools.wraps(func)
    async def wrapper(task, *args, **kwargs):  # type: ignore[no-untyped-def]
        try:
            await func(task, *args, **kwargs)
        except InvalidTaskError as exc:
            log.error("Invalid task %s: %s", getattr(task, "id", "?"), exc)
            raise
        except WorkerError as exc:
            log.error(
                "Task %s failed: %s",
                getattr(task, "id", "?"),
                exc,
                exc_info=exc.__cause__,
            )
            raise
        except Exception as exc:
            log.exception("Unexpected error in task %s", getattr(task, "id", "?"))
            raise WorkerError(f"Unexpected error: {exc}") from exc

    return wrapper  # type: ignore[return-value]