from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Admin, School
from ..schemas import AdminLogin, AdminOut, TokenOut, SwitchSchoolRequest, RefreshIn
from ..auth import (verify_password, create_jwt, create_refresh_jwt,
                    decode_token, get_current_admin)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _pack(admin: Admin, school_name: str = None) -> TokenOut:
    """签发 access + refresh，并附管理员信息。"""
    sid = getattr(admin, "current_school_id", None)
    out = AdminOut.model_validate(admin)
    if school_name is not None:
        out.school_name = school_name
    elif admin.school:
        out.school_name = admin.school.name
    elif admin.role == "super":
        out.school_name = "平台管理"
    return TokenOut(
        access_token=create_jwt(admin.id, admin.username, sid),
        refresh_token=create_refresh_jwt(admin.id, admin.username, sid),
        admin=out,
    )


@router.post("/login", response_model=TokenOut)
def login(data: AdminLogin, db: Session = Depends(get_db)):
    admin = db.query(Admin).filter(Admin.username == data.username).first()
    if not admin or not verify_password(data.password, admin.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    admin.current_school_id = admin.school_id
    return _pack(admin)


@router.post("/refresh", response_model=TokenOut)
def refresh(data: RefreshIn, db: Session = Depends(get_db)):
    """用长期刷新令牌静默换新的 access token，避免频繁重新登录。"""
    try:
        payload = decode_token(data.refresh_token, "refresh")
        admin_id = int(payload.get("sub"))
        school_id = payload.get("school_id")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录已过期，请重新登录")

    admin = db.query(Admin).get(admin_id)
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在")

    # 学校归属以数据库为准，避免沿用令牌里的旧学校
    if admin.role == "super":
        if school_id is not None and not db.query(School).get(school_id):
            school_id = None
    else:
        school_id = admin.school_id
    admin.current_school_id = school_id

    school_name = None
    if school_id:
        school = db.query(School).get(school_id)
        school_name = school.name if school else None
    elif admin.role == "super":
        school_name = "全部学校"
    return _pack(admin, school_name)


@router.get("/me", response_model=AdminOut)
def me(current: Admin = Depends(get_current_admin)):
    out = AdminOut.model_validate(current)
    if current.school:
        out.school_name = current.school.name
    return out


@router.post("/switch-school", response_model=TokenOut)
def switch_school(
    data: SwitchSchoolRequest,
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    if current.role != "super":
        raise HTTPException(403, "仅超级管理员可切换学校")
    current.current_school_id = data.school_id
    out = AdminOut.model_validate(current)
    if data.school_id:
        school = db.query(School).get(data.school_id)
        if school:
            out.school_name = school.name
    else:
        out.school_name = "全部学校"
    return TokenOut(
        access_token=create_jwt(current.id, current.username, data.school_id),
        refresh_token=create_refresh_jwt(current.id, current.username, data.school_id),
        admin=out,
    )
