# worker/handlers.py
from __future__ import annotations
from .services.db import get_pool
from .services.ports import start_port_forward, stop_port_forward
import re
from typing import Any
from kr8s.asyncio.objects import Deployment

from .queue.base import Task
from .services.kubeconfig import get_client_for_user
from .services.k8s import (
    delete_deployment,
    ensure_namespace,
    scale_deployment,
    update_deployment_image,
)
from .utils import InvalidTaskError, log, with_error_handling
from kr8s.asyncio.objects import Deployment, Service

_DNS_LABEL = re.compile(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$")
_MAX_REPLICAS = 100


def _validate_name(value: str, field: str) -> str:
    if not isinstance(value, str) or not _DNS_LABEL.match(value):
        raise InvalidTaskError(f"payload.{field} '{value}' is not a valid DNS label")
    return value


def _validate_image(image: str) -> str:
    if not isinstance(image, str) or not image.strip():
        raise InvalidTaskError("payload.image must be a non-empty string")
    return image.strip()


def _validate_replicas(replicas: int) -> int:
    if not isinstance(replicas, int) or not (1 <= replicas <= _MAX_REPLICAS):
        raise InvalidTaskError(
            f"payload.replicas must be an integer between 1 and {_MAX_REPLICAS}"
        )
    return replicas

def _validate_port(value: Any) -> int:
    try:
        port = int(value)
    except (ValueError, TypeError):
        raise InvalidTaskError(f"payload.port '{value}' must be an integer")
    if not (1 <= port <= 65535):
        raise InvalidTaskError(f"payload.port must be 1..65535, got {port}")
    return port

def _validate_tenant(tenant_id: str) -> str:
    if not isinstance(tenant_id, str) or not _DNS_LABEL.match(tenant_id):
        raise InvalidTaskError(
            f"tenant_id '{tenant_id}' is not a valid DNS label / username"
        )
    return tenant_id


@with_error_handling
async def handle_deploy(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    image = _validate_image(task.payload.get("image", ""))
    replicas = _validate_replicas(task.payload.get("replicas", 1))
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")
    container_port = _validate_port(task.payload.get("port", 80))

    pool = get_pool()
    if pool is None:
        raise InvalidTaskError("DB pool not initialized")
    host_port = await pool.fetchval("SELECT nextval('deployment_host_port_seq')")

    client = await get_client_for_user(tenant_id)
    ns = await ensure_namespace(tenant_id, tenant_id)

    deployment = Deployment(
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {
                "name": deploy_name,
                "namespace": ns.name,
                "annotations": {
                    "mini-paas/host-port": str(host_port),
                    "mini-paas/container-port": str(container_port),
                },
            },
            "spec": {
                "replicas": replicas,
                "selector": {"matchLabels": {"app": deploy_name}},
                "template": {
                    "metadata": {"labels": {"app": deploy_name}},
                    "spec": {
                        "containers": [{
                            "name": deploy_name,
                            "image": image,
                            "ports": [{"containerPort": container_port, "protocol": "TCP"}],
                        }]
                    },
                },
            },
        },
        api=client,
    )
    await deployment.create()

    # Service для балансировки запросов при нескольких репликах
    service = Service(
        {
            "apiVersion": "v1",
            "kind": "Service",
            "metadata": {"name": deploy_name, "namespace": ns.name},
            "spec": {
                "selector": {"app": deploy_name},
                "ports": [{
                    "name": "http",
                    "port": container_port,
                    "targetPort": container_port,
                    "protocol": "TCP",
                }],
            },
        },
        api=client,
    )
    try:
        await service.create()
    except Exception as exc:
        # Service мог уже существовать, если deploy с тем же именем делает update
        log.warning("Service create for %s: %s (продолжаем)", deploy_name, exc)

    await start_port_forward(tenant_id, deploy_name, host_port, container_port)

    log.info(
        "Deployed '%s' in '%s' (tenant='%s') image='%s' replicas=%d port=%d→%d",
        deploy_name, ns.name, tenant_id, image, replicas, host_port, container_port,
    )

@with_error_handling
async def handle_scale(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")
    replicas = _validate_replicas(task.payload.get("replicas", 1))

    # Клиент создаётся внутри scale_deployment; здесь он не нужен.
    await scale_deployment(tenant_id, deploy_name, tenant_id, replicas)

    log.info(
        "Scaled '%s' in tenant '%s' to %d replicas",
        deploy_name, tenant_id, replicas,
    )


@with_error_handling
async def handle_update(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")
    image = _validate_image(task.payload.get("image", ""))

    await update_deployment_image(tenant_id, deploy_name, tenant_id, image)

    log.info(
        "Updated image of '%s' in tenant '%s' to '%s'",
        deploy_name, tenant_id, image,
    )


@with_error_handling
async def handle_delete(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")

    await stop_port_forward(tenant_id, deploy_name)

    # Удаляем и Service, и Deployment
    client = await get_client_for_user(tenant_id)
    try:
        svc = Service(deploy_name, namespace=tenant_id, api=client)
        if await svc.exists():
            await svc.delete()
    except Exception as exc:
        log.warning("Service delete for %s: %s", deploy_name, exc)

    await delete_deployment(tenant_id, deploy_name, tenant_id)

    log.info("Deleted deployment '%s' from tenant '%s'", deploy_name, tenant_id)

HANDLERS = {
    "deploy": handle_deploy,
    "scale": handle_scale,
    "update": handle_update,
    "delete": handle_delete,
}


async def dispatch(task: Task) -> None:
    handler = HANDLERS.get(task.type)
    if handler is None:
        raise InvalidTaskError(f"Unknown task type: '{task.type}'")
    await handler(task)
