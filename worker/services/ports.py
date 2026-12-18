# worker/services/ports.py
from __future__ import annotations

import asyncio

from .kubeconfig import KUBECONFIG_DIR, get_client_for_user
from ..utils import log

_port_forwards: dict[tuple[str, str], asyncio.subprocess.Process] = {}
_lock = asyncio.Lock()


async def start_port_forward(
    tenant_id: str,
    name: str,
    host_port: int,
    container_port: int = 80,
) -> None:
    """Запускает kubectl port-forward svc/{name} {host_port}:{container_port}.
    При неудаче (pod ещё не готов / образ ещё тянется) — повторяет каждые 5 с."""
    key = (tenant_id, name)
    async with _lock:
        existing = _port_forwards.get(key)
        if existing and existing.returncode is None:
            return
    asyncio.create_task(_port_forward_loop(tenant_id, name, host_port, container_port))


async def _port_forward_loop(
    tenant_id: str,
    name: str,
    host_port: int,
    container_port: int,
) -> None:
    key = (tenant_id, name)
    kubeconfig = KUBECONFIG_DIR / f"{tenant_id}.yaml"

    for attempt in range(20):
        if not kubeconfig.exists():
            log.error("port-forward: kubeconfig for %s not found", tenant_id)
            return

        cmd = [
            "kubectl",
            f"--kubeconfig={kubeconfig}",
            "-n", tenant_id,
            "port-forward",
            "--address", "0.0.0.0",
            f"svc/{name}",
            f"{host_port}:{container_port}",
        ]
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            log.error("port-forward: kubectl not found in worker image")
            return
        except Exception as exc:
            log.error("port-forward spawn error: %s", exc)
            await asyncio.sleep(5)
            continue

        _port_forwards[key] = proc
        first_ok = False

        try:
            if proc.stderr:
                async for raw_line in proc.stderr:
                    text = raw_line.decode(errors="replace").strip()
                    if text:
                        log.info("port-forward[%s/%s]: %s", tenant_id, name, text)
                    if "Forwarding from" in text and not first_ok:
                        first_ok = True
                        log.info(
                            "port-forward UP: %s/%s → host :%d → svc :%d",
                            tenant_id, name, host_port, container_port,
                        )
        except Exception as exc:
            log.warning("port-forward stderr reader: %s", exc)

        rc = await proc.wait()
        log.warning("port-forward[%s/%s] exited rc=%s, retrying in 5s", tenant_id, name, rc)
        _port_forwards.pop(key, None)
        await asyncio.sleep(5)

    log.error("port-forward[%s/%s] gave up after 20 attempts", tenant_id, name)


async def stop_port_forward(tenant_id: str, name: str) -> None:
    key = (tenant_id, name)
    proc = _port_forwards.pop(key, None)
    if proc is None:
        return
    try:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
    except Exception as exc:
        log.warning("stop_port_forward error: %s", exc)


async def restore_port_forwards(tenant_ids: list[str]) -> None:
    """При старте worker'а — поднять port-forward для существующих Deployment'ов."""
    for tenant_id in tenant_ids:
        try:
            client = await get_client_for_user(tenant_id)
            async for d in client.get("deployments", namespace=tenant_id):
                raw = d if isinstance(d, dict) else d.raw
                meta = raw.get("metadata", {})
                ann = meta.get("annotations") or {}
                hp = ann.get("mini-paas/host-port")
                cp = ann.get("mini-paas/container-port", "80")
                if not hp:
                    continue
                try:
                    host_port = int(hp)
                    container_port = int(cp)
                except (ValueError, TypeError):
                    continue
                await start_port_forward(tenant_id, meta["name"], host_port, container_port)
        except Exception as exc:
            log.warning("restore_port_forwards(%s): %s", tenant_id, exc)
