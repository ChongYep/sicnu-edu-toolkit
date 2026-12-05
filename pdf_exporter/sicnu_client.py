"""四川师范大学教务综合平台（202.115.194.60）客户端：统一身份认证登录与报表抓取。"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import html as html_mod
import http.cookiejar
import json
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

JWC_HOST = "http://202.115.194.60"
CAS_HOST = "https://authserver.sicnu.edu.cn"
CAS_SERVICE = f"{JWC_HOST}/CasLogin.aspx"
CAS_LOGIN_URL = f"{CAS_HOST}/authserver/login?service={urllib.parse.quote(CAS_SERVICE, safe='')}"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36 Edg/136.0.0.0"
)
AES_CHARS = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"

APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "pdf_exporter_data")
CRED_PATH = os.path.join(DATA_DIR, "credentials.bin")
TRUST_COOKIES_PATH = os.path.join(DATA_DIR, "cas_trust.bin")
EDGE_PROFILE = os.path.join(os.environ.get("LOCALAPPDATA", DATA_DIR), "SicnuPdfExporter", "edge_profile")

MFA_CODE_TYPE_MAP = {
    "3": "reAuthDynamicCodeType",
    "4": "reAuthWChatDynamicCodeType",
    "5": "reAuthCpdailyDynamicCodeType",
    "11": "reAuthEmailDynamicCodeType",
    "12": "reAuthDingTalkDynamicCodeType",
    "13": "reAuthWeLinkDynamicCodeType",
    "15": "reAuthWeChatServiceDynamicCodeType",
}
DEFAULT_MFA_METHODS: list[tuple[str, str]] = [("4", "企业微信验证码"), ("3", "短信验证码")]


class LoginError(Exception):
    """登录失败。"""


class CaptchaRequired(LoginError):
    """服务端要求验证码（图形验证码或滑块）。"""

    def __init__(self, message: str, image_bytes: bytes | None = None, slider: bool = False):
        super().__init__(message)
        self.image_bytes = image_bytes
        self.slider = slider


class MfaRequired(LoginError):
    """服务端要求多因子二次认证（如企业微信/短信验证码）。"""

    def __init__(
        self,
        message: str,
        methods: list[tuple[str, str]] | None = None,
        current_type: str = "",
        student_name: str = "",
    ):
        super().__init__(message)
        self.methods = methods or list(DEFAULT_MFA_METHODS)
        self.current_type = current_type or self.methods[0][0]
        self.student_name = student_name


# ------------------------------------------------------------ DPAPI 本地加密保存密码

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.c_void_p)]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    bi, bo = _Blob(len(data), ctypes.cast(buf, ctypes.c_void_p)), _Blob()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    fn.restype = ctypes.c_int
    if not fn(ctypes.byref(bi), None, None, None, None, 1, ctypes.byref(bo)):
        raise OSError("Windows DPAPI 调用失败")
    try:
        return ctypes.string_at(bo.pbData, bo.cbData)
    finally:
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree(ctypes.c_void_p(bo.pbData))


def save_credentials(username: str, password: str) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    raw = json.dumps({"username": username, "password": password}, ensure_ascii=False).encode("utf-8")
    with open(CRED_PATH, "wb") as f:
        f.write(_dpapi(raw, True))


def load_credentials() -> tuple[str, str]:
    try:
        with open(CRED_PATH, "rb") as f:
            data = json.loads(_dpapi(f.read(), False).decode("utf-8"))
        return str(data.get("username") or ""), str(data.get("password") or "")
    except Exception:  # noqa: BLE001
        return "", ""


def clear_credentials() -> None:
    try:
        os.remove(CRED_PATH)
    except OSError:
        pass


def _device_bfp() -> str:
    seed = f"{os.environ.get('COMPUTERNAME', '')}|{os.environ.get('USERNAME', '')}|SicnuPdfExporter"
    return hashlib.md5(seed.encode("utf-8")).hexdigest().upper()


def save_trust_cookies(jar: http.cookiejar.CookieJar) -> None:
    """使用 DPAPI 加密保存统一身份认证持久化可信设备 Cookie（如 MULTIFACTOR_BROWSER_FINGERPRINT）。"""
    items = []
    now = time.time()
    for c in jar:
        dom = (c.domain or "").lower()
        if "sicnu.edu.cn" not in dom:
            continue
        if c.expires is None or c.expires <= now:
            continue
        items.append({
            "name": c.name,
            "value": c.value,
            "domain": c.domain,
            "path": c.path or "/",
            "secure": bool(c.secure),
            "expires": c.expires,
            "discard": False,
        })
    if not items:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    raw = json.dumps(items, ensure_ascii=False).encode("utf-8")
    with open(TRUST_COOKIES_PATH, "wb") as f:
        f.write(_dpapi(raw, True))


def load_trust_cookies(jar: http.cookiejar.CookieJar) -> int:
    """从 DPAPI 文件恢复持久化可信设备 Cookie 到 CookieJar。"""
    try:
        with open(TRUST_COOKIES_PATH, "rb") as f:
            items = json.loads(_dpapi(f.read(), False).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return 0
    if not isinstance(items, list):
        return 0
    now = time.time()
    loaded = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        dom = str(item.get("domain") or "")
        name = str(item.get("name") or "")
        if not name or "sicnu.edu.cn" not in dom.lower():
            continue
        exp = item.get("expires")
        try:
            exp = float(exp) if exp is not None else None
        except (TypeError, ValueError):
            exp = None
        if exp is None or exp <= now:
            continue
        cookie = http.cookiejar.Cookie(
            version=0, name=name, value=str(item.get("value") or ""),
            port=None, port_specified=False,
            domain=dom, domain_specified=True, domain_initial_dot=dom.startswith("."),
            path=str(item.get("path") or "/"), path_specified=True,
            secure=bool(item.get("secure")), expires=exp, discard=False,
            comment=None, comment_url=None, rest={}, rfc2109=False,
        )
        jar.set_cookie(cookie)
        loaded += 1
    return loaded


def extract_jwc_error(url: str, html: str = "") -> str:
    """提取教务系统 error.aspx 的具体错误原因。"""
    if url:
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        for k, vals in qs.items():
            if k.lower() == "err" and vals:
                err_txt = urllib.parse.unquote(vals[0]).strip()
                if err_txt:
                    return err_txt
    if html:
        for pat in (
            r'id="(?:lblErr|lblMsg|lblError|Label1|errMsg)"[^>]*>(.*?)</(?:span|label|div|p)>',
            r"alert\(\s*['\"]([^'\"]+)['\"]\s*\)",
        ):
            m = re.search(pat, html, re.S | re.I)
            if m:
                txt = re.sub(r"<[^>]+>", "", m.group(1)).strip()
                if txt and len(txt) < 180:
                    return txt
        txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
        txt = re.sub(r"<[^>]+>", " ", txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        for prefix in ("系统错误提示", "错误提示"):
            if txt.startswith(prefix):
                txt = txt[len(prefix):].strip(" ：:!-")
        if txt and len(txt) <= 160 and "页面出错" not in txt:
            return txt
    return "教务系统返回错误页（会话失效、多处同时登录或无访问权限）"


# ------------------------------------------------------------ 金智 CAS AES-128-CBC 加密

def _rand_str(n: int) -> str:
    return "".join(random.choice(AES_CHARS) for _ in range(n))


def encrypt_cas_password(password: str, salt: str) -> str:
    key = salt.strip().encode("utf-8")
    if not key:
        return password
    iv = _rand_str(16).encode("utf-8")
    plain = (_rand_str(64) + password).encode("utf-8")
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plain) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    enc = cipher.encryptor()
    ct = enc.update(padded) + enc.finalize()
    return base64.b64encode(ct).decode("ascii")


# ------------------------------------------------------------ 教务可导出文档目录

REPORT_CATALOG = [
    {"id": "score_term", "group": "成绩单打印", "name": "按学期课程成绩表",
     "desc": "官方课程考试成绩表（支持选定单学期或全部学期），含验证码与盖章栏",
     "path": "ScoreQuery/wp_StudentElectCourseScore_Query_Print.aspx", "uses_term": True, "landscape": True, "watermark": True},
    {"id": "score_all", "group": "成绩单打印", "name": "全部学期汇总成绩册",
     "desc": "历年全部课程完整成绩汇总表",
     "path": "ScoreQuery/wp_StudentElectCourseScore_All_Print.aspx", "uses_term": False, "landscape": True, "watermark": True},
    {"id": "score_usual", "group": "成绩单打印", "name": "我的平时成绩",
     "desc": "当前或指定学期的平时成绩明细表",
     "path": "ScoreQuery/wp_MyUsualScore_Query.aspx", "uses_term": True, "landscape": False, "watermark": False},
    {"id": "score_cert", "group": "成绩单打印", "name": "官方成绩证明（中文）",
     "desc": "自助打印模块中的正式中文成绩证明",
     "path": "SelfPrint/wp_xsscore.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "score_cert_en", "group": "成绩单打印", "name": "官方成绩证明（英文版）",
     "desc": "自助打印模块中的英文成绩证明",
     "path": "SelfPrint/wp_yw.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "gpa_cert", "group": "成绩单打印", "name": "绩点算法证明",
     "desc": "川师大官方绩点计算说明证明",
     "path": "SelfPrint/wp_jd.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "exam_card", "group": "考试与准考证", "name": "我的期末准考证",
     "desc": "自动内嵌个人照片与考场座位的正式准考证",
     "path": "ExamManage/wp_StudentExamCertificate_PrintBySelf.aspx", "uses_term": True, "landscape": False, "watermark": False},
    {"id": "exam_arrange", "group": "考试与准考证", "name": "我的考试安排表",
     "desc": "包含考试科目、时间、地点与座位的个人排考表",
     "path": "ExamManage/wp_StudentExamArrangeResult_PrintBySelf.aspx", "uses_term": True, "landscape": True, "watermark": False},
    {"id": "status_normal", "group": "学籍与各类证明", "name": "在读学籍证明（普通版）",
     "desc": "在校生在读证明（中文）",
     "path": "SelfPrint/wp_zdzm.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "status_en", "group": "学籍与各类证明", "name": "在读学籍证明（英文版）",
     "desc": "在校生在读证明（英文）",
     "path": "SelfPrint/wp_ywzd.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "status_grad", "group": "学籍与各类证明", "name": "学籍证明（毕业版）",
     "desc": "毕业版学籍证明",
     "path": "SelfPrint/wp_byszdzm.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "gpa_en", "group": "学籍与各类证明", "name": "绩点证明（英文版）",
     "desc": "英文版绩点计算证明",
     "path": "SelfPrint/wp_ywjd.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "tuimian", "group": "学籍与各类证明", "name": "推免生证明",
     "desc": "推免相关证明文件",
     "path": "SelfPrint/wp_byzm.aspx", "uses_term": False, "landscape": False, "watermark": True},
    {"id": "books", "group": "学籍与各类证明", "name": "领书明细表",
     "desc": "个人教材领书明细打印表",
     "path": "BookManage/wp_BookStudentReceive_PrintBySelf.aspx", "uses_term": True, "landscape": False, "watermark": False},
]


# ------------------------------------------------------------ 教务会话客户端

class SicnuClient:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        load_trust_cookies(self.jar)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [
            ("User-Agent", UA),
            ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
            ("Accept-Language", "zh-CN,zh;q=0.9"),
            ("Accept-Encoding", "identity"),
        ]
        self.username = ""
        self.student_name = ""
        self.sid = ""
        self.terms: list[tuple[str, str]] = []
        self.default_term: str = "-1"
        self._cas_execution = ""
        self._cas_salt = ""
        self._cas_lt = ""
        self._cas_url = CAS_LOGIN_URL
        self._mfa_params: dict = {}
        self._index_url: str = f"{JWC_HOST}/Index.aspx"

    def _open(self, url: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 20):
        req = urllib.request.Request(url, data=data, headers=headers or {})
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                return resp.status, resp.geturl(), resp.headers.get("content-type", ""), resp.read()
        except urllib.error.HTTPError as exc:
            raise LoginError(f"服务器返回 HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            raise LoginError(f"网络连接失败：{exc}") from exc

    def _parse_cas_page(self, html: str, final_url: str):
        self._cas_url = final_url
        m_ex = re.search(r'name="execution"[^>]*value="([^"]+)"', html) or re.search(r'id="execution"[^>]*value="([^"]+)"', html)
        m_salt = re.search(r'id="pwdEncryptSalt"[^>]*value="([^"]+)"', html) or re.search(r'id="encryptSalt"[^>]*value="([^"]+)"', html)
        m_lt = re.search(r'name="lt"[^>]*value="([^"]*)"', html)
        self._cas_execution = m_ex.group(1) if m_ex else "e1s1"
        self._cas_salt = m_salt.group(1) if m_salt else ""
        self._cas_lt = m_lt.group(1) if m_lt else ""

    def _ensure_browser_fingerprint(self) -> None:
        if any(c.name == "MULTIFACTOR_BROWSER_FINGERPRINT" for c in self.jar):
            return
        try:
            bfp_url = f"{CAS_HOST}/authserver/bfp/info?bfp={_device_bfp()}&_={int(time.time() * 1000)}"
            self._open(
                bfp_url,
                headers={"X-Requested-With": "XMLHttpRequest", "Referer": self._cas_url or CAS_LOGIN_URL},
            )
            save_trust_cookies(self.jar)
        except Exception:  # noqa: BLE001
            pass

    def prepare_cas(self) -> tuple[str, str]:
        _st, url, _ct, raw = self._open(CAS_LOGIN_URL)
        html = raw.decode("utf-8", "replace")
        self._parse_cas_page(html, url)
        self._ensure_browser_fingerprint()
        return url, html

    def check_need_captcha(self, username: str) -> tuple[bool, bytes | None]:
        if not self._cas_execution:
            self.prepare_cas()
        url = f"{CAS_HOST}/authserver/checkNeedCaptcha.htl?username={urllib.parse.quote(username)}&_={int(time.time() * 1000)}"
        try:
            _st, _u, _ct, raw = self._open(url, headers={"X-Requested-With": "XMLHttpRequest"})
            text = raw.decode("utf-8", "replace").strip()
            if text.lower() == "true":
                need = True
            else:
                need = bool(json.loads(text).get("isNeed"))
        except Exception:  # noqa: BLE001
            need = False
        if not need:
            return False, None
        return True, self.fetch_captcha_image()

    def fetch_captcha_image(self) -> bytes | None:
        try:
            url = f"{CAS_HOST}/authserver/getCaptcha.htl?{int(time.time() * 1000)}"
            _st, _u, ct, raw = self._open(url)
            return raw if raw and "image" in ct.lower() else None
        except Exception:  # noqa: BLE001
            return None

    def _handle_post_auth_response(self, username: str, final_url: str, html: str) -> dict:
        if "reAuthCheck" in final_url or "reAuthLoginView" in final_url or "reAuthParams" in html:
            self.username = username
            raise self._parse_mfa_challenge(final_url, html)

        if "authserver.sicnu.edu.cn" in final_url.lower():
            raise LoginError("统一身份认证需要额外安全校验，请点击「备用：浏览器窗口登录」完成认证")

        if "error.aspx" in final_url.lower():
            raise LoginError(extract_jwc_error(final_url, html))

        self.username = username
        return self._finish_login(final_url, html)

    def login_with_password(self, username: str, password: str, captcha: str = "") -> dict:
        username = username.strip()
        if not username or not password:
            raise LoginError("请输入学号和密码")
        if not self._cas_execution or "authserver/login" not in (self._cas_url or "").lower():
            prep_url, prep_html = self.prepare_cas()
            if "authserver/login" not in prep_url.lower():
                return self._handle_post_auth_response(username, prep_url, prep_html)

        self._ensure_browser_fingerprint()

        if not captcha:
            need, img = self.check_need_captcha(username)
            if need:
                raise CaptchaRequired("服务端要求输入图形验证码", image_bytes=img)

        enc_pwd = encrypt_cas_password(password, self._cas_salt)
        form = {
            "username": username,
            "password": enc_pwd,
            "captcha": captcha.strip(),
            "_eventId": "submit",
            "cllt": "userNameLogin",
            "dllt": "generalLogin",
            "lt": self._cas_lt,
            "execution": self._cas_execution,
        }
        body = urllib.parse.urlencode(form).encode("utf-8")
        _st, final_url, _ct, raw = self._open(
            self._cas_url,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": self._cas_url},
        )
        html = raw.decode("utf-8", "replace")

        if "authserver/login" in final_url:
            self._parse_cas_page(html, final_url)
            err_m = re.search(r'id="showErrorTip"[^>]*>\s*([^<]+)', html)
            msg = err_m.group(1).strip() if err_m else ""
            if ("滑块" in html or "sliderCaptcha" in html) and "captcha" not in msg.lower() and not msg:
                raise CaptchaRequired("需要滑块验证，请点击「备用：浏览器窗口登录」手动验证", slider=True)
            if "验证码" in msg:
                raise CaptchaRequired(msg, image_bytes=self.fetch_captcha_image())
            if not msg:
                need, img = self.check_need_captcha(username)
                if need:
                    raise CaptchaRequired("登录需要验证码，请输入验证码重试", image_bytes=img)
                msg = "账号或密码错误，或服务端要求二次验证"
            raise LoginError(msg)

        return self._handle_post_auth_response(username, final_url, html)

    def _parse_mfa_challenge(self, mfa_url: str, html: str) -> MfaRequired:
        def _param(key: str, default: str = "") -> str:
            m = re.search(rf'"{re.escape(key)}"\s*:\s*"([^"]*)"', html)
            if not m:
                return default
            val = m.group(1).replace(r"\/", "/")
            return val

        cur_type = _param("reAuthType", "4")
        is_mfa = _param("isMultifactor", "true")
        svc = _param("service", CAS_SERVICE) or CAS_SERVICE
        uid = _param("reAuthUserId", self.username) or self.username

        methods: list[tuple[str, str]] = []
        seen_t: set[str] = set()
        for pat in (
            r'data-type="([^"]+)"[^>]*data-name="([^"]+)"',
            r'class="reauth-tab-more-item"[^>]*id="([^"]+)"[^>]*data-name="([^"]+)"',
        ):
            for m in re.finditer(pat, html):
                t, lbl = m.group(1).strip(), m.group(2).strip()
                if t in MFA_CODE_TYPE_MAP and t not in seen_t:
                    seen_t.add(t)
                    methods.append((t, lbl))
        if not methods:
            methods = list(DEFAULT_MFA_METHODS)
        if cur_type not in MFA_CODE_TYPE_MAP:
            cur_type = methods[0][0]

        m_stu = re.search(r"你好[，,]\s*([^\s<]+)", html) or re.search(r'<input[^>]+id="username"[^>]+value="([^"]+)"', html)
        stu_name = m_stu.group(1).strip() if m_stu else ""
        if stu_name and stu_name != uid:
            self.student_name = stu_name

        self._mfa_params = {
            "url": mfa_url,
            "reAuthType": cur_type,
            "isMultifactor": is_mfa,
            "service": svc,
            "reAuthUserId": uid,
        }
        return MfaRequired(
            "本次登录需要多因子二次认证，请获取并输入验证码",
            methods=methods,
            current_type=cur_type,
            student_name=stu_name,
        )

    def mfa_switch_type(self, re_auth_type: str) -> None:
        if not self._mfa_params:
            raise LoginError("二次认证会话已失效，请重新登录")
        if re_auth_type not in MFA_CODE_TYPE_MAP:
            raise LoginError("暂不支持该验证方式，请使用「备用：浏览器窗口登录」")
        if self._mfa_params.get("reAuthType") == re_auth_type:
            return
        body = urllib.parse.urlencode({
            "isMultifactor": self._mfa_params.get("isMultifactor") or "true",
            "reAuthType": re_auth_type,
            "service": self._mfa_params.get("service") or CAS_SERVICE,
        }).encode("utf-8")
        _st, _u, _ct, raw = self._open(
            f"{CAS_HOST}/authserver/reAuthCheck/changeReAuthType.do",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": self._mfa_params.get("url") or CAS_LOGIN_URL,
            },
        )
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            raise LoginError("切换验证方式返回异常") from exc
        if str(data.get("code")) != "1":
            raise LoginError(str(data.get("message") or data.get("msg") or "切换认证方式失败"))
        new_t = str((data.get("data") or {}).get("reAuthType") or re_auth_type)
        self._mfa_params["reAuthType"] = new_t

    def mfa_send_code(self, re_auth_type: str) -> tuple[str, int]:
        self.mfa_switch_type(re_auth_type)
        code_type_name = MFA_CODE_TYPE_MAP[re_auth_type]
        body = urllib.parse.urlencode({
            "userName": self._mfa_params.get("reAuthUserId") or self.username,
            "authCodeTypeName": code_type_name,
        }).encode("utf-8")
        _st, _u, _ct, raw = self._open(
            f"{CAS_HOST}/authserver/dynamicCode/getDynamicCodeByReauth.do",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": self._mfa_params.get("url") or CAS_LOGIN_URL,
            },
        )
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            raise LoginError("发送验证码返回格式异常") from exc

        res = str(data.get("res") or "")
        ret_msg = str(data.get("returnMessage") or "").strip()
        if res in ("success", "wechat_success", "cpdaily_success", "other_success"):
            mobile = str(data.get("mobile") or "").strip()
            msg = f"{ret_msg}{mobile}" if ret_msg else "验证码已发送，请注意查收"
            try:
                sec = int(data.get("codeTime") or (120 if res in ("wechat_success", "cpdaily_success") else 60))
            except (TypeError, ValueError):
                sec = 60
            return msg, max(10, sec)
        raise LoginError(ret_msg or "发送验证码失败，请稍后重试")

    def mfa_submit_code(self, re_auth_type: str, code: str, trust_device: bool = True) -> dict:
        code = code.strip()
        if not code:
            raise LoginError("请输入收到的验证码")
        self._ensure_browser_fingerprint()
        self.mfa_switch_type(re_auth_type)
        svc = self._mfa_params.get("service") or CAS_SERVICE
        fields = {
            "service": svc,
            "reAuthType": re_auth_type,
            "isMultifactor": self._mfa_params.get("isMultifactor") or "true",
            "password": "",
            "dynamicCode": code,
            "uuid": "",
            "answer1": "",
            "answer2": "",
            "otpCode": "",
        }
        if trust_device:
            fields["skipTmpReAuth"] = "true"
        body = urllib.parse.urlencode(fields).encode("utf-8")
        mfa_ref = self._mfa_params.get("url") or CAS_LOGIN_URL
        _st, _u, _ct, raw = self._open(
            f"{CAS_HOST}/authserver/reAuthCheck/reAuthSubmit.do",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": mfa_ref,
            },
        )
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            raise LoginError("二次验证响应异常") from exc
        err_msg = str(data.get("msg") or data.get("message") or "").strip()
        if data.get("code") in ("reAuth_failed", "reAuth_unauthorized"):
            raise LoginError(err_msg or "二次验证未通过，请检查验证码")
        if str(data.get("code") or "") not in ("", "reAuth_success", "1", "success") and err_msg:
            raise LoginError(err_msg)

        if trust_device:
            save_trust_cookies(self.jar)

        login_target = f"{CAS_HOST}/authserver/login?service={urllib.parse.quote(svc, safe='')}"
        _st, final_url, _ct, raw = self._open(login_target, headers={"Referer": mfa_ref})
        if trust_device:
            save_trust_cookies(self.jar)
        return self._finish_login(final_url, raw.decode("utf-8", "replace"))

    def inject_cookies(self, cookies: list[dict], username_hint: str = "", landed_url: str = "") -> dict:
        self.jar.clear()
        has_jwc_cookie = False
        for c in cookies:
            domain = c.get("domain") or ""
            if "202.115.194.60" not in domain and "sicnu.edu.cn" not in domain:
                continue
            if "202.115.194.60" in domain:
                has_jwc_cookie = True
            exp = c.get("expires")
            try:
                exp_val = float(exp) if exp and float(exp) > 0 else None
            except (TypeError, ValueError):
                exp_val = None
            cookie = http.cookiejar.Cookie(
                version=0, name=c["name"], value=str(c.get("value") or ""),
                port=None, port_specified=False,
                domain=domain, domain_specified=bool(domain), domain_initial_dot=domain.startswith("."),
                path=c.get("path") or "/", path_specified=True,
                secure=bool(c.get("secure")), expires=exp_val, discard=(exp_val is None),
                comment=None, comment_url=None, rest={}, rfc2109=False,
            )
            self.jar.set_cookie(cookie)

        save_trust_cookies(self.jar)

        target = landed_url if (has_jwc_cookie and landed_url and "202.115.194.60" in landed_url) else (
            f"{JWC_HOST}/Index.aspx" if has_jwc_cookie else CAS_LOGIN_URL
        )
        _st, final_url, _ct, raw = self._open(target)
        html = raw.decode("utf-8", "replace")
        if "error.aspx" in final_url.lower() and has_jwc_cookie and target != CAS_LOGIN_URL:
            _st, final_url, _ct, raw = self._open(CAS_LOGIN_URL)
            html = raw.decode("utf-8", "replace")
        if "authserver/" in final_url.lower():
            raise LoginError("浏览器会话尚未完成统一身份认证")
        if "error.aspx" in final_url.lower():
            raise LoginError(extract_jwc_error(final_url, html))
        self.username = username_hint
        return self._finish_login(final_url, html)

    @staticmethod
    def _extract_js_redirect(html: str, base_url: str) -> str | None:
        m = re.search(r"""(?:window\.)?(?:top\.)?location(?:\.href)?\s*=\s*['"]([^'"]+)['"]""", html, re.I)
        if m:
            target = m.group(1).strip()
            if target and not target.startswith(("javascript:", "#")):
                return urllib.parse.urljoin(base_url, target)
        m_meta = re.search(r'<meta[^>]+http-equiv=["\']refresh["\'][^>]+content=["\'][^"\']*url=([^"\';>\s]+)', html, re.I)
        if m_meta:
            return urllib.parse.urljoin(base_url, m_meta.group(1).strip())
        return None

    def _finish_login(self, final_url: str, html: str) -> dict:
        for _ in range(2):
            if "CasLogin.aspx" in final_url or ("202.115.194.60" in final_url and "Index.aspx" not in final_url and "error.aspx" not in final_url.lower()):
                nxt = self._extract_js_redirect(html, final_url)
                if nxt and nxt != final_url:
                    _st, final_url, _ct, raw = self._open(nxt, headers={"Referer": final_url})
                    html = raw.decode("utf-8", "replace")
                    continue
            break

        low_url = final_url.lower()
        if "reauthcheck" in low_url or "reauthloginview" in low_url or "reAuthParams" in html:
            raise self._parse_mfa_challenge(final_url, html)
        if "authserver" in low_url:
            raise LoginError("统一身份认证未完成或会话已失效，请重新验证")
        if "error.aspx" in low_url:
            raise LoginError(extract_jwc_error(final_url, html))
        if "202.115.194.60" not in low_url:
            raise LoginError(f"未能成功跳转至教务系统（当前页面：{final_url}）")

        has_jwc_cookie = any("202.115.194.60" in (c.domain or "") for c in self.jar)
        if not has_jwc_cookie:
            raise LoginError("未获取到教务系统登录会话（Cookie）")

        self._index_url = final_url
        m_sid = re.search(r"[?&]sid=([^&#]+)", final_url, re.I)
        if m_sid:
            self.sid = m_sid.group(1)
        m_name = (
            re.search(r"用户[：:]\s*([^\s<|&]+)", html)
            or re.search(r"姓名[：:]\s*([^\s<|&]+)", html)
            or re.search(r"欢迎[您你]?[：:\s]*([^\s<|（(]{2,6})", html)
        )
        if m_name:
            self.student_name = m_name.group(1).strip()
        if not self.username:
            m_id = re.search(r"学号[：:]\s*(?:<[^>]+>)*\s*(\d{8,14})", html) or re.search(r"[?&]Id=(\d{8,14})", html)
            if m_id:
                self.username = m_id.group(1)

        self._load_terms_and_profile()
        return {
            "username": self.username,
            "name": self.student_name,
            "terms": self.terms,
            "default_term": self.default_term,
        }

    def _load_terms_and_profile(self):
        q_url = f"{JWC_HOST}/ScoreQuery/wp_MyElectCourseScore_Query.aspx"
        _st, u, _ct, raw = self._open(q_url, headers={"Referer": self._index_url or f"{JWC_HOST}/Index.aspx"})
        html = raw.decode("utf-8", "replace")
        low_u = u.lower()
        if "error.aspx" in low_u:
            raise LoginError(f"教务系统会话验证未通过：{extract_jwc_error(u, html)}")
        if "authserver" in low_u or "login" in low_u:
            raise LoginError("教务系统会话未通过认证，请重新登录")

        m_sel = re.search(r'<select[^>]+id="ctl00_ctl00_body_body_wucXndXq1_ddlItem"[^>]*>(.*?)</select>', html, re.S | re.I)
        terms: list[tuple[str, str]] = []
        if m_sel:
            for opt in re.finditer(r'<option([^>]*)value="([^"]*)"[^>]*>([^<]*)</option>', m_sel.group(1), re.I):
                attrs, val, lbl = opt.group(1), html_mod.unescape(opt.group(2)).strip(), html_mod.unescape(opt.group(3)).strip()
                terms.append((val, lbl))
                if "selected" in attrs.lower():
                    self.default_term = val
        if terms:
            self.terms = terms
        if not self.student_name:
            m_n = re.search(r"姓名[：:]\s*(?:<[^>]+>)*\s*([^\s<&]+)", html)
            if m_n:
                self.student_name = m_n.group(1).strip()
        if not self.username:
            m_u = re.search(r"学号[：:]\s*(?:<[^>]+>)*\s*(\d{8,14})", html)
            if m_u:
                self.username = m_u.group(1).strip()
        if not self.username and "btnPrintAll" in html:
            try:
                btn_val = self._find_button_value(html, "ctl00$ctl00$body$body$btnPrintAll", "打印学期成绩册")
                p_url, p_html = self._postback_submit(u, html, "ctl00$ctl00$body$body$btnPrintAll", btn_val)
                if "error.aspx" not in p_url.lower() and "authserver" not in p_url.lower():
                    m_uid = re.search(r"[?&]Id=(\d{8,14})", p_url) or re.search(r"学号[：:]\s*(?:<[^>]+>)*\s*(\d{8,14})", p_html)
                    if m_uid:
                        self.username = m_uid.group(1).strip()
                    if not self.student_name:
                        m_n2 = re.search(r"姓名[：:]\s*(?:<[^>]+>)*\s*([^\s<&]+)", p_html)
                        if m_n2:
                            self.student_name = m_n2.group(1).strip()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 报表抓取与资源下载

    def fetch_bytes(self, url: str, referer: str = JWC_HOST + "/") -> tuple[str, bytes]:
        full = urllib.parse.urljoin(referer, url)
        _st, _u, ct, raw = self._open(full, headers={"Referer": referer})
        return ct, raw

    @staticmethod
    def _find_button_value(html: str, button_name: str, default: str) -> str:
        for m in re.finditer(r"<input[^>]*>", html, re.I):
            tag = m.group(0)
            nm = re.search(r'name=["\']([^"\']+)["\']', tag, re.I)
            if nm and nm.group(1) == button_name:
                vl = re.search(r'value=["\']([^"\']*)["\']', tag, re.I)
                if vl:
                    return html_mod.unescape(vl.group(1))
        return default

    @staticmethod
    def _extract_form_fields(html: str) -> dict[str, str]:
        fields: dict[str, str] = {}
        for m in re.finditer(r'<input[^>]*type=["\']hidden["\'][^>]*>', html, re.I):
            tag = m.group(0)
            nm = re.search(r'name=["\']([^"\']+)["\']', tag, re.I)
            vl = re.search(r'value=["\']([^"\']*)["\']', tag, re.I)
            if nm:
                fields[nm.group(1)] = html_mod.unescape(vl.group(1)) if vl else ""
        for sm in re.finditer(r'<select[^>]+name=["\']([^"\']+)["\'][^>]*>(.*?)</select>', html, re.S | re.I):
            sn = sm.group(1)
            sel_opt = re.search(r'<option[^>]*selected[^>]*value=["\']([^"\']*)["\']', sm.group(2), re.I)
            if not sel_opt:
                sel_opt = re.search(r'<option[^>]*value=["\']([^"\']*)["\'][^>]*selected', sm.group(2), re.I)
            if sel_opt:
                fields[sn] = html_mod.unescape(sel_opt.group(1))
        return fields

    @staticmethod
    def _resolve_form_action(url: str, html: str) -> str:
        m = re.search(r'<form[^>]+action=["\']([^"\']*)["\']', html, re.I)
        if m and m.group(1).strip():
            return urllib.parse.urljoin(url, html_mod.unescape(m.group(1).strip()))
        return url

    def fetch_report_html(self, item: dict, term: str = "") -> tuple[str, str]:
        path = item["path"].lstrip("/")
        if item["id"] in ("score_term", "score_all"):
            q_url = f"{JWC_HOST}/ScoreQuery/wp_MyElectCourseScore_Query.aspx"
            _st, q_url, _ct, raw = self._open(q_url, headers={"Referer": self._index_url or f"{JWC_HOST}/Index.aspx"})
            q_html = raw.decode("utf-8", "replace")
            if "error.aspx" in q_url.lower() or "authserver" in q_url.lower():
                return q_url, q_html

            if item["id"] == "score_term":
                xq = term or self.default_term or "-1"
                m_ddl = re.search(r'<select[^>]+name=["\']([^"\']*wucXndXq[^"\']*ddlItem)["\'][^>]*>(.*?)</select>', q_html, re.S | re.I)
                if m_ddl:
                    ddl_name, ddl_body = m_ddl.group(1), m_ddl.group(2)
                    cur_sel = re.search(r'<option[^>]*selected[^>]*value=["\']([^"\']*)["\']', ddl_body, re.I)
                    cur_val = html_mod.unescape(cur_sel.group(1)) if cur_sel else ""
                    if cur_val != xq and f'value="{xq}"' in ddl_body:
                        q_html, q_url = self._postback_select(q_url, q_html, ddl_name, xq)
                btn_name = "ctl00$ctl00$body$body$btnPrintQuery"
                btn_val = self._find_button_value(q_html, btn_name, "打印显示成绩册")
            else:
                btn_name = "ctl00$ctl00$body$body$btnPrintAll"
                btn_val = self._find_button_value(q_html, btn_name, "打印学期成绩册")

            final_url, print_html = self._postback_submit(q_url, q_html, btn_name, btn_val)
            m_uid = re.search(r"[?&]Id=(\d{8,14})", final_url)
            if m_uid:
                self.username = m_uid.group(1)
            return final_url, print_html

        url = f"{JWC_HOST}/{path}"
        _st, final_url, _ct, raw = self._open(url, headers={"Referer": self._index_url or f"{JWC_HOST}/Index.aspx"})
        html = raw.decode("utf-8", "replace")

        if item.get("uses_term") and term and term != "-1":
            m_ddl = re.search(r'<select[^>]+name="([^"]*wucXndXq[^"]*ddlItem)"[^>]*>(.*?)</select>', html, re.S | re.I)
            if m_ddl:
                ddl_name, ddl_body = m_ddl.group(1), m_ddl.group(2)
                cur_sel = re.search(r'<option[^>]*selected[^>]*value=["\']([^"\']*)["\']', ddl_body, re.I)
                cur_val = html_mod.unescape(cur_sel.group(1)) if cur_sel else ""
                if f'value="{term}"' in ddl_body and cur_val != term:
                    html, final_url = self._postback_select(final_url, html, ddl_name, term)
        return final_url, html

    def _postback_select(self, url: str, html: str, select_name: str, value: str) -> tuple[str, str]:
        fields = self._extract_form_fields(html)
        fields["__EVENTTARGET"] = select_name
        fields["__EVENTARGUMENT"] = ""
        fields[select_name] = value
        action = self._resolve_form_action(url, html)
        data = urllib.parse.urlencode(fields).encode("utf-8")
        _st, final_url, _ct, raw = self._open(
            action, data=data, headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": url}
        )
        return raw.decode("utf-8", "replace"), final_url

    def _postback_submit(self, url: str, html: str, button_name: str, button_value: str) -> tuple[str, str]:
        fields = self._extract_form_fields(html)
        fields["__EVENTTARGET"] = ""
        fields["__EVENTARGUMENT"] = ""
        fields[button_name] = button_value
        action = self._resolve_form_action(url, html)
        data = urllib.parse.urlencode(fields).encode("utf-8")
        _st, final_url, _ct, raw = self._open(
            action, data=data, headers={"Content-Type": "application/x-www-form-urlencoded", "Referer": url}
        )
        return final_url, raw.decode("utf-8", "replace")


# ------------------------------------------------------------ 备用：独立 Edge 窗口登录

def edge_path() -> str | None:
    for p in (
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Edge\Application\msedge.exe"),
    ):
        if p and os.path.exists(p):
            return p
    return None


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) != 0


def cdp_call(port: int, method: str, params: dict | None = None, timeout: float = 15.0) -> dict:
    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3).read())
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    preferred = [t for t in pages if str(t.get("url") or "").startswith(("http://", "https://", "file://"))]
    ws_url = (preferred[0] if preferred else (pages[0] if pages else {})).get("webSocketDebuggerUrl")
    if not ws_url:
        raise RuntimeError("没有可调试的页面")
    path = "/" + ws_url.split("/", 3)[3]
    key = base64.b64encode(os.urandom(16)).decode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        sock.sendall((
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise OSError("WebSocket 握手失败")
            head += chunk
        payload = json.dumps({"id": 1, "method": method, "params": params or {}}).encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        sz = len(payload)
        if sz < 126:
            hdr.append(0x80 | sz)
        elif sz < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", sz)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", sz)
        hdr += mask
        sock.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

        def recv_exact(n: int) -> bytes:
            buf = b""
            while len(buf) < n:
                ch = sock.recv(n - len(buf))
                if not ch:
                    raise OSError("连接断开")
                buf += ch
            return buf

        deadline = time.time() + timeout
        while time.time() < deadline:
            b1, b2 = recv_exact(2)
            op, size = b1 & 0x0F, b2 & 0x7F
            if size == 126:
                size = struct.unpack(">H", recv_exact(2))[0]
            elif size == 127:
                size = struct.unpack(">Q", recv_exact(8))[0]
            m = recv_exact(4) if (b2 & 0x80) else None
            data = recv_exact(size)
            if m:
                data = bytes(b ^ m[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                break
            if op in (0x1, 0x2) and data:
                msg = json.loads(data.decode("utf-8", "replace"))
                if msg.get("id") == 1:
                    if "error" in msg:
                        raise RuntimeError(str(msg["error"]))
                    return msg.get("result") or {}
    finally:
        try:
            sock.close()
        except OSError:
            pass
    raise RuntimeError("CDP 调用超时")


def interactive_browser_login(timeout: float = 300.0) -> tuple[list[dict], str]:
    """弹出纯净独立 Edge 窗口，让用户在窗口内完成统一身份认证，成功后自动关闭并返回 Cookie 与目标 URL。"""
    edge = edge_path()
    if not edge:
        raise LoginError("找不到 Microsoft Edge")
    tmp_prof = tempfile.mkdtemp(prefix="sicnu_edge_login_")
    port = next((p for p in range(9245, 9260) if _port_free(p)), 9245)
    proc = subprocess.Popen([
        edge,
        f"--user-data-dir={tmp_prof}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--disable-extensions",
        "--disable-component-extensions-with-background-pages",
        "--disable-features=msImplicitSignIn,msAccountConsistency,msEdgeAccountConsistency,msEdgeSync,msEdgeOnRamp",
        "--no-service-autorun",
        "--new-window",
        "--window-size=980,760",
        f"--remote-debugging-port={port}",
        CAS_LOGIN_URL,
    ])
    deadline = time.time() + timeout
    try:
        while time.time() < deadline:
            if proc.poll() is not None:
                raise LoginError("登录窗口已关闭")
            err_url = ""
            try:
                targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                urls = [t.get("url") or "" for t in targets if t.get("type") == "page"]
                err_url = next((u for u in urls if "202.115.194.60/error.aspx" in u.lower()), "")
                if not err_url:
                    landed = next((u for u in urls if "202.115.194.60/Index.aspx" in u), "")
                    if not landed and any("202.115.194.60/CasLogin.aspx" in u for u in urls):
                        time.sleep(0.5)
                        continue
                    if landed:
                        cookies = (cdp_call(port, "Storage.getCookies", timeout=5).get("cookies") or [])
                        if any("202.115.194.60" in (c.get("domain") or "") for c in cookies):
                            return cookies, landed
            except Exception:  # noqa: BLE001
                pass
            if err_url:
                raise LoginError(extract_jwc_error(err_url, ""))
            time.sleep(0.8)
        raise LoginError("等待登录超时")
    finally:
        try:
            cdp_call(port, "Browser.close", timeout=2)
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except OSError:
                pass
        shutil.rmtree(tmp_prof, ignore_errors=True)
