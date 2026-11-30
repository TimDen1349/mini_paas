# worker/handlers.py
from __future__ import annotations

import re

from kr8s.asyncio.objects import Deployment

from .queue.base import Task
from .services.k8s import (
    delete_deployment,
    ensure_namespace,
    get_client,
    get_deployment,
    scale_deployment,
    update_deployment_image,
)
from .utils import InvalidTaskError, log, with_error_handling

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


def _validate_tenant(tenant_id: str) -> str:
    return _validate_name(tenant_id, "tenant_id")


@with_error_handling
async def handle_deploy(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    image = _validate_image(task.payload.get("image", ""))
    replicas = _validate_replicas(task.payload.get("replicas", 1))
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")

    client = await get_client(tenant_id)
    ns = await ensure_namespace(client, tenant_id)

    deployment = Deployment(
        {
            "apiVersion": "apps/v1",
            "kind": "Deployment",
            "metadata": {"name": deploy_name, "namespace": ns.name},
            "spec": {
                "replicas": replicas,
                "selector": {"matchLabels": {"app": deploy_name}},
                "template": {
                    "metadata": {"labels": {"app": deploy_name}},
                    "spec": {
                        "containers": [{"name": deploy_name, "image": image}]
                    },
                },
            },
        },
        api=client,
    )
    await deployment.create()

    log.info(
        "Deployed '%s' in '%s' (context='%s') image='%s' replicas=%d",
        deploy_name, ns.name, tenant_id, image, replicas,
    )


@with_error_handling
async def handle_scale(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")
    replicas = _validate_replicas(task.payload.get("replicas", 1))

    client = await get_client(tenant_id)
    await scale_deployment(client, deploy_name, tenant_id, replicas)

    log.info(
        "Scaled '%s' in tenant '%s' to %d replicas",
        deploy_name, tenant_id, replicas,
    )


@with_error_handling
async def handle_update(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")
    image = _validate_image(task.payload.get("image", ""))

    client = await get_client(tenant_id)
    await update_deployment_image(client, deploy_name, tenant_id, image)

    log.info(
        "Updated image of '%s' in tenant '%s' to '%s'",
        deploy_name, tenant_id, image,
    )


@with_error_handling
async def handle_delete(task: Task) -> None:
    tenant_id = _validate_tenant(task.tenant_id)
    deploy_name = _validate_name(task.payload.get("name", "app"), "name")

    client = await get_client(tenant_id)
    await delete_deployment(client, deploy_name, tenant_id)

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