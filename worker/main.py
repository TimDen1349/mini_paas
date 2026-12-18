# worker/main.py
from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent   # <repo>/mini_paas
load_dotenv(PROJECT_ROOT / ".env")

import asyncio
import os

import asyncpg

from .handlers import dispatch
from .queue.postgres_queue import PostgresTaskQueue
from .services.events import sync_tenant_deployments
from .services.watcher import watch_deployments
from .utils import log
from .services.kubeconfig import KUBECONFIG_DIR, create_kind_cluster
from .services.db import set_pool
from .services.ports import restore_port_forwards

# DSN вынесен в env (было хардкодом)
DSN = os.getenv("DATABASE_URL")
if not DSN:
    raise RuntimeError("DATABASE_URL is not set")


async def fair_loop(queue: PostgresTaskQueue) -> None:
    tenants_cycle: list[str] = []
    index = 0
    while True:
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


async def watcher_supervisor(pool: asyncpg.Pool, watchers: dict[str, asyncio.Task]) -> None:
    while True:
        try:
            rows = await pool.fetch("SELECT original_username FROM users")
            current = {r["original_username"] for r in rows}

            for tid in list(watchers.keys()):
                if watchers[tid].done():
                    del watchers[tid]
                    log.info("Watcher for %s finished, will restart", tid)

            for tid in current:
                if tid not in watchers:
                    kubeconfig = KUBECONFIG_DIR / f"{tid}.yaml"
                    if not kubeconfig.exists():
                        try:
                            log.info("Creating kind cluster for '%s'...", tid)
                            await create_kind_cluster(tid)
                            log.info("Cluster created for '%s'", tid)
                        except Exception as e:
                            log.error("Failed to create cluster for '%s': %s", tid, e)
                            continue  # попробуем в следующем цикле
                    watchers[tid] = asyncio.create_task(watch_deployments(tid))
                    log.info("Started watcher for %s", tid)

            for tid in list(watchers.keys()):
                if tid not in current:
                    watchers[tid].cancel()
                    del watchers[tid]
                    log.info("Cancelled watcher for removed user %s", tid)
        except Exception as exc:
            log.warning("Watcher supervisor error: %s", exc)
        await asyncio.sleep(30)


async def snapshot_sync_loop(pool: asyncpg.Pool) -> None:
    """Q7: периодически шлёт полный SNAPSHOT по каждому tenant'у."""
    while True:
        try:
            rows = await pool.fetch("SELECT original_username FROM users")
            for r in rows:
                await sync_tenant_deployments(r["original_username"])
        except Exception as exc:
            log.warning("Snapshot sync loop error: %s", exc)
        await asyncio.sleep(30)


async def main() -> None:
    pool = await asyncpg.create_pool(
        DSN, min_size=2, max_size=10, timeout=10.0,
        command_timeout=30.0, max_inactive_connection_lifetime=60.0,
    )
    set_pool(pool)
    queue = PostgresTaskQueue(pool)

    watchers: dict[str, asyncio.Task] = {}
    supervisor_task = asyncio.create_task(watcher_supervisor(pool, watchers))
    sync_task = asyncio.create_task(snapshot_sync_loop(pool))
    
    async def _restore():
        try:
            rows = await pool.fetch("SELECT original_username FROM users")
            tids = [r["original_username"] for r in rows]
            await restore_port_forwards(tids)
        except Exception as exc:
            log.warning("restore_port_forwards: %s", exc)
    asyncio.create_task(_restore())
    
    log.info("Worker started")
    try:
        await fair_loop(queue)
    finally:
        supervisor_task.cancel()
        sync_task.cancel()
        for t in watchers.values():
            t.cancel()
        await pool.close()
   


if __name__ == "__main__":
    asyncio.run(main())
