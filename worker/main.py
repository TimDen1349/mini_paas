# worker/main.py
from __future__ import annotations

import asyncio
from pathlib import Path

import asyncpg

from .handlers import dispatch
from .queue.postgres_queue import PostgresTaskQueue
from .services.watcher import watch_deployments
from .utils import log

DSN = "postgresql://postgres:post1349@localhost:5432/mini_paas_db?sslmode=disable"


async def fair_loop(queue: PostgresTaskQueue) -> None:
    """Бесконечный цикл, который по кругу опрашивает tenant_id."""
    tenants_cycle: list[str] = []
    index = 0

    while True:
        # Периодически обновляем список активных tenant_id
        if not tenants_cycle or index >= len(tenants_cycle):
            tenants_cycle = await queue.get_tenant_ids()
            index = 0
            if not tenants_cycle:
                await asyncio.sleep(1.0)
                continue

        tenant_id = tenants_cycle[index]
        index += 1

        task = await queue.get_next_task_for_tenant(tenant_id)
        if task is None:
            continue

        log.info("Picked task %s (%s) for tenant %s", task.id, task.type, task.tenant_id)
        try:
            await dispatch(task)
            await queue.mark_done(task)
            log.info("Task %s completed", task.id)
        except Exception as exc:
            await queue.mark_failed(task, exc)
            log.error("Task %s failed: %s", task.id, exc)


async def main() -> None:
    pool = await asyncpg.create_pool(DSN,min_size=2,max_size=10,timeout=10.0,command_timeout=30.0,max_inactive_connection_lifetime=60.0)
    queue = PostgresTaskQueue(pool)

    watcher_task = asyncio.create_task(watch_deployments("minikube"))

    log.info("Worker started (PostgreSQL queue). Waiting for tasks...")
    try:
        await fair_loop(queue)
    finally:
        watcher_task.cancel()
        try:
            await watcher_task
        except asyncio.CancelledError:
            pass
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())