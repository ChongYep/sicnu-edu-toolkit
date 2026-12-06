import type { Course, OverridesMap, Period, ScheduleData } from "../types";

export const WEEKDAY_CN = ["一", "二", "三", "四", "五", "六", "日"];

export function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function parseIsoDate(s: string): Date {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y || 2026, (m || 9) - 1, d || 7);
}

export function addDays(d: Date, days: number): Date {
  const n = new Date(d.getFullYear(), d.getMonth(), d.getDate() + days);
  return n;
}

export function isoWeekday(d: Date): number {
  const w = d.getDay();
  return w === 0 ? 7 : w;
}

export function weekOf(day: Date, start: Date): number {
  const ms = day.setHours(0, 0, 0, 0) - new Date(start).setHours(0, 0, 0, 0);
  return Math.floor(ms / 86400000 / 7) + 1;
}

export function semesterStartDate(schedule: ScheduleData | null): Date {
  return parseIsoDate(schedule?.meta.semester.start || "2026-09-07");
}

export function minToText(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function hhmmToMinutes(text: string): number {
  const [h, m] = text.trim().split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return 0;
  return h * 60 + m;
}

export function humanDelta(minutes: number): string {
  if (minutes < 1) return "不到 1 分钟";
  if (minutes < 60) return `${minutes} 分钟`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} 小时 ${m} 分` : `${h} 小时`;
}

export function segmentKey(c: Course): string {
  return `${c.lesson_id ?? "none"}:${c.day}:${c.start_period}:${c.end_period}`;
}

function inferPeriods(
  periods: Period[],
  startMin: number,
  endMin: number
): [number, number] {
  const valid = periods.filter((p) => p.no > 0);
  if (!valid.length) return [1, 2];
  const hits = valid
    .filter((p) => p.end > startMin && p.start < endMin)
    .map((p) => p.no);
  if (hits.length) return [Math.min(...hits), Math.max(...hits)];
  let best = valid[0];
  for (const p of valid) {
    if (Math.abs(p.start - startMin) < Math.abs(best.start - startMin)) best = p;
  }
  return [best.no, best.no];
}

export function coursesOn(
  schedule: ScheduleData | null,
  day: Date,
  overrides: OverridesMap
): Course[] {
  if (!schedule) return [];
  const start = semesterStartDate(schedule);
  const wk = weekOf(new Date(day), start);
  const wd = isoWeekday(day);
  const key = toIsoDate(day);
  const ov = overrides[key];
  const cancelled = new Set(ov?.cancelled || []);

  const items: Course[] = schedule.courses.filter(
    (c) => c.day === wd && c.weeks.includes(wk) && !cancelled.has(segmentKey(c))
  );

  (ov?.extra || []).forEach((ex, idx) => {
    const sMin = hhmmToMinutes(ex.start);
    const eMin = hhmmToMinutes(ex.end);
    const [sp, ep] = inferPeriods(schedule.periods, sMin, eMin);
    items.push({
      lesson_id: null,
      name: ex.name || "临时安排",
      teacher: ex.teacher || "",
      room: ex.room || "",
      building: "",
      campus: "",
      day: wd,
      start_period: sp,
      end_period: ep,
      start: sMin,
      end: eMin,
      weeks: [wk],
      weeks_text: `第${wk}周（临时）`,
      credits: null,
      type: "临时",
      color: "#64748B",
      extra: true,
      extra_idx: idx,
    });
  });

  items.sort((a, b) => a.start - b.start);
  return items;
}

export function weekRangeText(schedule: ScheduleData | null, week: number): string {
  const monday = addDays(semesterStartDate(schedule), (week - 1) * 7);
  const sunday = addDays(monday, 6);
  const m1 = monday.getMonth() + 1;
  const d1 = monday.getDate();
  const m2 = sunday.getMonth() + 1;
  const d2 = sunday.getDate();
  return m1 === m2 ? `${m1}/${d1}–${d2}` : `${m1}/${d1}–${m2}/${d2}`;
}

export function semesterShort(name: string): string {
  const m = name.match(/(\d{2}-\d{2}).*?第\s*(\d)\s*学期/);
  return m ? `${m[1]}-${m[2]}` : name;
}
