# worker/services/events.py
from __future__ import annotations

import json
import os
from typing import Any

import httpx

from .kubeconfig import get_client_for_user
from ..utils import log

API_EVENTS_URL = os.getenv("API_EVENTS_URL")
INTERNAL_API_SECRET = os.getenv("INTERNAL_API_SECRET", "")


def build_deployment_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    meta = raw.get("metadata", {})
    spec = raw.get("spec", {})
    status = raw.get("status", {})
    ann = meta.get("annotations") or {}
    hp = ann.get("mini-paas/host-port")
    cp = ann.get("mini-paas/container-port", "80")
    try:
        host_port = int(hp) if hp else None
    except (ValueError, TypeError):
        host_port = None
    try:
        container_port = int(cp)
    except (ValueError, TypeError):
        container_port = 80

    return {
        "name": meta.get("name"),
        "namespace": meta.get("namespace"),
        "replicas": spec.get("replicas", 0),
        "availableReplicas": status.get("availableReplicas", 0),
        "readyReplicas": status.get("readyReplicas", 0),
        "images": [
            c.get("image")
            for c in spec.get("template", {}).get("spec", {}).get("containers", [])
        ],
        "host_port": host_port,
        "container_port": container_port,
    }


async def send_event(event: dict[str, Any]) -> None:
    if not API_EVENTS_URL:
        log.info("No API_EVENTS_URL set, event: %s", json.dumps(event, default=str))
        return
    try:
        async with httpx.AsyncClient(timeout=5.0) as http:
            await http.post(
                API_EVENTS_URL,
                json=event,
                headers={"X-Internal-Token": INTERNAL_API_SECRET},
            )
    except Exception as exc:
        log.warning("Failed to send event to API: %s", exc)


async def sync_tenant_deployments(tenant_id: str) -> None:
    """Q7: полный SNAPSHOT деплойментов тенанта → /internal/events."""
    try:
        client = await get_client_for_user(tenant_id)
        objects: list[dict[str, Any]] = []
        async for d in client.get("deployments", namespace=tenant_id):
            raw = d if isinstance(d, dict) else d.raw
            objects.append(build_deployment_snapshot(raw))
        await send_event({
            "kind": "deployment",
            "tenant_id": tenant_id,
            "type": "SNAPSHOT",
            "objects": objects,
        })
    except Exception as exc:
        log.warning("Snapshot sync failed for %s: %s", tenant_id, exc)
