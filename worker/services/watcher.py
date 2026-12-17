# worker/services/watcher.py
from __future__ import annotations

import asyncio

from .events import build_deployment_snapshot, send_event
from .kubeconfig import get_client_for_user
from ..utils import log


async def watch_deployments(tenant_id: str) -> None:
    client = await get_client_for_user(tenant_id)
    log.info("Watcher started for tenant '%s'", tenant_id)
    try:
        async for event_type, obj in client.watch("deployments", namespace=tenant_id):
            payload = {
                "kind": "deployment",
                "tenant_id": tenant_id,
                "type": event_type,
                "object": build_deployment_snapshot(obj.raw),
            }
            await send_event(payload)
    except asyncio.CancelledError:
        log.info("Watcher for tenant '%s' cancelled", tenant_id)
        raise
    except Exception as exc:
        log.error("Watcher for tenant '%s' crashed: %s", tenant_id, exc)
        # Не raise — supervisor перезапустит через 30 с