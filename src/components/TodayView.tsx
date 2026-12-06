import React from "react";
import { Clock, MapPin, Plus, User } from "lucide-react";
import type { Course, OverridesMap, ScheduleData } from "../types";
import {
  addDays,
  coursesOn,
  humanDelta,
  minToText,
  toIsoDate,
  WEEKDAY_CN,
} from "../utils/schedule";

interface Props {
  schedule: ScheduleData | null;
  overrides: OverridesMap;
  theme: string;
  nowMinutes: number;
  today: Date;
  onSelectCourse: (course: Course, dayIso: string) => void;
  onAddExtra: (dayIso: string) => void;
}

export const TodayView: React.FC<Props> = ({
  schedule,
  overrides,
  theme,
  nowMinutes,
  today,
  onSelectCourse,
  onAddExtra,
}) => {
  const isDark = theme === "dark";
  const todayIso = toIsoDate(today);
  const tomorrow = addDays(today, 1);
  const tomorrowIso = toIsoDate(tomorrow);

  const todayCourses = coursesOn(schedule, today, overrides);
  const tomorrowCourses = coursesOn(schedule, tomorrow, overrides);

  const dayDots = Array.from({ length: 7 }, (_, i) => {
    const mondayOffset = ((today.getDay() + 6) % 7) * -1;
    const d = addDays(today, mondayOffset + i);
    return {
      label: WEEKDAY_CN[i],
      isToday: toIsoDate(d) === todayIso,
      courses: coursesOn(schedule, d, overrides),
    };
  });

  if (!schedule) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center">
        <div
          className={`flex h-12 w-12 items-center justify-center rounded-2xl ${
            isDark ? "bg-slate-800 text-blue-400" : "bg-blue-50 text-blue-600"
          }`}
        >
          <Clock className="h-6 w-6" />
        </div>
        <div className={`text-sm font-semibold ${isDark ? "text-slate-100" : "text-slate-800"}`}>
          尚未同步课表
        </div>
        <p className={`text-xs leading-relaxed ${isDark ? "text-slate-400" : "text-slate-500"}`}>
          点击右上角设置按钮登录教务系统或粘贴 Cookie，即可自动拉取今日与整周课表。
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-1 flex-col gap-3 overflow-y-auto px-3.5 py-2">
      {todayCourses.length === 0 ? (
        <div
          className={`flex flex-col items-center justify-center rounded-2xl border px-4 py-8 text-center ${
            isDark
              ? "border-slate-700/60 bg-slate-800/40 text-slate-300"
              : "border-slate-200/80 bg-white/75 text-slate-600"
          }`}
        >
          <div className="text-sm font-semibold">今天没有安排课程</div>
          <div className={`mt-1 text-xs ${isDark ? "text-slate-400" : "text-slate-400"}`}>
            好好休息或自由安排时间吧
          </div>
          <button
            onClick={() => onAddExtra(todayIso)}
            className="mt-3 inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            添加今日临时安排
          </button>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          {todayCourses.map((c, idx) => {
            const active = nowMinutes >= c.start && nowMinutes < c.end;
            const past = nowMinutes >= c.end;
            const upcomingSoon = !active && !past && c.start - nowMinutes <= 45;
            const progress = active
              ? Math.max(0, Math.min(100, ((nowMinutes - c.start) / Math.max(1, c.end - c.start)) * 100))
              : 0;

            return (
              <button
                key={`${c.name}-${idx}`}
                onClick={() => onSelectCourse(c, todayIso)}
                className={`group relative w-full overflow-hidden rounded-2xl border p-3 text-left transition-all ${
                  active
                    ? isDark
                      ? "border-blue-500/80 bg-slate-800/90 shadow-md"
                      : "border-blue-400 bg-white shadow-sm"
                    : isDark
                    ? "border-slate-700/60 bg-slate-800/65 hover:border-slate-600"
                    : "border-slate-200/80 bg-white/85 hover:border-slate-300"
                } ${past ? "opacity-55" : ""}`}
              >
                <span
                  className="absolute bottom-2.5 left-1.5 top-2.5 w-1 rounded-full"
                  style={{ backgroundColor: c.color }}
                />
                <div className="pl-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div
                      className={`text-[13px] font-bold leading-snug ${
                        isDark ? "text-slate-100" : "text-slate-900"
                      }`}
                    >
                      {c.name}
                    </div>
                    {active && (
                      <span className="shrink-0 rounded-full bg-blue-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                        上课中 · 剩 {humanDelta(c.end - nowMinutes)}
                      </span>
                    )}
                    {upcomingSoon && (
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          isDark
                            ? "bg-amber-500/20 text-amber-300"
                            : "bg-amber-50 text-amber-700"
                        }`}
                      >
                        {humanDelta(c.start - nowMinutes)}后开始
                      </span>
                    )}
                  </div>

                  <div
                    className={`mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] ${
                      isDark ? "text-slate-300" : "text-slate-500"
                    }`}
                  >
                    <span className="inline-flex items-center gap-1 font-medium">
                      <Clock className="h-3 w-3 opacity-75" />
                      {minToText(c.start)}–{minToText(c.end)}（第{c.start_period}–{c.end_period}节）
                    </span>
                    {c.room && (
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3 w-3 opacity-75" />
                        {c.room}
                      </span>
                    )}
                    {c.teacher && (
                      <span className="inline-flex items-center gap-1">
                        <User className="h-3 w-3 opacity-75" />
                        {c.teacher}
                      </span>
                    )}
                  </div>

                  {active && (
                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{ width: `${progress}%`, backgroundColor: c.color }}
                      />
                    </div>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* 本周概览课点 */}
      <div
        className={`rounded-2xl border p-2.5 ${
          isDark
            ? "border-slate-700/60 bg-slate-800/55"
            : "border-slate-200/80 bg-white/75"
        }`}
      >
        <div className="mb-1.5 flex items-center justify-between">
          <span className={`text-[11px] font-semibold ${isDark ? "text-slate-300" : "text-slate-600"}`}>
            本周课表概览
          </span>
          <button
            onClick={() => onAddExtra(todayIso)}
            className="inline-flex items-center gap-0.5 text-[11px] font-medium text-blue-600 hover:underline dark:text-blue-400"
          >
            <Plus className="h-3 w-3" /> 加临时课
          </button>
        </div>
        <div className="grid grid-cols-7 gap-1">
          {dayDots.map((d) => (
            <div
              key={d.label}
              className={`flex flex-col items-center rounded-xl py-1.5 ${
                d.isToday
                  ? isDark
                    ? "bg-blue-500/20 text-blue-300"
                    : "bg-blue-50 text-blue-700"
                  : isDark
                  ? "text-slate-400"
                  : "text-slate-500"
              }`}
            >
              <span className="text-[10px] font-semibold">{d.label}</span>
              <div className="mt-1 flex min-h-3 flex-wrap justify-center gap-0.5 px-1">
                {d.courses.slice(0, 5).map((c, idx) => (
                  <span
                    key={idx}
                    className="h-1.5 w-1.5 rounded-full"
                    style={{ backgroundColor: c.color }}
                    title={c.name}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 明日预告 */}
      <div
        className={`rounded-2xl border px-3 py-2.5 ${
          isDark
            ? "border-slate-700/60 bg-slate-800/45"
            : "border-slate-200/80 bg-white/70"
        }`}
      >
        <div className="flex items-center justify-between">
          <span className={`text-[11px] font-semibold ${isDark ? "text-slate-300" : "text-slate-600"}`}>
            明日预告（{tomorrow.getMonth() + 1}/{tomorrow.getDate()} 周{WEEKDAY_CN[(tomorrow.getDay() + 6) % 7]}）
          </span>
          <span className={`text-[11px] ${isDark ? "text-slate-400" : "text-slate-400"}`}>
            {tomorrowCourses.length} 节安排
          </span>
        </div>
        {tomorrowCourses.length > 0 ? (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {tomorrowCourses.map((c, i) => (
              <button
                key={i}
                onClick={() => onSelectCourse(c, tomorrowIso)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] transition ${
                  isDark
                    ? "bg-slate-700/60 text-slate-200 hover:bg-slate-700"
                    : "bg-slate-100/90 text-slate-700 hover:bg-slate-200/80"
                }`}
              >
                <span className="h-2 w-2 rounded-full" style={{ backgroundColor: c.color }} />
                <span className="max-w-36 truncate font-medium">{c.name}</span>
                <span className="opacity-65">{minToText(c.start)}</span>
              </button>
            ))}
          </div>
        ) : (
          <div className={`mt-1 text-[11px] ${isDark ? "text-slate-500" : "text-slate-400"}`}>
            明天无课，提前祝好心情
          </div>
        )}
      </div>
    </div>
  );
};
