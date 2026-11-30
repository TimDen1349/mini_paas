# api/main.py
from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import asyncpg
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from pydantic import BaseModel, Field

DSN = "postgresql://postgres:post1349@localhost:5432/mini_paas_db?sslmode=disable"

app = FastAPI()

# Пул для обычных запросов (создание задач, чтение статусов)
_pool: asyncpg.Pool | None = None


@app.on_event("startup")
async def startup() -> None:
    global _pool
    _pool = await asyncpg.create_pool(DSN, min_size=2, max_size=10)


@app.on_event("shutdown")
async def shutdown() -> None:
    if _pool:
        await _pool.close()


# ---------- Модели ----------

class TaskCreate(BaseModel):
    tenant_id: str = Field(..., min_length=1, max_length=63)
    type: str = Field(..., pattern="^(deploy|scale|update|delete)$")
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskOut(BaseModel):
    id: str
    tenant_id: str
    type: str
    payload: dict[str, Any]
    status: str


# ---------- REST ----------

@app.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(body: TaskCreate) -> TaskOut:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    row = await _pool.fetchrow(
        """
        INSERT INTO tasks (tenant_id, type, payload)
        VALUES ($1, $2, $3::jsonb)
        RETURNING id, tenant_id, type, payload, status
        """,
        body.tenant_id,
        body.type,
        json.dumps(body.payload),
    )
    return TaskOut(
        id=str(row["id"]),
        tenant_id=row["tenant_id"],
        type=row["type"],
        payload=json.loads(row["payload"]),
        status=row["status"],
    )


@app.get("/tasks/{tenant_id}", response_model=list[TaskOut])
async def list_tasks(tenant_id: str) -> list[TaskOut]:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    rows = await _pool.fetch(
        "SELECT id, tenant_id, type, payload, status FROM tasks WHERE tenant_id = $1 ORDER BY created_at",
        tenant_id,
    )
    return [
        TaskOut(
            id=str(r["id"]),
            tenant_id=r["tenant_id"],
            type=r["type"],
            payload=json.loads(r["payload"]),
            status=r["status"],
        )
        for r in rows
    ]


# ---------- WebSocket + LISTEN/NOTIFY ----------

_connections: dict[str, set[WebSocket]] = {}


async def _notify_listener() -> None:
    """
    Отдельное соединение (не из пула) для LISTEN.
    При получении NOTIFY рассылает событие всем WebSocket-клиентам tenant_id.
    """
    conn = await asyncpg.connect(DSN)
    try:
        await conn.add_listener("task_events", _on_notify)
        # Держим соединение живым
        while True:
            await asyncio.sleep(3600)
    finally:
        await conn.close()


def _on_notify(
    connection: asyncpg.Connection, pid: int, channel: str, payload: str
) -> None:
    # Эта функция вызывается в event loop, но не является корутиной.
    # Планируем асинхронную рассылку.
    asyncio.create_task(_broadcast(payload))


async def _broadcast(raw: str) -> None:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return
    tenant_id = data.get("tenant_id")
    if not tenant_id:
        return
    for ws in list(_connections.get(tenant_id, set())):
        try:
            await ws.send_json(data)
        except Exception:
            _connections[tenant_id].discard(ws)


@app.on_event("startup")
async def start_listener() -> None:
    asyncio.create_task(_notify_listener())


@app.websocket("/ws/{tenant_id}")
async def websocket_endpoint(websocket: WebSocket, tenant_id: str) -> None:
    await websocket.accept()
    _connections.setdefault(tenant_id, set()).add(websocket)
    try:
        while True:
            # Держим соединение; клиент может присылать ping'и
            await websocket.receive_text()
    except WebSocketDisconnect:
        _connections.get(tenant_id, set()).discard(websocket)


# ---------- Внутренний эндпоинт для событий от Worker'а ----------

@app.post("/internal/events", status_code=202)
async def internal_event(event: dict[str, Any]) -> dict[str, str]:
    """
    Worker отправляет сюда события watcher'а.
    API немедленно рассылает их WebSocket-клиентам через LISTEN/NOTIFY.
    """
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    payload = json.dumps(event, default=str)
    # pg_notify() — функция, поэтому $1 и $2 допустимы (в отличие от команды NOTIFY).
    await _pool.execute("SELECT pg_notify($1, $2)", "task_events", payload)
    return {"status": "ok"}