# worker/services/watcher.py
from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx
from .kubeconfig import get_client_for_user
from ..utils import log

API_EVENTS_URL = os.getenv("API_EVENTS_URL")


async def watch_deployments(tenant_id: str) -> None:
    """Следит за Deployment в namespace tenant_id и отправляет события."""
    client = await get_client_for_user(tenant_id)
    log.info("Watcher started for tenant '%s'", tenant_id)

    async def send(event: dict[str, Any]) -> None:
        if API_EVENTS_URL:
            try:
                async with httpx.AsyncClient(timeout=5.0) as http:
                    await http.post(API_EVENTS_URL, json=event)
            except Exception as exc:
                log.warning("Failed to send event to API: %s", exc)
        else:
            log.info("Event [%s]: %s", tenant_id, json.dumps(event, default=str))

    try:
        # watch() возвращает AsyncGenerator[tuple[str, APIObject]]
        # Распаковываем кортеж прямо в цикле.
        async for event_type, obj in client.watch(
            "deployments", namespace=tenant_id
        ):
            meta = obj.raw.get("metadata", {})
            spec = obj.raw.get("spec", {})
            status = obj.raw.get("status", {})
            payload = {
                "kind": "deployment",
                "tenant_id": tenant_id,
                "type": event_type,
                "object": {
                    "name": meta.get("name"),
                    "namespace": meta.get("namespace"),
                    "replicas": spec.get("replicas"),
                    "availableReplicas": status.get("availableReplicas", 0),
                    "readyReplicas": status.get("readyReplicas", 0),
                    "images": [c.get("image") for c in spec.get("template", {}).get("spec", {}).get("containers", [])],
                },
            }
            await send(payload)
    except asyncio.CancelledError:
        log.info("Watcher for tenant '%s' cancelled", tenant_id)
        raise
    except Exception as exc:
        log.error("Watcher for tenant '%s' crashed: %s", tenant_id, exc)