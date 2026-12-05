"""课表小窗入口：极简状态控制、后台同步与无头静默续期。"""
from __future__ import annotations

import ctypes
import datetime as dt
import os
import subprocess
import sys
import threading
import time
import traceback
import webbrowser

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

import schedule as S
import source
from widget import Widget

COURSE_PAGE = "https://jwcxk.sicnu.edu.cn/student/for-std/course-table"
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup\课表小窗.lnk")
LOGIN_STATE_PATH = os.path.join(S.DATA_DIR, "login_state.json")
EDGE_PROFILE = os.path.join(os.environ.get("LOCALAPPDATA", S.DATA_DIR), "KebiaoWidget", "edge_profile")


class Controller(QObject):
    changed = pyqtSignal()
    semester_changed = pyqtSignal(int, str)

    def __init__(self):
        super().__init__()
        cfg = S.load_json(S.CONFIG_PATH, {}) or {}
        self.config = {k: ({**v, **cfg[k]} if isinstance(v, dict) and isinstance(cfg.get(k), dict) else cfg.get(k, v))
                       for k, v in S.DEFAULT_CONFIG.items()}
        self.state = {**S.DEFAULT_STATE, **(S.load_json(S.STATE_PATH, {}) or {})}
        self.schedule = S.load_json(S.SCHEDULE_PATH)
        if self.schedule:
            S.assign_course_colors(self.schedule.get("courses", []))
        self.overrides = S.load_json(S.OVERRIDES_PATH, {}) or {}
        self.session = S.load_json(S.SESSION_PATH, {}) or {}
        self.semesters = S.load_json(S.SEMESTERS_PATH, []) or []
        self.semesters_at = 0.0
        self.status = "ok" if self.schedule else "never"
        self.error, self.busy, self.login_window_open = "", False, False
        ts = ((self.schedule or {}).get("meta") or {}).get("synced_at")
        try:
            self.last_sync = dt.datetime.fromisoformat(ts) if ts else None
        except ValueError:
            self.last_sync = None
        self._recover_blocked_until = float((S.load_json(LOGIN_STATE_PATH, {}) or {}).get("recover_until") or 0)
        if self._recover_blocked_until > time.time():
            self.status, self.error = "expired", "登录已失效，请右键「登录（小窗内）」"
        self._syncing, self._stop = threading.Lock(), threading.Event()

    def save_state(self):
        S.save_json(S.STATE_PATH, self.state)

    def save_overrides(self):
        S.save_json(S.OVERRIDES_PATH, self.overrides)

    def _save_session(self, cookie: str, via: str):
        self.session = {"cookie": cookie, "saved_at": dt.datetime.now().isoformat(timespec="seconds"), "via": via}
        S.save_json(S.SESSION_PATH, self.session)
        self._recover_blocked_until = 0.0
        S.save_json(LOGIN_STATE_PATH, {"recover_until": 0.0})

    def log(self, text: str):
        p = os.path.join(S.DATA_DIR, "app.log")
        try:
            os.makedirs(S.DATA_DIR, exist_ok=True)
            if os.path.exists(p) and os.path.getsize(p) > 256 * 1024:
                with open(p, "rb") as rf:
                    rf.seek(-128 * 1024, os.SEEK_END)
                    tail = rf.read().decode("utf-8", "replace")
                with open(p, "w", encoding="utf-8") as wf:
                    wf.write(tail[tail.find("\n") + 1:] if "\n" in tail else tail)
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
        except OSError:
            pass

    def sync_badge(self) -> tuple[str, str]:
        if self.login_window_open:
            return "yellow", "等待登录"
        if self.busy:
            return "accent", "同步中…"
        if self.status == "expired":
            return "red", "登录已过期"
        if self.status == "error":
            return "yellow", "同步失败"
        if not self.last_sync:
            return "dim", "未同步"
        d = (dt.datetime.now() - self.last_sync).total_seconds()
        return ("green", "刚刚同步") if d < 90 else (("green", f"{int(d // 60)} 分钟前") if d < 3600 else ("yellow", f"{int(d // 3600)} 小时前"))

    def start(self):
        if getattr(sys, "frozen", False) and self.autostart_enabled():
            threading.Thread(target=self.set_autostart, args=(True,), daemon=True).start()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        if self.session.get("cookie") or self._edge_ready():
            self.sync_now()

    def _poll_loop(self):
        interval = int(self.config.get("sync", {}).get("interval_sec") or 300)
        while not self._stop.wait(interval):
            if self.session.get("cookie"):
                self._do_sync()

    def shutdown(self):
        self._stop.set()

    def sync_now(self):
        if not self.busy:
            threading.Thread(target=self._do_sync, daemon=True).start()

    def _do_sync(self):
        if self.login_window_open or not self._syncing.acquire(blocking=False):
            return
        self.busy = True
        self.changed.emit()
        try:
            cookie = (self.session.get("cookie") or "").strip()
            sem = self.config.get("semester", {})
            sem_id, known_dead = int(sem.get("id") or 153), self.status == "expired"
            if not cookie and not known_dead:
                cookie = self._recover_session(sem_id)
            if not cookie:
                raise source.SessionExpired("登录已失效，请右键「登录（小窗内）」")
            try:
                snap, found, via = *self._fetch_with(cookie, sem_id, sem), "cookie"
            except source.SessionExpired:
                if known_dead:
                    raise
                cookie = self._recover_session(sem_id)
                if not cookie:
                    raise
                snap, found, via = *self._fetch_with(cookie, sem_id, sem), "headless"
            self._apply(snap, found, via)
            if not self.semesters or time.time() - self.semesters_at > 3600:
                self.refresh_semesters(cookie)
        except source.SessionExpired as exc:
            self.status, self.error = "expired", str(exc)
            self.log(f"session expired: {exc}")
        except (source.SyncError, ValueError) as exc:
            self.status, self.error = "error", str(exc)
            self.log(f"sync error: {exc}")
        except Exception as exc:  # noqa: BLE001
            self.status, self.error = "error", str(exc)
            self.log(traceback.format_exc())
        finally:
            self.busy = False
            self._syncing.release()
            self.changed.emit()

    def _fetch_with(self, cookie: str, sem_id: int, semester: dict):
        try:
            return source.fetch_snapshot(cookie, sem_id), semester
        except source.SessionExpired:
            found = source.discover_semester(cookie)
            if not found or found.get("id") == sem_id:
                raise
            return source.fetch_snapshot(cookie, int(found["id"])), found

    def _apply(self, snapshot: dict, semester: dict, source_name: str):
        sem = {**self.config.get("semester", {}), **{k: v for k, v in (semester or {}).items() if v}}
        if sem.get("start") and sem.get("end"):
            sem["total_weeks"] = source.semester_weeks(sem["start"], sem["end"])
        parsed = S.parse_snapshot(snapshot, sem)
        parsed["meta"]["source"] = source_name
        self.schedule, self.config["semester"] = parsed, sem
        S.save_json(S.SCHEDULE_PATH, parsed)
        S.save_json(S.CONFIG_PATH, self.config)
        try:
            S.save_json(S.RAW_PATH, snapshot)
        except (OSError, ValueError):
            pass
        self.last_sync, self.status, self.error = dt.datetime.now(), "ok", ""
        self.log(f"synced {len(parsed['courses'])} segments ({source_name})")

    def _edge_ready(self) -> bool:
        return os.path.isdir(os.path.join(EDGE_PROFILE, "Default"))

    def _session_value(self) -> str:
        return next((p.strip()[8:] for p in (self.session.get("cookie") or "").split(";")
                     if p.strip().startswith("SESSION=")), "")

    def _recover_session(self, sem_id: int) -> str | None:
        if self.login_window_open or not self._edge_ready() or time.time() < self._recover_blocked_until:
            return None
        try:
            header = source.capture_headless(EDGE_PROFILE, stale_value=self._session_value(), semester_id=sem_id)
        except Exception:  # noqa: BLE001
            self.log(f"headless recover failed:\n{traceback.format_exc()}")
            header = None
        if not header:
            self._recover_blocked_until = time.time() + 300
            S.save_json(LOGIN_STATE_PATH, {"recover_until": self._recover_blocked_until})
            self.log("headless recover gave up, cooling down 5 min")
            return None
        self._save_session(header, "headless")
        self.log("session recovered from browser profile")
        return header

    def open_login_window(self):
        if self.login_window_open:
            return
        self.login_window_open, self.status = True, "login"
        self.changed.emit()
        threading.Thread(target=self._launch_login, daemon=True).start()

    def _launch_login(self):
        try:
            proc, port = source.start_login_browser(EDGE_PROFILE)
        except Exception as exc:  # noqa: BLE001
            self.login_window_open, self.status, self.error = False, "error", f"打开登录窗口失败：{exc}"
            self.log(traceback.format_exc())
            self.changed.emit()
            return
        self.log(f"login window opened (cdp {port})")
        threading.Thread(target=self._watch_login, args=(proc,), daemon=True).start()
        threading.Thread(target=self._capture_login, args=(port,), daemon=True).start()

    def _capture_login(self, port: int):
        stale = {self._session_value()} if self._session_value() else set()
        sem_id = int((self.config.get("semester") or {}).get("id") or 153)
        deadline = time.time() + 900
        while time.time() < deadline and self.login_window_open:
            cookies = source.wait_for_session(port, timeout=max(5.0, min(120.0, deadline - time.time())),
                                              should_stop=lambda: not self.login_window_open, stale_values=stale)
            if not cookies:
                return
            header, val = source.cookies_to_header(cookies), source.cookie_value(cookies)
            if "SESSION=" not in header:
                return
            if not source.session_valid(header, sem_id):
                stale.add(val)
                continue
            self._save_session(header, "browser")
            self.status = "ok"
            self.log("login cookie captured")
            source.close_browser(port)
            return

    def _watch_login(self, proc: subprocess.Popen):
        try:
            proc.wait()
        finally:
            self.login_window_open = False
            self.log("login window closed")
            self.sync_now()

    def open_course_page(self):
        webbrowser.open(COURSE_PAGE)

    def save_cookie(self, raw: str) -> bool:
        c = raw.strip()
        if c.lower().startswith("cookie:"):
            c = c.split(":", 1)[1].strip()
        c = " ".join(c.split())
        if not c:
            return False
        self._save_session(c, "manual")
        self.status = "ok"
        return True

    def refresh_semesters(self, cookie: str | None = None):
        cookie = (cookie or self.session.get("cookie") or "").strip()
        if self.login_window_open or not cookie:
            return
        try:
            semesters = source.fetch_semesters(cookie)
        except Exception as exc:  # noqa: BLE001
            self.log(f"semester list failed: {exc}")
            return
        if semesters:
            self.semesters, self.semesters_at = semesters, time.time()
            S.save_json(S.SEMESTERS_PATH, semesters)
            self.log(f"semesters: {[s['id'] for s in semesters]}")

    def refresh_semesters_now(self):
        threading.Thread(target=self.refresh_semesters, daemon=True).start()

    def is_current_semester(self) -> bool:
        today = dt.date.today().isoformat()
        cur = next((s["id"] for s in self.semesters
                    if s.get("start") and s.get("end") and s["start"] <= today <= s["end"]), None)
        return cur is None or (self.config.get("semester") or {}).get("id") == cur

    def select_semester(self, semester_id):
        item = next((s for s in self.semesters if s.get("id") == semester_id), None)
        if not item:
            return
        sem = {"id": item["id"], "name": item.get("name") or "", "start": item.get("start") or "",
               "end": item.get("end") or "", "total_weeks": source.semester_weeks(item.get("start") or "", item.get("end") or "")}
        self.config["semester"] = sem
        S.save_json(S.CONFIG_PATH, self.config)
        self.log(f"select semester {semester_id}")
        today = dt.date.today()
        try:
            start, end = S.parse_date(sem["start"]), S.parse_date(sem["end"])
            ok = start <= today <= end
        except ValueError:
            start, ok = None, False
        self.semester_changed.emit(S.week_of(today, start) if ok else 1, "today" if ok else "week")
        self.sync_now()

    def toggle_cancel(self, day: dt.date, course: dict):
        key = day.isoformat()
        entry = self.overrides.setdefault(key, {})
        cancelled = entry.setdefault("cancelled", [])
        seg, lid = S.segment_key(course), course.get("lesson_id")
        if seg in cancelled:
            cancelled.remove(seg)
        else:
            cancelled.append(seg)
            if lid in cancelled:
                cancelled.remove(lid)
        if not cancelled and not entry.get("extra"):
            self.overrides.pop(key, None)
        self.save_overrides()
        self.changed.emit()

    def add_extra(self, day: dt.date, name: str, room: str, start: str, end: str):
        self.overrides.setdefault(day.isoformat(), {}).setdefault("extra", []).append(
            {"name": name, "room": room, "start": start, "end": end})
        self.save_overrides()
        self.changed.emit()

    def remove_extra(self, day: dt.date, idx: int):
        key, entry = day.isoformat(), self.overrides.get(day.isoformat()) or {}
        extras = entry.get("extra") or []
        if 0 <= idx < len(extras):
            extras.pop(idx)
        if not extras:
            entry.pop("extra", None)
        if not entry.get("cancelled") and not entry.get("extra"):
            self.overrides.pop(key, None)
        self.save_overrides()
        self.changed.emit()

    def autostart_enabled(self) -> bool:
        return os.path.exists(STARTUP_LNK)

    def set_autostart(self, enable: bool):
        try:
            if not enable:
                if os.path.exists(STARTUP_LNK):
                    os.remove(STARTUP_LNK)
                return
            q = lambda s: s.replace("'", "''")
            if getattr(sys, "frozen", False):
                target, args = sys.executable, ""
            else:
                pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
                target = pyw if os.path.exists(pyw) else sys.executable
                args = f'"{os.path.join(S.APP_DIR, "课表小窗.pyw")}"'
            ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(STARTUP_LNK)}');"
                  f"$s.TargetPath='{q(target)}';$s.Arguments='{q(args)}';"
                  f"$s.WorkingDirectory='{q(S.APP_DIR)}';$s.Save()")
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           creationflags=0x08000000, timeout=20, check=False)
        except Exception:  # noqa: BLE001
            self.log(traceback.format_exc())


def main():
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\KebiaoWidgetSingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)
    ctrl = Controller()
    win = Widget(ctrl)
    win.show()
    ctrl.start()
    try:
        qt_app.exec()
    finally:
        ctrl.shutdown()
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)


if __name__ == "__main__":
    main()
