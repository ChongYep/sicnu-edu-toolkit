import React, { useState } from "react";
import { Ban, CalendarPlus, Trash2, X } from "lucide-react";
import type { Course, ExtraCourse } from "../types";
import { minToText } from "../utils/schedule";

interface CourseDetailProps {
  course: Course;
  dayIso: string;
  onClose: () => void;
  onToggleCancel: (dayIso: string, course: Course) => void;
  onRemoveExtra: (dayIso: string, idx: number) => void;
}

export const CourseDetailModal: React.FC<CourseDetailProps> = ({
  course,
  dayIso,
  onClose,
  onToggleCancel,
  onRemoveExtra,
}) => (
  <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-xs">
    <div className="w-full max-w-xs rounded-2xl border border-slate-200 bg-white p-4 shadow-xl dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="h-3 w-3 rounded-full" style={{ backgroundColor: course.color }} />
          <h3 className="text-sm font-bold leading-snug">{course.name}</h3>
        </div>
        <button
          onClick={onClose}
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-3 space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
        <div>日期：{dayIso}</div>
        <div>
          时间：{minToText(course.start)}–{minToText(course.end)}（第{course.start_period}–
          {course.end_period}节）
        </div>
        {course.room && (
          <div>
            地点：{course.campus ? `${course.campus} ` : ""}
            {course.room}
          </div>
        )}
        {course.teacher && <div>教师：{course.teacher}</div>}
        {course.weeks_text && <div>周次：{course.weeks_text}</div>}
        {course.type && <div>类别：{course.type}</div>}
      </div>

      <div className="mt-4 flex justify-end gap-2">
        {course.extra && course.extra_idx !== null ? (
          <button
            onClick={() => {
              onRemoveExtra(dayIso, course.extra_idx!);
              onClose();
            }}
            className="inline-flex items-center gap-1 rounded-xl bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
          >
            <Trash2 className="h-3.5 w-3.5" />
            删除该临时安排
          </button>
        ) : (
          <button
            onClick={() => {
              onToggleCancel(dayIso, course);
              onClose();
            }}
            className="inline-flex items-center gap-1 rounded-xl bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
          >
            <Ban className="h-3.5 w-3.5" />
            当天停课（仅隐藏当日）
          </button>
        )}
      </div>
    </div>
  </div>
);

interface AddExtraProps {
  dayIso: string;
  onClose: () => void;
  onSubmit: (dayIso: string, extra: ExtraCourse) => void;
}

export const AddExtraModal: React.FC<AddExtraProps> = ({ dayIso, onClose, onSubmit }) => {
  const [name, setName] = useState("");
  const [room, setRoom] = useState("");
  const [teacher, setTeacher] = useState("");
  const [start, setStart] = useState("19:00");
  const [end, setEnd] = useState("20:30");

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-xs">
      <div className="w-full max-w-xs rounded-2xl border border-slate-200 bg-white p-4 shadow-xl dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-bold">
            <CalendarPlus className="h-4 w-4 text-blue-600" />
            添加临时安排（{dayIso}）
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 space-y-2.5 text-xs">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="日程或补课名称 *"
            className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              value={room}
              onChange={(e) => setRoom(e.target.value)}
              placeholder="地点 / 教室"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              value={teacher}
              onChange={(e) => setTeacher(e.target.value)}
              placeholder="备注 / 教师"
              className="rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-[11px] text-slate-500">开始时间</label>
              <input
                value={start}
                onChange={(e) => setStart(e.target.value)}
                placeholder="19:00"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-500">结束时间</label>
              <input
                value={end}
                onChange={(e) => setEnd(e.target.value)}
                placeholder="20:30"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
          </div>
        </div>

        <div className="mt-4 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-xl px-3 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-100"
          >
            取消
          </button>
          <button
            disabled={!name.trim()}
            onClick={() => {
              onSubmit(dayIso, { name: name.trim(), room, teacher, start, end });
              onClose();
            }}
            className="rounded-xl bg-blue-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            保存安排
          </button>
        </div>
      </div>
    </div>
  );
};
