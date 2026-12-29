import React from "react";
import type { Course, OverridesMap, ScheduleData } from "../types";
import {
  addDays,
  coursesOn,
  minToText,
  semesterStartDate,
  toIsoDate,
  WEEKDAY_CN,
} from "../utils/schedule";

interface Props {
  schedule: ScheduleData | null;
  overrides: OverridesMap;
  week: number;
  currentWeek: number;
  theme: string;
  nowMinutes: number;
  today: Date;
  onSelectCourse: (course: Course, dayIso: string) => void;
  onAddExtra: (dayIso: string) => void;
}

const TOTAL_PERIODS = 14;
const ROW_H = 34;

export const WeekView: React.FC<Props> = ({
  schedule,
  overrides,
  week,
  currentWeek,
  theme,
  nowMinutes,
  today,
  onSelectCourse,
  onAddExtra,
}) => {
  const isDark = theme === "dark";
  const start = semesterStartDate(schedule);
  const monday = addDays(start, (week - 1) * 7);
  const todayIso = toIsoDate(today);

  const days = Array.from({ length: 7 }, (_, i) => {
    const d = addDays(monday, i);
    return {
      date: d,
      iso: toIsoDate(d),
      wdLabel: WEEKDAY_CN[i],
      dateLabel: `${d.getMonth() + 1}/${d.getDate()}`,
      isToday: toIsoDate(d) === todayIso,
      courses: coursesOn(schedule, d, overrides),
    };
  });

  // Compute current time indicator position if viewing current week
  let timeTop: number | null = null;
  if (week === currentWeek && schedule?.periods?.length) {
    const sorted = [...schedule.periods].filter((p) => p.no > 0).sort((a, b) => a.no - b.no);
    if (sorted.length > 0) {
      for (const p of sorted) {
        if (nowMinutes >= p.start && nowMinutes <= p.end) {
          const frac = (nowMinutes - p.start) / Math.max(1, p.end - p.start);
          timeTop = (p.no - 1 + frac) * ROW_H;
          break;
        }
      }
      if (timeTop === null && nowMinutes > sorted[0].start && nowMinutes < sorted[sorted.length - 1].end) {
        const nextP = sorted.find((p) => p.start > nowMinutes);
        if (nextP) {
          timeTop = (nextP.no - 1) * ROW_H;
        }
      }
    }
  }

  return (
    <div className="flex flex-1 flex-col overflow-hidden px-3 py-2">
      {/* Header row */}
      <div className="grid grid-cols-[32px_repeat(7,1fr)] gap-1 pb-1.5">
        <div />
        {days.map((d) => (
          <button
            key={d.iso}
            onClick={() => onAddExtra(d.iso)}
            title="点击为该日添加临时安排"
            className={`flex flex-col items-center rounded-xl py-1 transition ${
              d.isToday
                ? isDark
                  ? "bg-blue-600/30 text-blue-300"
                  : "bg-blue-600 text-white"
                : isDark
                ? "text-slate-300 hover:bg-slate-800"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <span className="text-[10px] font-bold">周{d.wdLabel}</span>
            <span className="text-[10px] opacity-80">{d.dateLabel}</span>
          </button>
        ))}
      </div>

      {/* Scrollable grid */}
      <div className="relative flex-1 overflow-y-auto pr-1">
        <div
          className="relative grid grid-cols-[32px_repeat(7,1fr)] gap-1"
          style={{ height: TOTAL_PERIODS * ROW_H }}
        >
          {/* Period labels column */}
          <div className="relative">
            {Array.from({ length: TOTAL_PERIODS }, (_, i) => (
              <div
                key={i}
                style={{ height: ROW_H }}
                className={`flex items-center justify-center text-[10px] font-semibold ${
                  isDark ? "text-slate-500" : "text-slate-400"
                }`}
              >
                {i + 1}
              </div>
            ))}
          </div>

          {/* 7 day columns */}
          {days.map((d) => (
            <div
              key={d.iso}
              className={`relative rounded-xl border ${
                d.isToday
                  ? isDark
                    ? "border-blue-500/35 bg-blue-500/5"
                    : "border-blue-200/80 bg-blue-50/40"
                  : isDark
                  ? "border-slate-800/70 bg-slate-900/20"
                  : "border-slate-200/50 bg-white/40"
              }`}
            >
              {/* Period horizontal guide lines (including lunch/evening emphasis at 4, 8, 10) */}
              {Array.from({ length: TOTAL_PERIODS - 1 }, (_, i) => {
                const pNo = i + 1;
                const major = pNo === 4 || pNo === 8 || pNo === 10;
                return (
                  <div
                    key={pNo}
                    style={{ top: pNo * ROW_H }}
                    className={`pointer-events-none absolute inset-x-0 border-t ${
                      major
                        ? isDark
                          ? "border-slate-600/70"
                          : "border-slate-300/80"
                        : isDark
                        ? "border-slate-800/60"
                        : "border-slate-200/50"
                    }`}
                  />
                );
              })}

              {/* Courses */}
              {d.courses.map((c, idx) => {
                const sp = Math.max(1, Math.min(TOTAL_PERIODS, c.start_period || 1));
                const ep = Math.max(sp, Math.min(TOTAL_PERIODS, c.end_period || sp));
                const top = (sp - 1) * ROW_H + 2;
                const height = (ep - sp + 1) * ROW_H - 4;

                return (
                  <button
                    key={`${c.name}-${idx}`}
                    onClick={() => onSelectCourse(c, d.iso)}
                    title={`${c.name}\n${minToText(c.start)}–${minToText(c.end)} ${c.room}`}
                    style={{
                      top,
                      height,
                      backgroundColor: `${c.color}20`,
                      borderColor: `${c.color}88`,
                    }}
                    className="absolute inset-x-0.5 flex flex-col justify-between overflow-hidden rounded-lg border px-1.5 py-1 text-left transition hover:brightness-95"
                  >
                    <div
                      className="line-clamp-2 text-[10.5px] font-bold leading-tight"
                      style={{ color: isDark ? "#F8FAFC" : "#0F172A" }}
                    >
                      {c.name}
                    </div>
                    {height >= 42 && (
                      <div
                        className="truncate text-[9.5px] opacity-80"
                        style={{ color: isDark ? "#CBD5E1" : "#334155" }}
                      >
                        {c.room || c.teacher}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          ))}

          {/* Current time red line */}
          {timeTop !== null && (
            <div
              style={{ top: timeTop }}
              className="pointer-events-none absolute left-8 right-0 z-20 flex items-center"
            >
              <span className="-ml-1 h-2 w-2 rounded-full bg-rose-500" />
              <div className="h-0.5 flex-1 bg-rose-500/85" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
