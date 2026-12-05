"""川师教务 PDF 导出工具：统一身份认证登录 + 高清 A4 PDF 一键导出桌面端。"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

import pdf_render as R
import sicnu_client as C

FONT = "Microsoft YaHei UI"
DEFAULT_OUT_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "教务PDF导出")

STYLESHEET = f"""
QMainWindow, QWidget#Central {{
    background-color: #F4F7FC;
    color: #0F172A;
    font-family: "{FONT}";
}}
QFrame.Card {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
}}
QLabel.Title {{ font-size: 16pt; font-weight: 700; color: #0F172A; }}
QLabel.H2 {{ font-size: 12pt; font-weight: 700; color: #0F172A; }}
QLabel.Sub {{ font-size: 9pt; color: #64748B; }}
QLabel.FieldLbl {{ font-size: 9pt; font-weight: 600; color: #334155; }}
QLineEdit, QComboBox {{
    background-color: #F8FAFC;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 0 11px;
    min-height: 36px;
    max-height: 36px;
    font-size: 9.5pt;
}}
QLineEdit:focus, QComboBox:focus {{
    background-color: #FFFFFF;
    border-color: #2563EB;
}}
QComboBox:disabled {{
    background-color: #F1F5F9;
    color: #94A3B8;
}}
QComboBox QAbstractItemView {{
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    selection-background-color: #EFF6FF;
    selection-color: #1D4ED8;
    padding: 4px;
}}
QPushButton.Primary {{
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 9px;
    padding: 9px 18px;
    font-size: 9.8pt;
    font-weight: 700;
}}
QPushButton.Primary:hover {{ background-color: #1D4ED8; }}
QPushButton.Primary:disabled {{ background-color: #93C5FD; }}
QPushButton.Secondary {{
    background-color: #F1F5F9;
    color: #334155;
    border: 1px solid #E2E8F0;
    border-radius: 9px;
    padding: 8px 14px;
    font-size: 9.2pt;
    font-weight: 600;
}}
QPushButton.Secondary:hover {{ background-color: #E2E8F0; color: #0F172A; }}
QPushButton.LinkBtn {{
    background: transparent;
    border: none;
    color: #2563EB;
    font-size: 8.8pt;
    font-weight: 600;
    padding: 4px 8px;
}}
QPushButton.LinkBtn:hover {{ color: #1D4ED8; text-decoration: underline; }}
QListWidget {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 6px;
    outline: none;
    font-size: 9.2pt;
}}
QListWidget::item {{
    padding: 6px 10px;
    border-radius: 8px;
    margin: 1px 0;
}}
QListWidget::item:hover:!selected {{ background-color: #F1F5F9; }}
QListWidget::item:selected {{
    background-color: #EFF6FF;
    color: #1D4ED8;
    font-weight: 700;
}}
QCheckBox {{ font-size: 9.2pt; color: #334155; spacing: 7px; }}
"""


def app_icon() -> QIcon:
    for p in (os.path.join(C.APP_DIR, "app.ico"), os.path.join(os.path.dirname(C.APP_DIR), "app.ico")):
        if os.path.exists(p):
            return QIcon(p)
    return QIcon()


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip()


# ------------------------------------------------------------ 后台线程任务

class LoginWorker(QThread):
    succeeded = pyqtSignal(dict)
    captcha_needed = pyqtSignal(str, bytes, bool)
    mfa_needed = pyqtSignal(str, list, str, str)
    failed = pyqtSignal(str)

    def __init__(self, client: C.SicnuClient, username: str, password: str, captcha: str = "", browser_mode: bool = False):
        super().__init__()
        self.client = client
        self.username = username
        self.password = password
        self.captcha = captcha
        self.browser_mode = browser_mode

    def run(self):
        try:
            if self.browser_mode:
                cookies, landed_url = C.interactive_browser_login()
                info = self.client.inject_cookies(cookies, username_hint=self.username, landed_url=landed_url)
            else:
                info = self.client.login_with_password(self.username, self.password, self.captcha)
            self.succeeded.emit(info)
        except C.MfaRequired as exc:
            self.mfa_needed.emit(str(exc), list(exc.methods), exc.current_type, exc.student_name)
        except C.CaptchaRequired as exc:
            self.captcha_needed.emit(str(exc), exc.image_bytes or b"", exc.slider)
        except C.LoginError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"登录异常：{exc}")


class MfaSendWorker(QThread):
    sent = pyqtSignal(str, int)
    failed = pyqtSignal(str)

    def __init__(self, client: C.SicnuClient, re_auth_type: str):
        super().__init__()
        self.client = client
        self.re_auth_type = re_auth_type

    def run(self):
        try:
            msg, sec = self.client.mfa_send_code(self.re_auth_type)
            self.sent.emit(msg, sec)
        except C.LoginError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"发送验证码异常：{exc}")


class MfaSubmitWorker(QThread):
    succeeded = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, client: C.SicnuClient, re_auth_type: str, code: str, trust_device: bool):
        super().__init__()
        self.client = client
        self.re_auth_type = re_auth_type
        self.code = code
        self.trust_device = trust_device

    def run(self):
        try:
            info = self.client.mfa_submit_code(self.re_auth_type, self.code, self.trust_device)
            self.succeeded.emit(info)
        except C.MfaRequired:
            self.failed.emit("二次验证尚未通过或设备指纹未生效，请重试或点击下方「备用：浏览器窗口登录」")
        except C.LoginError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"二次验证异常：{exc}")


class CaptchaRefreshWorker(QThread):
    loaded = pyqtSignal(bytes)

    def __init__(self, client: C.SicnuClient):
        super().__init__()
        self.client = client

    def run(self):
        img = self.client.fetch_captcha_image()
        if img:
            self.loaded.emit(img)


class ExportWorker(QThread):
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, client: C.SicnuClient, item: dict, term: str, output_pdf: str,
                 landscape: bool, watermark: bool, print_bg: bool):
        super().__init__()
        self.client = client
        self.item = item
        self.term = term
        self.output_pdf = output_pdf
        self.landscape = landscape
        self.watermark = watermark
        self.print_bg = print_bg

    def run(self):
        try:
            page_url, raw_html = self.client.fetch_report_html(self.item, self.term)
            if "authserver/login" in page_url or "CasLogin.aspx" in page_url:
                raise RuntimeError("教务登录会话已超时，请退出后重新登录")
            if "error.aspx" in page_url.lower():
                raise RuntimeError(C.extract_jwc_error(page_url, raw_html))
            clean_html = R.prepare_printable_html(
                self.client, page_url, raw_html,
                add_watermark=self.watermark, landscape=self.landscape,
            )
            pdf_path = R.render_html_to_pdf(
                clean_html, self.output_pdf,
                landscape=self.landscape, print_background=self.print_bg,
            )
            self.finished_ok.emit(pdf_path)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


# ------------------------------------------------------------ 主窗口

class ExporterWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.client = C.SicnuClient()
        self.out_dir = DEFAULT_OUT_DIR
        self._worker: QThread | None = None
        self._cap_worker: QThread | None = None
        self._mfa_worker: QThread | None = None
        self._mfa_countdown = 0
        self._mfa_timer = QTimer(self)
        self._mfa_timer.setInterval(1000)
        self._mfa_timer.timeout.connect(self._tick_mfa_countdown)
        self._current_item: dict = C.REPORT_CATALOG[0]

        self.setWindowTitle("川师教务 PDF 导出工具")
        self.setWindowIcon(app_icon())
        self.resize(920, 670)
        self.setMinimumSize(860, 620)

        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack)

        self._build_login_page()
        self._build_workspace_page()
        self.stack.setCurrentIndex(0)
        self._prefill_credentials()

    # ------------------------------------------------------------ 登录页
    def _build_login_page(self):
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        card = QFrame()
        card.setProperty("class", "Card")
        card.setFixedWidth(430)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(30, 28, 30, 26)
        cl.setSpacing(12)

        t = QLabel("川师教务 PDF 导出工具")
        t.setProperty("class", "Title")
        sub = QLabel("直连 202.115.194.60 · 免装 C-Lodop · 一键导出高清 A4 PDF")
        sub.setProperty("class", "Sub")
        sub.setWordWrap(True)
        cl.addWidget(t)
        cl.addWidget(sub)
        cl.addSpacing(4)

        lbl_u = QLabel("学号 / 统一身份认证账号")
        lbl_u.setProperty("class", "FieldLbl")
        self.in_user = QLineEdit()
        self.in_user.setPlaceholderText("请输入学号，例如 2025000001")

        lbl_p = QLabel("密码")
        lbl_p.setProperty("class", "FieldLbl")
        pwd_row = QHBoxLayout()
        pwd_row.setSpacing(6)
        self.in_pwd = QLineEdit()
        self.in_pwd.setPlaceholderText("统一身份认证密码")
        self.in_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.in_pwd.returnPressed.connect(self._do_password_login)
        self.btn_eye = QPushButton("显示")
        self.btn_eye.setProperty("class", "Secondary")
        self.btn_eye.setFixedWidth(58)
        self.btn_eye.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eye.clicked.connect(self._toggle_pwd)
        pwd_row.addWidget(self.in_pwd, 1)
        pwd_row.addWidget(self.btn_eye)

        cl.addWidget(lbl_u)
        cl.addWidget(self.in_user)
        cl.addWidget(lbl_p)
        cl.addLayout(pwd_row)

        # 动态验证码行（默认隐藏）
        self.cap_box = QWidget()
        cap_lay = QVBoxLayout(self.cap_box)
        cap_lay.setContentsMargins(0, 2, 0, 2)
        cap_lay.setSpacing(6)
        lbl_c = QLabel("图形验证码（点击图片可刷新）")
        lbl_c.setProperty("class", "FieldLbl")
        crow = QHBoxLayout()
        crow.setSpacing(8)
        self.in_cap = QLineEdit()
        self.in_cap.setPlaceholderText("请输入右侧验证码")
        self.in_cap.returnPressed.connect(self._do_password_login)
        self.cap_img_btn = QPushButton()
        self.cap_img_btn.setFixedSize(112, 38)
        self.cap_img_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cap_img_btn.setStyleSheet("QPushButton { border: 1px solid #CBD5E1; border-radius: 6px; background: #FFF; padding: 2px; }")
        self.cap_img_btn.clicked.connect(self._refresh_captcha)
        crow.addWidget(self.in_cap, 1)
        crow.addWidget(self.cap_img_btn)
        cap_lay.addWidget(lbl_c)
        cap_lay.addLayout(crow)
        self.cap_box.hide()
        cl.addWidget(self.cap_box)

        # 多因子二次认证区（默认隐藏）
        self.mfa_box = QFrame()
        self.mfa_box.setObjectName("MfaBox")
        self.mfa_box.setStyleSheet(
            "QFrame#MfaBox { background-color: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 10px; }"
        )
        mfa_lay = QVBoxLayout(self.mfa_box)
        mfa_lay.setContentsMargins(12, 10, 12, 10)
        mfa_lay.setSpacing(8)

        mfa_top = QHBoxLayout()
        mfa_top.setSpacing(6)
        self.mfa_title = QLabel("本次登录需要多因子二次认证")
        self.mfa_title.setStyleSheet("color: #1E40AF; font-size: 9pt; font-weight: 700;")
        self.mfa_title.setWordWrap(True)
        self.btn_mfa_back = QPushButton("返回修改账号")
        self.btn_mfa_back.setProperty("class", "LinkBtn")
        self.btn_mfa_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mfa_back.clicked.connect(self._reset_mfa_mode)
        mfa_top.addWidget(self.mfa_title, 1)
        mfa_top.addWidget(self.btn_mfa_back)
        mfa_lay.addLayout(mfa_top)

        self.cmb_mfa_type = QComboBox()
        mfa_lay.addWidget(self.cmb_mfa_type)

        code_row = QHBoxLayout()
        code_row.setSpacing(8)
        self.in_mfa_code = QLineEdit()
        self.in_mfa_code.setPlaceholderText("输入收到的动态验证码")
        self.in_mfa_code.returnPressed.connect(self._do_password_login)
        self.btn_send_mfa = QPushButton("获取验证码")
        self.btn_send_mfa.setProperty("class", "Secondary")
        self.btn_send_mfa.setFixedHeight(36)
        self.btn_send_mfa.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_send_mfa.clicked.connect(self._send_mfa_code)
        code_row.addWidget(self.in_mfa_code, 1)
        code_row.addWidget(self.btn_send_mfa)
        mfa_lay.addLayout(code_row)

        self.chk_trust_device = QCheckBox("信任此设备，下次登录免二次验证")
        self.chk_trust_device.setChecked(True)
        self.chk_trust_device.setStyleSheet("QCheckBox { color: #1E3A8A; font-size: 8.8pt; }")
        mfa_lay.addWidget(self.chk_trust_device)

        self.mfa_box.hide()
        cl.addWidget(self.mfa_box)

        opt_row = QHBoxLayout()
        self.chk_remember = QCheckBox("本机加密记住账号和密码（DPAPI）")
        self.chk_remember.setChecked(True)
        opt_row.addWidget(self.chk_remember)
        opt_row.addStretch()
        cl.addLayout(opt_row)

        self.btn_login = QPushButton("账号密码登录")
        self.btn_login.setProperty("class", "Primary")
        self.btn_login.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_login.clicked.connect(self._do_password_login)

        self.btn_browser_login = QPushButton("备用：浏览器窗口登录（扫码 / 滑块验证时使用）")
        self.btn_browser_login.setProperty("class", "Secondary")
        self.btn_browser_login.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browser_login.clicked.connect(self._do_browser_login)

        self.login_status = QLabel("")
        self.login_status.setWordWrap(True)
        self.login_status.setStyleSheet("color: #DC2626; font-size: 8.8pt;")

        cl.addSpacing(2)
        cl.addWidget(self.btn_login)
        cl.addWidget(self.btn_browser_login)
        cl.addWidget(self.login_status)

        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.stack.addWidget(page)

    def _prefill_credentials(self):
        u, p = C.load_credentials()
        if u:
            self.in_user.setText(u)
        if p:
            self.in_pwd.setText(p)

    def _toggle_pwd(self):
        show = self.in_pwd.echoMode() == QLineEdit.EchoMode.Password
        self.in_pwd.setEchoMode(QLineEdit.EchoMode.Normal if show else QLineEdit.EchoMode.Password)
        self.btn_eye.setText("隐藏" if show else "显示")

    def _set_login_busy(self, busy: bool, msg: str = "", status_type: str = "error"):
        self.btn_login.setEnabled(not busy)
        self.btn_browser_login.setEnabled(not busy)
        self.btn_send_mfa.setEnabled(not busy and self._mfa_countdown <= 0)
        if busy:
            self.btn_login.setText("正在完成二次验证…" if not self.mfa_box.isHidden() else "正在登录教务系统…")
        else:
            self.btn_login.setText("完成验证并进入教务系统" if not self.mfa_box.isHidden() else "账号密码登录")
        color_map = {"ok": "#059669", "info": "#2563EB", "busy": "#475569", "error": "#DC2626"}
        color = color_map["busy"] if busy else color_map.get(status_type, "#DC2626")
        self.login_status.setStyleSheet(f"color: {color}; font-size: 8.8pt;")
        self.login_status.setText(msg)

    def _do_password_login(self):
        if not self.mfa_box.isHidden():
            code = self.in_mfa_code.text().strip()
            if not code:
                return self._set_login_busy(False, "请先点击「获取验证码」，并输入收到的验证码")
            re_auth_type = str(self.cmb_mfa_type.currentData() or "4")
            trust = self.chk_trust_device.isChecked()
            self._set_login_busy(True, "正在提交二次验证码并进入教务系统…", status_type="busy")
            self._mfa_worker = MfaSubmitWorker(self.client, re_auth_type, code, trust)
            self._mfa_worker.succeeded.connect(self._on_login_ok)
            self._mfa_worker.failed.connect(lambda m: self._set_login_busy(False, m))
            self._mfa_worker.start()
            return

        u = self.in_user.text().strip()
        p = self.in_pwd.text()
        cap = self.in_cap.text().strip() if self.cap_box.isVisible() else ""
        if not u or not p:
            return self._set_login_busy(False, "请输入学号和密码")
        self._set_login_busy(True, "正在连接统一身份认证并进入教务平台…", status_type="busy")
        self._worker = LoginWorker(self.client, u, p, cap, browser_mode=False)
        self._worker.succeeded.connect(self._on_login_ok)
        self._worker.captcha_needed.connect(self._on_captcha_needed)
        self._worker.mfa_needed.connect(self._on_mfa_needed)
        self._worker.failed.connect(lambda m: self._set_login_busy(False, m))
        self._worker.start()

    def _do_browser_login(self):
        self._set_login_busy(True, "已弹出独立 Edge 登录窗口，请在窗口中完成认证…", status_type="busy")
        self._worker = LoginWorker(self.client, self.in_user.text().strip(), "", "", browser_mode=True)
        self._worker.succeeded.connect(self._on_login_ok)
        self._worker.failed.connect(lambda m: self._set_login_busy(False, m))
        self._worker.start()

    def _on_mfa_needed(self, msg: str, methods: list, current_type: str, student_name: str):
        self.cap_box.hide()
        self.in_user.setEnabled(False)
        self.in_pwd.setEnabled(False)
        self.mfa_title.setText(f"你好，{student_name} · 需要多因子二次认证" if student_name else "本次登录需要多因子二次认证")

        self.cmb_mfa_type.blockSignals(True)
        self.cmb_mfa_type.clear()
        sel_idx = 0
        for idx, (val, lbl) in enumerate(methods):
            self.cmb_mfa_type.addItem(lbl, val)
            if val == current_type:
                sel_idx = idx
        self.cmb_mfa_type.setCurrentIndex(sel_idx)
        self.cmb_mfa_type.blockSignals(False)

        self.in_mfa_code.clear()
        self._mfa_timer.stop()
        self._mfa_countdown = 0
        self.btn_send_mfa.setText("获取验证码")
        self.btn_send_mfa.setEnabled(True)
        self.mfa_box.show()
        self.in_mfa_code.setFocus()
        self._set_login_busy(False, f"{msg}；也可点下方「备用：浏览器窗口登录」扫码", status_type="info")

    def _send_mfa_code(self):
        re_auth_type = str(self.cmb_mfa_type.currentData() or "4")
        self.btn_send_mfa.setEnabled(False)
        self.btn_send_mfa.setText("发送中…")
        self._mfa_worker = MfaSendWorker(self.client, re_auth_type)
        self._mfa_worker.sent.connect(self._on_mfa_sent)
        self._mfa_worker.failed.connect(self._on_mfa_send_failed)
        self._mfa_worker.start()

    def _on_mfa_sent(self, msg: str, sec: int):
        self._mfa_countdown = sec
        self.btn_send_mfa.setEnabled(False)
        self.btn_send_mfa.setText(f"{sec}s 后重发")
        self._mfa_timer.start()
        self._set_login_busy(False, msg, status_type="ok")
        self.in_mfa_code.setFocus()

    def _on_mfa_send_failed(self, msg: str):
        self._mfa_countdown = 0
        self._mfa_timer.stop()
        self.btn_send_mfa.setText("获取验证码")
        self.btn_send_mfa.setEnabled(True)
        self._set_login_busy(False, msg, status_type="error")

    def _tick_mfa_countdown(self):
        self._mfa_countdown -= 1
        if self._mfa_countdown <= 0:
            self._mfa_timer.stop()
            self.btn_send_mfa.setText("获取验证码")
            self.btn_send_mfa.setEnabled(True)
        else:
            self.btn_send_mfa.setText(f"{self._mfa_countdown}s 后重发")

    def _reset_mfa_mode(self):
        self._mfa_timer.stop()
        self._mfa_countdown = 0
        self.mfa_box.hide()
        self.in_user.setEnabled(True)
        self.in_pwd.setEnabled(True)
        self.btn_send_mfa.setText("获取验证码")
        self.btn_send_mfa.setEnabled(True)
        self.client = C.SicnuClient()
        self._set_login_busy(False, "")

    def _on_captcha_needed(self, msg: str, img_bytes: bytes, slider: bool):
        if slider:
            self._set_login_busy(False, msg)
            return
        self.cap_box.show()
        self.in_cap.clear()
        self.in_cap.setFocus()
        if img_bytes:
            self._set_captcha_pixmap(img_bytes)
        self._set_login_busy(False, msg)

    def _set_captcha_pixmap(self, img_bytes: bytes):
        pm = QPixmap()
        if pm.loadFromData(img_bytes):
            self.cap_img_btn.setIcon(QIcon(pm))
            self.cap_img_btn.setIconSize(self.cap_img_btn.size())

    def _refresh_captcha(self):
        self._cap_worker = CaptchaRefreshWorker(self.client)
        self._cap_worker.loaded.connect(self._set_captcha_pixmap)
        self._cap_worker.start()

    def _on_login_ok(self, info: dict):
        if self.chk_remember.isChecked() and self.in_user.text().strip() and self.in_pwd.text():
            try:
                C.save_credentials(self.in_user.text().strip(), self.in_pwd.text())
            except Exception:  # noqa: BLE001
                pass
        elif not self.chk_remember.isChecked():
            C.clear_credentials()

        self._mfa_timer.stop()
        self._mfa_countdown = 0
        self.mfa_box.hide()
        self.cap_box.hide()
        self.in_user.setEnabled(True)
        self.in_pwd.setEnabled(True)
        self._set_login_busy(False, "")
        self._populate_workspace(info)
        self.stack.setCurrentIndex(1)

    # ------------------------------------------------------------ 工作区页
    def _build_workspace_page(self):
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # 顶部栏
        top_card = QFrame()
        top_card.setProperty("class", "Card")
        th = QHBoxLayout(top_card)
        th.setContentsMargins(16, 12, 16, 12)
        th.setSpacing(10)

        t_lbl = QLabel("川师教务 PDF 导出")
        t_lbl.setProperty("class", "H2")
        self.stu_badge = QLabel("未登录")
        self.stu_badge.setStyleSheet(
            "background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; "
            "border-radius: 11px; padding: 3px 10px; font-size: 8.8pt; font-weight: 600;"
        )
        self.dir_lbl = QLabel(f"保存至：{self.out_dir}")
        self.dir_lbl.setProperty("class", "Sub")
        btn_dir = QPushButton("更改目录")
        btn_dir.setProperty("class", "Secondary")
        btn_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_dir.clicked.connect(self._choose_dir)
        btn_logout = QPushButton("退出登录")
        btn_logout.setProperty("class", "LinkBtn")
        btn_logout.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_logout.clicked.connect(self._logout)

        th.addWidget(t_lbl)
        th.addWidget(self.stu_badge)
        th.addStretch(1)
        th.addWidget(self.dir_lbl)
        th.addWidget(btn_dir)
        th.addWidget(btn_logout)
        root.addWidget(top_card)

        # 主体左右栏
        body = QHBoxLayout()
        body.setSpacing(12)

        # 左栏：报表列表
        left_wrap = QVBoxLayout()
        left_wrap.setSpacing(6)
        l_head = QLabel("选择要导出的官方文件")
        l_head.setProperty("class", "FieldLbl")
        self.report_list = QListWidget()
        self.report_list.setFixedWidth(295)
        self.report_list.currentItemChanged.connect(self._on_report_selected)
        self._fill_catalog()
        left_wrap.addWidget(l_head)
        left_wrap.addWidget(self.report_list, 1)
        body.addLayout(left_wrap)

        # 右栏：配置与导出
        right = QVBoxLayout()
        right.setSpacing(12)

        info_card = QFrame()
        info_card.setProperty("class", "Card")
        il = QVBoxLayout(info_card)
        il.setContentsMargins(18, 15, 18, 15)
        il.setSpacing(4)
        self.r_title = QLabel()
        self.r_title.setProperty("class", "H2")
        self.r_desc = QLabel()
        self.r_desc.setProperty("class", "Sub")
        self.r_desc.setWordWrap(True)
        il.addWidget(self.r_title)
        il.addWidget(self.r_desc)
        right.addWidget(info_card)

        opt_card = QFrame()
        opt_card.setProperty("class", "Card")
        ol = QVBoxLayout(opt_card)
        ol.setContentsMargins(18, 16, 18, 16)
        ol.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(12)
        t_col = QVBoxLayout()
        t_col.setSpacing(4)
        t_col.addWidget(self._flbl("选择学期"))
        self.cmb_term = QComboBox()
        self.cmb_term.currentIndexChanged.connect(self._update_suggested_filename)
        t_col.addWidget(self.cmb_term)

        o_col = QVBoxLayout()
        o_col.setSpacing(4)
        o_col.addWidget(self._flbl("纸张方向"))
        self.cmb_orient = QComboBox()
        self.cmb_orient.addItem("自动推荐（按报表自适应）", "auto")
        self.cmb_orient.addItem("纵向 A4", "portrait")
        self.cmb_orient.addItem("横向 A4", "landscape")
        o_col.addWidget(self.cmb_orient)
        row1.addLayout(t_col, 3)
        row1.addLayout(o_col, 2)
        ol.addLayout(row1)

        ol.addWidget(self._flbl("导出文件名"))
        self.in_filename = QLineEdit()
        ol.addWidget(self.in_filename)

        chk_row = QHBoxLayout()
        chk_row.setSpacing(16)
        self.chk_watermark = QCheckBox("附加教务处防伪水印")
        self.chk_bg = QCheckBox("保留页面背景与边框")
        self.chk_bg.setChecked(True)
        self.chk_open = QCheckBox("导出后自动打开")
        self.chk_open.setChecked(True)
        chk_row.addWidget(self.chk_watermark)
        chk_row.addWidget(self.chk_bg)
        chk_row.addWidget(self.chk_open)
        chk_row.addStretch()
        ol.addLayout(chk_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self.btn_export = QPushButton("导出为高清 PDF")
        self.btn_export.setProperty("class", "Primary")
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.clicked.connect(self._do_export)
        btn_open_dir = QPushButton("打开导出目录")
        btn_open_dir.setProperty("class", "Secondary")
        btn_open_dir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open_dir.clicked.connect(self._open_out_dir)
        act_row.addWidget(self.btn_export, 2)
        act_row.addWidget(btn_open_dir, 1)
        ol.addLayout(act_row)
        right.addWidget(opt_card)

        log_card = QFrame()
        log_card.setProperty("class", "Card")
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(16, 12, 16, 12)
        ll.setSpacing(6)
        self.export_status = QLabel("就绪：选择左侧文档后点击「导出为高清 PDF」即可生成（免 C-Lodop）。")
        self.export_status.setProperty("class", "Sub")
        self.export_status.setWordWrap(True)
        ll.addWidget(self.export_status)

        ll.addWidget(self._flbl("最近导出的 PDF（双击直接打开）"))
        self.recent_list = QListWidget()
        self.recent_list.setStyleSheet("QListWidget { border: 1px solid #F1F5F9; background: #F8FAFC; }")
        self.recent_list.itemDoubleClicked.connect(self._open_recent_item)
        ll.addWidget(self.recent_list, 1)
        right.addWidget(log_card, 1)

        body.addLayout(right, 1)
        root.addLayout(body, 1)
        self.stack.addWidget(page)

        # 默认选中第一条报表
        for i in range(self.report_list.count()):
            it = self.report_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole):
                self.report_list.setCurrentItem(it)
                break

    @staticmethod
    def _flbl(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("class", "FieldLbl")
        return lbl

    def _fill_catalog(self):
        last_group = ""
        for item in C.REPORT_CATALOG:
            if item["group"] != last_group:
                last_group = item["group"]
                hdr = QListWidgetItem(f"  {last_group}")
                hdr.setFlags(Qt.ItemFlag.NoItemFlags)
                f = QFont(FONT, 8)
                f.setWeight(QFont.Weight.Bold)
                hdr.setFont(f)
                hdr.setForeground(QColor("#64748B"))
                self.report_list.addItem(hdr)
            li = QListWidgetItem(f"   {item['name']}")
            li.setData(Qt.ItemDataRole.UserRole, item)
            self.report_list.addItem(li)

    def _populate_workspace(self, info: dict):
        name = info.get("name") or "同学"
        uid = info.get("username") or ""
        self.stu_badge.setText(f"{name} · {uid}" if uid else name)

        self.cmb_term.blockSignals(True)
        self.cmb_term.clear()
        terms = info.get("terms") or [("-1", "全部学期")]
        def_term = info.get("default_term") or "-1"
        def_idx = 0
        for idx, (val, lbl) in enumerate(terms):
            self.cmb_term.addItem(lbl, val)
            if val == def_term:
                def_idx = idx
        self.cmb_term.setCurrentIndex(def_idx)
        self.cmb_term.blockSignals(False)
        self._update_suggested_filename()

    def _on_report_selected(self, cur: QListWidgetItem | None, _prev):
        if not cur:
            return
        item = cur.data(Qt.ItemDataRole.UserRole)
        if not item:
            return
        self._current_item = item
        self.r_title.setText(item["name"])
        self.r_desc.setText(item["desc"])
        self.cmb_term.setEnabled(bool(item.get("uses_term")))
        self.chk_watermark.setChecked(bool(item.get("watermark")))
        self.cmb_orient.setCurrentIndex(0)
        self._update_suggested_filename()

    def _update_suggested_filename(self):
        item = self._current_item
        uid = self.client.username or "sicnu"
        term_val = self.cmb_term.currentData() or ""
        suffix = f"_{term_val}" if (item.get("uses_term") and term_val and term_val != "-1") else ""
        fname = sanitize_filename(f"{uid}_{item['name']}{suffix}.pdf")
        self.in_filename.setText(fname)

    def _choose_dir(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择 PDF 保存目录", self.out_dir)
        if chosen:
            self.out_dir = chosen
            self.dir_lbl.setText(f"保存至：{self.out_dir}")

    def _open_out_dir(self):
        os.makedirs(self.out_dir, exist_ok=True)
        os.startfile(self.out_dir)

    def _logout(self):
        self._mfa_timer.stop()
        self._mfa_countdown = 0
        self.mfa_box.hide()
        self.cap_box.hide()
        self.in_user.setEnabled(True)
        self.in_pwd.setEnabled(True)
        self.btn_send_mfa.setText("获取验证码")
        self.btn_send_mfa.setEnabled(True)
        self.client = C.SicnuClient()
        self._set_login_busy(False, "")
        self.stack.setCurrentIndex(0)

    def _do_export(self):
        fname = sanitize_filename(self.in_filename.text())
        if not fname:
            fname = f"教务报表_{dt.datetime.now():%Y%m%d_%H%M%S}.pdf"
        if not fname.lower().endswith(".pdf"):
            fname += ".pdf"
        out_path = os.path.join(self.out_dir, fname)

        orient_mode = self.cmb_orient.currentData()
        landscape = self._current_item["landscape"] if orient_mode == "auto" else (orient_mode == "landscape")
        term = (self.cmb_term.currentData() or "") if self._current_item.get("uses_term") else ""

        self.btn_export.setEnabled(False)
        self.btn_export.setText("正在抓取数据并生成高清 PDF…")
        self.export_status.setStyleSheet("color: #2563EB; font-size: 9pt; font-weight: 600;")
        self.export_status.setText(f"正在导出「{self._current_item['name']}」，请稍候…")

        self._worker = ExportWorker(
            self.client, self._current_item, term, out_path,
            landscape, self.chk_watermark.isChecked(), self.chk_bg.isChecked(),
        )
        self._worker.finished_ok.connect(self._on_export_ok)
        self._worker.failed.connect(self._on_export_err)
        self._worker.start()

    def _on_export_ok(self, pdf_path: str):
        self.btn_export.setEnabled(True)
        self.btn_export.setText("导出为高清 PDF")
        self.export_status.setStyleSheet("color: #059669; font-size: 9pt; font-weight: 600;")
        self.export_status.setText(f"导出成功：{pdf_path}")
        it = QListWidgetItem(f"{dt.datetime.now():%H:%M:%S}  {os.path.basename(pdf_path)}")
        it.setData(Qt.ItemDataRole.UserRole, pdf_path)
        self.recent_list.insertItem(0, it)
        if self.chk_open.isChecked() and os.path.exists(pdf_path):
            os.startfile(pdf_path)

    def _on_export_err(self, err: str):
        self.btn_export.setEnabled(True)
        self.btn_export.setText("导出为高清 PDF")
        self.export_status.setStyleSheet("color: #DC2626; font-size: 9pt; font-weight: 600;")
        self.export_status.setText(f"导出失败：{err}")

    def _open_recent_item(self, item: QListWidgetItem):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and os.path.exists(path):
            os.startfile(path)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLESHEET)
    win = ExporterWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
