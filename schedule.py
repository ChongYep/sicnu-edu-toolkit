"""课表数据模型：解析教务快照、按日期/周次检索课程、读写本地配置。"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys

APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")

CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
SCHEDULE_PATH = os.path.join(DATA_DIR, "schedule.json")
OVERRIDES_PATH = os.path.join(DATA_DIR, "overrides.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
SESSION_PATH = os.path.join(DATA_DIR, "session.json")
SEMESTERS_PATH = os.path.join(DATA_DIR, "semesters.json")
RAW_PATH = os.path.join(DATA_DIR, "last_snapshot.json")

PALETTE = [
    "#3B82F6", "#F97316", "#10B981", "#8B5CF6",
    "#F43F5E", "#06B6D4", "#EAB308", "#EC4899",
    "#14B8A6", "#6366F1", "#84CC16", "#D946EF",
    "#0EA5E9", "#FB7185", "#F59E0B", "#22C55E",
]

DEFAULT_CONFIG = {
    "semester": {
        "id": 153,
        "name": "26-27学年第1学期",
        "start": "2026-09-07",
        "end": "2027-01-24",
        "total_weeks": 20,
    },
    "sync": {"interval_sec": 300},
}

DEFAULT_STATE = {
    "x": None,
    "y": None,
    "view": "today",
    "opacity": 1.0,
    "topmost": True,
    "theme": "light",
}

WEEKDAY_CN = ["一", "二", "三", "四", "五", "六", "日"]


# ---------------------------------------------------------------- 基础工具

def load_json(path: str, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def hhmm(value) -> int:
    """'19:10' / 810 / 1910 -> 当天分钟数。"""
    if value is None or value == "":
        return 0
    if isinstance(value, str):
        parts = value.strip().split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        value = int(value)
    value = int(value)
    return (value // 100) * 60 + (value % 100)


def min_to_text(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_date(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def week_of(day: dt.date, start: dt.date) -> int:
    return (day - start).days // 7 + 1


def color_for(key) -> str:
    digest = hashlib.md5(str(key).encode("utf-8")).hexdigest()
    return PALETTE[int(digest[:8], 16) % len(PALETTE)]


def assign_course_colors(courses: list[dict]) -> None:
    """为同一课表的不同课程分配尽量不冲突的颜色，同类课程保持一致。"""
    keys = sorted({str(c.get("name") or c.get("lesson_id") or "") for c in courses if c.get("name") or c.get("lesson_id")})
    assigned: dict[str, str] = {}
    used: set[str] = set()
    for k in keys:
        base = int(hashlib.md5(k.encode("utf-8")).hexdigest()[:8], 16) % len(PALETTE)
        chosen = PALETTE[base]
        if chosen in used and len(used) < len(PALETTE):
            for offset in range(1, len(PALETTE)):
                cand = PALETTE[(base + offset) % len(PALETTE)]
                if cand not in used:
                    chosen = cand
                    break
        assigned[k] = chosen
        used.add(chosen)
    for c in courses:
        k = str(c.get("name") or c.get("lesson_id") or "")
        c["color"] = assigned.get(k) or color_for(c.get("lesson_id") or k)


def now_minutes() -> int:
    forced = os.environ.get("KEBIAO_NOW")
    if forced:
        try:
            return int(forced)
        except ValueError:
            pass
    n = dt.datetime.now()
    return n.hour * 60 + n.minute


# ---------------------------------------------------------------- 快照解析

def parse_snapshot(snapshot: dict, semester: dict | None = None) -> dict:
    tables = snapshot.get("studentTableVms") or []
    if not tables:
        raise ValueError("快照中没有 studentTableVms")
    student = tables[0]
    units = (student.get("timeTableLayout") or {}).get("courseUnitList") or []
    periods = sorted(
        (
            {
                "no": u.get("indexNo"),
                "start": hhmm(u.get("startTime")),
                "end": hhmm(u.get("endTime")),
                "name": u.get("nameZh") or "",
                "part": u.get("dayPart") or "",
            }
            for u in units
        ),
        key=lambda p: p["no"] or 0,
    )
    pmap = {p["no"]: p for p in periods}

    courses = []
    for a in student.get("activities") or []:
        weeks = [int(w) for w in (a.get("weekIndexes") or [])]
        if not weeks:
            continue
        start = hhmm(a.get("startTime")) or (pmap.get(a.get("startUnit")) or {}).get("start", 0)
        end = hhmm(a.get("endTime")) or (pmap.get(a.get("endUnit")) or {}).get("end", 0)
        courses.append({
            "lesson_id": a.get("lessonId"),
            "name": a.get("courseName") or "",
            "teacher": "、".join(t for t in (a.get("teachers") or []) if t),
            "room": a.get("room") or "",
            "building": a.get("building") or "",
            "campus": a.get("campus") or "",
            "day": int(a.get("weekday") or 0),
            "start_period": a.get("startUnit"),
            "end_period": a.get("endUnit"),
            "start": start,
            "end": end,
            "weeks": weeks,
            "weeks_text": a.get("weeksStr") or "",
            "credits": a.get("credits"),
            "type": (a.get("courseType") or {}).get("nameZh") or "",
            "color": color_for(a.get("lessonId")),
        })
    courses.sort(key=lambda c: (c["day"], c["start"]))
    assign_course_colors(courses)

    sem = dict(DEFAULT_CONFIG["semester"])
    if semester:
        sem.update({k: v for k, v in semester.items() if v})
    if not sem.get("start"):
        raise ValueError("缺少学期开始日期")

    meta = {
        "student": {
            "name": student.get("name") or "",
            "id": student.get("code") or "",
            "major": student.get("major") or "",
            "class": student.get("adminclass") or "",
            "department": student.get("department") or "",
            "grade": student.get("grade") or "",
        },
        "semester": sem,
        "synced_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    return {"meta": meta, "periods": periods, "courses": courses}


# ---------------------------------------------------------------- 查询与调课

def semester_start(schedule: dict) -> dt.date:
    sem = (schedule or {}).get("meta", {}).get("semester") or {}
    try:
        return parse_date(sem.get("start") or DEFAULT_CONFIG["semester"]["start"])
    except ValueError:
        return parse_date(DEFAULT_CONFIG["semester"]["start"])


def total_weeks(schedule: dict) -> int:
    sem = (schedule or {}).get("meta", {}).get("semester") or {}
    return int(sem.get("total_weeks") or DEFAULT_CONFIG["semester"]["total_weeks"])


def segment_key(course: dict) -> str:
    return f"{course.get('lesson_id')}:{course.get('day')}:{course.get('start_period')}:{course.get('end_period')}"


def is_cancelled(course: dict, cancelled) -> bool:
    if not cancelled:
        return False
    return segment_key(course) in cancelled or course.get("lesson_id") in cancelled


def infer_periods(periods: list[dict], start_min: int, end_min: int) -> tuple[int, int]:
    valid = [p for p in (periods or []) if p.get("no")]
    if not valid:
        return 1, 2
    hits = [int(p["no"]) for p in valid if p["end"] > start_min and p["start"] < end_min]
    if hits:
        return min(hits), max(hits)
    no = int(min(valid, key=lambda p: abs(p["start"] - start_min))["no"])
    return no, no


def _make_extra(extra: dict, idx: int, day: dt.date, week: int, periods: list[dict]) -> dict:
    s_min, e_min = hhmm(extra.get("start") or 0), hhmm(extra.get("end") or 0)
    sp, ep = infer_periods(periods, s_min, e_min)
    return {
        "lesson_id": None,
        "name": extra.get("name") or "临时安排",
        "teacher": extra.get("teacher") or "",
        "room": extra.get("room") or "",
        "campus": "",
        "day": day.isoweekday(),
        "start_period": sp,
        "end_period": ep,
        "start": s_min,
        "end": e_min,
        "weeks": [week],
        "weeks_text": f"第{week}周（临时）",
        "type": "临时",
        "color": "#64748B",
        "extra": True,
        "extra_idx": idx,
        "date": day.isoformat(),
    }


def courses_on(schedule: dict, day: dt.date, overrides: dict | None = None) -> list[dict]:
    if not schedule:
        return []
    week = week_of(day, semester_start(schedule))
    key = day.isoformat()
    ov = (overrides or {}).get(key, {})
    cancelled = set(ov.get("cancelled") or [])
    periods = schedule.get("periods") or []

    items = [
        {**c, "date": key}
        for c in schedule.get("courses", [])
        if c["day"] == day.isoweekday() and week in c["weeks"] and not is_cancelled(c, cancelled)
    ]
    items.extend(_make_extra(ex, i, day, week, periods) for i, ex in enumerate(ov.get("extra") or []))
    items.sort(key=lambda c: c["start"])
    return items


def courses_in_week(schedule: dict, week: int, overrides: dict | None = None,
                    monday: dt.date | None = None) -> dict[int, list[dict]]:
    if not schedule:
        return {}
    monday = monday or (semester_start(schedule) + dt.timedelta(weeks=week - 1))
    return {
        offset + 1: courses_on(schedule, monday + dt.timedelta(days=offset), overrides)
        for offset in range(7)
    }


def human_delta(minutes: int) -> str:
    if minutes < 1:
        return "不到 1 分钟"
    if minutes < 60:
        return f"{minutes} 分钟"
    h, m = divmod(minutes, 60)
    return f"{h} 小时 {m} 分" if m else f"{h} 小时"


def semester_short(name: str) -> str:
    match = re.search(r"(\d{2}-\d{2}).*?第\s*(\d)\s*学期", name or "")
    return f"{match.group(1)}-{match.group(2)}" if match else (name or "")


def week_range_text(schedule: dict, week: int) -> str:
    monday = semester_start(schedule) + dt.timedelta(weeks=week - 1)
    sunday = monday + dt.timedelta(days=6)
    if monday.month == sunday.month:
        return f"{monday.month}/{monday.day}–{sunday.day}"
    return f"{monday.month}/{monday.day}–{sunday.month}/{sunday.day}"
