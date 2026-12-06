import React, { useState } from "react";
import { KeyRound, X } from "lucide-react";

interface Props {
  onClose: () => void;
  onSave: (cookie: string) => void;
}

export const CookieDialog: React.FC<Props> = ({ onClose, onSave }) => {
  const [val, setVal] = useState("");
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-xs">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-4 shadow-xl dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-bold">
            <KeyRound className="h-4 w-4 text-blue-600" />
            手动粘贴 jwcxk Cookie
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100">
            <X className="h-4 w-4" />
          </button>
        </div>
        <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">
          从浏览器 DevTools 复制 `jwcxk.sicnu.edu.cn` 请求头中的 `SESSION=...` 粘贴到下方：
        </p>
        <textarea
          rows={3}
          value={val}
          onChange={(e) => setVal(e.target.value)}
          placeholder="SESSION=..."
          className="mt-2.5 w-full rounded-xl border border-slate-300 bg-slate-50 p-2.5 text-xs outline-none focus:border-blue-500 dark:border-slate-700 dark:bg-slate-800"
        />
        <div className="mt-3 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-xl px-3 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-100"
          >
            取消
          </button>
          <button
            disabled={!val.trim()}
            onClick={() => {
              onSave(val.trim());
              onClose();
            }}
            className="rounded-xl bg-blue-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
          >
            保存并同步
          </button>
        </div>
      </div>
    </div>
  );
};
