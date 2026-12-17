# api/main.py
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Self

import asyncpg
import kr8s.asyncio
from dotenv import load_dotenv
from fastapi import (
    BackgroundTasks, Depends, FastAPI, Header, HTTPException,
    Query, WebSocket, WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from jose import jwt, JWTError
from pydantic import BaseModel, EmailStr, Field, model_validator

from worker.services.kubeconfig import create_kind_cluster, get_client_for_user

from .auth import (
    ALGORITHM, SECRET_KEY,
    create_access_token, get_current_admin, get_current_tenant,
    get_current_user_info, hash_password, verify_password,
)

load_dotenv()
DSN = os.getenv("DATABASE_URL")
if not DSN:
    raise RuntimeError("DATABASE_URL is not set in .env")

INTERNAL_API_SECRET = os.getenv("INTERNAL_API_SECRET", "")

_pool: asyncpg.Pool | None = None
_deployments_cache: dict[str, dict[str, dict]] = {}
KUBECONFIG_DIR = Path(__file__).resolve().parent.parent / "kubeconfigs"


async def refresh_deployments_cache(tenant_id: str) -> None:
    """Полный list deployments → запись в кэш. Используется только на старте API."""
    kubeconfig_file = KUBECONFIG_DIR / f"{tenant_id}.yaml"
    if not kubeconfig_file.exists():
        print(f"Kubeconfig for '{tenant_id}' not found, skipping cache refresh.")
        return
    try:
        client = await kr8s.asyncio.Api(kubeconfig=str(kubeconfig_file), bypass_factory=True)
        new_cache: dict[str, dict] = {}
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
                    for c in spec.get("template", {}).get("spec", {}).get("containers", [])
                ],
            }
        _deployments_cache[tenant_id] = new_cache
    except Exception as e:
        print(f"Failed to refresh deployments cache for '{tenant_id}': {e}")

async def _create_admin_cluster(tenant_id: str) -> None:
    """Фоновая задача: создать kind-кластер для админа (fire-and-forget)."""
    try:
        await create_kind_cluster(tenant_id)
        print(f"Cluster for admin '{tenant_id}' created.")
    except Exception as e:
        print(f"Failed to create cluster for admin '{tenant_id}': {e}")


async def ensure_admin_exists() -> None:
    """
    Идемпотентное сидирование админа из env.
    Логика:
      - если в БД уже есть role='admin' — ничего не делаем;
      - если пользователь с ADMIN_USERNAME уже есть (role='user') — повышаем;
      - иначе — создаём нового пользователя с role='admin'.
    Кластер админу создаётся в фоне (если kubeconfig ещё нет).
    """
    admin_username = os.getenv("ADMIN_USERNAME")
    admin_password = os.getenv("ADMIN_PASSWORD")
    admin_email = os.getenv("ADMIN_EMAIL") or (
        f"{admin_username}@admin.local" if admin_username else ""
    )

    if not admin_username or not admin_password:
        print("ADMIN_USERNAME / ADMIN_PASSWORD not set — admin seeding skipped.")
        return

    # 1. Админ уже есть?
    if _pool is not None: 
        row = await _pool.fetchrow(
            "SELECT original_username FROM users WHERE role = 'admin' LIMIT 1"
        )
        if row:
            print(f"Admin already exists: {row['original_username']}")
            return

        # 2. Пользователь с таким именем уже существует → повышаем
        existing = await _pool.fetchrow(
            "SELECT id, original_username FROM users WHERE username = $1 OR original_username = $1",
            admin_username,
        )
        if existing:
            await _pool.execute(
                "UPDATE users SET role = 'admin' WHERE id = $1", existing["id"]
            )
            tenant_id = existing["original_username"]
            print(f"Promoted existing user '{tenant_id}' to admin.")
        else:
            hashed = hash_password(admin_password)
            await _pool.execute(
                """
                INSERT INTO users (username, original_username, email, hashed_password, role)
                VALUES ($1, $1, $2, $3, 'admin')
                """,
                admin_username, admin_email, hashed,
            )
            tenant_id = admin_username
            print(f"Created admin user '{tenant_id}'.")

    # 3. Кластер — в фоне, если kubeconfig ещё нет
    if not (KUBECONFIG_DIR / f"{tenant_id}.yaml").exists():
        asyncio.create_task(_create_admin_cluster(tenant_id))

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pool
    _pool = await asyncpg.create_pool(DSN, min_size=2, max_size=10)

    listener_task = asyncio.create_task(_notify_listener())

    await ensure_admin_exists()  # <-- NEW

    try:
        rows = await _pool.fetch("SELECT original_username FROM users")
        tenant_ids = [r["original_username"] for r in rows]
    except Exception as e:
        print(f"Failed to load users from DB: {e}")
        tenant_ids = []

    for tenant_id in tenant_ids:
        await refresh_deployments_cache(tenant_id)

    yield

    listener_task.cancel()
    try:
        await listener_task
    except asyncio.CancelledError:
        pass
    await _pool.close()

app = FastAPI(lifespan=lifespan)
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:4200").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Pydantic ----------

class TaskCreate(BaseModel):
    type: str = Field(..., pattern="^(deploy|scale|update|delete)$")
    payload: dict[str, Any] = Field(default_factory=dict)


class TaskOut(BaseModel):
    id: str
    tenant_id: str
    type: str
    payload: dict[str, Any]
    status: str


class UserRegister(BaseModel):
    # Q2: ужесточённый regex — DNS-label (нижний регистр, дефис)
    username: str = Field(..., min_length=3, max_length=30,
                          pattern=r'^[a-z0-9]([-a-z0-9]*[a-z0-9])?$')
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


class UserUpdate(BaseModel):
    username: str = Field(..., min_length=3, max_length=30,
                          pattern=r'^[a-z0-9]([-a-z0-9]*[a-z0-9])?$')


# ---------- Tasks ----------

@app.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(body: TaskCreate, tenant_id: str = Depends(get_current_tenant)) -> TaskOut:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    row = await _pool.fetchrow(
        """
        INSERT INTO tasks (tenant_id, type, payload)
        VALUES ($1, $2, $3::jsonb)
        RETURNING id, tenant_id, type, payload, status
        """,
        tenant_id, body.type, json.dumps(body.payload),
    )
    return TaskOut(
        id=str(row["id"]), tenant_id=row["tenant_id"],
        type=row["type"], payload=json.loads(row["payload"]), status=row["status"],
    )


@app.get("/tasks", response_model=list[TaskOut])
async def list_tasks(tenant_id: str = Depends(get_current_tenant)) -> list[TaskOut]:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    rows = await _pool.fetch(
        "SELECT id, tenant_id, type, payload, status FROM tasks WHERE tenant_id = $1 ORDER BY created_at",
        tenant_id,
    )
    return [TaskOut(
        id=str(r["id"]), tenant_id=r["tenant_id"], type=r["type"],
        payload=json.loads(r["payload"]), status=r["status"],
    ) for r in rows]


@app.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: str, tenant_id: str = Depends(get_current_tenant)):
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    try:
        result = await _pool.execute(
            "DELETE FROM tasks WHERE id = $1::uuid AND tenant_id = $2",
            task_id, tenant_id,
        )
    except asyncpg.PostgresError:
        raise HTTPException(400, "Invalid task id")
    if result == "DELETE 0":
        raise HTTPException(404, "Task not found or access denied")


# ---------- Deployments (Q7: без refresh на GET) ----------

@app.get("/clusters/deployments")
async def get_deployments(tenant_id: str = Depends(get_current_tenant)) -> list[dict]:
    """Возвращает текущее состояние из кэша БЕЗ запроса в кластер.
    Кэш наполняется: (а) на старте API (lifespan), (б) событиями /internal/events,
    (в) периодическим SNAPSHOT от worker'а."""
    return list(_deployments_cache.get(tenant_id, {}).values())


@app.get("/clusters/deployments/{name}/exists")
async def deployment_exists(name: str, tenant_id: str = Depends(get_current_tenant)) -> dict:
    try:
        client = await get_client_for_user(tenant_id)
        deploy = kr8s.asyncio.objects.Deployment(name, namespace=tenant_id, api=client)
        return {"exists": await deploy.exists()}
    except Exception:
        return {"exists": False}


# ---------- WebSocket ----------

_connections: dict[str, set[WebSocket]] = {}


async def _notify_listener() -> None:
    conn = await asyncpg.connect(DSN)
    try:
        await conn.add_listener("task_events", _on_notify)
        while True:
            await asyncio.sleep(3600)
    finally:
        await conn.close()


def _on_notify(connection, pid: int, channel: str, payload: str) -> None:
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


# ---------- Внутренний эндпоинт (Q5: shared secret + SNAPSHOT) ----------

@app.post("/internal/events", status_code=202)
async def internal_event(
    event: dict[str, Any],
    x_internal_token: str | None = Header(default=None),
) -> dict[str, str]:
    # Q5: простая проверка shared secret
    if not INTERNAL_API_SECRET or x_internal_token != INTERNAL_API_SECRET:
        raise HTTPException(403, "Forbidden")

    tenant_id = event.get("tenant_id")
    event_type = event.get("type")
    kind = event.get("kind")

    if tenant_id and kind == "deployment":
        if event_type == "SNAPSHOT":
            # Q7: полная замена кэша для tenant'а. НЕ транслируем в WebSocket,
            # т.к. фронт не умеет обрабатывать SNAPSHOT (см. «Аудит»).
            objects = event.get("objects") or []
            _deployments_cache[tenant_id] = {obj["name"]: obj for obj in objects}
            return {"status": "ok"}

        obj = event.get("object")
        if obj and "name" in obj:
            if tenant_id not in _deployments_cache:
                _deployments_cache[tenant_id] = {}
            name = obj["name"]
            if event_type == "DELETED":
                _deployments_cache[tenant_id].pop(name, None)
            else:
                _deployments_cache[tenant_id][name] = obj

    if _pool is None:
        raise HTTPException(503, "Database not ready")
    payload = json.dumps(event, default=str)
    await _pool.execute("SELECT pg_notify($1, $2)", "task_events", payload)
    return {"status": "ok"}


# ---------- Аутентификация ----------

@app.post("/register", status_code=201)
async def register(body: UserRegister, background_tasks: BackgroundTasks):
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    existing = await _pool.fetchrow(
        "SELECT id FROM users WHERE username = $1 OR original_username = $1 OR email = $2",
        body.username, body.email,
    )
    if existing:
        raise HTTPException(400, "User with this username or email already exists")

    hashed = hash_password(body.password)
    await _pool.execute(
        """
        INSERT INTO users (username, original_username, email, hashed_password)
        VALUES ($1, $1, $2, $3)
        """,
        body.username, body.email, hashed,
    )
    background_tasks.add_task(create_kind_cluster, body.username)
    return {"message": "User registered. Cluster is being created in the background."}


@app.post("/login", response_model=TokenResponse)
async def login(body: UserLogin):
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    row = await _pool.fetchrow(
        "SELECT username, original_username, hashed_password, role "
        "FROM users WHERE username = $1",
        body.username,
    )
    if row is None or not verify_password(body.password, row["hashed_password"]):
        raise HTTPException(401, "Invalid username or password")
    token = create_access_token(row["original_username"], row["username"], row["role"])
    return TokenResponse(access_token=token)


@app.get("/users/exists")
async def check_user_exists(email: str):
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    row = await _pool.fetchrow("SELECT id FROM users WHERE email = $1", email)
    return {"exists": row is not None}


# ---------- Профиль (Q4: rename только display, kubeconfig/cluster не трогаем) ----------

@app.put("/users/me")
async def update_user(body: UserUpdate, tenant_id: str = Depends(get_current_tenant)):
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    me = await _pool.fetchrow(
        "SELECT username FROM users WHERE original_username = $1",
        tenant_id,
    )
    if me is None:
        raise HTTPException(401, "User not found")
    if body.username == me["username"]:
        return {"message": "Username unchanged"}

    # Конфликт: новое имя занято как display у кого-то ИЛИ как original у кого-то (не себя)
    conflict = await _pool.fetchrow(
        "SELECT id FROM users WHERE (username = $1 OR original_username = $1) AND original_username != $2",
        body.username, tenant_id,
    )
    if conflict:
        raise HTTPException(400, "Username already taken")

    await _pool.execute(
        "UPDATE users SET username = $1 WHERE original_username = $2",
        body.username, tenant_id,
    )
    return {"message": "Username updated. Please log in again."}


@app.delete("/users/me", status_code=204)
async def _delete_user_by_tenant(tenant_id: str) -> None:
    """Общая логика удаления: kind-кластер, kubeconfig, задачи, пользователь, кэш."""
    import subprocess

    def _delete_cluster() -> None:
        subprocess.run(
            ["kind", "delete", "cluster", "--name", f"{tenant_id}-cluster"],
            capture_output=True,
        )

    await asyncio.to_thread(_delete_cluster)

    kubeconfig_file = KUBECONFIG_DIR / f"{tenant_id}.yaml"
    if kubeconfig_file.exists():
        kubeconfig_file.unlink()
    if _pool is not None:
        await _pool.execute("DELETE FROM tasks WHERE tenant_id = $1", tenant_id)
        await _pool.execute("DELETE FROM users WHERE original_username = $1", tenant_id)
        _deployments_cache.pop(tenant_id, None)


@app.delete("/users/me", status_code=204)
async def delete_user(tenant_id: str = Depends(get_current_tenant)):
    if _pool is None:
        raise HTTPException(503, "Database not ready")

    row = await _pool.fetchrow(
        "SELECT role FROM users WHERE original_username = $1", tenant_id
    )
    if row is None:
        raise HTTPException(404, "User not found")
    if row["role"] == "admin":
        raise HTTPException(403, "Admin account cannot be deleted")

    await _delete_user_by_tenant(tenant_id)


# ---------- Admin-only ----------

@app.get("/admin/users")
async def admin_list_users(_admin = Depends(get_current_admin)) -> list[dict]:
    if _pool is None:
        raise HTTPException(503, "Database not ready")
    rows = await _pool.fetch(
        "SELECT username, original_username, email, role, created_at "
        "FROM users ORDER BY created_at"
    )
    return [
        {
            "username": r["username"],
            "tenant_id": r["original_username"],
            "email": r["email"],
            "role": r["role"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]


@app.delete("/admin/users/{tenant_id}", status_code=204)
async def admin_delete_user(tenant_id: str, _admin = Depends(get_current_admin)):
    if _pool is None:
        raise HTTPException(503, "Database not ready")

    row = await _pool.fetchrow(
        "SELECT role FROM users WHERE original_username = $1", tenant_id
    )
    if row is None:
        raise HTTPException(404, "User not found")
    if row["role"] == "admin":
        raise HTTPException(403, "Admin cannot be deleted")

    await _delete_user_by_tenant(tenant_id)