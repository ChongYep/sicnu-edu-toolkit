"""课表来源：直连川师大教务接口、独立 Edge 窗口登录、后台无头静默续期。"""
from __future__ import annotations

import base64
import datetime as dt
import http.client
import json
import os
import re
import socket
import struct
import subprocess
import time
import urllib.error
import urllib.request

HOST = "https://jwcxk.sicnu.edu.cn"
BASE = HOST + "/student"
SSO_URL = BASE + "/sso/login"
COURSE_TABLE_URL = BASE + "/for-std/course-table"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36 Edg/136.0.0.0"
)


class SessionExpired(Exception):
    """登录态失效，需要重新授权。"""


class SyncError(Exception):
    """网络或接口异常。"""


# ------------------------------------------------------------ 精简 CDP / WebSocket

def _ws_connect(host: str, port: int, path: str, timeout: float = 8.0) -> socket.socket:
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    )
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.sendall(req.encode())
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = sock.recv(4096)
        if not chunk:
            raise OSError("WebSocket 握手失败")
        head += chunk
    if b" 101 " not in head.split(b"\r\n", 1)[0]:
        raise OSError("WebSocket 未升级")
    return sock


def _ws_send_text(sock: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    mask = os.urandom(4)
    header = bytearray([0x81])
    size = len(payload)
    if size < 126:
        header.append(0x80 | size)
    elif size < 65536:
        header.append(0x80 | 126)
        header += struct.pack(">H", size)
    else:
        header.append(0x80 | 127)
        header += struct.pack(">Q", size)
    header += mask
    sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("连接已关闭")
        buf += chunk
    return buf


def _ws_recv_text(sock: socket.socket) -> str | None:
    b1, b2 = _recv_exact(sock, 2)
    opcode = b1 & 0x0F
    size = b2 & 0x7F
    if size == 126:
        size = struct.unpack(">H", _recv_exact(sock, 2))[0]
    elif size == 127:
        size = struct.unpack(">Q", _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if (b2 & 0x80) else None
    data = _recv_exact(sock, size)
    if mask:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    if opcode == 0x8:
        return None
    return data.decode("utf-8", "replace") if opcode in (0x1, 0x2) else ""


def _cdp_call(port: int, method: str, params: dict | None = None, timeout: float = 8.0) -> dict:
    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3).read())
    ws_url = next(
        (t["webSocketDebuggerUrl"] for t in targets
         if t.get("type") == "page" and t.get("webSocketDebuggerUrl")),
        None,
    )
    if not ws_url:
        raise SyncError("没有可调试的页面")
    path = "/" + ws_url.split("/", 3)[3]
    sock = _ws_connect("127.0.0.1", port, path, timeout)
    try:
        _ws_send_text(sock, json.dumps({"id": 1, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            text = _ws_recv_text(sock)
            if text is None:
                break
            if not text:
                continue
            msg = json.loads(text)
            if msg.get("id") == 1:
                return msg.get("result") or {}
    finally:
        try:
            sock.close()
        except OSError:
            pass
    raise SyncError("DevTools 没有返回结果")


# ------------------------------------------------------------ Edge 登录与无头续期

def edge_path() -> str | None:
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""),
                     r"Microsoft\Edge\Application\msedge.exe"),
    ]
    return next((p for p in candidates if p and os.path.exists(p)), None)


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def start_login_browser(profile_dir: str, port: int = 9223) -> tuple[subprocess.Popen, int]:
    edge = edge_path()
    if not edge:
        raise SyncError("找不到 Microsoft Edge")
    os.makedirs(profile_dir, exist_ok=True)
    chosen = next((p for p in range(port, port + 6) if _port_free(p)), port)
    proc = subprocess.Popen([
        edge,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        f"--remote-debugging-port={chosen}",
        f"--app={SSO_URL}",
    ])
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            _cdp_call(chosen, "Browser.getVersion", timeout=2)
            return proc, chosen
        except Exception:  # noqa: BLE001
            time.sleep(0.8)
    return proc, chosen


def close_browser(port: int) -> None:
    try:
        _cdp_call(port, "Browser.close", timeout=3)
    except Exception:  # noqa: BLE001
        pass


def cookies_to_header(cookies: list[dict]) -> str:
    return "; ".join(
        f"{c['name']}={c['value']}"
        for c in cookies
        if "jwcxk.sicnu.edu.cn" in (c.get("domain") or "") and c.get("value") is not None
    )


def cookie_value(cookies: list[dict], name: str = "SESSION") -> str:
    return next((str(c["value"]) for c in cookies if c.get("name") == name and c.get("value")), "")


def wait_for_session(port: int, timeout: float = 900.0, should_stop=None, stale_values=None):
    deadline = time.time() + timeout
    failures = 0
    stale = {v for v in (stale_values or ()) if v}
    while time.time() < deadline:
        if should_stop and should_stop():
            return None
        try:
            cookies = (_cdp_call(port, "Storage.getCookies").get("cookies") or [])
            failures = 0
        except Exception:  # noqa: BLE001
            cookies = []
            failures += 1
            if failures >= 25:
                return None
        cur = next((c for c in cookies if c.get("name") == "SESSION"), None)
        if cur and cur.get("value") not in stale:
            return cookies
        time.sleep(1.2)
    return None


def session_valid(cookie: str, semester_id: int = 153) -> bool:
    if not cookie or "SESSION=" not in cookie:
        return False
    try:
        return bool(fetch_snapshot(cookie, semester_id).get("studentTableVms"))
    except Exception:  # noqa: BLE001
        return False


def capture_headless(profile_dir: str, port: int = 9233, timeout: float = 25.0,
                     stale_value: str = "", semester_id: int = 153) -> str | None:
    """无头启动 Edge，借独立 profile 里的 CASTGC 静默换回有效会话 Cookie。"""
    edge = edge_path()
    if not edge or not os.path.isdir(profile_dir):
        return None
    chosen = next((p for p in range(port, port + 6) if _port_free(p)), port)
    proc = subprocess.Popen([
        edge,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        f"--remote-debugging-port={chosen}",
        f"--user-data-dir={profile_dir}",
        SSO_URL,
    ], creationflags=0x08000000)
    try:
        cookies = wait_for_session(chosen, timeout=timeout,
                                   stale_values={stale_value} if stale_value else None)
        if not cookies:
            return None
        header = cookies_to_header(cookies)
        return header if session_valid(header, semester_id) else None
    finally:
        close_browser(chosen)
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
            except OSError:
                pass


# ------------------------------------------------------------ 教务数据接口

def _request(url: str, cookie: str) -> tuple[int, str, bytes]:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "identity",
        "Cookie": cookie,
        "Referer": COURSE_TABLE_URL,
        "X-Requested-With": "XMLHttpRequest",
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.headers.get("content-type", ""), resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SessionExpired(f"HTTP {exc.code}") from exc
        raise SyncError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise SyncError(str(exc.reason)) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise SyncError("连接超时") from exc
    except (ConnectionError, http.client.HTTPException, OSError) as exc:
        raise SyncError(f"网络连接中断：{exc}") from exc


def fetch_snapshot(cookie: str, semester_id: int = 153) -> dict:
    url = f"{BASE}/for-std/course-table/semester/{semester_id}/print-data"
    _status, ctype, body = _request(url, cookie)
    text = body.decode("utf-8", "replace")
    if "json" not in ctype.lower() or not text.lstrip().startswith("{"):
        raise SessionExpired("返回了登录页")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SyncError("返回内容不是合法 JSON") from exc
    if not data.get("studentTableVms"):
        raise SessionExpired("接口未返回课表")
    return data


def fetch_semesters(cookie: str) -> list[dict]:
    _status, _ctype, body = _request(COURSE_TABLE_URL, cookie)
    html = body.decode("utf-8", "replace")
    match = re.search(r"var\s+semesters\s*=\s*JSON\.parse\(\s*'(.*?)'\s*\)\s*;", html, re.S)
    if not match:
        raise SyncError("没有解析到学期列表")
    raw = match.group(1).replace('\\"', '"').replace("\\\\", "\\")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise SyncError("学期列表解析失败") from exc
    return [
        {
            "id": item.get("id"),
            "name": item.get("nameZh") or "",
            "start": item.get("startDate") or "",
            "end": item.get("endDate") or "",
        }
        for item in data if item.get("enabled", True)
    ]


def discover_semester(cookie: str) -> dict | None:
    try:
        semesters = fetch_semesters(cookie)
    except (SyncError, SessionExpired):
        return None
    today = dt.date.today().isoformat()
    return next(
        (s for s in semesters if s["start"] and s["end"] and s["start"] <= today <= s["end"]),
        None,
    )


def semester_weeks(start: str, end: str) -> int:
    try:
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    except ValueError:
        return 20
    return max(1, ((b - a).days + 1 + 6) // 7)
