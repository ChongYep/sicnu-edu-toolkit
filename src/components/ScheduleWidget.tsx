import React, { useEffect, useMemo, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import {
  ChevronLeft,
  ChevronRight,
  FileDown,
  LogIn,
  Minus,
  Pin,
  PinOff,
  RefreshCw,
  Settings,
  X,
} from "lucide-react";
import { api } from "../api";
import type { Course, WidgetSnapshotDto } from "../types";
import {
  semesterShort,
  semesterStartDate,
  weekOf,
  weekRangeText,
  WEEKDAY_CN,
} from "../utils/schedule";
import { AddExtraModal, CourseDetailModal } from "./CourseModal";
import { CookieDialog } from "./CookieDialog";
import { TodayView } from "./TodayView";
import { WeekView } from "./WeekView";

export const ScheduleWidget: React.FC = () => {
  const [snap, setSnap] = useState<WidgetSnapshotDto | null>(null);
  const [viewWeek, setViewWeek] = useState<number>(1);
  const [now, setNow] = useState<Date>(() => new Date());
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [cookieDialogOpen, setCookieDialogOpen] = useState(false);
  const [detailTarget, setDetailTarget] = useState<{ course: Course; dayIso: string } | null>(null);
  const [addTargetDay, setAddTargetDay] = useState<string | null>(null);

  useEffect(() => {
    api.getWidgetState().then((d) => {
      setSnap(d);
      if (d.schedule) {
        const curW = Math.max(
          1,
          Math.min(
            d.schedule.meta.semester.total_weeks || 20,
            weekOf(new Date(), semesterStartDate(d.schedule))
          )
        );
        setViewWeek(curW);
      }
    });

    const unlistenPromise = listen<WidgetSnapshotDto>("widget-updated", (e) => {
      setSnap(e.payload);
    });

    const timer = setInterval(() => setNow(new Date()), 30000);
    return () => {
      clearInterval(timer);
      unlistenPromise.then((fn) => fn());
    };
  }, []);

  const currentWeek = useMemo(() => {
    if (!snap?.schedule) return 1;
    const total = snap.schedule.meta.semester.total_weeks || 20;
    return Math.max(1, Math.min(total, weekOf(new Date(now), semesterStartDate(snap.schedule))));
  }, [snap?.schedule, now]);

  const totalWeeks = snap?.schedule?.meta.semester.total_weeks || snap?.config.semester.total_weeks || 20;
  const prefs = snap?.prefs || { view: "today", opacity: 1.0, topmost: true, theme: "light" };
  const isDark = prefs.theme === "dark";
  const isPastel = prefs.theme === "pastel";
  const nowMinutes = now.getHours() * 60 + now.getMinutes();

  const updatePrefs = (patch: Partial<typeof prefs>, autostart?: boolean) => {
    const next = { ...prefs, ...patch };
    api.updateWidgetPrefs(next, autostart).then(setSnap);
  };

  const syncBadge = useMemo(() => {
    if (!snap) return { cls: "bg-slate-400", text: "加载中" };
    if (snap.login_open) return { cls: "bg-amber-400", text: "等待登录" };
    if (snap.busy) return { cls: "bg-blue-500 animate-pulse", text: "同步中" };
    if (snap.status === "expired") return { cls: "bg-rose-500", text: "登录已过期" };
    if (snap.status === "error") return { cls: "bg-amber-500", text: snap.error || "同步失败" };
    if (!snap.last_sync) return { cls: "bg-slate-400", text: "未同步" };
    return { cls: "bg-emerald-500", text: "已同步" };
  }, [snap]);

  const shellClass = isDark
    ? "border-slate-700/80 bg-slate-900/95 text-slate-100"
    : isPastel
    ? "border-indigo-200/80 bg-gradient-to-br from-rose-50/95 via-sky-50/95 to-indigo-50/95 text-slate-900"
    : "border-slate-200/90 bg-white/95 text-slate-900";

  return (
    <div
      style={{ opacity: Math.max(0.45, Math.min(1, prefs.opacity || 1)) }}
      className={`flex h-screen w-screen flex-col overflow-hidden rounded-2xl border shadow-2xl ${shellClass} ${
        isDark ? "dark" : ""
      }`}
    >
      {/* Draggable header bar */}
      <div
        data-tauri-drag-region
        onDoubleClick={() => updatePrefs({ view: prefs.view === "week" ? "today" : "week" })}
        className={`flex items-center justify-between gap-2 border-b px-3.5 py-2.5 ${
          isDark ? "border-slate-800" : "border-slate-200/70"
        }`}
      >
        <div data-tauri-drag-region className="flex min-w-0 items-center gap-2">
          <div className="min-w-0">
            <div data-tauri-drag-region className="flex items-center gap-1.5 text-sm font-bold leading-none">
              <span data-tauri-drag-region>
                {prefs.view === "week" ? `第 ${viewWeek} 周` : `周${WEEKDAY_CN[(now.getDay() + 6) % 7]}`}
              </span>
              <span
                title={syncBadge.text}
                className={`inline-block h-2 w-2 rounded-full ${syncBadge.cls}`}
              />
            </div>
            <div
              data-tauri-drag-region
              className={`mt-1 truncate text-[11px] ${isDark ? "text-slate-400" : "text-slate-500"}`}
            >
              {prefs.view === "week"
                ? `${weekRangeText(snap?.schedule || null, viewWeek)} · ${semesterShort(
                    snap?.config.semester.name || ""
                  )}`
                : `${now.getMonth() + 1}月${now.getDate()}日 · 第 ${currentWeek} 周`}
            </div>
          </div>
        </div>

        {/* Right toolbar */}
        <div className="flex shrink-0 items-center gap-1">
          {prefs.view === "week" && (
            <div className="mr-1 flex items-center gap-0.5">
              <button
                onClick={() => setViewWeek((w) => Math.max(1, w - 1))}
                className="rounded-lg p-1 hover:bg-slate-200/70 dark:hover:bg-slate-800"
                title="上一周"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </button>
              {viewWeek !== currentWeek && (
                <button
                  onClick={() => setViewWeek(currentWeek)}
                  className="rounded-lg px-1.5 py-0.5 text-[10px] font-semibold text-blue-600 hover:bg-blue-50 dark:text-blue-400 dark:hover:bg-slate-800"
                >
                  本周
                </button>
              )}
              <button
                onClick={() => setViewWeek((w) => Math.min(totalWeeks, w + 1))}
                className="rounded-lg p-1 hover:bg-slate-200/70 dark:hover:bg-slate-800"
                title="下一周"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {/* View toggle */}
          <div
            className={`flex rounded-lg p-0.5 text-[11px] font-semibold ${
              isDark ? "bg-slate-800" : "bg-slate-100"
            }`}
          >
            <button
              onClick={() => updatePrefs({ view: "today" })}
              className={`rounded-md px-2 py-0.5 transition ${
                prefs.view !== "week"
                  ? isDark
                    ? "bg-slate-700 text-white"
                    : "bg-white text-blue-600 shadow-2xs"
                  : "opacity-65 hover:opacity-100"
              }`}
            >
              今日
            </button>
            <button
              onClick={() => updatePrefs({ view: "week" })}
              className={`rounded-md px-2 py-0.5 transition ${
                prefs.view === "week"
                  ? isDark
                    ? "bg-slate-700 text-white"
                    : "bg-white text-blue-600 shadow-2xs"
                  : "opacity-65 hover:opacity-100"
              }`}
            >
              整周
            </button>
          </div>

          {/* Open PDF Exporter */}
          <button
            onClick={() => api.openExporterWindow()}
            title="打开教务高清 PDF 导出工具"
            className="ml-0.5 inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-blue-700"
          >
            <FileDown className="h-3.5 w-3.5" />
            PDF
          </button>

          {/* Sync now */}
          <button
            onClick={() => api.syncSchedule().then(setSnap)}
            disabled={snap?.busy}
            title="立即同步课表"
            className="rounded-lg p-1.5 opacity-75 hover:bg-slate-200/70 hover:opacity-100 dark:hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${snap?.busy ? "animate-spin text-blue-500" : ""}`} />
          </button>

          {/* Settings popover button */}
          <button
            onClick={() => setSettingsOpen((o) => !o)}
            title="设置与登录"
            className={`rounded-lg p-1.5 hover:bg-slate-200/70 dark:hover:bg-slate-800 ${
              settingsOpen ? "bg-blue-50 text-blue-600 dark:bg-slate-800 dark:text-blue-400" : "opacity-75"
            }`}
          >
            <Settings className="h-3.5 w-3.5" />
          </button>

          <button
            onClick={() => getCurrentWindow().hide()}
            title="隐藏到托盘"
            className="rounded-lg p-1.5 opacity-60 hover:bg-slate-200/70 hover:opacity-100 dark:hover:bg-slate-800"
          >
            <Minus className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Settings Drawer */}
      {settingsOpen && snap && (
        <div
          className={`border-b px-3.5 py-2.5 text-xs ${
            isDark ? "border-slate-800 bg-slate-900/95" : "border-slate-200/80 bg-slate-50/90"
          }`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => {
                setSettingsOpen(false);
                api.startScheduleLogin().then(setSnap);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-blue-700"
            >
              <LogIn className="h-3.5 w-3.5" />
              小窗内登录教务
            </button>
            <button
              onClick={() => {
                setSettingsOpen(false);
                setCookieDialogOpen(true);
              }}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
            >
              粘贴 Cookie
            </button>
            <button
              onClick={() => updatePrefs({ topmost: !prefs.topmost })}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
            >
              {prefs.topmost ? <Pin className="h-3.5 w-3.5 text-blue-600" /> : <PinOff className="h-3.5 w-3.5" />}
              {prefs.topmost ? "已置顶" : "未置顶"}
            </button>
            <button
              onClick={() => api.quitApp()}
              className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
            >
              <X className="h-3.5 w-3.5" /> 退出程序
            </button>
          </div>

          <div className="mt-2.5 flex flex-wrap items-center gap-3">
            {/* Theme pills */}
            <div className="flex items-center gap-1">
              <span className="text-[11px] opacity-70">主题:</span>
              {(["light", "pastel", "dark"] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => updatePrefs({ theme: t })}
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                    prefs.theme === t
                      ? "bg-blue-600 text-white"
                      : "bg-slate-200/70 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                  }`}
                >
                  {t === "light" ? "明亮" : t === "pastel" ? "淡彩" : "深色"}
                </button>
              ))}
            </div>

            {/* Opacity slider */}
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] opacity-70">透明:</span>
              <input
                type="range"
                min={55}
                max={100}
                value={Math.round((prefs.opacity || 1) * 100)}
                onChange={(e) => updatePrefs({ opacity: Number(e.target.value) / 100 })}
                className="w-20 accent-blue-600"
              />
            </div>

            {/* Autostart */}
            <label className="inline-flex cursor-pointer items-center gap-1 text-[11px]">
              <input
                type="checkbox"
                checked={snap.autostart}
                onChange={(e) => updatePrefs({}, e.target.checked)}
                className="accent-blue-600"
              />
              开机自启
            </label>
          </div>

          {snap.semesters.length > 0 && (
            <div className="mt-2 flex items-center gap-2">
              <span className="text-[11px] opacity-70">学期:</span>
              <select
                value={snap.config.semester.id}
                onChange={(e) => api.selectSemester(Number(e.target.value)).then(setSnap)}
                className="flex-1 rounded-lg border border-slate-300 bg-white px-2 py-1 text-[11px] dark:border-slate-700 dark:bg-slate-800"
              >
                {snap.semesters.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}

      {/* Error banner */}
      {snap?.error && (
        <div className="flex items-center justify-between bg-rose-500/15 px-3.5 py-1.5 text-[11px] text-rose-600 dark:text-rose-300">
          <span className="truncate">{snap.error}</span>
          <button
            onClick={() => api.startScheduleLogin().then(setSnap)}
            className="ml-2 shrink-0 font-semibold underline"
          >
            去登录
          </button>
        </div>
      )}

      {/* Main Content */}
      {prefs.view === "week" ? (
        <WeekView
          schedule={snap?.schedule || null}
          overrides={snap?.overrides || {}}
          week={viewWeek}
          currentWeek={currentWeek}
          theme={prefs.theme}
          nowMinutes={nowMinutes}
          today={now}
          onSelectCourse={(course, dayIso) => setDetailTarget({ course, dayIso })}
          onAddExtra={(dayIso) => setAddTargetDay(dayIso)}
        />
      ) : (
        <TodayView
          schedule={snap?.schedule || null}
          overrides={snap?.overrides || {}}
          theme={prefs.theme}
          nowMinutes={nowMinutes}
          today={now}
          onSelectCourse={(course, dayIso) => setDetailTarget({ course, dayIso })}
          onAddExtra={(dayIso) => setAddTargetDay(dayIso)}
        />
      )}

      {/* Footer meta */}
      <div
        className={`flex items-center justify-between border-t px-3.5 py-1.5 text-[10px] ${
          isDark ? "border-slate-800 text-slate-500" : "border-slate-200/70 text-slate-400"
        }`}
      >
        <span>
          {snap?.schedule?.meta.student.name
            ? `${snap.schedule.meta.student.name} · ${snap.schedule.meta.student.id}`
            : "川师教务工具箱 v2.0 (Tauri)"}
        </span>
        <span>{syncBadge.text}</span>
      </div>

      {/* Modals */}
      {detailTarget && (
        <CourseDetailModal
          course={detailTarget.course}
          dayIso={detailTarget.dayIso}
          onClose={() => setDetailTarget(null)}
          onToggleCancel={(dayIso, course) => api.toggleCancelCourse(dayIso, course).then(setSnap)}
          onRemoveExtra={(dayIso, idx) => api.removeExtraCourse(dayIso, idx).then(setSnap)}
        />
      )}
      {addTargetDay && (
        <AddExtraModal
          dayIso={addTargetDay}
          onClose={() => setAddTargetDay(null)}
          onSubmit={(dayIso, extra) => api.addExtraCourse(dayIso, extra).then(setSnap)}
        />
      )}
      {cookieDialogOpen && (
        <CookieDialog
          onClose={() => setCookieDialogOpen(false)}
          onSave={(cookie) => api.saveManualCookie(cookie).then(setSnap)}
        />
      )}
    </div>
  );
};
