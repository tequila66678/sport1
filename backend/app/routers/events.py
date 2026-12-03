from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import SportEvent, ScoringStandard, Class, Admin
from ..schemas import (
    SportEventCreate, SportEventUpdate, SportEventOut,
    ScoringStandardUpdate
)
from ..auth import get_super_admin, get_current_admin, require_school, editable_class_ids

router = APIRouter(prefix="/api/events", tags=["events"])

def _school_filter(q, school_id):
    if school_id is not None:
        return q.filter(SportEvent.school_id == school_id)
    return q


_JUNK = {"none", "null", "undefined", "nan"}


def _clean_text(v) -> str:
    """脏数据兜底：把 None / "None" / "null" 等统一视为空串。"""
    s = (v or "").strip() if isinstance(v, str) else ""
    return "" if s.lower() in _JUNK else s

@router.get("", response_model=list[SportEventOut])
def list_events(db: Session = Depends(get_db), current: Admin = Depends(get_current_admin)):
    sid = require_school(current)
    return _school_filter(db.query(SportEvent), sid).order_by(SportEvent.sort_order).all()

@router.post("", response_model=SportEventOut)
def create_event(data: SportEventCreate, db: Session = Depends(get_db), current: Admin = Depends(get_super_admin)):
    sid = require_school(current)
    event = SportEvent(**data.model_dump(), school_id=sid)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event

@router.put("/{event_id}", response_model=SportEventOut)
def update_event(event_id: int, data: SportEventUpdate, db: Session = Depends(get_db), current: Admin = Depends(get_super_admin)):
    sid = require_school(current)
    event = _school_filter(db.query(SportEvent), sid).filter(SportEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="项目不存在")
    for key, val in data.model_dump(exclude_unset=True).items():
        setattr(event, key, val)
    db.commit()
    db.refresh(event)
    return event

@router.delete("/{event_id}")
def delete_event(event_id: int, db: Session = Depends(get_db), current: Admin = Depends(get_super_admin)):
    sid = require_school(current)
    event = _school_filter(db.query(SportEvent), sid).filter(SportEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404)
    db.delete(event)
    db.commit()
    return {"ok": True}

@router.put("/{event_id}/standards")
def update_standards(
    event_id: int,
    standards: list[ScoringStandardUpdate],
    db: Session = Depends(get_db),
    current: Admin = Depends(get_super_admin)
):
    sid = require_school(current)
    event = _school_filter(db.query(SportEvent), sid).filter(SportEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=404, detail="项目不存在")
    db.query(ScoringStandard).filter(ScoringStandard.event_id == event_id).delete()
    for s in standards:
        gender_val = s.gender if s.gender in ("M", "F", "both") else "both"
        std = ScoringStandard(event_id=event_id, gender=gender_val, score=s.score, standard_value=s.standard_value)
        db.add(std)
    db.commit()
    return {"ok": True, "count": len(standards)}

@router.get("/classes", response_model=list[dict])
def list_classes(db: Session = Depends(get_db), current: Admin = Depends(get_current_admin)):
    sid = require_school(current)
    q = db.query(Class)
    if sid is not None:
        q = q.filter(Class.school_id == sid)
    classes = q.order_by(Class.school_id, Class.grade, Class.name).all()
    allowed = editable_class_ids(db, current)
    # 超管「全部学校」视图：跨校列出全部班级，标签带学校名以免重名混淆
    multi_school = sid is None and len({c.school_id for c in classes}) > 1
    out = []
    for c in classes:
        # 历史脏数据里存在字符串 "None" 的年级，统一按空处理，避免出现「xx·None」
        base = f"{_clean_text(c.grade)}{_clean_text(c.name)}".strip() or f"班级#{c.id}"
        school_name = c.school.name if c.school else ""
        out.append({
            "id": c.id,
            "grade": c.grade,
            "name": c.name,
            "label": f"{school_name}·{base}" if multi_school and school_name else base,
            "school_id": c.school_id,
            "school_name": school_name,
            # can_edit=False 的班级对老师只读；超管/学校管理员恒为 True
            "can_edit": allowed is None or c.id in allowed,
        })
    return out
