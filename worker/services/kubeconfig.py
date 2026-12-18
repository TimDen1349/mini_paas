# worker/services/kubeconfig.py
from __future__ import annotations

import os
from pathlib import Path
import asyncio
import subprocess
import kr8s.asyncio
from kr8s.asyncio import Api

# Путь к папке с kubeconfig'ами относительно корня проекта
KUBECONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "kubeconfigs"


async def get_client_for_user(username: str) -> Api:
    """
    Возвращает асинхронный клиент kr8s, использующий kubeconfig
    конкретного пользователя. Кэш kr8s обходится, чтобы клиенты
    разных пользователей не перемешивались.
    """
    kubeconfig_path = KUBECONFIG_DIR / f"{username}.yaml"

    if not kubeconfig_path.exists():
        raise FileNotFoundError(
            f"Kubeconfig for user '{username}' not found at {kubeconfig_path}"
        )

    # bypass_factory=True отключает кэширование клиентов.
    # Это критически важно: иначе kr8s может вернуть клиент,
    # созданный ранее для другого kubeconfig.
    client = await kr8s.asyncio.Api(
        kubeconfig=str(kubeconfig_path),
        bypass_factory=True,
    )
    return client

async def create_kind_cluster(username: str) -> None:
    cluster_name = f"{username}-cluster"
    kubeconfig_path = KUBECONFIG_DIR / f"{username}.yaml"

    KUBECONFIG_DIR.mkdir(parents=True, exist_ok=True)

    def _run() -> None:
        result = subprocess.run(
            [
                "kind", "create", "cluster",
                "--name", cluster_name,
                "--kubeconfig", str(kubeconfig_path),
        	"--image", "kindest/node:v1.30.0",   # или v1.31.0 / v1.32.0
	        "--wait", "300s",
            ],
            capture_output=True,
            text=True,
            timeout=360,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Failed to create kind cluster '{cluster_name}': {result.stderr}"
            )

    # Выполняем синхронный subprocess в отдельном потоке,
    # чтобы не блокировать event loop FastAPI
    await asyncio.to_thread(_run)
