from datetime import datetime, timedelta
from typing import Optional
from jose import jwt, JWTError
import bcrypt
from fastapi import Depends, HTTPException, status, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db
from .models import Admin, TeacherClass

bearer_scheme = HTTPBearer()
optional_bearer = HTTPBearer(auto_error=False)

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))

def create_jwt(admin_id: int, username: str, school_id: Optional[int] = None) -> str:
    payload = {
        "sub": str(admin_id),
        "username": username,
        "school_id": school_id,
        "typ": "access",
        "exp": datetime.utcnow() + timedelta(minutes=settings.jwt_expire_minutes)
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_jwt(admin_id: int, username: str, school_id: Optional[int] = None) -> str:
    """长期刷新令牌：只用于换新的 access token，不能直接调业务接口。"""
    payload = {
        "sub": str(admin_id),
        "username": username,
        "school_id": school_id,
        "typ": "refresh",
        "exp": datetime.utcnow() + timedelta(days=settings.refresh_expire_days)
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expect: str) -> dict:
    """校验签名与类型；过期或类型不符抛 ValueError。"""
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
    if payload.get("typ", "access") != expect:
        raise ValueError("token type mismatch")
    return payload


def get_current_admin(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
) -> Admin:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        # 刷新令牌不能当业务凭证用
        if payload.get("typ") == "refresh":
            raise ValueError("refresh token not allowed")
        admin_id = int(payload.get("sub"))
        school_id = payload.get("school_id")
    except (JWTError, ValueError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的登录凭证")

    admin = db.query(Admin).get(admin_id)
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="管理员不存在")
    admin.current_school_id = school_id
    return admin

def get_super_admin(current: Admin = Depends(get_current_admin)) -> Admin:
    if current.role != "super":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要超级管理员权限")
    return current

def get_school_admin(current: Admin = Depends(get_current_admin)) -> Admin:
    """Super admin or school admin — for settings page access."""
    if current.role not in ("super", "school_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要学校管理员权限")
    return current

def get_school_id(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> Optional[int]:
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        if payload.get("typ") == "refresh":
            raise JWTError("refresh token not allowed")
        return payload.get("school_id")
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的登录凭证")

def require_school(current: Admin = Depends(get_current_admin)) -> Optional[int]:
    """Get current admin's school_id for filtering.
    Super-admin with no school → None (see all schools).
    Regular admin with no school → error."""
    sid = getattr(current, "current_school_id", None)
    if sid is None and current.role != "super":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请先选择学校")
    return sid  # None for super-admin = see all schools

def get_current_admin_flexible(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer),
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db)
) -> Admin:
    """Auth for file downloads: tries Bearer header first, then ?token= query param."""
    for t in ([credentials.credentials] if credentials else []) + ([token] if token else []):
        try:
            payload = jwt.decode(t, settings.secret_key, algorithms=[settings.jwt_algorithm])
            if payload.get("typ") == "refresh":
                continue
            admin_id = int(payload.get("sub"))
            admin = db.query(Admin).get(admin_id)
            if admin:
                admin.current_school_id = payload.get("school_id")
                return admin
        except (JWTError, ValueError, TypeError):
            continue
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的登录凭证")

def verify_student_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


# ===== 班级级权限 =====
# 只有被分配任教班级的老师才可写该班数据；超管/学校管理员返回 None 表示不受限。
UNASSIGNED_HINT = "你还未被分配任教班级，请联系管理员在「系统设置 → 管理员」中分配"


def editable_class_ids(db: Session, current: Admin) -> Optional[set]:
    """返回当前管理员可写的班级 id 集合；None 表示全校可写（超管/学校管理员）。"""
    if current.role in ("super", "school_admin"):
        return None
    rows = db.query(TeacherClass.class_id).filter(TeacherClass.admin_id == current.id).all()
    return {r[0] for r in rows}


def ensure_can_edit_class(db: Session, current: Admin, class_id: Optional[int], what: str = "数据"):
    """写操作前的守卫：老师的写范围限定在自己任教班级内。"""
    ids = editable_class_ids(db, current)
    if ids is None:
        return
    if not ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=UNASSIGNED_HINT)
    if class_id is None or class_id not in ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"只能修改自己所任教班级的{what}，其他班级仅可查看",
        )
