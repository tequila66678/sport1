from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import text
from ..database import get_db
from ..models import Score, Student, SportEvent, ScoringStandard, Class, Admin, SystemConfig, InputFormat, Gender
from ..schemas import ScoreBatchSave, ScoreWithChange, ClearAllRequest
from ..auth import (get_current_admin, get_current_admin_flexible, get_super_admin,
                    get_school_admin, require_school, verify_password,
                    editable_class_ids, ensure_can_edit_class, UNASSIGNED_HINT)
from ..scoring import calculate_score, normalize_time_ms, parse_value
from ..config import settings
import openpyxl
from io import BytesIO
from datetime import date, timedelta
from typing import Optional
from collections import defaultdict

router = APIRouter(prefix="/api/scores", tags=["scores"])

# 班级详情的「一个月内」判定天数。窗口与回退都用它，别在调用处裸写 30 ——
# 裸写过一次，_pick_best_in_window 就悄悄吃了默认的 365。
RECENT_WINDOW_DAYS = 30


def _get_admin_school(current: Admin) -> Optional[int]:
    return require_school(current)

def _maybe_filter(query, model, sid):
    """Apply school filter only if sid is not None (super-admin sees all)."""
    if sid is not None:
        return query.filter(model.school_id == sid)
    return query


def _get_class(db, sid, class_id):
    """按当前学校上下文取班级；超管「全部学校」视图（sid=None）时按 id 直取。"""
    q = db.query(Class).filter(Class.id == class_id)
    if sid is not None:
        q = q.filter(Class.school_id == sid)
    return q.first()

def _scores_by_student_event(scores):
    """按 (student_id, event_id) 预分组，组内按 test_date 升序。

    替代「对每个 (学生, 项目) 组合再把整张成绩表扫一遍」的写法：
    那种写法是 O(学生 × 项目 × 成绩)，全校 538×33×2583 ≈ 4586 万次比较，
    线上弱 CPU 下会卡到分钟级、接口直接超时；预分组后是 O(成绩)，2583 次就够。
    三个统计接口（班级/年级/全校）曾各写了一遍同样的三重循环。
    """
    grouped = defaultdict(list)
    for sc in scores:
        grouped[(sc.student_id, sc.event_id)].append(sc)
    for lst in grouped.values():
        lst.sort(key=lambda x: x.test_date)
    return grouped


def _pick_best_in_window(scores, days=365):
    """Keep best earned_score per (student_id, event_id) within the last `days` days.
    Returns dict {(student_id, event_id): Score}"""
    cutoff = date.today() - timedelta(days=days)
    best = {}
    for sc in scores:
        if sc.test_date < cutoff:
            continue
        key = (sc.student_id, sc.event_id)
        if key not in best or sc.earned_score > best[key].earned_score:
            best[key] = sc
    return best

def _pick_best_or_recent(scores, days=RECENT_WINDOW_DAYS):
    """同 _pick_best_in_window，但窗口内没有成绩的 (学生, 项目) 回退到「最近一次」。

    不回退的话，一个多月没测的学生会直接从统计里消失——人数、均分、总分预测全塌。
    「最近一次」显式比较 test_date，不依赖调用方传进来的排序。

    回退时跳过 0 分：库里不少 0 分是录入手滑（如跳绳 raw='1'），
    让它当「最近一次成绩」显示出来会平白拉低班级均分。但若该生该项目全是 0 分，
    仍旧显示 0——宁可显示一个真实的差成绩，也不能让他从统计里消失。
    窗口内的 0 分不跳过：那是本月真测出来的结果，不粉饰。
    Returns dict {(student_id, event_id): Score}"""
    best = _pick_best_in_window(scores, days=days)
    recent = {}        # 最近一次，不限分数（兜底用）
    recent_valid = {}  # 最近一次非 0 分
    for sc in scores:
        key = (sc.student_id, sc.event_id)
        cur = recent.get(key)
        if cur is None or sc.test_date > cur.test_date:
            recent[key] = sc
        if sc.earned_score:
            cur_v = recent_valid.get(key)
            if cur_v is None or sc.test_date > cur_v.test_date:
                recent_valid[key] = sc
    for key, sc in recent.items():
        best.setdefault(key, recent_valid.get(key, sc))
    return best


def _pick_all_time_best(scores):
    """PB（个人最好成绩）口径：取每生每项目的历史最高分，不设时间窗口。

    与 _pick_best_or_recent 的区别只有一条——不看成绩是否过期。
    近期口径问的是「现在什么水平」，PB 口径问的是「曾经达到过多好」，
    用于看绝对上限与进步空间。取 max 天然跳过手滑的 0 分。
    Returns dict {(student_id, event_id): Score}"""
    best = {}
    for sc in scores:
        key = (sc.student_id, sc.event_id)
        if key not in best or sc.earned_score > best[key].earned_score:
            best[key] = sc
    return best


def _pick_best_in_window_as_of(scores, as_of_date: date, days=30):
    """Same as _pick_best_in_window but uses a custom reference date (for trend calculation)."""
    cutoff = as_of_date - timedelta(days=days)
    best = {}
    for sc in scores:
        if sc.test_date < cutoff or sc.test_date > as_of_date:
            continue
        key = (sc.student_id, sc.event_id)
        if key not in best or sc.earned_score > best[key].earned_score:
            best[key] = sc
    return best


def _calc_top3_scores(student_event_scores: dict, mandatory_event_ids: set) -> list:
    """中考总分 = 长跑(800/1000米必考)最好成绩 + 其余项目最好2项之和（满分30）。

    student_event_scores: {student_id: {event_id: score}}
    mandatory_event_ids: 必考项目 event_id 集合
    """
    result = []
    for evt_scores in student_event_scores.values():
        mandatory = []
        other = []
        for eid, score in evt_scores.items():
            if eid in mandatory_event_ids:
                mandatory.append(score)
            else:
                other.append(score)
        best_mandatory = max(mandatory) if mandatory else 0
        best2 = sum(sorted(other, reverse=True)[:2])
        result.append(best_mandatory + best2)
    return result

def _score_distribution(totals: list, participants: int) -> dict:
    """将中考总分分档统计，返回满分率和各档位人数"""
    buckets = {"30(满分)": 0, "28-29": 0, "25-27": 0, "20-24": 0, "20以下": 0}
    for t in totals:
        if t >= 30:
            buckets["30(满分)"] += 1
        elif t >= 28:
            buckets["28-29"] += 1
        elif t >= 25:
            buckets["25-27"] += 1
        elif t >= 20:
            buckets["20-24"] += 1
        else:
            buckets["20以下"] += 1
    return {
        "full_score_rate": round(buckets["30(满分)"] / participants * 100, 1) if participants else 0,
        "buckets": [{"label": k, "count": v} for k, v in buckets.items()]
    }

def _score_distribution_scaled(totals: list, participants: int, scale: int) -> dict:
    """按当前口径分档：30 分制沿用原 5 档；其余（单项 10 分制）按 满分 / 9 / 8 / 及以下。"""
    if scale == 30:
        return _score_distribution(totals, participants)
    buckets = {f"{scale}(满分)": 0, f"{scale - 1}分": 0, f"{scale - 2}分": 0, f"{scale - 3}分及以下": 0}
    keys = list(buckets)
    for t in totals:
        if t >= scale:
            buckets[keys[0]] += 1
        elif t >= scale - 1:
            buckets[keys[1]] += 1
        elif t >= scale - 2:
            buckets[keys[2]] += 1
        else:
            buckets[keys[3]] += 1
    return {
        "full_score_rate": round(buckets[keys[0]] / participants * 100, 1) if participants else 0,
        "buckets": [{"label": k, "count": v} for k, v in buckets.items()]
    }


def _get_previous_score(db: Session, student_db_id: int, event_id: int, current_date: date) -> Optional[Score]:
    return (
        db.query(Score)
        .filter(
            Score.student_id == student_db_id,
            Score.event_id == event_id,
            Score.test_date < current_date
        )
        .order_by(Score.test_date.desc())
        .first()
    )

@router.post("/batch", response_model=list[ScoreWithChange])
def batch_save_scores(
    data: ScoreBatchSave,
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    sid = _get_admin_school(current)
    if sid is None and current.role != "super":
        raise HTTPException(status_code=400, detail="请先选择学校再进行成绩录入")
    allowed_classes = editable_class_ids(db, current)
    if allowed_classes is not None and not allowed_classes:
        raise HTTPException(status_code=403, detail=UNASSIGNED_HINT)
    results = []
    praise_threshold = 1
    warning_threshold = 2
    praise_cfg = _maybe_filter(db.query(SystemConfig), SystemConfig, sid).filter(
        SystemConfig.key == "praise_threshold"
    ).first()
    warning_cfg = _maybe_filter(db.query(SystemConfig), SystemConfig, sid).filter(
        SystemConfig.key == "warning_threshold"
    ).first()
    if praise_cfg:
        praise_threshold = int(praise_cfg.value)
    if warning_cfg:
        warning_threshold = int(warning_cfg.value)

    for entry in data.scores:
        student = db.query(Student).get(entry.student_id)
        if not student:
            raise HTTPException(status_code=404, detail="学生不存在")
        # 权限先判：越权时直接 403，不要被后面的项目校验掩盖成 400
        if allowed_classes is not None and student.class_id not in allowed_classes:
            raise HTTPException(
                status_code=403,
                detail="只能修改自己所任教班级的成绩，其他班级仅可查看",
            )
        # 超管在「全部学校」视图下没有 sid，就按学生所在学校取项目、落库
        item_sid = sid
        if item_sid is None:
            item_sid = student.class_.school_id if student.class_ else None
        if item_sid is None:
            raise HTTPException(status_code=400, detail="该学生未分配班级，无法录入成绩")
        event = _maybe_filter(
            db.query(SportEvent).filter(SportEvent.id == entry.event_id),
            SportEvent, item_sid
        ).first()
        if not event:
            raise HTTPException(status_code=400, detail="测试项目不存在，或不属于该学生所在学校")
        raw_value = entry.raw_value
        if event and event.input_format == InputFormat.time_ms:
            raw_value = normalize_time_ms(raw_value)
        standards = db.query(ScoringStandard).filter(ScoringStandard.event_id == entry.event_id).all()
        earned = calculate_score(raw_value, event, standards, student.gender.value if student else None)

        prev = _get_previous_score(db, entry.student_id, entry.event_id, entry.test_date)
        prev_score = None
        change = None
        is_praise = False
        is_warning = False
        if prev:
            prev_score = prev.earned_score
            change = earned - prev_score
            is_praise = change >= praise_threshold
            is_warning = (prev_score - earned) >= warning_threshold

        existing = (
            db.query(Score)
            .filter(
                Score.student_id == entry.student_id,
                Score.event_id == entry.event_id,
                Score.test_date == entry.test_date
            ).first()
        )
        if existing:
            existing.raw_value = raw_value
            existing.earned_score = earned
            existing.recorder_id = current.id
            score_obj = existing
        else:
            score_obj = Score(
                student_id=entry.student_id,
                event_id=entry.event_id,
                raw_value=raw_value,
                earned_score=earned,
                test_date=entry.test_date,
                recorder_id=current.id,
                school_id=item_sid
            )
            db.add(score_obj)

        db.flush()
        db.refresh(score_obj)

        result = ScoreWithChange(
            id=score_obj.id,
            student_id=score_obj.student_id,
            event_id=score_obj.event_id,
            raw_value=score_obj.raw_value,
            earned_score=score_obj.earned_score,
            test_date=score_obj.test_date,
            previous_score=prev_score,
            change=change,
            is_praise=is_praise,
            is_warning=is_warning,
        )
        results.append(result)

    db.commit()
    return results

@router.get("/batch-import-template")
def download_batch_import_template(
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Download an Excel template for batch score import with event columns."""
    sid = _get_admin_school(current)
    if sid is None:
        raise HTTPException(400, "请先选择学校再进行操作")

    events = db.query(SportEvent).filter(SportEvent.school_id == sid).order_by(SportEvent.sort_order).all()
    if not events:
        raise HTTPException(400, "当前学校没有体育项目，请先在项目设置中添加")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "成绩导入模板"

    headers = ["学号", "姓名"] + [e.name for e in events]
    ws.append(headers)

    # Example row
    example = ["202401", "张三"] + [""] * len(events)
    ws.append(example)

    # Format: auto-width for readability
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = openpyxl.styles.Font(bold=True)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=score_import_template.xlsx"}
    )


@router.post("/batch-import")
def batch_import_scores(
    class_id: int = Query(...),
    test_date: str = Query(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Import scores from Excel. Col A=student_id, Col B=name, Col C+=event names as headers."""
    sid = _get_admin_school(current)

    cls = _get_class(db, sid, class_id)
    if not cls:
        raise HTTPException(404, "班级不存在")
    ensure_can_edit_class(db, current, class_id, "成绩")

    test_dt = date.fromisoformat(test_date)

    try:
        wb = openpyxl.load_workbook(file.file, data_only=True)
        ws = wb.active
    except Exception:
        raise HTTPException(400, "无法读取Excel文件")

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        raise HTTPException(400, "Excel文件为空或无数据行")

    headers = [str(h).strip() if h else "" for h in rows[0]]
    if len(headers) < 2:
        raise HTTPException(400, "表头至少需要学号和姓名两列")

    # Match header columns to sport events (columns C+)
    events = db.query(SportEvent).filter(SportEvent.school_id == sid).all()
    col_event_map = {}  # col_idx -> SportEvent
    for col_idx, h in enumerate(headers):
        if col_idx < 2:
            continue  # skip 学号, 姓名
        for e in events:
            if h == e.name:
                col_event_map[col_idx] = e
                break

    if not col_event_map:
        raise HTTPException(400, "未找到匹配的体育项目，请检查表头是否包含项目名称")

    # Preload class students for matching
    students = db.query(Student).filter(Student.class_id == class_id).all()
    student_map = {s.student_id: s for s in students}

    imported = 0
    skipped = []
    for row_idx, row in enumerate(rows[1:], start=2):
        student_id = str(row[0]).strip() if row[0] else ""
        student = student_map.get(student_id)
        if not student:
            skipped.append(f"行{row_idx}: 学号{student_id}不在本班")
            continue

        for col_idx, event in col_event_map.items():
            raw_value = row[col_idx]
            if raw_value is None or str(raw_value).strip() == "":
                continue
            raw_value = str(raw_value).strip()

            # Normalize time formats
            if event.input_format == InputFormat.time_ms:
                raw_value = normalize_time_ms(raw_value)

            standards = db.query(ScoringStandard).filter(
                ScoringStandard.event_id == event.id
            ).all()
            earned = calculate_score(raw_value, event, standards, student.gender.value)

            # Upsert
            existing = db.query(Score).filter(
                Score.student_id == student.id,
                Score.event_id == event.id,
                Score.test_date == test_dt
            ).first()
            if existing:
                existing.raw_value = raw_value
                existing.earned_score = earned
                existing.recorder_id = current.id
            else:
                db.add(Score(
                    student_id=student.id,
                    event_id=event.id,
                    raw_value=raw_value,
                    earned_score=earned,
                    test_date=test_dt,
                    recorder_id=current.id,
                    school_id=cls.school_id
                ))
            imported += 1

    db.commit()
    return {"ok": True, "imported": imported, "skipped": skipped}

@router.delete("/{score_id}")
def delete_score(score_id: int, db: Session = Depends(get_db), current: Admin = Depends(get_current_admin)):
    sc = db.query(Score).get(score_id)
    if not sc:
        raise HTTPException(404, "成绩记录不存在")
    student = db.query(Student).get(sc.student_id)
    ensure_can_edit_class(db, current, student.class_id if student else None, "成绩")
    db.delete(sc)
    db.commit()
    return {"ok": True}

@router.get("/class-stats")
def class_stats(
    class_id: int = Query(...),
    event_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    sid = _get_admin_school(current)
    cls = _maybe_filter(db.query(Class), Class, sid).filter(Class.id == class_id).first()
    if not cls:
        raise HTTPException(404, "班级不存在")

    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    students = db.query(Student).filter(Student.class_id == class_id).all()
    scores_q = _maybe_filter(db.query(Score), Score, sid).filter(
        Score.student_id.in_([s.id for s in students])
    )
    if event_id_list:
        scores_q = scores_q.filter(Score.event_id.in_(event_id_list))

    all_scores = scores_q.order_by(Score.test_date.desc()).all()
    # 一个月内的最好成绩，超期则回退最近一次 —— 与下方成绩表同一规则，
    # 否则表格里的分数会和这里的平均分/中考总分预测对不上。
    best = _pick_best_or_recent(all_scores)

    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()
    # 必考项：长跑 800/1000 米（从全校全部项目中识别，不受 event_ids 筛选影响）
    mandatory_event_ids = {e.id for e in events if '800' in e.name or '1000' in e.name}
    if event_id_list:
        events = [e for e in events if e.id in event_id_list]

    event_scores = defaultdict(list)
    student_totals = defaultdict(list)
    student_event_scores = defaultdict(dict)  # {student_id: {event_id: score}}
    for (_sid, eid), sc in best.items():
        event_scores[eid].append(sc.earned_score)
        student_totals[_sid].append(sc.earned_score)
        student_event_scores[_sid][eid] = sc.earned_score

    event_avgs = []
    for e in events:
        scores_list = event_scores.get(e.id, [])
        avg = sum(scores_list) / len(scores_list) if scores_list else 0
        event_avgs.append({"event_id": e.id, "event_name": e.name, "avg_score": round(avg, 1), "count": len(scores_list)})

    all_scores_list = [sum(v) for v in student_totals.values() if v]
    max_per_student = len(events)
    n_participants = len(student_totals)
    overall_avg = sum(all_scores_list) / len(all_scores_list) if all_scores_list else 0
    excellent_count = sum(1 for t in all_scores_list if max_per_student > 0 and t / max_per_student >= 9)
    pass_count = sum(1 for t in all_scores_list if max_per_student > 0 and t / max_per_student >= 6)

    # 中考总分 = 长跑(必考)最好成绩 + 其余项目最好2项之和
    # 口径：不筛项目 = 3 项 30 分制；选了单项/长跑 = 1 项 10 分制
    if event_id_list:
        counted_items = 1 if any(e.id in mandatory_event_ids for e in events) else 0
        counted_items += min(2, len([e for e in events if e.id not in mandatory_event_ids]))
        counted_items = counted_items or 1
    else:
        counted_items = 3
    scale = 10 * counted_items
    total_scores_3best = _calc_top3_scores(student_event_scores, mandatory_event_ids)
    dist = _score_distribution_scaled(total_scores_3best, n_participants, scale)
    predicted_avg_score = round(sum(total_scores_3best) / len(total_scores_3best), 1) if total_scores_3best else 0

    # Risk events for this class
    risk_events = sorted(event_avgs, key=lambda x: x["avg_score"])[:5]

    warning_students = []
    score_hist = _scores_by_student_event(all_scores)
    for s in students:
        for e in events:
            student_scores = score_hist.get((s.id, e.id))
            if student_scores and len(student_scores) >= 2:
                prev_score = student_scores[-2].earned_score
                curr_score = student_scores[-1].earned_score
                if prev_score - curr_score >= 2:
                    warning_students.append({
                        "student_id": s.id,
                        "student_name": s.name,
                        "student_no": s.student_id,
                        "student_gender": s.gender.value,
                        "class_name": f"{cls.grade}{cls.name}",
                        "event_name": e.name,
                        "prev_score": prev_score,
                        "curr_score": curr_score
                    })

    return {
        "class_id": class_id,
        "class_name": f"{cls.grade}{cls.name}",
        "total_students": len(students),
        "participants": n_participants,
        "avg_score": round(overall_avg, 1),
        "predicted_avg_score": predicted_avg_score,
        "excellent_rate": round(excellent_count / n_participants * 100, 1) if n_participants else 0,
        "pass_rate": round(pass_count / n_participants * 100, 1) if n_participants else 0,
        "scale": scale,
        "full_score_rate": dist["full_score_rate"],
        "score_distribution": dist["buckets"],
        "event_avgs": event_avgs,
        "risk_events": risk_events,
        "warning_students": warning_students
    }

@router.get("/class-score-table")
def class_score_table(
    class_id: int = Query(...),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Per-student per-event score matrix for a class.
    Each cell = best score in last 30 days, falling back to most recent if none in 30 days.
    """
    sid = _get_admin_school(current)
    cls = _maybe_filter(db.query(Class), Class, sid).filter(Class.id == class_id).first()
    if not cls:
        raise HTTPException(404, "班级不存在")

    students = db.query(Student).filter(Student.class_id == class_id).order_by(Student.student_id).all()
    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()

    # Load all scores for these students
    student_ids = [s.id for s in students]
    all_scores = db.query(Score).filter(Score.student_id.in_(student_ids)).order_by(Score.test_date.desc()).all()

    # 一个月内最好，超期回退最近一次
    best = _pick_best_or_recent(all_scores)
    # 哪些格子的成绩是窗口内取到的。前端据此把「超期回退」的日期标出来，
    # 让老师看得出这一格是本月测的还是几个月前测的。
    # 阈值只在这里算一次，不让前端拿 test_date 自己再推一遍「一个月」。
    in_window = _pick_best_in_window(all_scores, days=RECENT_WINDOW_DAYS)
    # 窗口优先，所以键在 in_window 里 ⟺ 显示的就是窗口内那条
    window_keys = set(in_window)

    # Build matrix
    event_list = [{"id": e.id, "name": e.name} for e in events]
    rows = []
    for s in students:
        row = {
            "id": s.id,
            "student_id": s.student_id,
            "student_name": s.name,
            "gender": s.gender.value,
            "scores": {}
        }
        for e in events:
            sc = best.get((s.id, e.id))
            if sc:
                row["scores"][str(e.id)] = {
                    "earned_score": sc.earned_score,
                    "raw_value": sc.raw_value,
                    "test_date": sc.test_date.isoformat(),
                    "in_window": (s.id, e.id) in window_keys,
                }
        rows.append(row)

    return {"events": event_list, "students": rows}


@router.get("/student-stats/{student_id}")
def student_stats(
    student_id: int,
    event_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    sid = _get_admin_school(current)
    sq = db.query(Student).join(Class).filter(Student.id == student_id)
    if sid is not None:
        sq = sq.filter(Class.school_id == sid)
    s = sq.first()
    if not s:
        raise HTTPException(404, "学生不存在")

    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    scores_q = db.query(Score).filter(Score.student_id == student_id)
    if event_id_list:
        scores_q = scores_q.filter(Score.event_id.in_(event_id_list))

    all_scores = scores_q.order_by(Score.test_date.desc()).all()

    scores_by_event = defaultdict(list)
    for sc in all_scores:
        event = db.query(SportEvent).get(sc.event_id)
        try:
            nv = parse_value(sc.raw_value, event.input_format)
        except (ValueError, AttributeError):
            nv = None
        scores_by_event[event.name].append({
            "id": sc.id,
            "raw_value": sc.raw_value,
            "earned_score": sc.earned_score,
            "test_date": sc.test_date.isoformat(),
            "numeric_value": nv,
            "unit": event.unit,
            "higher_better": event.higher_better
        })

    latest_per_event = {}
    for sc in all_scores:
        if sc.event_id not in latest_per_event:
            latest_per_event[sc.event_id] = sc

    recs = sorted(latest_per_event.items(), key=lambda x: x[1].earned_score, reverse=True)[:4]
    recommended = []
    medals = ["🥇", "🥈", "🥉", "④"]
    for i, (eid, sc) in enumerate(recs):
        event = db.query(SportEvent).get(eid)
        recommended.append({
            "rank": i + 1,
            "medal": medals[i],
            "event_name": event.name,
            "score": sc.earned_score
        })

    # 该生是否在当前管理员的可写范围内：前端据此决定是否显示「删除成绩」
    allowed = editable_class_ids(db, current)
    can_edit = allowed is None or (s.class_id is not None and s.class_id in allowed)

    return {
        "student": {
            "id": s.id,
            "student_id": s.student_id,
            "name": s.name,
            "gender": s.gender.value,
            "class_name": s.class_.name if s.class_ else "",
            "class_grade": s.class_.grade if s.class_ else "",
            "class_id": s.class_id,
            "can_edit": can_edit,
        },
        "scores_by_event": dict(scores_by_event),
        "recommended_events": recommended
    }

@router.get("/export/class")
def export_class_scores(
    class_id: int = Query(...),
    event_ids: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    sid = _get_admin_school(current)
    cls = _get_class(db, sid, class_id)
    if not cls:
        raise HTTPException(404, "班级不存在")
    students = db.query(Student).filter(Student.class_id == class_id).order_by(Student.student_id).all()
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    events_q = db.query(SportEvent).filter(SportEvent.school_id == sid)
    if event_id_list:
        events_q = events_q.filter(SportEvent.id.in_(event_id_list))
    events = events_q.order_by(SportEvent.sort_order).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{cls.grade}{cls.name}成绩"
    headers = ["学号", "姓名", "性别"] + [e.name for e in events] + ["总分"]
    ws.append(headers)

    for s in students:
        row = [s.student_id, s.name, "男" if s.gender.value == "M" else "女"]
        total = 0
        for e in events:
            latest = (
                db.query(Score)
                .filter(Score.student_id == s.id, Score.event_id == e.id)
                .order_by(Score.test_date.desc())
                .first()
            )
            if latest:
                row.append(latest.earned_score)
                total += latest.earned_score
            else:
                row.append("-")
        row.append(total)
        ws.append(row)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=class_{class_id}_scores.xlsx"}
    )

@router.get("/export/student/{student_id}")
def export_student_scores(
    student_id: int,
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    s = db.query(Student).get(student_id)
    if not s:
        raise HTTPException(404)

    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "成绩汇总"
    ws1.append(["项目", "成绩", "得分", "测试日期"])
    events = db.query(SportEvent).order_by(SportEvent.sort_order).all()
    total = 0
    for e in events:
        latest = (
            db.query(Score)
            .filter(Score.student_id == student_id, Score.event_id == e.id)
            .order_by(Score.test_date.desc())
            .first()
        )
        if latest:
            ws1.append([e.name, latest.raw_value, latest.earned_score, latest.test_date.isoformat()])
            total += latest.earned_score
        else:
            ws1.append([e.name, "-", "-", "-"])
    ws1.append(["总分", "", total, ""])

    ws2 = wb.create_sheet("历史记录")
    ws2.append(["项目", "成绩", "得分", "测试日期"])
    scores = db.query(Score).filter(Score.student_id == student_id).order_by(Score.test_date.desc()).all()
    for sc in scores:
        event = db.query(SportEvent).get(sc.event_id)
        ws2.append([event.name, sc.raw_value, sc.earned_score, sc.test_date.isoformat()])

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=student_{student_id}_scores.xlsx"}
    )

@router.get("/class-comparison")
def class_comparison(
    event_ids: Optional[str] = Query(None),
    basis: Optional[str] = Query("recent"),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """各班总分对比：按年级分组的班级对照表。

    两种取分口径，由 basis 决定：
      recent（默认）= 近期状态：近一个月最好，超期回退最近一次（跳过手滑 0 分）
      pb            = 个人最好成绩：每生每项目取历史最高，不看时间
    两种口径下中考总分都 = 长跑(800/1000 必考) + 其余最好 2 项，满分 30。
    班级编码：初一=29xx、初二=28xx、初三=27xx（如初一3班 → 2903）。
    年级展示顺序：初三 → 初二 → 初一。
    """
    import re

    sid = _get_admin_school(current)
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()
    # 必考项：长跑 800/1000 米（从全校全部项目中识别，不受项目筛选影响）
    mandatory_event_ids = {e.id for e in events if '800' in e.name or '1000' in e.name}
    if event_id_list:
        events = [e for e in events if e.id in event_id_list]

    all_students = _maybe_filter(db.query(Student).join(Class), Class, sid).all()
    classes = _maybe_filter(db.query(Class), Class, sid).all()
    all_scores = _maybe_filter(db.query(Score), Score, sid).all()
    use_pb = (basis or "recent").lower() == "pb"
    best = _pick_all_time_best(all_scores) if use_pb else _pick_best_or_recent(all_scores)

    selected_event_ids = {e.id for e in events}
    student_event_scores = defaultdict(dict)
    for (st_id, eid), sc in best.items():
        if eid in selected_event_ids:
            student_event_scores[st_id][eid] = sc.earned_score

    students_by_class = defaultdict(list)
    for s in all_students:
        students_by_class[s.class_id].append(s)

    # 班级编码：优先取 grade 里的 20xx 届；否则按中文年级映射
    grade_code = {"初一": 29, "初二": 28, "初三": 27}
    def _class_code(grade, name):
        m = re.search(r'20(\d{2})', grade or '')
        prefix = int(m.group(1)) if m else grade_code.get((grade or '').strip(), 0)
        n = re.search(r'\d+', name or '')
        return prefix * 100 + int(n.group()) if n and prefix else 0

    # 档位随口径变化：
    #   中考满分（不筛项目）= 长跑 + 其余最好2项，单生满分 30 → 满分 / 29-28 / 27-25 / ≤25
    #   选了单项或长跑 = 只计该项目，单生满分 10 → 满分 / 8-9 / 6-7 / ≤5
    if event_id_list:
        mand_selected = [e for e in events if e.id in mandatory_event_ids]
        other_selected = [e for e in events if e.id not in mandatory_event_ids]
        counted_items = (1 if mand_selected else 0) + min(2, len(other_selected))
        counted_items = counted_items or 1
    else:
        counted_items = 3
    scale = 10 * counted_items

    if scale == 30:
        band_labels = ["满分", "29-28分", "27-25分", "≤25分"]

        def _band_of(t):
            if t >= 30:
                return 0
            if t >= 28:
                return 1
            if t >= 25:
                return 2
            return 3
    elif scale == 10:
        # 单项口径按「一分一档」：满分 / 9 分 / 8 分 / ≤7 分
        band_labels = ["满分", "9分", "8分", "≤7分"]

        def _band_of(t):
            if t >= 10:
                return 0
            if t >= 9:
                return 1
            if t >= 8:
                return 2
            return 3
    else:
        band_labels = ["满分", f"{scale - 2}-{scale - 1}分", f"{scale - 4}-{scale - 3}分", f"≤{scale - 5}分"]

        def _band_of(t):
            if t >= scale:
                return 0
            if t >= scale - 2:
                return 1
            if t >= scale - 4:
                return 2
            return 3

    rows = []
    for cls in classes:
        students = students_by_class.get(cls.id, [])
        cls_ids = {s.id for s in students}
        totals = _calc_top3_scores(
            {k: v for k, v in student_event_scores.items() if k in cls_ids},
            mandatory_event_ids
        )
        ok = len(totals)
        male = sum(1 for s in students if getattr(s.gender, 'value', s.gender) == 'M')
        counts = [0, 0, 0, 0]
        for t in totals:
            counts[_band_of(t)] += 1
        full = counts[0]
        rows.append({
            "class_id": cls.id,
            "grade": cls.grade,
            "label": f"{cls.grade}{cls.name}",
            "code": _class_code(cls.grade, cls.name),
            "n": len(students),
            "m": male,
            "f": len(students) - male,
            "ok": ok,
            "abs": len(students) - ok,
            "avg": round(sum(totals) / ok, 2) if ok else 0,
            "full": full,
            "d29": counts[1],
            "d27": counts[2],
            "dle": counts[3],
            "rate": round(full / ok * 100) if ok else 0,
        })

    groups_by_grade = defaultdict(list)
    for r in rows:
        groups_by_grade[r["grade"]].append(r)

    groups = []
    for grade_name, grows in groups_by_grade.items():
        grows.sort(key=lambda r: (-r["avg"], r["code"]))
        for i, r in enumerate(grows):
            # 无成绩的班级不参与排名
            r["gr"] = i + 1 if r["ok"] else None
        scored = [r for r in grows if r["ok"]]
        groups.append({
            "grade": grade_name,
            "count": len(grows),
            "avg": round(sum(r["avg"] for r in scored) / len(scored), 2) if scored else 0,
            "classes": grows,
        })

    # 年级顺序：届别小的在前（初三 27xx → 初二 28xx → 初一 29xx）
    def _grade_order(g):
        nums = [c["code"] // 100 for c in g["classes"] if c["code"]]
        return min(nums) if nums else 99
    groups.sort(key=_grade_order)

    for i, g in enumerate(groups):
        g["rank"] = i + 1
        g["total"] = len(groups)

    # 年级总览：把每个年级的所有班聚合，供「年级对比」tab 做初一~初三横向比较
    grade_summary = []
    for g in groups:
        cs = g["classes"]
        n = sum(c["n"] for c in cs)
        ok = sum(c["ok"] for c in cs)
        full = sum(c["full"] for c in cs)
        grade_summary.append({
            "grade": g["grade"],
            "classes_count": len(cs),
            "n": n,
            "m": sum(c["m"] for c in cs),
            "f": sum(c["f"] for c in cs),
            "ok": ok,
            "abs": sum(c["abs"] for c in cs),
            "avg": g["avg"],
            "full": full,
            "d29": sum(c["d29"] for c in cs),
            "d27": sum(c["d27"] for c in cs),
            "dle": sum(c["dle"] for c in cs),
            "rate": round(full / ok * 100) if ok else 0,
            "rank": g["rank"],
        })

    return {
        "groups": groups,
        "grade_summary": grade_summary,
        "mode": {
            "scale": scale,
            "bands": band_labels,
            "items": counted_items,
            "unit": "中考总分" if scale == 30 else "单项分",
            "basis": "pb" if use_pb else "recent",
            "basis_label": "PB 个人最好" if use_pb else "近期状态",
        },
    }


@router.get("/school-stats")
def school_stats(
    event_ids: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """School-wide statistics. Optional grade filter (e.g. '2027届')."""
    sid = _get_admin_school(current)
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()
    # 必考项：长跑 800/1000 米（从全校全部项目中识别）
    mandatory_event_ids = {e.id for e in events if '800' in e.name or '1000' in e.name}
    if event_id_list:
        events = [e for e in events if e.id in event_id_list]

    # Base queries with optional grade filter
    student_q = _maybe_filter(db.query(Student).join(Class), Class, sid)
    class_q = _maybe_filter(db.query(Class), Class, sid)
    if grade:
        student_q = student_q.filter(Class.grade == grade)
        class_q = class_q.filter(Class.grade == grade)

    all_students = student_q.all()
    classes = class_q.order_by(Class.grade, Class.name).all()
    # Scores: filter by school, and by grade-filtered students if grade is set
    score_q = _maybe_filter(db.query(Score), Score, sid)
    if grade:
        grade_student_ids = [s.id for s in all_students]
        score_q = score_q.filter(Score.student_id.in_(grade_student_ids))
    all_scores = score_q.order_by(Score.test_date.desc()).all()

    # Training count this month
    today = date.today()
    month_start = date(today.year, today.month, 1)
    training_count_this_month = sum(1 for sc in all_scores if sc.test_date and sc.test_date >= month_start)

    # Best score per student per event within last 30 days
    best = _pick_best_in_window(all_scores)

    event_scores = defaultdict(list)
    student_totals = defaultdict(list)
    student_event_scores = defaultdict(dict)
    for (_sid, eid), sc in best.items():
        if eid in [e.id for e in events]:
            event_scores[eid].append(sc.earned_score)
            student_totals[_sid].append(sc.earned_score)
            student_event_scores[_sid][eid] = sc.earned_score

    event_avgs = []
    for e in events:
        scores_list = event_scores.get(e.id, [])
        avg = sum(scores_list) / len(scores_list) if scores_list else 0
        event_avgs.append({"event_id": e.id, "event_name": e.name, "avg_score": round(avg, 1), "count": len(scores_list)})

    all_scores_list = [sum(v) for v in student_totals.values() if v]
    n_participants = len(student_totals)
    max_per_student = len(events)
    overall_avg = sum(all_scores_list) / len(all_scores_list) if all_scores_list else 0
    excellent_count = sum(1 for t in all_scores_list if max_per_student > 0 and t / max_per_student >= 9)
    pass_count = sum(1 for t in all_scores_list if max_per_student > 0 and t / max_per_student >= 6)

    # 中考总分 = 长跑(必考)最好成绩 + 其余项目最好2项之和
    total_scores_3best = _calc_top3_scores(student_event_scores, mandatory_event_ids)
    dist = _score_distribution(total_scores_3best, n_participants)
    predicted_avg_score = round(sum(total_scores_3best) / len(total_scores_3best), 1) if total_scores_3best else 0

    # Risk events: lowest avg_score first
    risk_events = sorted(event_avgs, key=lambda x: x["avg_score"])[:5]

    # Build student-id -> class lookup for warning
    student_class_map = {}
    for s in all_students:
        student_class_map[s.id] = f"{s.class_.grade}{s.class_.name}" if s.class_ else ""

    class_summaries = []
    for cls in classes:
        cls_students = [s for s in all_students if s.class_id == cls.id]
        cls_total = 0
        cls_count = 0
        for s in cls_students:
            if s.id in student_totals:
                cls_total += sum(student_totals[s.id])
                cls_count += 1
        cls_avg = cls_total / (cls_count * max_per_student) * 10 if cls_count > 0 and max_per_student > 0 else 0
        class_summaries.append({
            "class_id": cls.id, "class_name": f"{cls.grade}{cls.name}",
            "students": len(cls_students), "participants": cls_count,
            "avg_score": round(cls_avg, 1)
        })

    # Risk classes: class-level 中考总分 averages, lowest first
    risk_classes = []
    for cls in classes:
        cls_student_ids = {s.id for s in all_students if s.class_id == cls.id}
        cls_event_scores = {sid: evt for sid, evt in student_event_scores.items() if sid in cls_student_ids}
        cls_total_scores = _calc_top3_scores(cls_event_scores, mandatory_event_ids)
        if cls_total_scores:
            risk_classes.append({
                "class_id": cls.id, "class_name": f"{cls.grade}{cls.name}",
                "predicted_avg_score": round(sum(cls_total_scores) / len(cls_total_scores), 1),
                "participants": len(cls_total_scores)
            })
    risk_classes.sort(key=lambda x: x["predicted_avg_score"])

    warning_students = []
    score_hist = _scores_by_student_event(all_scores)
    for s in all_students:
        for e in events:
            student_scores = score_hist.get((s.id, e.id))
            if student_scores and len(student_scores) >= 2:
                prev = student_scores[-2].earned_score
                curr = student_scores[-1].earned_score
                if prev - curr >= 2:
                    warning_students.append({
                        "student_no": s.student_id, "student_name": s.name,
                        "student_gender": s.gender.value,
                        "class_name": student_class_map.get(s.id, ""),
                        "event_name": e.name, "prev_score": prev, "curr_score": curr
                    })

    return {
        "total_students": len(all_students),
        "total_classes": len(class_summaries),
        "participants": n_participants,
        "avg_score": round(overall_avg, 1),
        "predicted_avg_score": predicted_avg_score,
        "excellent_rate": round(excellent_count / n_participants * 100, 1) if n_participants else 0,
        "pass_rate": round(pass_count / n_participants * 100, 1) if n_participants else 0,
        "full_score_rate": dist["full_score_rate"],
        "score_distribution": dist["buckets"],
        "event_avgs": event_avgs,
        "class_summaries": class_summaries,
        "training_count_this_month": training_count_this_month,
        "risk_events": risk_events,
        "risk_classes": risk_classes[:5],
        "warning_students": warning_students
    }


@router.get("/grade-stats")
def grade_stats(
    event_ids: Optional[str] = Query(None),
    grade: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Grade-level statistics: group classes by grade and aggregate."""
    sid = _get_admin_school(current)
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()
    # 必考项：长跑 800/1000 米（从全校全部项目中识别）
    mandatory_event_ids = {e.id for e in events if '800' in e.name or '1000' in e.name}
    if event_id_list:
        events = [e for e in events if e.id in event_id_list]

    all_classes = _maybe_filter(db.query(Class), Class, sid).order_by(Class.grade, Class.name).all()
    all_scores = _maybe_filter(db.query(Score), Score, sid).order_by(Score.test_date.desc()).all()

    # Best score per student per event within last 30 days
    best = _pick_best_in_window(all_scores)

    # Group classes by grade
    grade_classes = defaultdict(list)
    for cls in all_classes:
        grade_classes[cls.grade].append(cls)

    if grade:
        grade_classes = {grade: grade_classes[grade]} if grade in grade_classes else {}

    result = []
    for grade_name, classes_in_grade in sorted(grade_classes.items()):
        class_ids = [c.id for c in classes_in_grade]
        grade_students = db.query(Student).filter(Student.class_id.in_(class_ids)).all()
        grade_student_ids = [s.id for s in grade_students]

        event_scores = defaultdict(list)
        student_totals = defaultdict(list)
        student_event_scores = defaultdict(dict)
        for (st_id, eid), sc in best.items():
            if st_id in grade_student_ids and eid in [e.id for e in events]:
                event_scores[eid].append(sc.earned_score)
                student_totals[st_id].append(sc.earned_score)
                student_event_scores[st_id][eid] = sc.earned_score

        event_avgs = []
        for e in events:
            scores_list = event_scores.get(e.id, [])
            avg = sum(scores_list) / len(scores_list) if scores_list else 0
            event_avgs.append({"event_id": e.id, "event_name": e.name, "avg_score": round(avg, 1), "count": len(scores_list)})

        all_scores_for_grade = [sum(v) for v in student_totals.values() if v]
        n_participants = len(student_totals)
        max_per_student = len(events)
        overall_avg = sum(all_scores_for_grade) / len(all_scores_for_grade) if all_scores_for_grade else 0
        excellent_count = sum(1 for t in all_scores_for_grade if max_per_student > 0 and t / max_per_student >= 9)
        pass_count = sum(1 for t in all_scores_for_grade if max_per_student > 0 and t / max_per_student >= 6)

        # 中考总分 = 长跑(必考)最好成绩 + 其余项目最好2项之和
        total_scores_3best = _calc_top3_scores(student_event_scores, mandatory_event_ids)
        dist = _score_distribution(total_scores_3best, n_participants)
        predicted_avg_score = round(sum(total_scores_3best) / len(total_scores_3best), 1) if total_scores_3best else 0

        # Risk events for this grade
        risk_events = sorted(event_avgs, key=lambda x: x["avg_score"])[:5]

        class_summaries = []
        for cls in classes_in_grade:
            cls_students = [s for s in grade_students if s.class_id == cls.id]
            cls_total = 0
            cls_count = 0
            for s in cls_students:
                if s.id in student_totals:
                    cls_total += sum(student_totals[s.id])
                    cls_count += 1
            cls_avg = cls_total / (cls_count * max_per_student) * 10 if cls_count > 0 and max_per_student > 0 else 0
            class_summaries.append({
                "class_id": cls.id, "class_name": f"{cls.grade}{cls.name}",
                "students": len(cls_students), "participants": cls_count,
                "avg_score": round(cls_avg, 1)
            })

        # Risk classes for this grade: class-level 中考总分 averages, lowest first
        risk_classes = []
        for cls in classes_in_grade:
            cls_student_ids = {s.id for s in grade_students if s.class_id == cls.id}
            cls_event_scores = {sid: evt for sid, evt in student_event_scores.items() if sid in cls_student_ids}
            cls_total_scores = _calc_top3_scores(cls_event_scores, mandatory_event_ids)
            if cls_total_scores:
                risk_classes.append({
                    "class_id": cls.id, "class_name": f"{cls.grade}{cls.name}",
                    "predicted_avg_score": round(sum(cls_total_scores) / len(cls_total_scores), 1),
                    "participants": len(cls_total_scores)
                })
        risk_classes.sort(key=lambda x: x["predicted_avg_score"])

        warning_students = []
        score_hist = _scores_by_student_event(all_scores)
        for s in grade_students:
            for e in events:
                student_scores = score_hist.get((s.id, e.id))
                if student_scores and len(student_scores) >= 2:
                    prev = student_scores[-2].earned_score
                    curr = student_scores[-1].earned_score
                    if prev - curr >= 2:
                        cls_name = ""
                        for c in classes_in_grade:
                            if c.id == s.class_id:
                                cls_name = f"{c.grade}{c.name}"
                                break
                        warning_students.append({
                            "student_no": s.student_id, "student_name": s.name,
                            "student_gender": s.gender.value,
                            "class_name": cls_name,
                            "event_name": e.name, "prev_score": prev, "curr_score": curr
                        })

        result.append({
            "grade": grade_name,
            "total_students": len(grade_students),
            "total_classes": len(classes_in_grade),
            "participants": n_participants,
            "avg_score": round(overall_avg, 1),
            "predicted_avg_score": predicted_avg_score,
            "excellent_rate": round(excellent_count / n_participants * 100, 1) if n_participants else 0,
            "pass_rate": round(pass_count / n_participants * 100, 1) if n_participants else 0,
            "full_score_rate": dist["full_score_rate"],
            "score_distribution": dist["buckets"],
            "event_avgs": event_avgs,
            "class_summaries": class_summaries,
            "risk_events": risk_events,
            "risk_classes": risk_classes[:5],
            "warning_students": warning_students
        })

    return result


@router.get("/trends")
def score_trends(
    grade: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Monthly trend data for the last 6 months: predicted_avg_score + full_score_rate."""
    sid = _get_admin_school(current)
    today = date.today()

    events = _maybe_filter(db.query(SportEvent), SportEvent, sid).order_by(SportEvent.sort_order).all()
    mandatory_event_ids = {e.id for e in events if '800' in e.name or '1000' in e.name}
    event_ids = [e.id for e in events]

    score_q = _maybe_filter(db.query(Score), Score, sid)
    if grade:
        grade_student_ids = [s.id for s in _maybe_filter(db.query(Student).join(Class), Class, sid).filter(Class.grade == grade).all()]
        score_q = score_q.filter(Score.student_id.in_(grade_student_ids))
    all_scores = score_q.order_by(Score.test_date.desc()).all()

    # Build month list (last 6 months)
    months = []
    for i in range(5, -1, -1):
        y, m = today.year, today.month - i
        while m <= 0:
            m += 12
            y -= 1
        # End of month (or today for current month)
        if m == 12:
            month_end = date(y, 12, 31)
        else:
            month_end = date(y, m + 1, 1) - timedelta(days=1)
        if i == 0:  # current month: use today
            month_end = today
        months.append(month_end)

    trends = []
    for month_end in months:
        # Best scores as of month_end (within 30 days)
        best = _pick_best_in_window_as_of(all_scores, month_end)

        student_event_scores = defaultdict(dict)
        for (st_id, eid), sc in best.items():
            if eid in event_ids:
                student_event_scores[st_id][eid] = sc.earned_score

        total_scores_3best = _calc_top3_scores(student_event_scores, mandatory_event_ids)
        n = len(total_scores_3best)

        avg_score = round(sum(total_scores_3best) / n, 1) if n else 0
        full_score_count = sum(1 for t in total_scores_3best if t >= 30)
        full_score_rate = round(full_score_count / n * 100, 1) if n else 0

        trends.append({
            "month": month_end.strftime("%Y-%m"),
            "predicted_avg_score": avg_score,
            "full_score_rate": full_score_rate
        })

    return trends


@router.post("/export/preview")
def export_preview(
    scope: str = Query(...),        # "school" | "class" | "student"
    class_id: Optional[int] = Query(None),
    student_id: Optional[int] = Query(None),
    event_ids: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    mode: str = Query("all"),       # "all" | "best" | "latest"
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Preview export data before downloading."""
    sid = _get_admin_school(current)
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None

    # Build query - always scoped to school
    q = _maybe_filter(db.query(Score), Score, sid)
    if scope == "class" and class_id:
        students_in_class = db.query(Student).filter(Student.class_id == class_id).all()
        q = q.filter(Score.student_id.in_([s.id for s in students_in_class]))
    elif scope == "student" and student_id:
        q = q.filter(Score.student_id == student_id)
    if event_id_list:
        q = q.filter(Score.event_id.in_(event_id_list))
    if date_from:
        q = q.filter(Score.test_date >= date.fromisoformat(date_from))
    if date_to:
        q = q.filter(Score.test_date <= date.fromisoformat(date_to))

    all_scores = q.order_by(Score.test_date.desc(), Score.student_id).all()
    events = db.query(SportEvent).filter(SportEvent.school_id == sid).all()
    event_map = {e.id: e for e in events}

    if mode == "best":
        best = {}
        for sc in all_scores:
            key = (sc.student_id, sc.event_id)
            if key not in best or sc.earned_score > best[key].earned_score:
                best[key] = sc
        all_scores = sorted(best.values(), key=lambda x: (x.student_id, x.event_id))
    elif mode == "latest":
        latest = {}
        for sc in all_scores:
            key = (sc.student_id, sc.event_id)
            if key not in latest:
                latest[key] = sc
        all_scores = sorted(latest.values(), key=lambda x: (x.student_id, x.event_id))

    # Preload students and classes
    student_ids = {sc.student_id for sc in all_scores} if all_scores else set()
    if student_ids:
        students_list = db.query(Student).filter(Student.id.in_(student_ids)).all()
        class_ids = {s.class_id for s in students_list}
        classes_map = {c.id: c for c in db.query(Class).filter(Class.id.in_(class_ids)).all()} if class_ids else {}
        students_map = {s.id: s for s in students_list}
    else:
        students_map = {}
        classes_map = {}

    # Build preview rows
    rows = []
    for sc in all_scores:
        student = students_map.get(sc.student_id)
        cls = classes_map.get(student.class_id) if student else None
        rows.append({
            "student_id": student.student_id if student else "",
            "student_name": student.name if student else "",
            "gender": student.gender.value if student else "",
            "class": f"{cls.grade}{cls.name}" if cls else "",
            "event_name": event_map[sc.event_id].name if sc.event_id in event_map else "",
            "raw_value": sc.raw_value,
            "earned_score": sc.earned_score,
            "test_date": sc.test_date.isoformat()
        })

    return {"rows": rows, "total": len(rows)}

@router.get("/export/download")
def export_download(
    scope: str = Query(...),
    class_id: Optional[int] = Query(None),
    student_id: Optional[int] = Query(None),
    event_ids: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    mode: str = Query("all"),
    format: str = Query("xlsx"),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin_flexible)
):
    """Download export file (xlsx or txt)."""
    sid = _get_admin_school(current)
    try:
        return _do_export_download(scope, class_id, student_id, event_ids, date_from, date_to, mode, format, sid, db)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")

def _do_export_download(scope, class_id, student_id, event_ids, date_from, date_to, mode, format, sid, db):
    # Reuse preview logic
    event_id_list = [int(x) for x in event_ids.split(",")] if event_ids else None
    q = _maybe_filter(db.query(Score), Score, sid)
    if scope == "class" and class_id:
        students_in_class = db.query(Student).filter(Student.class_id == class_id).all()
        q = q.filter(Score.student_id.in_([s.id for s in students_in_class]))
    elif scope == "student" and student_id:
        q = q.filter(Score.student_id == student_id)
    if event_id_list:
        q = q.filter(Score.event_id.in_(event_id_list))
    if date_from:
        q = q.filter(Score.test_date >= date.fromisoformat(date_from))
    if date_to:
        q = q.filter(Score.test_date <= date.fromisoformat(date_to))

    all_scores = q.order_by(Score.test_date.desc(), Score.student_id).all()
    events = db.query(SportEvent).filter(SportEvent.school_id == sid).all()
    event_map = {e.id: e for e in events}

    if mode == "best":
        best = {}
        for sc in all_scores:
            key = (sc.student_id, sc.event_id)
            if key not in best or sc.earned_score > best[key].earned_score:
                best[key] = sc
        all_scores = sorted(best.values(), key=lambda x: (x.student_id, x.event_id))
    elif mode == "latest":
        latest = {}
        for sc in all_scores:
            key = (sc.student_id, sc.event_id)
            if key not in latest:
                latest[key] = sc
        all_scores = sorted(latest.values(), key=lambda x: (x.student_id, x.event_id))

    # Preload students and classes
    student_ids = {sc.student_id for sc in all_scores} if all_scores else set()
    if student_ids:
        students_list = db.query(Student).filter(Student.id.in_(student_ids)).all()
        class_ids = {s.class_id for s in students_list}
        classes_map = {c.id: c for c in db.query(Class).filter(Class.id.in_(class_ids)).all()} if class_ids else {}
        students_map = {s.id: s for s in students_list}
    else:
        students_map = {}
        classes_map = {}

    scope_label = {"school": "全校", "class": "班级", "student": "个人"}.get(scope, "")
    mode_label = {"all": "全部", "best": "最优", "latest": "最近"}.get(mode, "")

    if format == "txt":
        lines = []
        for sc in all_scores:
            student = students_map.get(sc.student_id)
            cls = classes_map.get(student.class_id) if student else None
            name = student.name if student else ""
            evt = event_map[sc.event_id].name if sc.event_id in event_map else ""
            lines.append(f"{name}\t{evt}\t{sc.raw_value}\t{sc.earned_score}分\t{sc.test_date}")
        content = "\n".join(lines)
        return StreamingResponse(
            iter([content]), media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=export_{scope}_{mode}.txt"}
        )

    # xlsx
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{scope_label}成绩{mode_label}"
    ws.append(["学号", "姓名", "性别", "班级", "项目", "成绩", "得分", "测试日期"])
    for sc in all_scores:
        student = students_map.get(sc.student_id)
        cls = classes_map.get(student.class_id) if student else None
        ws.append([
            student.student_id if student else "", student.name if student else "",
            student.gender.value if student else "", f"{cls.grade}{cls.name}" if cls else "",
            event_map[sc.event_id].name if sc.event_id in event_map else "",
            sc.raw_value, sc.earned_score, sc.test_date.isoformat()
        ])
    buffer = BytesIO()
    wb.save(buffer); buffer.seek(0)
    return StreamingResponse(
        buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=export_{scope}_{mode}.xlsx"}
    )


@router.get("/student-list/{class_id}")
def get_class_students(
    class_id: int,
    event_id: int = Query(None),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    sid = _get_admin_school(current)
    cls = _get_class(db, sid, class_id)
    if not cls:
        raise HTTPException(404, "班级不存在")
    q = db.query(Student).filter(Student.class_id == class_id)
    if event_id:
        event = db.query(SportEvent).filter(
            SportEvent.id == event_id, SportEvent.school_id == sid
        ).first()
        if event and event.gender.value != "both":
            q = q.filter(Student.gender == event.gender)
    students = q.order_by(Student.student_id).all()
    return [{"id": s.id, "student_id": s.student_id, "name": s.name, "gender": s.gender.value} for s in students]


@router.get("/today-summary")
def today_summary(
    db: Session = Depends(get_db),
    current: Admin = Depends(get_current_admin)
):
    """Return today's score entry summary grouped by class + event."""
    sid = _get_admin_school(current)
    today = date.today()
    scores = _maybe_filter(db.query(Score), Score, sid).filter(Score.test_date == today).all()
    if not scores:
        return {"records": [], "total": 0}

    # Collect unique student/event ids to batch-load names
    student_ids = list({s.student_id for s in scores})
    event_ids = list({s.event_id for s in scores})

    students_map = {s.id: s for s in db.query(Student).filter(Student.id.in_(student_ids)).all()}
    events_map = {e.id: e for e in db.query(SportEvent).filter(SportEvent.id.in_(event_ids)).all()}
    classes_map = {}
    if student_ids:
        student_class_ids = {s.class_id for s in students_map.values()}
        classes_map = {c.id: c for c in db.query(Class).filter(Class.id.in_(student_class_ids)).all()}

    # Group by (class_id, event_id)
    groups = defaultdict(lambda: {"count": 0, "student_ids": set()})
    for s in scores:
        key = (students_map[s.student_id].class_id if s.student_id in students_map else 0, s.event_id)
        groups[key]["count"] += 1
        groups[key]["student_ids"].add(s.student_id)

    records = []
    for (class_id, event_id), g in groups.items():
        cls = classes_map.get(class_id)
        evt = events_map.get(event_id)
        records.append({
            "class_label": f"{cls.grade}{cls.name}" if cls else "未知班级",
            "event_name": evt.name if evt else "未知项目",
            "count": g["count"],
            "student_count": len(g["student_ids"])
        })

    return {"records": records, "total": sum(r["count"] for r in records)}


@router.get("/backup-all")
def backup_all_data(db: Session = Depends(get_db), current: Admin = Depends(get_school_admin)):
    """Backup current school data as Excel (7 sheets)."""
    sid = _get_admin_school(current)
    wb = openpyxl.Workbook()

    # Sheet 1: Classes
    ws1 = wb.active
    ws1.title = "班级信息"
    ws1.append(["ID", "年级", "班级名", "学校ID"])
    classes = db.query(Class).filter(Class.school_id == sid).order_by(Class.grade, Class.name).all()
    for c in classes:
        ws1.append([c.id, c.grade, c.name, c.school_id])

    # Sheet 2: Sport Events
    ws2 = wb.create_sheet("体育项目")
    ws2.append(["ID", "名称", "性别", "越大越好", "单位", "输入格式", "排序", "学校ID"])
    events = db.query(SportEvent).filter(SportEvent.school_id == sid).order_by(SportEvent.sort_order).all()
    for e in events:
        ws2.append([e.id, e.name, e.gender.value if e.gender else "both", e.higher_better, e.unit, e.input_format.value if e.input_format else "decimal_seconds", e.sort_order, e.school_id])

    # Sheet 3: Scoring Standards
    ws3 = wb.create_sheet("评分标准")
    ws3.append(["ID", "项目ID", "性别", "分数", "标准值"])
    event_ids = [e.id for e in events]
    standards = db.query(ScoringStandard).filter(ScoringStandard.event_id.in_(event_ids)).order_by(ScoringStandard.event_id, ScoringStandard.score.desc()).all() if event_ids else []
    for std in standards:
        ws3.append([std.id, std.event_id, std.gender.value if std.gender else "both", std.score, std.standard_value])

    # Sheet 4: Students
    ws4 = wb.create_sheet("学生信息")
    ws4.append(["ID", "学号", "姓名", "性别", "班级ID", "密码哈希"])
    class_ids = [c.id for c in classes]
    students = db.query(Student).filter(Student.class_id.in_(class_ids)).order_by(Student.student_id).all() if class_ids else []
    for s in students:
        ws4.append([s.id, s.student_id, s.name, s.gender.value if s.gender else "M", s.class_id, s.password_hash])

    # Sheet 5: Scores
    ws5 = wb.create_sheet("成绩记录")
    ws5.append(["ID", "学生ID", "项目ID", "成绩", "得分", "测试日期", "录入人ID", "学校ID"])
    scores = db.query(Score).filter(Score.school_id == sid).order_by(Score.test_date.desc()).all()
    for sc in scores:
        ws5.append([sc.id, sc.student_id, sc.event_id, sc.raw_value, sc.earned_score, sc.test_date.isoformat(), sc.recorder_id or "", sc.school_id])

    # Sheet 6: Admins
    ws6 = wb.create_sheet("管理员")
    ws6.append(["ID", "用户名", "密码哈希", "超管", "显示名", "学校ID"])
    admins = db.query(Admin).filter((Admin.school_id == sid) | (Admin.is_super == True)).order_by(Admin.id).all()
    for a in admins:
        ws6.append([a.id, a.username, a.password_hash, a.is_super, a.display_name, a.school_id or ""])

    # Sheet 7: System Config
    ws7 = wb.create_sheet("系统设置")
    ws7.append(["键", "值", "学校ID"])
    configs = db.query(SystemConfig).filter(SystemConfig.school_id == sid).all()
    for cfg in configs:
        ws7.append([cfg.key, cfg.value, cfg.school_id])

    buffer = BytesIO(); wb.save(buffer); buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=sports_backup.xlsx"})

@router.post("/restore-all")
def restore_all_data(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current: Admin = Depends(get_school_admin)
):
    """Restore current school data from backup Excel file."""
    sid = _get_admin_school(current)
    try:
        wb = openpyxl.load_workbook(file.file, data_only=True)
    except Exception:
        raise HTTPException(400, "无法读取文件，请确认是备份Excel文件")

    # Read sheets by index (order is fixed regardless of encoding)
    def get_sheet_data(idx):
        if idx < len(wb.sheetnames):
            return list(wb[wb.sheetnames[idx]].iter_rows(min_row=2, values_only=True))
        return []

    # Sheet order: 0=班级信息, 1=体育项目, 2=评分标准, 3=学生信息, 4=成绩记录, 5=管理员, 6=系统设置
    classes_data = [{"id": int(r[0]), "grade": str(r[1]), "name": str(r[2]), "school_id": int(r[3]) if len(r) > 3 and r[3] else sid} for r in get_sheet_data(0) if r[0] is not None]
    events_data = []
    for r in get_sheet_data(1):
        if r[0] is not None:
            events_data.append({
                "id": int(r[0]), "name": str(r[1]), "gender": Gender(str(r[2])) if r[2] else Gender.both,
                "higher_better": r[3] in (True, "True", "true", 1, "1"),
                "unit": str(r[4]), "input_format": InputFormat(str(r[5])) if r[5] else InputFormat.decimal_seconds,
                "sort_order": int(r[6] or 0), "school_id": int(r[7]) if len(r) > 7 and r[7] else sid
            })
    standards_data = []
    for r in get_sheet_data(2):
        if r[0] is not None:
            standards_data.append({
                "id": int(r[0]), "event_id": int(r[1]),
                "gender": Gender(str(r[2])) if r[2] else Gender.both,
                "score": int(r[3]), "standard_value": str(r[4])
            })
    students_data = []
    for r in get_sheet_data(3):
        if r[0] is not None:
            students_data.append({
                "id": int(r[0]), "student_id": str(r[1]), "name": str(r[2]),
                "gender": Gender(str(r[3])) if r[3] else Gender.M, "class_id": int(r[4]),
                "password_hash": str(r[5]) if len(r) > 5 and r[5] else ""
            })
    scores_data = []
    for r in get_sheet_data(4):
        if r[0] is not None:
            scores_data.append({
                "id": int(r[0]), "student_id": int(r[1]), "event_id": int(r[2]),
                "raw_value": str(r[3]), "earned_score": int(r[4]),
                "test_date": date.fromisoformat(str(r[5])) if r[5] else date.today(),
                "recorder_id": int(r[6]) if r[6] and str(r[6]).strip() else None,
                "school_id": int(r[7]) if len(r) > 7 and r[7] else sid
            })
    admins_data = []
    for r in get_sheet_data(5):
        if r[0] is not None:
            admins_data.append({
                "id": int(r[0]), "username": str(r[1]), "password_hash": str(r[2]),
                "is_super": r[3] in (True, "True", "true", 1, "1"), "display_name": str(r[4]),
                "school_id": int(r[5]) if len(r) > 5 and r[5] else None
            })
    configs_data = []
    for r in get_sheet_data(6):
        if r[0] is not None:
            configs_data.append({
                "key": str(r[0]), "value": str(r[1]),
                "school_id": int(r[2]) if len(r) > 2 and r[2] else sid
            })

    try:
        # Delete current school's data in reverse dependency order
        db.query(Score).filter(Score.school_id == sid).delete(synchronize_session=False)
        db.query(ScoringStandard).filter(ScoringStandard.event_id.in_(
            db.query(SportEvent.id).filter(SportEvent.school_id == sid)
        )).delete(synchronize_session=False)
        db.query(Student).filter(Student.class_id.in_(
            db.query(Class.id).filter(Class.school_id == sid)
        )).delete(synchronize_session=False)
        db.query(SportEvent).filter(SportEvent.school_id == sid).delete(synchronize_session=False)
        db.query(Class).filter(Class.school_id == sid).delete(synchronize_session=False)
        db.query(Admin).filter(Admin.school_id == sid).delete(synchronize_session=False)
        db.query(SystemConfig).filter(SystemConfig.school_id == sid).delete(synchronize_session=False)
        db.flush()

        # Insert in dependency order
        for d in classes_data:
            db.add(Class(**d))
        for d in events_data:
            db.add(SportEvent(**d))
        for d in standards_data:
            db.add(ScoringStandard(**d))
        for d in students_data:
            db.add(Student(**d))
        for d in scores_data:
            db.add(Score(**d))
        for d in admins_data:
            db.add(Admin(**d))
        for d in configs_data:
            db.add(SystemConfig(**d))
        db.flush()

        # Reset auto-increment sequences (PostgreSQL only; SQLite handles it automatically)
        if 'postgresql' in settings.database_url:
            for tbl in ['classes', 'sport_events', 'scoring_standards', 'students', 'scores', 'admins']:
                db.execute(text(f"SELECT setval('{tbl}_id_seq', COALESCE((SELECT MAX(id) FROM {tbl}), 1))"))

        db.commit()
        return {"ok": True, "classes": len(classes_data), "events": len(events_data), "standards": len(standards_data),
                "students": len(students_data), "scores": len(scores_data), "admins": len(admins_data), "configs": len(configs_data)}
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"恢复失败: {e}")

@router.post("/clear-all")
def clear_all_scores(
    data: ClearAllRequest,
    db: Session = Depends(get_db),
    current: Admin = Depends(get_super_admin)
):
    """Delete all score records for current school (super admin only, password required)."""
    if not verify_password(data.password, current.password_hash):
        raise HTTPException(403, "密码错误")
    sid = _get_admin_school(current)
    count = _maybe_filter(db.query(Score), Score, sid).count()
    _maybe_filter(db.query(Score), Score, sid).delete(synchronize_session=False)
    db.commit()
    return {"ok": True, "deleted": count}
