# worker/services/k8s.py
from __future__ import annotations
from .kubeconfig import get_client_for_user

from kr8s.asyncio.objects import Deployment, Namespace
from ..utils import InvalidTaskError, K8sOperationError


async def ensure_namespace(tenant_id: str, name: str):
    client = await get_client_for_user(tenant_id)
    ns = Namespace(
        {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": name}},
        api=client,
    )
    try:
        if not await ns.exists():
            await ns.create()
        return ns
    except Exception as exc:
        raise K8sOperationError(
            f"Failed to ensure namespace '{name}': {exc}"
        ) from exc

async def get_deployment(client, name: str, namespace: str) -> Deployment:
    """Возвращает Deployment или бросает InvalidTaskError, если его нет."""
    try:
        deploy = Deployment(name, namespace=namespace, api=client)
        if not await deploy.exists():
            raise InvalidTaskError(
                f"Deployment '{name}' not found in namespace '{namespace}'"
            )
        return deploy
    except InvalidTaskError:
        raise
    except Exception as exc:
        raise K8sOperationError(
            f"Failed to get deployment '{name}': {exc}"
        ) from exc


async def scale_deployment(tenant_id: str, name: str, namespace: str, replicas: int) -> None:
    client = await get_client_for_user(tenant_id)
    deploy = await get_deployment(client, name, namespace)
    try:
        await deploy.scale(replicas)
    except Exception as exc:
        raise K8sOperationError(
            f"Failed to scale deployment '{name}' to {replicas}: {exc}"
        ) from exc


async def update_deployment_image(tenant_id: str, name: str, namespace: str, image: str) -> None:
    client = await get_client_for_user(tenant_id)
    deploy = await get_deployment(client, name, namespace)
    patch = {
        "spec": {
            "template": {
                "spec": {
                    "containers": [{"name": name, "image": image}]
                }
            }
        }
    }
    try:
        await deploy.patch(patch, type="strategic")
    except Exception as exc:
        raise K8sOperationError(
            f"Failed to update image of deployment '{name}' to '{image}': {exc}"
        ) from exc


async def delete_deployment(tenant_id: str, name: str, namespace: str) -> None:
    client = await get_client_for_user(tenant_id)
    try:
        deploy = Deployment(name, namespace=namespace, api=client)
        if await deploy.exists():
            await deploy.delete()
    except Exception as exc:
        raise K8sOperationError(
            f"Failed to delete deployment '{name}': {exc}"
        ) from exc