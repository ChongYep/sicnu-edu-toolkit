//! Schedule data model, snapshot parsing, course color assignment, and local day overrides.

use chrono::{Datelike, Local, NaiveDate};
use md5::{Digest, Md5};
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

pub const PALETTE: [&str; 16] = [
    "#3B82F6", "#F97316", "#10B981", "#8B5CF6", "#F43F5E", "#06B6D4", "#EAB308", "#EC4899",
    "#14B8A6", "#6366F1", "#84CC16", "#D946EF", "#0EA5E9", "#FB7185", "#F59E0B", "#22C55E",
];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SemesterInfo {
    pub id: i64,
    pub name: String,
    pub start: String,
    pub end: String,
    #[serde(default = "default_total_weeks")]
    pub total_weeks: i32,
}

fn default_total_weeks() -> i32 {
    20
}

impl Default for SemesterInfo {
    fn default() -> Self {
        Self {
            id: 153,
            name: "26-27学年第1学期".to_string(),
            start: "2026-09-07".to_string(),
            end: "2027-01-24".to_string(),
            total_weeks: 20,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StudentProfile {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub major: String,
    #[serde(default)]
    pub class: String,
    #[serde(default)]
    pub department: String,
    #[serde(default)]
    pub grade: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScheduleMeta {
    pub student: StudentProfile,
    pub semester: SemesterInfo,
    #[serde(default)]
    pub synced_at: String,
    #[serde(default)]
    pub source: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Period {
    pub no: i32,
    pub start: i32,
    pub end: i32,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub part: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Course {
    pub lesson_id: Option<i64>,
    pub name: String,
    #[serde(default)]
    pub teacher: String,
    #[serde(default)]
    pub room: String,
    #[serde(default)]
    pub building: String,
    #[serde(default)]
    pub campus: String,
    pub day: i32,
    pub start_period: i32,
    pub end_period: i32,
    pub start: i32,
    pub end: i32,
    pub weeks: Vec<i32>,
    #[serde(default)]
    pub weeks_text: String,
    #[serde(default)]
    pub credits: Option<f64>,
    #[serde(rename = "type", default)]
    pub course_type: String,
    pub color: String,
    #[serde(default)]
    pub extra: bool,
    #[serde(default)]
    pub extra_idx: Option<usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ScheduleData {
    pub meta: ScheduleMeta,
    pub periods: Vec<Period>,
    pub courses: Vec<Course>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ExtraCourse {
    pub name: String,
    #[serde(default)]
    pub room: String,
    pub start: String,
    pub end: String,
    #[serde(default)]
    pub teacher: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct DayOverride {
    #[serde(default)]
    pub cancelled: Vec<String>,
    #[serde(default)]
    pub extra: Vec<ExtraCourse>,
}

pub type OverridesMap = HashMap<String, DayOverride>;

pub fn hhmm(value: Option<&Value>) -> i32 {
    let Some(v) = value else { return 0 };
    if let Some(s) = v.as_str() {
        let trimmed = s.trim();
        if trimmed.is_empty() {
            return 0;
        }
        if let Some((h, m)) = trimmed.split_once(':') {
            let hh: i32 = h.trim().parse().unwrap_or(0);
            let mm: i32 = m.trim().parse().unwrap_or(0);
            return hh * 60 + mm;
        }
        if let Ok(num) = trimmed.parse::<i32>() {
            return (num / 100) * 60 + (num % 100);
        }
        return 0;
    }
    if let Some(num) = v.as_i64() {
        let n = num as i32;
        return (n / 100) * 60 + (n % 100);
    }
    0
}

pub fn color_for(key: &str) -> String {
    let mut hasher = Md5::new();
    hasher.update(key.as_bytes());
    let digest = hasher.finalize();
    let idx = u32::from_be_bytes([digest[0], digest[1], digest[2], digest[3]]) as usize % PALETTE.len();
    PALETTE[idx].to_string()
}

pub fn assign_course_colors(courses: &mut [Course]) {
    let mut keys: Vec<String> = courses
        .iter()
        .filter_map(|c| {
            if !c.name.is_empty() {
                Some(c.name.clone())
            } else {
                c.lesson_id.map(|id| id.to_string())
            }
        })
        .collect::<HashSet<_>>()
        .into_iter()
        .collect();
    keys.sort();

    let mut assigned: HashMap<String, String> = HashMap::new();
    let mut used: HashSet<String> = HashSet::new();
    for k in keys {
        let mut hasher = Md5::new();
        hasher.update(k.as_bytes());
        let digest = hasher.finalize();
        let base = u32::from_be_bytes([digest[0], digest[1], digest[2], digest[3]]) as usize % PALETTE.len();
        let mut chosen = PALETTE[base].to_string();
        if used.contains(&chosen) && used.len() < PALETTE.len() {
            for offset in 1..PALETTE.len() {
                let cand = PALETTE[(base + offset) % PALETTE.len()].to_string();
                if !used.contains(&cand) {
                    chosen = cand;
                    break;
                }
            }
        }
        used.insert(chosen.clone());
        assigned.insert(k, chosen);
    }

    for c in courses.iter_mut() {
        let key = if !c.name.is_empty() {
            c.name.clone()
        } else {
            c.lesson_id.map(|id| id.to_string()).unwrap_or_default()
        };
        c.color = assigned
            .get(&key)
            .cloned()
            .unwrap_or_else(|| color_for(&key));
    }
}

pub fn semester_weeks(start: &str, end: &str) -> i32 {
    let Ok(a) = NaiveDate::parse_from_str(start, "%Y-%m-%d") else {
        return 20;
    };
    let Ok(b) = NaiveDate::parse_from_str(end, "%Y-%m-%d") else {
        return 20;
    };
    let days = (b - a).num_days();
    (((days + 1) + 6) / 7).max(1) as i32
}

pub fn parse_snapshot(snapshot: &Value, semester: Option<&SemesterInfo>) -> Result<ScheduleData, String> {
    let tables = snapshot
        .get("studentTableVms")
        .and_then(|v| v.as_array())
        .filter(|arr| !arr.is_empty())
        .ok_or_else(|| "快照中没有 studentTableVms".to_string())?;

    let student = &tables[0];
    let mut periods: Vec<Period> = student
        .get("timeTableLayout")
        .and_then(|v| v.get("courseUnitList"))
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .map(|u| Period {
                    no: u.get("indexNo").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                    start: hhmm(u.get("startTime")),
                    end: hhmm(u.get("endTime")),
                    name: u.get("nameZh").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                    part: u.get("dayPart").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                })
                .collect()
        })
        .unwrap_or_default();
    periods.sort_by_key(|p| p.no);

    let pmap: HashMap<i32, &Period> = periods.iter().map(|p| (p.no, p)).collect();
    let mut courses: Vec<Course> = Vec::new();
    if let Some(acts) = student.get("activities").and_then(|v| v.as_array()) {
        for a in acts {
            let weeks: Vec<i32> = a
                .get("weekIndexes")
                .and_then(|v| v.as_array())
                .map(|arr| arr.iter().filter_map(|w| w.as_i64().map(|x| x as i32)).collect())
                .unwrap_or_default();
            if weeks.is_empty() {
                continue;
            }
            let sp = a.get("startUnit").and_then(|v| v.as_i64()).unwrap_or(1) as i32;
            let ep = a.get("endUnit").and_then(|v| v.as_i64()).unwrap_or(sp as i64) as i32;
            let start = {
                let s = hhmm(a.get("startTime"));
                if s > 0 { s } else { pmap.get(&sp).map(|p| p.start).unwrap_or(0) }
            };
            let end = {
                let e = hhmm(a.get("endTime"));
                if e > 0 { e } else { pmap.get(&ep).map(|p| p.end).unwrap_or(0) }
            };
            let teachers = a
                .get("teachers")
                .and_then(|v| v.as_array())
                .map(|arr| {
                    arr.iter()
                        .filter_map(|t| t.as_str().map(str::trim).filter(|s| !s.is_empty()))
                        .collect::<Vec<_>>()
                        .join("、")
                })
                .unwrap_or_default();

            let lesson_id = a.get("lessonId").and_then(|v| v.as_i64());
            let name = a.get("courseName").and_then(|v| v.as_str()).unwrap_or("").to_string();
            let color = color_for(&lesson_id.map(|id| id.to_string()).unwrap_or_else(|| name.clone()));

            courses.push(Course {
                lesson_id,
                name,
                teacher: teachers,
                room: a.get("room").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                building: a.get("building").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                campus: a.get("campus").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                day: a.get("weekday").and_then(|v| v.as_i64()).unwrap_or(0) as i32,
                start_period: sp,
                end_period: ep,
                start,
                end,
                weeks,
                weeks_text: a.get("weeksStr").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                credits: a.get("credits").and_then(|v| v.as_f64()),
                course_type: a
                    .get("courseType")
                    .and_then(|v| v.get("nameZh"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
                color,
                extra: false,
                extra_idx: None,
            });
        }
    }
    courses.sort_by_key(|c| (c.day, c.start));
    assign_course_colors(&mut courses);

    let mut sem = SemesterInfo::default();
    if let Some(s) = semester {
        if s.id != 0 {
            sem.id = s.id;
        }
        if !s.name.is_empty() {
            sem.name = s.name.clone();
        }
        if !s.start.is_empty() {
            sem.start = s.start.clone();
        }
        if !s.end.is_empty() {
            sem.end = s.end.clone();
        }
        if s.total_weeks > 0 {
            sem.total_weeks = s.total_weeks;
        }
    }
    if sem.start.is_empty() {
        return Err("缺少学期开始日期".to_string());
    }

    let meta = ScheduleMeta {
        student: StudentProfile {
            name: student.get("name").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            id: student.get("code").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            major: student.get("major").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            class: student.get("adminclass").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            department: student.get("department").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            grade: student.get("grade").and_then(|v| v.as_str()).unwrap_or("").to_string(),
        },
        semester: sem,
        synced_at: Local::now().format("%Y-%m-%dT%H:%M:%S").to_string(),
        source: String::new(),
    };

    Ok(ScheduleData {
        meta,
        periods,
        courses,
    })
}

pub fn segment_key(c: &Course) -> String {
    format!(
        "{}:{}:{}:{}",
        c.lesson_id.map(|id| id.to_string()).unwrap_or_else(|| "none".to_string()),
        c.day,
        c.start_period,
        c.end_period
    )
}

pub fn week_of(day: NaiveDate, start: NaiveDate) -> i32 {
    ((day - start).num_days().div_euclid(7) + 1) as i32
}

pub fn semester_short(name: &str) -> String {
    let re = Regex::new(r"(\d{2}-\d{2}).*?第\s*(\d)\s*学期").unwrap();
    if let Some(caps) = re.captures(name) {
        format!("{}-{}", &caps[1], &caps[2])
    } else {
        name.to_string()
    }
}

pub fn courses_on(schedule: &ScheduleData, day: NaiveDate, overrides: &OverridesMap) -> Vec<Course> {
    let start = NaiveDate::parse_from_str(&schedule.meta.semester.start, "%Y-%m-%d")
        .unwrap_or_else(|_| NaiveDate::from_ymd_opt(2026, 9, 7).unwrap());
    let week = week_of(day, start);
    let weekday = day.weekday().number_from_monday() as i32;
    let key = day.format("%Y-%m-%d").to_string();
    let ov = overrides.get(&key);
    let cancelled: HashSet<&str> = ov
        .map(|o| o.cancelled.iter().map(String::as_str).collect())
        .unwrap_or_default();

    let mut items: Vec<Course> = schedule
        .courses
        .iter()
        .filter(|c| {
            c.day == weekday
                && c.weeks.contains(&week)
                && !cancelled.contains(segment_key(c).as_str())
        })
        .cloned()
        .collect();

    if let Some(day_ov) = ov {
        for (idx, ex) in day_ov.extra.iter().enumerate() {
            let s_min = hhmm(Some(&Value::String(ex.start.clone())));
            let e_min = hhmm(Some(&Value::String(ex.end.clone())));
            let (sp, ep) = infer_periods(&schedule.periods, s_min, e_min);
            items.push(Course {
                lesson_id: None,
                name: if ex.name.is_empty() { "临时安排".to_string() } else { ex.name.clone() },
                teacher: ex.teacher.clone(),
                room: ex.room.clone(),
                building: String::new(),
                campus: String::new(),
                day: weekday,
                start_period: sp,
                end_period: ep,
                start: s_min,
                end: e_min,
                weeks: vec![week],
                weeks_text: format!("第{week}周（临时）"),
                credits: None,
                course_type: "临时".to_string(),
                color: "#64748B".to_string(),
                extra: true,
                extra_idx: Some(idx),
            });
        }
    }

    items.sort_by_key(|c| c.start);
    items
}

pub fn infer_periods(periods: &[Period], start_min: i32, end_min: i32) -> (i32, i32) {
    let valid: Vec<&Period> = periods.iter().filter(|p| p.no > 0).collect();
    if valid.is_empty() {
        return (1, 2);
    }
    let hits: Vec<i32> = valid
        .iter()
        .filter(|p| p.end > start_min && p.start < end_min)
        .map(|p| p.no)
        .collect();
    if let (Some(&min_p), Some(&max_p)) = (hits.iter().min(), hits.iter().max()) {
        return (min_p, max_p);
    }
    let closest = valid
        .iter()
        .min_by_key(|p| (p.start - start_min).abs())
        .map(|p| p.no)
        .unwrap_or(1);
    (closest, closest)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parse_snapshot_and_override_cancel_extra() {
        let snap = json!({
            "studentTableVms": [{
                "name": "测试同学",
                "code": "2025000001",
                "major": "软件工程",
                "adminclass": "2501",
                "department": "计算机科学学院",
                "grade": "2025",
                "timeTableLayout": {
                    "courseUnitList": [
                        {"indexNo": 1, "startTime": 810, "endTime": 855, "nameZh": "第一节", "dayPart": "MORNING"},
                        {"indexNo": 2, "startTime": "09:00", "endTime": 945, "nameZh": "第二节", "dayPart": "MORNING"}
                    ]
                },
                "activities": [{
                    "lessonId": 1001,
                    "courseName": "数据结构",
                    "teachers": ["张老师"],
                    "room": "十教201",
                    "weekday": 1,
                    "startUnit": 1,
                    "endUnit": 2,
                    "weekIndexes": [1, 2, 3],
                    "weeksStr": "1-3周",
                    "credits": 4.0,
                    "courseType": {"nameZh": "专业必修"}
                }]
            }]
        });
        let sem = SemesterInfo::default();
        let data = parse_snapshot(&snap, Some(&sem)).expect("parse failed");
        assert_eq!(data.courses.len(), 1);
        assert_eq!(data.courses[0].start, 8 * 60 + 10);
        assert_eq!(data.courses[0].end, 9 * 60 + 45);

        let day = NaiveDate::from_ymd_opt(2026, 9, 7).unwrap();
        let mut overrides = OverridesMap::new();
        assert_eq!(courses_on(&data, day, &overrides).len(), 1);

        let seg = segment_key(&data.courses[0]);
        overrides.insert(
            "2026-09-07".to_string(),
            DayOverride {
                cancelled: vec![seg],
                extra: vec![ExtraCourse {
                    name: "实验补课".to_string(),
                    room: "机房B".to_string(),
                    start: "19:00".to_string(),
                    end: "20:30".to_string(),
                    teacher: "李老师".to_string(),
                }],
            },
        );
        let list = courses_on(&data, day, &overrides);
        assert_eq!(list.len(), 1);
        assert!(list[0].extra);
        assert_eq!(list[0].name, "实验补课");
    }
}
