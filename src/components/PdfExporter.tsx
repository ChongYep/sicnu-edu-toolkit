import React, { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  FileDown,
  FolderOpen,
  Globe,
  LogOut,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api } from "../api";
import type { LoginSuccessInfo, MfaMethod, ReportItem } from "../types";

function sanitizeFilename(name: string): string {
  return name.replace(/[\\/:*?"<>|]+/g, "_").trim();
}

export const PdfExporter: React.FC = () => {
  const [catalog, setCatalog] = useState<ReportItem[]>([]);
  const [outDir, setOutDir] = useState("");

  // Login states
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPwd, setShowPwd] = useState(false);
  const [remember, setRemember] = useState(true);
  const [captchaCode, setCaptchaCode] = useState("");
  const [captchaImg, setCaptchaImg] = useState<string | null>(null);
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginMsg, setLoginMsg] = useState<{ type: "info" | "ok" | "error"; text: string }>({
    type: "info",
    text: "",
  });

  // MFA states
  const [mfaVisible, setMfaVisible] = useState(false);
  const [mfaStudent, setMfaStudent] = useState("");
  const [mfaMethods, setMfaMethods] = useState<MfaMethod[]>([]);
  const [mfaType, setMfaType] = useState("4");
  const [mfaCode, setMfaCode] = useState("");
  const [trustDevice, setTrustDevice] = useState(true);
  const [countdown, setCountdown] = useState(0);

  // Authenticated workspace states
  const [sessionInfo, setSessionInfo] = useState<LoginSuccessInfo | null>(null);
  const [selectedId, setSelectedId] = useState("score_term");
  const [selectedTerm, setSelectedTerm] = useState("-1");
  const [orientMode, setOrientMode] = useState<"auto" | "portrait" | "landscape">("auto");
  const [filename, setFilename] = useState("");
  const [watermark, setWatermark] = useState(true);
  const [printBg, setPrintBg] = useState(true);
  const [autoOpen, setAutoOpen] = useState(true);
  const [exportBusy, setExportBusy] = useState(false);
  const [exportStatus, setExportStatus] = useState<{ type: "info" | "ok" | "error"; text: string }>({
    type: "info",
    text: "就绪：选择左侧文档后点击「导出为高清 PDF」即可生成（免 C-Lodop）。",
  });
  const [recentPdfs, setRecentPdfs] = useState<{ time: string; path: string; name: string }[]>([]);

  useEffect(() => {
    api.getExporterInit().then((init) => {
      setUsername(init.username);
      setPassword(init.password);
      setOutDir(init.default_out_dir);
      setCatalog(init.catalog);
      if (init.catalog.length > 0) {
        setSelectedId(init.catalog[0].id);
        setWatermark(init.catalog[0].watermark);
      }
    });
  }, []);

  useEffect(() => {
    if (countdown <= 0) return;
    const t = setTimeout(() => setCountdown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [countdown]);

  const currentItem = useMemo(
    () => catalog.find((c) => c.id === selectedId) || catalog[0] || null,
    [catalog, selectedId]
  );

  const groupedCatalog = useMemo(() => {
    const groups: { group: string; items: ReportItem[] }[] = [];
    for (const item of catalog) {
      const last = groups[groups.length - 1];
      if (last && last.group === item.group) {
        last.items.push(item);
      } else {
        groups.push({ group: item.group, items: [item] });
      }
    }
    return groups;
  }, [catalog]);

  useEffect(() => {
    if (!currentItem) return;
    setWatermark(currentItem.watermark);
    setOrientMode("auto");
  }, [currentItem?.id]);

  useEffect(() => {
    if (!currentItem || !sessionInfo) return;
    const uid = sessionInfo.username || "sicnu";
    const suffix = currentItem.uses_term && selectedTerm && selectedTerm !== "-1" ? `_${selectedTerm}` : "";
    setFilename(sanitizeFilename(`${uid}_${currentItem.name}${suffix}.pdf`));
  }, [currentItem, selectedTerm, sessionInfo]);

  const handleLoginSuccess = (info: LoginSuccessInfo) => {
    setSessionInfo(info);
    setMfaVisible(false);
    setCaptchaImg(null);
    setCaptchaCode("");
    setCountdown(0);
    setLoginMsg({ type: "info", text: "" });
    setSelectedTerm(info.default_term || "-1");
  };

  const handlePrimaryLogin = async () => {
    if (mfaVisible) {
      if (!mfaCode.trim()) {
        setLoginMsg({ type: "error", text: "请先点击「获取验证码」，并输入收到的验证码" });
        return;
      }
      setLoginBusy(true);
      setLoginMsg({ type: "info", text: "正在提交二次验证码并进入教务系统…" });
      try {
        const info = await api.casMfaSubmitCode(
          mfaType,
          mfaCode.trim(),
          trustDevice,
          username,
          password,
          remember
        );
        handleLoginSuccess(info);
      } catch (err) {
        setLoginMsg({ type: "error", text: String(err) });
      } finally {
        setLoginBusy(false);
      }
      return;
    }

    if (!username.trim() || !password) {
      setLoginMsg({ type: "error", text: "请输入学号和密码" });
      return;
    }
    setLoginBusy(true);
    setLoginMsg({ type: "info", text: "正在连接统一身份认证并进入教务平台…" });
    try {
      const res = await api.casLoginPassword(
        username.trim(),
        password,
        captchaImg ? captchaCode.trim() : "",
        remember
      );
      if (res.status === "ok") {
        handleLoginSuccess(res.info);
      } else if (res.status === "captcha") {
        if (!res.slider && res.image_base64) {
          setCaptchaImg(res.image_base64);
          setCaptchaCode("");
        }
        setLoginMsg({ type: "error", text: res.message });
      } else if (res.status === "mfa") {
        setCaptchaImg(null);
        setMfaMethods(res.methods);
        setMfaType(res.current_type || res.methods[0]?.id || "4");
        setMfaStudent(res.student_name);
        setMfaCode("");
        setCountdown(0);
        setMfaVisible(true);
        setLoginMsg({
          type: "info",
          text: `${res.message}；也可点下方「备用：浏览器窗口登录」扫码`,
        });
      }
    } catch (err) {
      setLoginMsg({ type: "error", text: String(err) });
    } finally {
      setLoginBusy(false);
    }
  };

  const handleBrowserLogin = async () => {
    setLoginBusy(true);
    setLoginMsg({ type: "info", text: "已弹出纯净 Edge 登录窗口，请在窗口中完成认证…" });
    try {
      const info = await api.casBrowserLogin(username.trim(), password, remember);
      handleLoginSuccess(info);
    } catch (err) {
      setLoginMsg({ type: "error", text: String(err) });
    } finally {
      setLoginBusy(false);
    }
  };

  const handleSendMfaCode = async () => {
    try {
      setLoginMsg({ type: "info", text: "正在发送动态验证码…" });
      const res = await api.casMfaSendCode(mfaType);
      setCountdown(res.countdown_sec);
      setLoginMsg({ type: "ok", text: res.message });
    } catch (err) {
      setLoginMsg({ type: "error", text: String(err) });
    }
  };

  const handleExport = async () => {
    if (!currentItem) return;
    let fname = sanitizeFilename(filename) || `教务报表_${Date.now()}.pdf`;
    if (!fname.toLowerCase().endsWith(".pdf")) fname += ".pdf";
    const sep = outDir.endsWith("\\") || outDir.endsWith("/") ? "" : "\\";
    const outPath = `${outDir}${sep}${fname}`;
    const landscape =
      orientMode === "auto" ? currentItem.landscape : orientMode === "landscape";

    setExportBusy(true);
    setExportStatus({ type: "info", text: `正在抓取「${currentItem.name}」并生成高清 PDF…` });
    try {
      const saved = await api.exportReportPdf({
        reportId: currentItem.id,
        term: currentItem.uses_term ? selectedTerm : "",
        outputPdf: outPath,
        landscape,
        watermark,
        printBg,
        autoOpen,
      });
      setExportStatus({ type: "ok", text: `导出成功：${saved}` });
      const nowStr = new Date().toTimeString().slice(0, 8);
      setRecentPdfs((prev) => [{ time: nowStr, path: saved, name: fname }, ...prev]);
    } catch (err) {
      setExportStatus({ type: "error", text: `导出失败：${String(err)}` });
    } finally {
      setExportBusy(false);
    }
  };

  if (!sessionInfo) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-100 p-6 text-slate-900">
        <div className="w-full max-w-[430px] rounded-2xl border border-slate-200 bg-white p-7 shadow-sm">
          <h1 className="text-xl font-bold text-slate-900">川师教务 PDF 导出工具</h1>
          <p className="mt-1 text-xs text-slate-500">
            直连 202.115.194.60 · 免装 C-Lodop · 一键导出高清 A4 PDF
          </p>

          <div className="mt-5 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                学号 / 统一身份认证账号
              </label>
              <input
                value={username}
                disabled={mfaVisible}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入学号，例如 2025000001"
                className="h-9 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 text-sm outline-none focus:border-blue-600 focus:bg-white disabled:opacity-60"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">密码</label>
              <div className="flex gap-1.5">
                <input
                  type={showPwd ? "text" : "password"}
                  value={password}
                  disabled={mfaVisible}
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handlePrimaryLogin()}
                  placeholder="统一身份认证密码"
                  className="h-9 flex-1 rounded-lg border border-slate-300 bg-slate-50 px-3 text-sm outline-none focus:border-blue-600 focus:bg-white disabled:opacity-60"
                />
                <button
                  type="button"
                  onClick={() => setShowPwd((s) => !s)}
                  className="flex h-9 w-12 items-center justify-center rounded-lg border border-slate-200 bg-slate-100 text-slate-600 hover:bg-slate-200"
                >
                  {showPwd ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {captchaImg && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  图形验证码（点击图片可刷新）
                </label>
                <div className="flex items-center gap-2">
                  <input
                    value={captchaCode}
                    onChange={(e) => setCaptchaCode(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handlePrimaryLogin()}
                    placeholder="请输入右侧验证码"
                    className="h-9 flex-1 rounded-lg border border-slate-300 bg-slate-50 px-3 text-sm outline-none focus:border-blue-600 focus:bg-white"
                  />
                  <button
                    type="button"
                    onClick={() => api.casRefreshCaptcha().then((img) => img && setCaptchaImg(img))}
                    className="h-9 w-28 overflow-hidden rounded-lg border border-slate-300 bg-white p-0.5"
                  >
                    <img
                      src={`data:image/png;base64,${captchaImg}`}
                      alt="captcha"
                      className="h-full w-full object-contain"
                    />
                  </button>
                </div>
              </div>
            )}

            {mfaVisible && (
              <div className="space-y-2.5 rounded-xl border border-blue-200 bg-blue-50 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1 text-xs font-bold text-blue-900">
                    <ShieldCheck className="h-4 w-4 text-blue-600" />
                    {mfaStudent ? `你好，${mfaStudent} · 需要二次认证` : "本次登录需要多因子二次认证"}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setMfaVisible(false);
                      setCountdown(0);
                      setLoginMsg({ type: "info", text: "" });
                      api.casLogout();
                    }}
                    className="text-xs font-semibold text-blue-600 hover:underline"
                  >
                    返回修改账号
                  </button>
                </div>

                <select
                  value={mfaType}
                  onChange={(e) => setMfaType(e.target.value)}
                  className="h-9 w-full rounded-lg border border-blue-200 bg-white px-2.5 text-sm outline-none focus:border-blue-600"
                >
                  {mfaMethods.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>

                <div className="flex gap-2">
                  <input
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && handlePrimaryLogin()}
                    placeholder="输入收到的动态验证码"
                    className="h-9 flex-1 rounded-lg border border-blue-200 bg-white px-3 text-sm outline-none focus:border-blue-600"
                  />
                  <button
                    type="button"
                    disabled={countdown > 0 || loginBusy}
                    onClick={handleSendMfaCode}
                    className="h-9 shrink-0 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-55"
                  >
                    {countdown > 0 ? `${countdown}s 后重发` : "获取验证码"}
                  </button>
                </div>

                <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-blue-900">
                  <input
                    type="checkbox"
                    checked={trustDevice}
                    onChange={(e) => setTrustDevice(e.target.checked)}
                    className="accent-blue-600"
                  />
                  信任此设备，下次登录免二次验证
                </label>
              </div>
            )}

            <label className="inline-flex cursor-pointer items-center gap-2 pt-0.5 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
                className="accent-blue-600"
              />
              本机加密记住账号和密码（DPAPI）
            </label>

            <button
              type="button"
              disabled={loginBusy}
              onClick={handlePrimaryLogin}
              className="w-full rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-700 disabled:bg-blue-300"
            >
              {loginBusy
                ? mfaVisible
                  ? "正在完成二次验证…"
                  : "正在登录教务系统…"
                : mfaVisible
                ? "完成验证并进入教务系统"
                : "账号密码登录"}
            </button>

            <button
              type="button"
              disabled={loginBusy}
              onClick={handleBrowserLogin}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-200 disabled:opacity-60"
            >
              <Globe className="h-3.5 w-3.5" />
              备用：浏览器窗口登录（扫码 / 滑块验证时使用）
            </button>

            {loginMsg.text && (
              <div
                className={`text-xs leading-relaxed ${
                  loginMsg.type === "ok"
                    ? "text-emerald-600"
                    : loginMsg.type === "info"
                    ? "text-blue-600"
                    : "text-rose-600"
                }`}
              >
                {loginMsg.text}
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen flex-col gap-3 bg-slate-100 p-4 text-slate-900">
      {/* Top header */}
      <div className="flex items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-2xs">
        <div className="flex items-center gap-2.5">
          <span className="text-base font-bold">川师教务 PDF 导出</span>
          <span className="rounded-full border border-blue-200 bg-blue-50 px-3 py-0.5 text-xs font-semibold text-blue-700">
            {sessionInfo.name || "同学"} · {sessionInfo.username}
          </span>
        </div>
        <div className="flex items-center gap-2.5">
          <span className="max-w-72 truncate text-xs text-slate-500" title={outDir}>
            保存至：{outDir}
          </span>
          <button
            onClick={() => api.pickExportFolder(outDir).then((d) => d && setOutDir(d))}
            className="rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-200"
          >
            更改目录
          </button>
          <button
            onClick={() => {
              api.casLogout();
              setSessionInfo(null);
            }}
            className="inline-flex items-center gap-1 px-2 py-1 text-xs font-semibold text-blue-600 hover:underline"
          >
            <LogOut className="h-3.5 w-3.5" /> 退出登录
          </button>
        </div>
      </div>

      {/* Main workspace split */}
      <div className="flex min-h-0 flex-1 gap-3">
        {/* Left sidebar */}
        <div className="flex w-72 shrink-0 flex-col gap-1.5">
          <div className="px-1 text-xs font-semibold text-slate-600">选择要导出的官方文件</div>
          <div className="flex-1 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-2">
            {groupedCatalog.map((grp) => (
              <div key={grp.group} className="mb-2">
                <div className="px-2.5 py-1 text-[11px] font-bold text-slate-400">{grp.group}</div>
                {grp.items.map((item) => {
                  const active = item.id === currentItem?.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => setSelectedId(item.id)}
                      className={`mb-0.5 w-full rounded-xl px-3 py-2 text-left text-xs transition ${
                        active
                          ? "bg-blue-50 font-bold text-blue-700"
                          : "text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {item.name}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>

        {/* Right detail & actions */}
        <div className="flex min-w-0 flex-1 flex-col gap-3">
          {currentItem && (
            <div className="rounded-2xl border border-slate-200 bg-white px-5 py-3.5">
              <div className="text-base font-bold text-slate-900">{currentItem.name}</div>
              <div className="mt-0.5 text-xs text-slate-500">{currentItem.desc}</div>
            </div>
          )}

          <div className="space-y-3 rounded-2xl border border-slate-200 bg-white px-5 py-4">
            <div className="grid grid-cols-5 gap-3">
              <div className="col-span-3">
                <label className="mb-1 block text-xs font-semibold text-slate-700">选择学期</label>
                <select
                  disabled={!currentItem?.uses_term}
                  value={selectedTerm}
                  onChange={(e) => setSelectedTerm(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-300 bg-slate-50 px-2.5 text-xs outline-none focus:border-blue-600 disabled:bg-slate-100 disabled:text-slate-400"
                >
                  {(sessionInfo.terms.length
                    ? sessionInfo.terms
                    : [{ value: "-1", label: "全部学期" }]
                  ).map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="col-span-2">
                <label className="mb-1 block text-xs font-semibold text-slate-700">纸张方向</label>
                <select
                  value={orientMode}
                  onChange={(e) =>
                    setOrientMode(e.target.value as "auto" | "portrait" | "landscape")
                  }
                  className="h-9 w-full rounded-lg border border-slate-300 bg-slate-50 px-2.5 text-xs outline-none focus:border-blue-600"
                >
                  <option value="auto">自动推荐（按报表自适应）</option>
                  <option value="portrait">纵向 A4</option>
                  <option value="landscape">横向 A4</option>
                </select>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">导出文件名</label>
              <input
                value={filename}
                onChange={(e) => setFilename(e.target.value)}
                className="h-9 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 text-xs outline-none focus:border-blue-600 focus:bg-white"
              />
            </div>

            <div className="flex flex-wrap items-center gap-4 text-xs text-slate-700">
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={watermark}
                  onChange={(e) => setWatermark(e.target.checked)}
                  className="accent-blue-600"
                />
                附加教务处防伪水印
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={printBg}
                  onChange={(e) => setPrintBg(e.target.checked)}
                  className="accent-blue-600"
                />
                保留页面背景与边框
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={autoOpen}
                  onChange={(e) => setAutoOpen(e.target.checked)}
                  className="accent-blue-600"
                />
                导出后自动打开
              </label>
            </div>

            <div className="flex gap-2.5 pt-1">
              <button
                disabled={exportBusy}
                onClick={handleExport}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-blue-600 py-2.5 text-sm font-bold text-white transition hover:bg-blue-700 disabled:bg-blue-300"
              >
                {exportBusy ? (
                  <RefreshCw className="h-4 w-4 animate-spin" />
                ) : (
                  <FileDown className="h-4 w-4" />
                )}
                {exportBusy ? "正在抓取数据并生成高清 PDF…" : "导出为高清 PDF"}
              </button>
              <button
                onClick={() => api.openPathInShell(outDir)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-200"
              >
                <FolderOpen className="h-4 w-4" />
                打开导出目录
              </button>
            </div>
          </div>

          {/* Status & recent list */}
          <div className="flex min-h-0 flex-1 flex-col rounded-2xl border border-slate-200 bg-white px-5 py-3.5">
            <div
              className={`flex items-center gap-1.5 text-xs font-semibold ${
                exportStatus.type === "ok"
                  ? "text-emerald-600"
                  : exportStatus.type === "error"
                  ? "text-rose-600"
                  : "text-slate-500"
              }`}
            >
              {exportStatus.type === "ok" && <CheckCircle2 className="h-4 w-4 shrink-0" />}
              <span className="break-all">{exportStatus.text}</span>
            </div>

            <div className="mt-3 text-xs font-semibold text-slate-700">
              最近导出的 PDF（双击直接打开）
            </div>
            <div className="mt-1.5 flex-1 overflow-y-auto rounded-xl border border-slate-100 bg-slate-50 p-1.5">
              {recentPdfs.length === 0 ? (
                <div className="flex h-full items-center justify-center text-xs text-slate-400">
                  暂无导出记录
                </div>
              ) : (
                recentPdfs.map((item, idx) => (
                  <button
                    key={idx}
                    onDoubleClick={() => api.openPathInShell(item.path)}
                    onClick={() => api.openPathInShell(item.path)}
                    className="mb-1 flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-left text-xs text-slate-700 hover:bg-blue-50 hover:text-blue-700"
                  >
                    <span className="truncate font-medium">{item.name}</span>
                    <span className="ml-2 shrink-0 text-[11px] text-slate-400">{item.time}</span>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
