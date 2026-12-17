# api/auth.py
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
from jose import jwt, JWTError
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(tenant_id: str, username: str, role: str) -> str:
    """JWT: sub=tenant_id (immutable), username=display, role='user'|'admin'."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"sub": tenant_id, "username": username, "role": role, "exp": expire}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


@dataclass
class UserInfo:
    tenant_id: str
    username: str
    role: str


async def get_current_user_info(token: str = Depends(oauth2_scheme)) -> UserInfo:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        tenant_id = payload.get("sub")
        username = payload.get("username")
        role = payload.get("role")
        if not tenant_id or not username or not role:
            raise credentials_exception
        return UserInfo(tenant_id=tenant_id, username=username, role=role)
    except JWTError:
        raise credentials_exception


async def get_current_tenant(info: UserInfo = Depends(get_current_user_info)) -> str:
    """tenant_id (original_username) — для всех обычных эндпоинтов."""
    return info.tenant_id


async def get_current_admin(info: UserInfo = Depends(get_current_user_info)) -> UserInfo:
    """Пускает только role='admin' (claim из JWT)."""
    if info.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Admin access required")
    return info