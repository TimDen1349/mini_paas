# worker/services/docker.py
from __future__ import annotations

import asyncio
from typing import Any, cast

import docker
from docker.models.containers import Container

from ..utils import DockerOperationError, log

_client = docker.from_env()


async def run_container(
    image: str,
    name: str,
    detach: bool = True,
    **kwargs: Any,
) -> str:
    """Запускает контейнер и возвращает его ID (строку)."""
    try:
        container = await asyncio.to_thread(
            _client.containers.run,
            image,
            name=name,
            detach=detach,  # type: ignore[arg-type]
            **kwargs,
        )
        # Приводим id к str на случай, если тайп-чекер считает его bytes.
        # Фактически Docker SDK возвращает str, но аннотации могут быть неточными.
        result = cast(Container, container)
        return cast(str, result.id)
    except Exception as exc:
        raise DockerOperationError(
            f"Failed to run container from image '{image}': {exc}"
        ) from exc


async def stop_container(container_id: str) -> None:
    try:
        container = await asyncio.to_thread(_client.containers.get, container_id)
        await asyncio.to_thread(container.stop)
    except Exception as exc:
        raise DockerOperationError(
            f"Failed to stop container '{container_id}': {exc}"
        ) from exc


async def remove_container(container_id: str, force: bool = False) -> None:
    try:
        container = await asyncio.to_thread(_client.containers.get, container_id)
        await asyncio.to_thread(container.remove, force=force)
    except Exception as exc:
        raise DockerOperationError(
            f"Failed to remove container '{container_id}': {exc}"
        ) from exc


async def get_container_logs(container_id: str, tail: int = 100) -> str:
    try:
        container = await asyncio.to_thread(_client.containers.get, container_id)
        logs = await asyncio.to_thread(container.logs, tail=tail)
        return logs.decode("utf-8", errors="replace")
    except Exception as exc:
        raise DockerOperationError(
            f"Failed to get logs for container '{container_id}': {exc}"
        ) from exc