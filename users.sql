CREATE TABLE IF NOT EXISTS users (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username          TEXT UNIQUE NOT NULL CHECK (username ~ '^[a-z0-9]([-a-z0-9]*[a-z0-9])?$'),
    original_username TEXT UNIQUE NOT NULL CHECK (original_username ~ '^[a-z0-9]([-a-z0-9]*[a-z0-9])?$'),
    email             TEXT UNIQUE NOT NULL,
    hashed_password   TEXT NOT NULL,
    role              TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS users_single_admin
    ON users ((role))
    WHERE role = 'admin';
