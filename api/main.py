# api/main.py
from __future__ import annotations
from contextlib import asynccontextmanager
import kr8s.asyncio
import asyncio
import json
from typing import Any
from dotenv import load_dotenv
import os
from worker.services.kubeconfig import get_client_for_user
from pathlib import Path
from .auth import verify_password, create_access_token, get_current_user
from .auth import SECRET_KEY, ALGORITHM
from worker.services.kubeconfig import create_kind_cluster
from .auth import hash_password
from jose import jwt, JWTError
import asyncpg
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, BackgroundTasks, Depends, Query
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel, EmailStr, Field, model_validator
from typing import Self

load_dotenv()
DSN = os.getenv("DATABASE_URL")
if not DSN:
    raise RuntimeError("DATABASE_URL is not set in .env")

_pool: asyncpg.Pool | None = None

# Глобальный кэш для Deployment'ов: { tenant_id: { deployment_name: object } }
_deployments_cache: dict[str, dict[str, dict]] = {}

KUBECONFIG_DIR = Path(__file__).resolve().parent.parent / "kubeconfigs"

# api/main.py (фрагмент, добавь перед @asynccontextmanager)

async def refresh_deployments_cache(tenant_id: str) -> None:
    """
    Запрашивает актуальное состояние Deployment'ов в кластере пользователя
    и обновляет глобальный кэш.
    """
    kubeconfig_file = KUBECONFIG_DIR / f"{tenant_id}.yaml"
    
    if not kubeconfig_file.exists():
        print(f"Kubeconfig for '{tenant_id}' not found, skipping cache refresh.")
        return

    try:
        client = await kr8s.asyncio.Api(
            kubeconfig=str(kubeconfig_file), 
            bypass_factory=True
        )
        
        new_cache = {}
        async for d in client.get("deployments", namespace=tenant_id):
            raw = d if isinstance(d, dict) else d.raw
            meta = raw.get("metadata", {})
            spec = raw.get("spec", {})
            status = raw.get("status", {})
            
            new_cache[meta["name"]] = {
                "name": meta["name"],
                "namespace": meta["namespace"],
                "replicas": spec.get("replicas", 0),
                "availableReplicas": status.get("availableReplicas", 0),
                "readyReplicas": status.get("readyReplicas", 0),
                "images": [
                    c.get("image")
                    for c in spec.get("template", {})
                    .get("spec", {})
                    .get("containers", [])
                ],
            }
            
        # Обновляем глобальный кэш только если запрос прошел успешно
        _deployments_cache[tenant_id] = new_cache
        
    except Exception as e:
        print(f"Failed to refresh deployments cache for '{tenant_id}': {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    _pool = await asyncpg.create_pool(DSN, min_size=2, max_size=10)

    try:
        rows = await _pool.fetch("SELECT username FROM users")
        tenant_ids = [r["username"] for r in rows]
    except Exception as e:
        print(f"Failed to load users from DB: {e}")
        tenant_ids = []
    
    # Наполняем кэш для всех пользователей при старте
    for tenant_id in tenant_ids:
        await refresh_deployments_cache(tenant_id)

    yield
    await _pool.close()

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_credentials=True,
    allow_methods=["*"],  # <-- Разрешаем все методы, включая OPTIONS
    allow_headers=["*"],
)

class TaskCreate(BaseModel):
    type: str = Field(..., pattern="^(deploy|scale|update|delete)$")
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskOut(BaseModel):
    id: str
    tenant_id: str
    type: str
    payload: dict[str, Any]
    status: str


@app.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(body: TaskCreate, current_user: str = Depends(get_current_user)) -> TaskOut:

    if _pool is None:
        raise HTTPException(503, "Database not ready")
    row = await _pool.fetchrow(
        """
        INSERT INTO tasks (tenant_id, type, payload)
        VALUES ($1, $2, $3::jsonb)
        RETURNING id, tenant_id, type, payload, status
        """,
        current_user,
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


# ВАЖНО: Оставлен только один роут, чтобы не было конфликта!
@app.get("/tasks", response_model=list[TaskOut])
async def list_tasks(current_user: str = Depends(get_current_user)) -> list[TaskOut]:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    rows = await _pool.fetch(
        "SELECT id, tenant_id, type, payload, status FROM tasks WHERE tenant_id = $1 ORDER BY created_at",
        current_user,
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


@app.get("/clusters/deployments")
async def get_deployments(current_user: str = Depends(get_current_user)) -> list[dict]:
    """Возвращает текущее состояние Deployment'ов из кэша."""
    # Обновляем кэш перед отправкой ответа
    await refresh_deployments_cache(current_user)
    
    return list(_deployments_cache.get(current_user, {}).values())


_connections: dict[str, set[WebSocket]] = {}


async def _notify_listener() -> None:
    conn = await asyncpg.connect(DSN)
    try:
        await conn.add_listener("task_events", _on_notify)
        while True:
            await asyncio.sleep(3600)
    finally:
        await conn.close()


def _on_notify(
    connection: asyncpg.Connection, pid: int, channel: str, payload: str
) -> None:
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


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = Query(...)) -> None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        tenant_id = payload.get("sub")
        if tenant_id is None:
            await websocket.close(code=1008)
            return
    except JWTError:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    _connections.setdefault(tenant_id, set()).add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        _connections.get(tenant_id, set()).discard(websocket)


@app.post("/internal/events", status_code=202)
async def internal_event(event: dict[str, Any]) -> dict[str, str]:
    """
    Обновляет кэш деплойментов и рассылает событие через pg_notify.
    """
    tenant_id = event.get("tenant_id")
    event_type = event.get("type")
    obj = event.get("object")

    # Обновляем кэш
    if tenant_id and obj and "name" in obj:
        if tenant_id not in _deployments_cache:
            _deployments_cache[tenant_id] = {}

        name = obj["name"]
        if event_type == "DELETED":
            _deployments_cache[tenant_id].pop(name, None)
        else:
            _deployments_cache[tenant_id][name] = obj

    # Отправляем в WebSocket через Postgres NOTIFY
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    payload = json.dumps(event, default=str)
    await _pool.execute("SELECT pg_notify($1, $2)", "task_events", payload)
    return {"status": "ok"}

@app.get("/clusters/deployments/{name}/exists")
async def deployment_exists(name: str, current_user: str = Depends(get_current_user)) -> dict:
    try:
        client = await get_client_for_user(current_user)
        deploy = kr8s.asyncio.objects.Deployment(name, namespace=current_user, api=client)
        exists = await deploy.exists()
        return {"exists": exists}
    except Exception:
        return {"exists": False}

# api/main.py (фрагмент)


class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=30, pattern=r'^[a-zA-Z0-9_-]+$')
    email: EmailStr
    password: str = Field(..., min_length=8)
    confirm_password: str

    @model_validator(mode="after")
    def passwords_match(self) -> Self:
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class UserLogin(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@app.post("/register", status_code=201)
async def register(body: UserRegister, background_tasks: BackgroundTasks):
    if _pool is None:
        raise HTTPException(503, "Database not ready")

    # Проверка на существующего пользователя
    existing = await _pool.fetchrow(
        "SELECT id FROM users WHERE username = $1 OR email = $2",
        body.username, body.email,
    )
    if existing:
        raise HTTPException(400, "User with this username or email already exists")

    # Хешируем пароль
    hashed = hash_password(body.password)

    # Сохраняем пользователя
    await _pool.execute(
        """
        INSERT INTO users (username, email, hashed_password)
        VALUES ($1, $2, $3)
        """,
        body.username, body.email, hashed,
    )

    # Запускаем создание кластера в фоне
    background_tasks.add_task(create_kind_cluster, body.username)

    return {"message": "User registered. Cluster is being created in the background."}


@app.post("/login", response_model=TokenResponse)
async def login(body: UserLogin):
    if _pool is None:
        raise HTTPException(503, "Database not ready")

    row = await _pool.fetchrow(
        "SELECT username, hashed_password FROM users WHERE username = $1",
        body.username,
    )
    if row is None or not verify_password(body.password, row["hashed_password"]):
        raise HTTPException(401, "Invalid username or password")

    token = create_access_token(row["username"])
    return TokenResponse(access_token=token)