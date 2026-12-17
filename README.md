# Mini-PaaS

Учебный проект: мульти-тенантная панель управления Kubernetes.
Каждый пользователь получает изолированный **kind**-кластер, в котором через
веб-интерфейс можно разворачивать, масштабировать, обновлять и удалять
Deployment'ы. Есть роль **администратора** — он видит список пользователей
и может удалять любого (кроме самого себя).

## Стек

| Слой        | Технология                                                              |
|-------------|-------------------------------------------------------------------------|
| Backend API | Python 3.11+, FastAPI 0.115+, Uvicorn                                   |
| Очередь     | PostgreSQL 13+ (`tasks`, `FOR UPDATE SKIP LOCKED`)                      |
| Worker      | Python 3.11+, `asyncpg`, `kr8s` (async Kubernetes client), `httpx`      |
| Frontend    | Angular 22, TypeScript 6, RxJS 7                                        |
| Кластеры    | `kind` (Kubernetes-in-Docker), по кластеру на пользователя             |
| Realtime    | PostgreSQL `LISTEN/NOTIFY` (`task_events`) + WebSocket                  |

## Архитектура

```
┌─────────┐      HTTP/WS       ┌─────────────┐     asyncpg      ┌────────────┐
│ Browser │ ─────────────────▶ │   FastAPI   │ ────────────────▶│ PostgreSQL │
│ Angular │ ◀───────────────── │   (api)     │                  │  users     │
└─────────┘                    └─────────────┘                  │  tasks     │
     ▲                               │                          └────────────┘
     │ WS: task_events               │ pg_notify                      ▲
     │                               ▼                                │
     │                        ┌─────────────┐      pick task          │
     └────────────────────────│   Worker    │ ────────────────────────┘
                              │  handlers   │
                              │  watcher    │──── kr8s ────▶ kind-кластеры (по одному на tenant)
                              └─────────────┘
```

**tenant_id** = `users.original_username` (immutable). Кластер `{tenant_id}-cluster`,
namespace `{tenant_id}`, kubeconfig `kubeconfigs/{tenant_id}.yaml`.
`users.username` — отображаемое имя, может меняться, на физические ресурсы не влияет.

## Требования

- **Python** ≥ 3.11
- **Node.js** ≥ 20 (для сборки фронтенда)
- **PostgreSQL** ≥ 13 (в 13+ `gen_random_uuid()` встроена; в 12 и ниже нужен `pgcrypto`)
- **Docker** ≥ 24 (нужен `kind` для запуска Kubernetes-кластеров)
- **kind** ≥ 0.20 — `kind create cluster` (установка: https://kind.sigs.k8s.io/docs/user/quick-start/#installation)
- **kubectl** — опционально (для отладки)

## Переменные окружения

Скопируйте `.env.example` в `.env` в корне проекта и заполните:

| Переменная             | Обязательно | Описание                                                              |
|------------------------|-------------|-----------------------------------------------------------------------|
| `DATABASE_URL`         | да          | DSN PostgreSQL                                                        |
| `JWT_SECRET_KEY`       | да          | HS256 secret для JWT. На сервере — сгенерировать случайно.            |
| `INTERNAL_API_SECRET`  | да          | Shared secret для `/internal/events`. Должен совпадать в API и Worker.|
| `API_EVENTS_URL`       | да          | Куда worker шлёт события (`http://localhost:8000/internal/events`)   |
| `ADMIN_USERNAME`       | да          | Логин сидируемого админа (DNS-label, нижний регистр)                  |
| `ADMIN_PASSWORD`       | да          | Пароль админа                                                         |
| `ADMIN_EMAIL`          | нет         | Email админа (по умолчанию `<username>@admin.local`)                  |
| `CORS_ORIGINS`         | нет         | Через запятую. По умолчанию `http://localhost:4200`                   |

Сгенерировать секрет:
```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Установка и запуск (локально)

### 1. База данных

```bash
psql -U postgres -c "CREATE DATABASE mini_paas_db;"
psql -U postgres -d mini_paas_db -f users.sql
psql -U postgres -d mini_paas_db -f schema.sql
```

Файлы `users.sql` и `schema.sql` лежат в корне проекта.

### 2. Зависимости Python

```bash
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

pip install -r requirements.txt
```

### 3. API и Worker (в двух терминалах)

```bash
# терминал 1
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# терминал 2
python -m worker.main
```

При первом старте API:
- сидируется админ из env (в логах: `Created admin user 'admin'.`);
- в фоне запускается `kind create cluster --name admin-cluster` (30–60 с, в логах появится `Cluster for admin 'admin' created.`);
- `lifespan` делает первичный `refresh_deployments_cache` по каждому пользователю.

Worker раз в 30 с проверяет список пользователей, запускает watcher'ы на новые, снимает watcher'ы с удалённых, и шлёт `SNAPSHOT` по каждому tenant.

### 4. Frontend

```bash
cd frontend
npm install
npm start   # http://localhost:4200
```

Регистрация: `username` — DNS-label (нижний регистр, `[a-z0-9-]`), пароль ≥ 8 символов.
Кластер пользователя создаётся в фоне, ~30–60 с.

## Роли

- **`user`** — регистрируется сам. Видит свои задачи и деплойменты. Может удалить свой аккаунт (`DELETE /users/me` — удалит kind-кластер, kubeconfig, задачи, пользователя).
- **`admin`** — сидируется из env при старте API. Единственный (страховка на уровне БД — unique partial index). Не может быть удалён (`DELETE /users/me` и `DELETE /admin/users/{id}` возвращают 403). В дашборде видит список пользователей и кнопку «Удалить пользователя».

## HTTP API

| Метод  | Путь                                  | Доступ   | Описание                                  |
|--------|---------------------------------------|----------|-------------------------------------------|
| POST   | `/register`                           | public   | Регистрация                               |
| POST   | `/login`                              | public   | JWT (`sub`=tenant_id, `username`, `role`) |
| GET    | `/users/exists?email=`                | public   | Проверка email                            |
| PUT    | `/users/me`                           | user     | Сменить отображаемое имя                  |
| DELETE | `/users/me`                           | user     | Удалить свой аккаунт (админ — 403)        |
| POST   | `/tasks`                              | user     | Поставить задачу (`deploy\|scale\|update\|delete`) |
| GET    | `/tasks`                              | user     | Свои задачи                               |
| DELETE | `/tasks/{id}`                         | user     | Удалить запись задачи (не ресурс в кластере) |
| GET    | `/clusters/deployments`               | user     | Кэш Deployment'ов                         |
| GET    | `/clusters/deployments/{name}/exists` | user     | Проверка существования Deployment'а       |
| GET    | `/admin/users`                        | admin    | Список пользователей                      |
| DELETE | `/admin/users/{tenant_id}`            | admin    | Удалить пользователя и его кластер        |
| POST   | `/internal/events`                    | worker   | Принимает события от watcher'а (`X-Internal-Token`) |
| WS     | `/ws?token=<JWT>`                     | user     | Live-события (`task_events`)              |

## Деплой на удалённый сервер

### 1. Что нужно на сервере

- **VPS с root/sudo** (не managed PaaS — `kind` не заведётся на Vercel/Heroku).
- **Docker** ≥ 24 (официальная инструкция: https://docs.docker.com/engine/install/).
- **kind** — `kind create cluster` требует Docker daemon. Установка: https://kind.sigs.k8s.io/docs/user/quick-start/#installation. Убедитесь, что `kind` в `PATH`.
- **PostgreSQL** ≥ 13 (можно в Docker: `docker run -d --name pg -e POSTGRES_PASSWORD=... -p 5432:5432 postgres:16`).
- **Python** ≥ 3.11, **Node** ≥ 20.
- **Ресурсы**: ~1 GB RAM на каждый kind-кластер. При 5 пользователях — ≥ 6–8 GB RAM.
- **Открытые порты**: 8000 (API), 80/443 (фронтенд, см. ниже). PostgreSQL наружу не выставлять.

### 2. Правки кода для remote

Сейчас в коде **hardcoded**:
- `api/main.py`: `allow_origins=["http://localhost:4200"]` — CORS.
- `frontend/src/app/services/auth.service.ts`, `task.service.ts`, `websocket.service.ts`: `http://localhost:8000` и `ws://localhost:8000`.

**CORS** — сделайте через env (правка `api/main.py`):

```python
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:4200").split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Frontend URL** — два варианта:

*Вариант A (рекомендую) — nginx reverse proxy на том же сервере.* Фронт и API на одном origin, никаких CORS-проблем, WS тоже через nginx. Пример `nginx.conf` — в разделе «Reverse proxy» ниже. Фронт тогда вызывает **относительные** URL (`/api/...`, `/ws`). Это требует небольшой правки сервисов фронта — заменить `http://localhost:8000` на `/api` (для HTTP) и `ws://localhost:8000/ws` на `ws://<host>/ws`. Плюс настроить `base href` и, если нужно, `proxy` в dev.

*Вариант B (быстрее) — environment.ts в Angular.* В `frontend/src/environments/` создать `environment.ts` и `environment.prod.ts`:

```typescript
// environment.ts (dev)
export const environment = {
  production: false,
  apiUrl: 'http://localhost:8000',
  wsUrl: 'ws://localhost:8000',
};

// environment.prod.ts (собрать на сервере)
export const environment = {
  production: true,
  apiUrl: 'http://203.0.113.42:8000',
  wsUrl: 'ws://203.0.113.42:8000',
};
```

Заменить в трёх сервисах `http://localhost:8000` на `${environment.apiUrl}`, `ws://localhost:8000` на `${environment.wsUrl}`. Собрать: `ng build --configuration production`. Тогда CORS в API надо прописать `http://203.0.113.42:4200` (если фронт на 4200) или `http://203.0.113.42` (если на 80).

### 3. Reverse proxy (опционально, но удобно для демо)

nginx перед API + статикой фронта:

```nginx
server {
    listen 80;
    server_name 203.0.113.42;

    # Angular SPA
    root /var/www/mini-paas/frontend/dist/frontend/browser;
    index index.html;
    location / {
        try_files $uri $uri/ /index.html;
    }

    # API
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        client_max_body_size 10m;
    }

    # WebSocket
    location /ws {
        proxy_pass http://127.0.0.1:8000/ws;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 3600s;
    }
}
```

При таком варианте `CORS_ORIGINS=http://203.0.113.42` (или просто оставить пустым — запросы same-origin). Фронту прописать относительные URL.

### 4. Systemd-юниты (чтобы жило после ребута)

`/etc/systemd/system/mini-paas-api.service`:

```ini
[Unit]
Description=Mini-PaaS API
After=network.target postgresql.service docker.service

[Service]
Type=simple
User=deploy
WorkingDirectory=/opt/mini-paas
EnvironmentFile=/opt/mini-paas/.env
ExecStart=/opt/mini-paas/.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/mini-paas-worker.service` — аналогично, `ExecStart=/opt/mini-paas/.venv/bin/python -m worker.main`.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mini-paas-api mini-paas-worker
sudo journalctl -u mini-paas-api -f     # логи
```

### 5. Что показать на демо

1. `kind get clusters` — видны кластеры пользователей.
2. Регистрация нового пользователя → в логах worker'а `Cluster for ... created` (через ~30 с).
3. Login → дашборд → deploy → live-обновление (без перезагрузки).
4. `scale`/`update`/`delete` — то же.
5. Войти под `admin` → видим список пользователей, кнопку «Удалить пользователя» → удалить нового пользователя → в `kind get clusters` его кластер исчез, в логах worker'а — `Cancelled watcher for removed user ...`.
6. Попытка удалить админа через UI → кнопки «Удалить аккаунт» нет; через `curl` → 403.

## Известные ограничения

- Один экземпляр API и один экземпляр Worker. При нескольких репликах `pg_notify` слушает только одна — часть клиентов не получит событий; кэш `_deployments_cache` у реплик разный.
- Watcher не переподключается сам при обрыве; его перезапустит `watcher_supervisor` в течение 30 с. Окно потери событий покрывается `SNAPSHOT`-циклом (тоже 30 с).
- Нет email-верификации, нет token revocation, JWT живёт 24 ч.
- `register` check-then-insert без обработки `UniqueViolation` → при гонке один запрос получит 500.
- `worker/services/docker.py` — мёртвый код (не импортируется); при импорте упадёт без Docker daemon.