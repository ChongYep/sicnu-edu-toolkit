"""PyQt6 现代玻璃风课表小窗：Hero 焦点横幅 + 顶部周历胶囊 + 垂直时间线 + 分段渐近周课表。"""
from __future__ import annotations

import datetime as dt
import os

from PyQt6.QtCore import QDate, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction, QColor, QFont, QFontMetrics, QIcon, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QDateEdit, QDialog, QFrame, QGraphicsDropShadowEffect,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
    QStackedWidget, QSystemTrayIcon, QTextEdit, QVBoxLayout, QWidget,
)

import schedule as S

FONT = "Microsoft YaHei UI"
SHADOW_M = 14
TODAY_SIZE = (404 + SHADOW_M * 2, 668 + SHADOW_M * 2)
WEEK_SIZE = (852 + SHADOW_M * 2, 660 + SHADOW_M * 2)
THEME_ORDER = ("light", "vivid", "dark")

THEMES = {
    "light": {
        "label": "晨雾琉璃", "dark": False, "solid": False,
        "bg_top": "#F8FAFF", "bg_bot": "#EEF3FB", "glow": "#60A5FA", "rim": (255, 255, 255, 195),
        "surface": "#FFFFFF", "surface2": "#F1F5F9", "border": "#E2E8F0",
        "text": "#0F172A", "sub": "#475569", "dim": "#94A3B8",
        "accent": "#3B6EF6", "accent2": "#6366F1", "green": "#10B981", "red": "#EF4444", "yellow": "#F59E0B",
    },
    "vivid": {
        "label": "炫彩画布", "dark": False, "solid": True,
        "bg_top": "#FBF8FF", "bg_bot": "#F1F5FF", "glow": "#A78BFA", "rim": (255, 255, 255, 195),
        "surface": "#FFFFFF", "surface2": "#F3F4F8", "border": "#E4E7F2",
        "text": "#0F172A", "sub": "#475569", "dim": "#94A3B8",
        "accent": "#4F46E5", "accent2": "#EC4899", "green": "#10B981", "red": "#EF4444", "yellow": "#F59E0B",
    },
    "dark": {
        "label": "极光暗夜", "dark": True, "solid": False,
        "bg_top": "#101726", "bg_bot": "#0B101B", "glow": "#38BDF8", "rim": (255, 255, 255, 24),
        "surface": "#162033", "surface2": "#1D2940", "border": "#273652",
        "text": "#F1F5F9", "sub": "#94A3B8", "dim": "#64748B",
        "accent": "#3B82F6", "accent2": "#818CF8", "green": "#34D399", "red": "#F87171", "yellow": "#FBBF24",
    },
}


def mix(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, float(t)))
    a, b = QColor(c1), QColor(c2)
    return QColor(int(a.red() * (1 - t) + b.red() * t), int(a.green() * (1 - t) + b.green() * t),
                  int(a.blue() * (1 - t) + b.blue() * t)).name()


def qfont(pt: float, bold: bool = False) -> QFont:
    f = QFont(FONT)
    f.setPointSizeF(pt)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def make_grad(x1: float, y1: float, x2: float, y2: float, c1: str, c2: str) -> QLinearGradient:
    g = QLinearGradient(x1, y1, x2, y2)
    g.setColorAt(0.0, QColor(c1))
    g.setColorAt(1.0, QColor(c2))
    return g


def draw_pill(p: QPainter, rect: QRectF, bg: QColor | QLinearGradient, text: str, fg: str, font: QFont, r: float | None = None):
    p.setBrush(bg)
    p.setPen(Qt.PenStyle.NoPen)
    rad = rect.height() / 2.0 if r is None else r
    p.drawRoundedRect(rect, rad, rad)
    p.setPen(QColor(fg))
    p.setFont(font)
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


def _lbl(text: str = "", pt: float = 9.0, bold: bool = False, align=None) -> QLabel:
    l = QLabel(text)
    l.setFont(qfont(pt, bold))
    if align is not None:
        l.setAlignment(align)
    return l


def _btn(text: str, w: int | None = None, h: int = 26, cb=None) -> QPushButton:
    b = QPushButton(text)
    if w:
        b.setFixedSize(w, h)
    else:
        b.setFixedHeight(h)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if cb:
        b.clicked.connect(cb)
    return b


def make_app_icon() -> QIcon:
    ico = os.path.join(S.APP_DIR, "app.ico")
    if os.path.exists(ico):
        return QIcon(ico)
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_pill(p, QRectF(4, 4, 56, 56), make_grad(0, 0, 64, 64, "#3B6EF6", "#6366F1"), "课", "#FFFFFF", qfont(22, True), 14)
    p.end()
    return QIcon(pm)


class GlassRoot(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = THEMES["light"]
        sh = QGraphicsDropShadowEffect(self)
        sh.setBlurRadius(26)
        sh.setOffset(0, 6)
        sh.setColor(QColor(15, 23, 42, 65))
        self.setGraphicsEffect(sh)

    def set_theme(self, theme: dict):
        self._theme = theme
        self.update()

    def paintEvent(self, _e):
        t, w, h = self._theme, float(self.width()), float(self.height())
        r = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(r, 20, 20)
        p.save()
        p.setClipPath(clip)
        p.fillRect(r, make_grad(0, 0, 0, h, t["bg_top"], t["bg_bot"]))
        gc = QColor(t["glow"])
        gc.setAlpha(44 if t["dark"] else 38)
        glow = QRadialGradient(QPointF(w * 0.84, h * 0.07), w * 0.68)
        glow.setColorAt(0.0, gc)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(r, glow)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(t["border"]), 1.0))
        p.drawRoundedRect(r, 20, 20)
        p.setPen(QPen(QColor(*t["rim"]), 1.0))
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3.0, h - 3.0), 19, 19)


class SegmentedToggle(QWidget):
    toggled = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(108, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._value, self._theme = "today", THEMES["light"]

    def set_state(self, value: str, theme: dict):
        self._value, self._theme = value, theme
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            nxt = "today" if e.position().x() < self.width() / 2 else "week"
            if nxt != self._value:
                self.toggled.emit(nxt)

    def paintEvent(self, _e):
        t, w, h = self._theme, float(self.width()), float(self.height())
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(t["surface2"]))
        p.setPen(QPen(QColor(t["border"]), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 15, 15)
        half = (w - 6.0) / 2.0
        pill = QRectF(3.0 if self._value == "today" else 3.0 + half, 3.0, half, h - 6.0)
        p.setBrush(make_grad(pill.left(), pill.top(), pill.right(), pill.bottom(), t["accent"], t["accent2"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(pill, 12, 12)
        for idx, (k, lbl) in enumerate((("today", "日程"), ("week", "课表"))):
            active = k == self._value
            p.setPen(QColor("#FFFFFF" if active else t["sub"]))
            p.setFont(qfont(8.5, active))
            p.drawText(QRectF(3.0 + idx * half, 0, half, h), Qt.AlignmentFlag.AlignCenter, lbl)


class CircleIconButton(QPushButton):
    def __init__(self, kind: str, parent=None):
        super().__init__("↻" if kind == "sync" else "", parent)
        self._kind, self._dot, self._theme = kind, None, THEMES["light"]
        self.setFixedSize(28, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def apply_style(self, theme: dict, dot_color: str | None = None):
        self._theme, self._dot = theme, dot_color
        hbg = mix(theme["accent"], theme["surface"], 0.86 if not theme["dark"] else 0.72)
        self.setStyleSheet(
            f"QPushButton {{ background: {theme['surface']}; color: {theme['sub']}; border: 1px solid {theme['border']}; "
            f"border-radius: 14px; font-family: '{FONT}'; font-size: 11.5pt; padding: 0 0 1px 0; }}"
            f"QPushButton:hover {{ background: {hbg}; border-color: {mix(theme['accent'], theme['border'], 0.45)}; color: {theme['accent']}; }}"
        )
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._kind == "theme":
            fg = QColor(self._theme["accent"] if self.underMouse() else self._theme["sub"])
            r = QRectF(8.0, 8.0, 12.0, 12.0)
            p.setPen(QPen(fg, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)
            p.setBrush(fg)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPie(r, 90 * 16, 180 * 16)
        if self._dot:
            p.setBrush(QColor(self._dot))
            p.setPen(QPen(QColor(self._theme["surface"]), 1.3))
            p.drawEllipse(QRectF(self.width() - 8.5, 1.5, 7.0, 7.0))


class DayCapsuleBar(QWidget):
    date_selected = pyqtSignal(dt.date)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(66)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._days, self._theme, self._hover = [], THEMES["light"], -1

    def set_data(self, monday: dt.date, selected: dt.date, today: dt.date, grid: dict[int, list[dict]], theme: dict):
        self._theme = theme
        self._days = [
            (monday + dt.timedelta(days=i), (monday + dt.timedelta(days=i)) == selected,
             (monday + dt.timedelta(days=i)) == today,
             [c.get("color") or theme["accent"] for c in grid.get(i + 1, [])])
            for i in range(7)
        ]
        self.update()

    def _hit(self, x: float) -> int:
        idx = int(x / max(1.0, self.width() / 7.0))
        return idx if (self._days and 0 <= idx < 7) else -1

    def mouseMoveEvent(self, e):
        idx = self._hit(e.position().x())
        if idx != self._hover:
            self._hover = idx
            self.update()

    def leaveEvent(self, _e):
        if self._hover != -1:
            self._hover = -1
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and (idx := self._hit(e.position().x())) >= 0:
            self.date_selected.emit(self._days[idx][0])

    def paintEvent(self, _e):
        if not self._days:
            return
        t, cw, p = self._theme, self.width() / 7.0, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, (day, is_sel, is_today, cols) in enumerate(self._days):
            r = QRectF(i * cw + 3.0, 2.0, cw - 6.0, self.height() - 4.0)
            if is_sel:
                p.setBrush(make_grad(r.left(), r.top(), r.right(), r.bottom(), t["accent"], t["accent2"]))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(r, 12, 12)
            elif is_today or i == self._hover:
                p.setBrush(QColor(t["surface"] if is_today else t["surface2"]))
                p.setPen(QPen(QColor(t["accent"]), 1.5) if is_today else Qt.PenStyle.NoPen)
                p.drawRoundedRect(r, 12, 12)
            p.setPen(QColor("#FFFFFF" if is_sel else (t["accent"] if is_today else t["dim"])))
            p.setFont(qfont(7.5, is_sel or is_today))
            p.drawText(QRectF(r.x(), 7, r.width(), 14), Qt.AlignmentFlag.AlignCenter, S.WEEKDAY_CN[i])
            p.setPen(QColor("#FFFFFF" if is_sel else (t["accent"] if is_today else t["text"])))
            p.setFont(qfont(10.5, True))
            p.drawText(QRectF(r.x(), 22, r.width(), 22), Qt.AlignmentFlag.AlignCenter, str(day.day))
            dots = cols[:3]
            if dots:
                sx = r.center().x() - (len(dots) - 1) * 4.2
                p.setPen(Qt.PenStyle.NoPen)
                for k, col in enumerate(dots):
                    p.setBrush(QColor("#FFFFFF" if is_sel else col))
                    p.drawEllipse(QRectF(sx + k * 8.4 - 2.3, 49, 4.6, 4.6))
            else:
                p.setPen(QColor(255, 255, 255, 150) if is_sel else QColor(t["dim"]))
                p.setFont(qfont(8))
                p.drawText(QRectF(r.x(), 44, r.width(), 14), Qt.AlignmentFlag.AlignCenter, "·")


class HeroBanner(QWidget):
    course_clicked = pyqtSignal(dict)
    reset_today = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode, self._course, self._info, self._theme = "empty", None, {}, THEMES["light"]

    def set_data(self, selected: dt.date, today: dt.date, courses: list[dict],
                 tm: list[dict], has_sched: bool, now_min: int, theme: dict):
        self._theme, self._course = theme, None
        if selected != today:
            self._mode, self._info = "preview", {"day": selected, "count": len(courses)}
        elif (live := next((c for c in courses if c["start"] <= now_min < c["end"]), None)) or (
                nxt := next((c for c in courses if c["start"] > now_min), None)):
            self._mode = "live" if live else "next"
            self._course = live or nxt
            self._info = {"now": now_min}
        else:
            self._mode = "done" if courses else "empty"
            self._info = {"count": len(courses), "tm": tm, "has_sched": has_sched}
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            (self.reset_today.emit() if self._mode == "preview" else (self.course_clicked.emit(self._course) if self._course else None))

    def paintEvent(self, _e):
        t, w, h = self._theme, float(self.width()), float(self.height())
        r, p = QRectF(0.5, 0.5, w - 1.0, h - 1.0), QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._mode == "preview":
            p.setBrush(QColor(t["surface"]))
            p.setPen(QPen(QColor(t["accent"]), 1.5))
            p.drawRoundedRect(r, 16, 16)
            day, cnt = self._info["day"], self._info["count"]
            p.setPen(QColor(t["text"]))
            p.setFont(qfont(11.5, True))
            p.drawText(QRectF(16, 18, w - 115, 26), Qt.AlignmentFlag.AlignVCenter, f"周{S.WEEKDAY_CN[day.weekday()]} · {day.month}月{day.day}日")
            p.setPen(QColor(t["sub"]))
            p.setFont(qfont(8.8))
            p.drawText(QRectF(16, 48, w - 115, 22), Qt.AlignmentFlag.AlignVCenter, f"当日共 {cnt} 节课程安排" if cnt else "当日没有课程安排")
            btn = QRectF(w - 92, (h - 30) / 2, 76, 30)
            draw_pill(p, btn, make_grad(btn.left(), btn.top(), btn.right(), btn.bottom(), t["accent"], t["accent2"]),
                      "回到今天", "#FFFFFF", qfont(8.5, True), 15)
            return

        c1, c2 = ((self._course.get("color") or t["accent"], mix(self._course.get("color") or t["accent"], "#0F172A", 0.32))
                  if self._mode == "live" else ((t["accent"], t["accent2"]) if self._mode == "next"
                  else (("#115E59", "#1E3A8A") if t["dark"] else ("#0D9488", "#2563EB"))))
        clip = QPainterPath()
        clip.addRoundedRect(r, 16, 16)
        p.save()
        p.setClipPath(clip)
        p.fillRect(r, make_grad(0, 0, w, h, c1, c2))
        p.setPen(Qt.PenStyle.NoPen)
        for pt, rad, al in ((QPointF(w - 22, 18), 52, 26), (QPointF(w - 64, h + 6), 44, 16)):
            p.setBrush(QColor(255, 255, 255, al))
            p.drawEllipse(pt, rad, rad)
        p.restore()

        pf = qfont(7.5, True)
        if self._mode in ("live", "next"):
            co, now = self._course, self._info["now"]
            pill_txt = "● 正在上课" if self._mode == "live" else "⏳ 下一节课"
            right_txt = f"还剩 {S.human_delta(co['end'] - now)}" if self._mode == "live" else f"{S.human_delta(co['start'] - now)}后开始"
            pw = QFontMetrics(pf).horizontalAdvance(pill_txt) + 18
            draw_pill(p, QRectF(15, 13, pw, 20), QColor(255, 255, 255, 48), pill_txt, "#FFFFFF", pf)
            p.drawText(QRectF(15 + pw, 13, w - 30 - pw, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, right_txt)
            nf = qfont(12, True)
            p.setFont(nf)
            p.drawText(QRectF(16, 37, w - 32, 24), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(nf).elidedText(co.get("name") or "", Qt.TextElideMode.ElideRight, int(w - 32)))
            sp, ep = co.get("start_period"), co.get("end_period")
            per = f"（第{sp}-{ep}节）" if (sp and ep and not co.get("extra")) else ""
            parts = [v for v in (
                f"{S.min_to_text(co['start'])}–{S.min_to_text(co['end'])}{per}" if self._mode == "next" else "",
                f"📍 {co['room']}" if co.get("room") else "",
                co.get("teacher") if self._mode == "live" and co.get("teacher") else "",
            ) if v]
            sf = qfont(8.2)
            p.setPen(QColor(255, 255, 255, 225))
            p.setFont(sf)
            p.drawText(QRectF(16, 62 if self._mode == "live" else 65, w - 32, 18), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(sf).elidedText(" · ".join(parts), Qt.TextElideMode.ElideRight, int(w - 32)))
            if self._mode == "live":
                ratio = max(0.04, min(1.0, (now - co["start"]) / max(1, co["end"] - co["start"])))
                bar = QRectF(16, h - 11, w - 32, 4.0)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 68))
                p.drawRoundedRect(bar, 2, 2)
                p.setBrush(QColor("#FFFFFF"))
                p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * ratio, bar.height()), 2, 2)
        else:
            pill_txt = "✨ 今日已结课" if self._mode == "done" else "☕ 今日无课"
            draw_pill(p, QRectF(15, 13, QFontMetrics(pf).horizontalAdvance(pill_txt) + 18, 20),
                      QColor(255, 255, 255, 45), pill_txt, "#FFFFFF", pf)
            p.setFont(qfont(12, True))
            p.drawText(QRectF(16, 38, w - 32, 24), Qt.AlignmentFlag.AlignVCenter,
                       f"今日 {self._info['count']} 节课已全部完成" if self._mode == "done" else "今天没有课程安排")
            tm = self._info["tm"]
            tm_txt = (f"明日首节 · {S.min_to_text(tm[0]['start'])} {tm[0]['name']}" if tm
                      else ("明天也没有课，好好休息" if self._info["has_sched"] else "点右上角 ↻ 同步课表，或右键登录"))
            sf = qfont(8.3)
            p.setPen(QColor(255, 255, 255, 220))
            p.setFont(sf)
            p.drawText(QRectF(16, 65, w - 32, 18), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(sf).elidedText(tm_txt, Qt.TextElideMode.ElideRight, int(w - 32)))


class TimelineRow(QWidget):
    clicked = pyqtSignal(dict)
    context_requested = pyqtSignal(QPoint, dict)

    def __init__(self, course: dict, state: str, theme: dict, is_first: bool, is_last: bool, parent=None):
        super().__init__(parent)
        self.course, self.state, self.theme = course, state, theme
        self.is_first, self.is_last, self._hover = is_first, is_last, False
        self.setFixedHeight(80)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, _e):
        self._hover = True
        self.update()

    def leaveEvent(self, _e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.course)
        elif e.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(e.globalPosition().toPoint(), self.course)

    def paintEvent(self, _e):
        t, c = self.theme, self.course
        col, past, live = c.get("color") or t["accent"], self.state == "past", self.state == "live"
        w, h, p = float(self.width()), float(self.height()), QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        p.setPen(QColor(t["dim"] if past else (col if live else t["text"])))
        p.setFont(qfont(10, True))
        p.drawText(QRectF(0, 14, 46, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, S.min_to_text(c["start"]))
        p.setPen(QColor(t["dim"]))
        p.setFont(qfont(7.5))
        p.drawText(QRectF(0, 34, 46, 15), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, S.min_to_text(c["end"]))

        rx, cy = 57.0, 24.0
        p.setPen(QPen(QColor(mix(t["border"], t["dim"], 0.25)), 2.0))
        if not self.is_first:
            p.drawLine(QPointF(rx, 0), QPointF(rx, cy - 6))
        if not self.is_last:
            p.drawLine(QPointF(rx, cy + 6), QPointF(rx, h))
        if live:
            hc = QColor(col)
            hc.setAlpha(65)
            p.setBrush(hc)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(rx, cy), 7.0, 7.0)
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(rx, cy), 3.8, 3.8)
        elif past:
            p.setBrush(QColor(t["dim"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(rx, cy), 3.3, 3.3)
        else:
            p.setBrush(QColor(t["surface"]))
            p.setPen(QPen(QColor(col), 2.3))
            p.drawEllipse(QPointF(rx, cy), 4.2, 4.2)

        card = QRectF(70.0, 4.0, w - 72.0, h - 8.0)
        bg = (mix(t["surface2"], t["surface"], 0.25 if self._hover else 0.0) if past
              else mix(col, t["surface"], (0.76 if self._hover else 0.84) if t["dark"] else (0.85 if self._hover else 0.91)))
        bd = col if (live or self._hover) else (mix(t["border"], t["surface2"], 0.35) if past else mix(col, t["border"], 0.55))
        p.setBrush(QColor(bg))
        p.setPen(QPen(QColor(bd), 1.5 if (live or self._hover) else 1.0))
        p.drawRoundedRect(card, 12, 12)

        sp, ep = c.get("start_period"), c.get("end_period")
        per = "临时" if c.get("extra") else (f"{sp}-{ep}节" if (sp and ep and sp != ep) else (f"{sp}节" if sp else ""))
        pw = 0.0
        if per:
            pf = qfont(7.2, True)
            pw = QFontMetrics(pf).horizontalAdvance(per) + 14
            fg_p = t["dim"] if past else col
            draw_pill(p, QRectF(card.right() - 10 - pw, card.y() + 11, pw, 19),
                      QColor(mix(fg_p, t["surface"], 0.86 if not t["dark"] else 0.78)), per, fg_p, pf)

        name = c.get("name") or ""
        tw = max(40.0, card.width() - 24 - (pw + 8 if pw else 0))
        nf = next((qfont(sz, True) for sz in (10.0, 9.2, 8.6)
                   if QFontMetrics(qfont(sz, True)).horizontalAdvance(name) <= tw), qfont(8.8, True))
        p.setPen(QColor(t["sub"] if past else t["text"]))
        p.setFont(nf)
        p.drawText(QRectF(card.x() + 12, card.y() + 10, tw, 22), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(nf).elidedText(name, Qt.TextElideMode.ElideRight, int(tw)))

        meta = "   ".join(v for v in (f"📍 {c['room']}" if c.get("room") else "",
                                      f"👤 {c['teacher']}" if c.get("teacher") else "") if v) or ("本地临时安排" if c.get("extra") else "—")
        mf = qfont(8)
        p.setPen(QColor(t["dim"] if past else t["sub"]))
        p.setFont(mf)
        p.drawText(QRectF(card.x() + 12, card.y() + 39, card.width() - 24, 18), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(mf).elidedText(meta, Qt.TextElideMode.ElideRight, int(card.width() - 24)))


class WeekGrid(QWidget):
    course_clicked = pyqtSignal(dict)
    course_context = pyqtSignal(QPoint, dict)
    blank_context = pyqtSignal(QPoint)
    wheel_step = pyqtSignal(int)
    LEFT_W, HEAD_H, GAP = 46.0, 38.0, 6.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self._schedule, self._week, self._cur_week = None, 1, 1
        self._monday, self._grid, self._theme, self._blocks, self._hover = dt.date.today(), {}, THEMES["light"], [], -1

    def set_data(self, schedule, week: int, cur_week: int, monday: dt.date, grid: dict[int, list[dict]], theme: dict):
        self._schedule, self._week, self._cur_week = schedule, week, cur_week
        self._monday, self._grid, self._theme, self._hover = monday, grid, theme, -1
        self._rebuild_blocks()
        self.update()

    def resizeEvent(self, _e):
        self._rebuild_blocks()

    def _metrics(self):
        periods = (self._schedule or {}).get("periods") or []
        max_p = max([15] + [int(p.get("no") or 0) for p in periods])
        return self.LEFT_W, self.HEAD_H, max(20.0, (self.width() - self.LEFT_W - 2.0) / 7.0), max(12.0, (self.height() - self.HEAD_H - 2.0 - 2 * self.GAP) / max_p), max_p

    @classmethod
    def _py(cls, p_no: int, top: float, rh: float) -> float:
        return top + (p_no - 1) * rh + cls.GAP * ((1 if p_no > 4 else 0) + (1 if p_no > 11 else 0))

    def _rebuild_blocks(self):
        self._blocks = []
        gl, top, dw, rh, _ = self._metrics()
        for d in range(1, 8):
            x0, clusters = gl + (d - 1) * dw, []
            for co in sorted(self._grid.get(d, []), key=lambda x: (x.get("start_period") or 1, -(x.get("end_period") or 1))):
                sp, ep = int(co.get("start_period") or 1), int(co.get("end_period") or 1)
                placed = next((cl for cl in clusters if any(not (ep < int(o.get("start_period") or 1) or sp > int(o.get("end_period") or 1)) for o in cl)), None)
                (placed.append(co) if placed else clusters.append([co]))
            for cl in clusters:
                bw = (dw - 6.0) / len(cl)
                for i, co in enumerate(cl):
                    sp, ep = int(co.get("start_period") or 1), max(int(co.get("start_period") or 1), int(co.get("end_period") or 1))
                    y1, y2 = self._py(sp, top, rh), self._py(ep, top, rh) + rh
                    self._blocks.append((co, QRectF(x0 + 3.0 + i * bw, y1 + 1.5, bw - 2.0, y2 - y1 - 3.0)))

    def _hit(self, pos: QPointF) -> int:
        return next((i for i, (_c, r) in enumerate(self._blocks) if r.contains(pos)), -1)

    def mouseMoveEvent(self, e):
        idx = self._hit(e.position())
        if idx != self._hover:
            self._hover = idx
            self.setCursor(Qt.CursorShape.PointingHandCursor if idx >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _e):
        if self._hover != -1:
            self._hover = -1
            self.update()

    def mouseReleaseEvent(self, e):
        idx = self._hit(e.position())
        if e.button() == Qt.MouseButton.LeftButton and idx >= 0:
            self.course_clicked.emit(self._blocks[idx][0])
        elif e.button() == Qt.MouseButton.RightButton:
            gpos = e.globalPosition().toPoint()
            (self.course_context.emit(gpos, self._blocks[idx][0]) if idx >= 0 else self.blank_context.emit(gpos))

    def wheelEvent(self, e):
        if e.angleDelta().y():
            self.wheel_step.emit(-1 if e.angleDelta().y() > 0 else 1)

    def _now_y(self, top: float, rh: float, max_p: int) -> tuple[float, int] | None:
        ordered = sorted((x for x in ((self._schedule or {}).get("periods") or []) if x.get("no")), key=lambda x: x["no"])
        now = S.now_minutes()
        if not ordered or now < ordered[0]["start"] - 20 or now > ordered[-1]["end"] + 20:
            return None
        for i, item in enumerate(ordered):
            no = int(item["no"])
            if item["start"] <= now <= item["end"]:
                return self._py(no, top, rh) + ((now - item["start"]) / max(1, item["end"] - item["start"])) * rh, now
            if i + 1 < len(ordered) and item["end"] < now < ordered[i + 1]["start"]:
                return self._py(no, top, rh) + rh + (self.GAP / 2 if no in (4, 11) else 0), now
        return (top if now < ordered[0]["start"] else self._py(max_p, top, rh) + rh), now

    def paintEvent(self, _e):
        t, p, today = self._theme, QPainter(self), dt.date.today()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        gl, top, dw, rh, max_p = self._metrics()
        gr, is_cur_week = gl + 7 * dw, (self._week == self._cur_week)

        for d in range(1, 8):
            day = self._monday + dt.timedelta(days=d - 1)
            hr = QRectF(gl + (d - 1) * dw + 5, 2, dw - 10, top - 10)
            lbl = f"周{S.WEEKDAY_CN[d - 1]}  {day.month}/{day.day}" if day.day == 1 else f"周{S.WEEKDAY_CN[d - 1]}  {day.day}"
            if is_cur_week and today.isoweekday() == d:
                draw_pill(p, hr, make_grad(hr.left(), hr.top(), hr.right(), hr.bottom(), t["accent"], t["accent2"]), lbl, "#FFFFFF", qfont(8.3, True), 10)
            else:
                p.setPen(QColor(t["sub"]))
                p.setFont(qfont(8.3))
                p.drawText(hr, Qt.AlignmentFlag.AlignCenter, lbl)

        for s_start, s_end in ((1, 4), (5, 11), (12, max_p)):
            sy1, sy2 = self._py(s_start, top, rh), self._py(s_end, top, rh) + rh
            sr = QRectF(gl, sy1, 7 * dw, sy2 - sy1)
            clip = QPainterPath()
            clip.addRoundedRect(sr, 10, 10)
            p.save()
            p.setClipPath(clip)
            p.fillRect(sr, QColor(t["surface"]))
            if is_cur_week:
                p.fillRect(QRectF(gl + (today.isoweekday() - 1) * dw, sy1, dw, sr.height()),
                           QColor(mix(t["accent"], t["surface"], 0.93 if not t["dark"] else 0.86)))
            for no in range(s_start + 1, s_end + 1):
                ly = self._py(no, top, rh)
                p.setPen(QPen(QColor(mix(t["border"], t["surface"], 0.50)), 1.0))
                p.drawLine(QPointF(gl, ly), QPointF(gr, ly))
            for d in range(1, 7):
                p.setPen(QPen(QColor(mix(t["border"], t["surface"], 0.45)), 1.0))
                p.drawLine(QPointF(gl + d * dw, sy1), QPointF(gl + d * dw, sy2))
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(t["border"]), 1.0))
            p.drawRoundedRect(sr, 10, 10)

        for i, (co, rect) in enumerate(self._blocks):
            self._paint_block_bg(p, co, rect, i == self._hover)

        now_info = self._now_y(top, rh, max_p) if is_cur_week else None
        if now_info:
            ny, tx1 = now_info[0], gl + (today.isoweekday() - 1) * dw
            p.setPen(QPen(QColor(mix(t["red"], t["surface"], 0.72)), 1.0))
            p.drawLine(QPointF(gl, ny), QPointF(gr, ny))
            p.setPen(QPen(QColor(t["red"]), 2.0))
            p.drawLine(QPointF(tx1, ny), QPointF(tx1 + dw, ny))

        for co, rect in self._blocks:
            self._paint_block_text(p, co, rect)

        pmap = {x["no"]: x for x in ((self._schedule or {}).get("periods") or [])}
        for no in range(1, max_p + 1):
            y = self._py(no, top, rh)
            if now_info and abs((y + rh * 0.45) - now_info[0]) < 14:
                continue
            p.setPen(QColor(t["sub"]))
            p.setFont(qfont(7.6, True))
            p.drawText(QRectF(0, y + 1, gl - 7, 13), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(no))
            if no in pmap:
                p.setPen(QColor(t["dim"]))
                p.setFont(qfont(6.3))
                p.drawText(QRectF(0, y + 13, gl - 7, 11), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, S.min_to_text(pmap[no]["start"]))
        if now_info:
            draw_pill(p, QRectF(2.0, now_info[0] - 8.5, gl - 6.0, 17.0), QColor(t["red"]), S.min_to_text(now_info[1]), "#FFFFFF", qfont(6.8, True))

    def _paint_block_bg(self, p: QPainter, co: dict, rect: QRectF, hover: bool):
        t, col = self._theme, co.get("color") or self._theme["accent"]
        if t["solid"]:
            p.setBrush(make_grad(rect.left(), rect.top(), rect.left(), rect.bottom(),
                                 mix(col, "#FFFFFF", 0.10) if hover else col, mix(col, "#0F172A", 0.14 if hover else 0.18)))
            p.setPen(QPen(QColor(mix(col, "#0F172A", 0.25 if hover else 0.15)), 1.4 if hover else 1.0))
            p.drawRoundedRect(rect, 8, 8)
        else:
            a, b = ((0.58, 0.72) if hover else (0.66, 0.78)) if t["dark"] else ((0.76, 0.86) if hover else (0.83, 0.91))
            base = t["surface"] if t["dark"] else "#FFFFFF"
            p.setBrush(make_grad(rect.left(), rect.top(), rect.left(), rect.bottom(), mix(col, base, a), mix(col, base, b)))
            p.setPen(QPen(QColor(col if hover else (mix(col, "#FFFFFF", 0.18) if t["dark"] else mix(col, t["border"], 0.48))), 1.4 if hover else 1.0))
            p.drawRoundedRect(rect, 8, 8)
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(rect.x() + 3, rect.y() + 5, 2.6, max(6.0, rect.height() - 10)), 1.3, 1.3)

    def _paint_block_text(self, p: QPainter, co: dict, rect: QRectF):
        t, col = self._theme, co.get("color") or self._theme["accent"]
        if t["solid"]:
            c = QColor(col)
            fg = "#FFFFFF" if (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) < 165 else "#0F172A"
            sub, lp = mix(fg, col, 0.20), 6.0
        elif t["dark"]:
            fg, sub, lp = t["text"], t["sub"], 9.0
        else:
            fg, sub, lp = mix(col, "#0F172A", 0.62), mix(col, "#334155", 0.52), 9.0

        name, room = co.get("name") or "", co.get("room") or ("临时" if co.get("extra") else "")
        iw = max(20.0, rect.width() - lp - 5.0)
        show_room = bool(room and rect.height() >= 42)
        avail_h = max(12.0, rect.height() - 9.0 - (14.0 if show_room else 0.0))
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWrapAnywhere)
        chosen = next((qfont(sz, True) for sz in (8.2, 7.4, 6.8)
                       if QFontMetrics(qfont(sz, True)).boundingRect(QRect(0, 0, int(iw), 400), flags, name).height() <= avail_h),
                      qfont(6.8, True))
        p.setPen(QColor(fg))
        p.setFont(chosen)
        p.drawText(QRectF(rect.x() + lp, rect.y() + 4.0, iw, avail_h + 2), flags, name)
        if show_room:
            rf = qfont(6.7)
            p.setPen(QColor(sub))
            p.setFont(rf)
            p.drawText(QRectF(rect.x() + lp, rect.bottom() - 16.0, iw, 13.5), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(rf).elidedText(room, Qt.TextElideMode.ElideRight, int(iw)))


# ---------------------------------------------------------------- 主题弹窗

class _StyledDialog(QDialog):
    def __init__(self, parent: QWidget | None, title: str, t: dict, accent: str | None = None, size=(380, 320)):
        super().__init__(parent)
        self.theme = t
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(*size)
        self.setStyleSheet(
            f"QDialog {{ background: {t['bg_top']}; color: {t['text']}; font-family: '{FONT}'; }}"
            f"QLabel {{ color: {t['text']}; }}"
            f"QLineEdit, QTextEdit, QDateEdit {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 6px 10px; font-size: 9.2pt; }}"
            f"QLineEdit:focus, QTextEdit:focus, QDateEdit:focus {{ border-color: {t['accent']}; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        bar = QFrame()
        bar.setFixedHeight(4)
        bar.setStyleSheet(f"background: {accent or t['accent']}; border: none;")
        root.addWidget(bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(22, 16, 22, 18)
        self.body.setSpacing(10)
        root.addLayout(self.body)
        if parent:
            self.move(parent.frameGeometry().center().x() - size[0] // 2, parent.frameGeometry().center().y() - size[1] // 2)

    def add_row(self, label: str, widget: QWidget):
        r, k = QHBoxLayout(), QLabel(label)
        k.setFixedWidth(38)
        k.setStyleSheet(f"color: {self.theme['sub']};")
        r.addWidget(k)
        r.addWidget(widget, 1)
        self.body.addLayout(r)

    def btn(self, text: str, primary: bool = False, cb=None) -> QPushButton:
        t = self.theme
        b = _btn(text, h=32, cb=cb)
        b.setStyleSheet(
            f"QPushButton {{ background: {t['accent'] if primary else t['surface2']}; color: {'#FFF' if primary else t['sub']}; "
            f"border: {('none' if primary else '1px solid ' + t['border'])}; border-radius: 8px; padding: 0 {18 if primary else 14}px; font-weight: {'600' if primary else '500'}; }}"
            f"QPushButton:hover {{ background: {mix(t['accent'], '#000000', 0.1) if primary else t['border']}; color: {'#FFF' if primary else t['text']}; }}"
        )
        return b

    def add_footer(self, *buttons: QPushButton, stretch_after: int = 0):
        f = QHBoxLayout()
        for i, b in enumerate(buttons):
            if i == stretch_after:
                f.addStretch()
            f.addWidget(b)
        self.body.addLayout(f)


class CourseDetailDialog(_StyledDialog):
    def __init__(self, parent, co: dict, t: dict):
        super().__init__(parent, "课程详情", t, accent=co.get("color") or t["accent"], size=(380, 325))
        title = _lbl(co.get("name") or "未命名课程", 12.5, True)
        title.setWordWrap(True)
        self.body.addWidget(title)
        card = QFrame()
        card.setStyleSheet(f"QFrame {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 12px; }}")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)
        sp, ep = co.get("start_period"), co.get("end_period")
        per = f"（第{sp}-{ep}节）" if (sp and ep and not co.get("extra")) else ""
        day_i = max(1, min(7, int(co.get("day") or 1)))
        for k, v in (
            ("时间", f"周{S.WEEKDAY_CN[day_i - 1]}  {S.min_to_text(co['start'])}–{S.min_to_text(co['end'])}{per}"),
            ("地点", " ".join(v for v in (co.get("campus"), co.get("room")) if v) or "—"),
            ("教师", co.get("teacher") or "—"), ("周次", co.get("weeks_text") or "—"), ("类型", co.get("type") or "—"),
        ):
            hl, lk, lv = QHBoxLayout(), QLabel(k), QLabel(v)
            lk.setFixedWidth(36)
            lk.setStyleSheet(f"color: {t['dim']}; border: none;")
            lv.setWordWrap(True)
            lv.setStyleSheet(f"color: {t['text']}; border: none; font-weight: 600;")
            hl.addWidget(lk, alignment=Qt.AlignmentFlag.AlignTop)
            hl.addWidget(lv, 1)
            cl.addLayout(hl)
        self.body.addWidget(card, 1)
        self.add_footer(self.btn("关闭", cb=self.accept))


class TempScheduleDialog(_StyledDialog):
    def __init__(self, parent, ctrl, t: dict, day: dt.date | None = None):
        super().__init__(parent, "添加临时安排", t, size=(395, 340))
        self.ctrl, d = ctrl, day or dt.date.today()
        self.body.addWidget(QLabel("添加本地临时安排（仅存本机，不改教务数据）"))
        self.date_edit = QDateEdit(QDate(d.year, d.month, d.day))
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.name_edit, self.room_edit = QLineEdit("临时补课"), QLineEdit()
        self.room_edit.setPlaceholderText("选填，如 1-A204")
        self.start_edit, self.end_edit = QLineEdit("14:10"), QLineEdit("15:45")
        for lbl, w in (("日期", self.date_edit), ("名称", self.name_edit), ("地点", self.room_edit)):
            self.add_row(lbl, w)
        tr, tw = QHBoxLayout(), QWidget()
        tr.setContentsMargins(0, 0, 0, 0)
        for w in (self.start_edit, QLabel("–"), self.end_edit):
            tr.addWidget(w, 1 if isinstance(w, QLineEdit) else 0)
        tw.setLayout(tr)
        self.add_row("时间", tw)
        self.err = QLabel("")
        self.err.setStyleSheet(f"color: {t['red']}; font-size: 8.5pt;")
        self.body.addWidget(self.err)
        self.body.addStretch()
        self.add_footer(self.btn("取消", cb=self.reject), self.btn("保存", True, self._save))

    def _save(self):
        name = self.name_edit.text().strip()
        try:
            s_min, e_min = S.hhmm(self.start_edit.text()), S.hhmm(self.end_edit.text())
        except ValueError:
            return self.err.setText("时间格式应为 HH:MM（例如 14:10）")
        if not name or e_min <= s_min:
            return self.err.setText("请检查名称和起止时间")
        qd = self.date_edit.date()
        self.ctrl.add_extra(dt.date(qd.year(), qd.month(), qd.day()), name,
                            self.room_edit.text().strip(), S.min_to_text(s_min), S.min_to_text(e_min))
        self.accept()


class CookieDialog(_StyledDialog):
    def __init__(self, parent, ctrl, t: dict):
        super().__init__(parent, "手动更新登录态", t, size=(520, 350))
        self.ctrl = ctrl
        tip = QLabel("1. 点「打开课表页」登录   2. F12 → Network → 刷新   3. 复制 print-data 的 Cookie 整行")
        tip.setWordWrap(True)
        tip.setStyleSheet(f"color: {t['sub']}; font-size: 8.5pt;")
        self.body.addWidget(tip)
        self.editor = QTextEdit()
        self.editor.setPlaceholderText("在此粘贴完整的 Cookie 字符串…")
        self.body.addWidget(self.editor, 1)
        self.err = QLabel("")
        self.err.setStyleSheet(f"color: {t['red']}; font-size: 8.5pt;")
        self.body.addWidget(self.err)
        self.add_footer(self.btn("打开课表页", cb=ctrl.open_course_page),
                        self.btn("取消", cb=self.reject), self.btn("保存并同步", True, self._save), stretch_after=1)

    def _save(self):
        if not self.ctrl.save_cookie(self.editor.toPlainText()):
            return self.err.setText("请粘贴非空的 Cookie 内容")
        self.ctrl.sync_now()
        self.accept()


# ---------------------------------------------------------------- 主窗口

class Widget(QWidget):
    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.theme_name = ctrl.state.get("theme") if ctrl.state.get("theme") in THEMES else "light"
        self.view = ctrl.state.get("view") if ctrl.state.get("view") in ("today", "week") else "today"
        self.week = self._clamped_current_week()
        self._last_today = self.selected_date = dt.date.today()
        self._drag_offset: QPoint | None = None
        op = float(ctrl.state.get("opacity", 1.0))
        self._opacity = 1.0 if op >= 0.95 else op

        self.setWindowTitle("课表小窗")
        self.setWindowIcon(make_app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._apply_flags(bool(ctrl.state.get("topmost", True)), init=True)
        self.setWindowOpacity(self._opacity)

        self._build_ui()
        self.tray = QSystemTrayIcon(make_app_icon(), self)
        self.tray.setToolTip("课表小窗")
        self.tray.activated.connect(self._on_tray)
        self.tray.show()

        self._apply_styles()
        self._apply_geometry(init=True)
        self.refresh_ui()
        self.ctrl.changed.connect(self.refresh_ui)
        self.ctrl.semester_changed.connect(self._on_semester_changed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_ui)
        self._timer.start(20_000)

    @property
    def theme(self) -> dict:
        return THEMES[self.theme_name]

    def _clamped_current_week(self) -> int:
        return max(1, min(S.total_weeks(self.ctrl.schedule), S.week_of(dt.date.today(), S.semester_start(self.ctrl.schedule))))

    def _apply_flags(self, topmost: bool, init: bool = False):
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                            (Qt.WindowType.WindowStaysOnTopHint if topmost else Qt.WindowType(0)))
        if not init:
            self.show()

    def _nav_controls(self):
        tb, sb, seg = CircleIconButton("theme"), CircleIconButton("sync"), SegmentedToggle()
        tb.clicked.connect(self._cycle_theme)
        sb.clicked.connect(self.ctrl.sync_now)
        seg.toggled.connect(self.set_view)
        return tb, sb, seg

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW_M, SHADOW_M, SHADOW_M, SHADOW_M)
        self.root = GlassRoot()
        outer.addWidget(self.root)
        self.stack = QStackedWidget()
        root_lay = QVBoxLayout(self.root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.addWidget(self.stack)

        # ---- Page 0: 日程 ----
        tpage = QWidget()
        tl = QVBoxLayout(tpage)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(8)
        th = QHBoxLayout()
        th.setContentsMargins(18, 16, 18, 2)
        th.setSpacing(8)
        tleft = QVBoxLayout()
        tleft.setSpacing(2)
        self.t_date_lbl, self.t_sub_lbl = _lbl(pt=19, bold=True), _lbl(pt=8.5)
        tleft.addWidget(self.t_date_lbl)
        tleft.addWidget(self.t_sub_lbl)
        th.addLayout(tleft, 1)
        self.t_theme_btn, self.t_sync_btn, self.t_seg = self._nav_controls()
        for w in (self.t_theme_btn, self.t_sync_btn, self.t_seg):
            th.addWidget(w, alignment=Qt.AlignmentFlag.AlignTop)
        tl.addLayout(th)

        self.t_cap_bar, self.t_hero = DayCapsuleBar(), HeroBanner()
        self.t_cap_bar.date_selected.connect(self._select_date)
        self.t_hero.course_clicked.connect(self._open_detail)
        self.t_hero.reset_today.connect(lambda: self._select_date(dt.date.today()))
        for w in (self.t_cap_bar, self.t_hero):
            wrap = QVBoxLayout()
            wrap.setContentsMargins(16, 0, 16, 0)
            wrap.addWidget(w)
            tl.addLayout(wrap)

        self.t_scroll = QScrollArea()
        self.t_scroll.setWidgetResizable(True)
        self.t_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.t_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self.t_list_lay = QVBoxLayout(host)
        self.t_list_lay.setContentsMargins(16, 2, 16, 4)
        self.t_list_lay.setSpacing(0)
        self.t_scroll.setWidget(host)
        tl.addWidget(self.t_scroll, 1)

        tfoot = QHBoxLayout()
        tfoot.setContentsMargins(18, 2, 18, 12)
        self.t_foot_lbl = _lbl(pt=7.8)
        self.t_add_btn = _btn("+ 临时安排", h=24, cb=lambda: TempScheduleDialog(self, self.ctrl, self.theme, self.selected_date).exec())
        tfoot.addWidget(self.t_foot_lbl, 1)
        tfoot.addWidget(self.t_add_btn)
        tl.addLayout(tfoot)
        self.stack.addWidget(tpage)

        # ---- Page 1: 整周 ----
        wpage = QWidget()
        wl = QVBoxLayout(wpage)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(6)
        wh = QHBoxLayout()
        wh.setContentsMargins(20, 14, 18, 4)
        wh.setSpacing(8)
        self.w_title_lbl, self.w_range_lbl = _lbl(pt=17.5, bold=True), _lbl(pt=8.8)
        self.w_prev_btn = _btn("‹", 26, 26, lambda: self._shift_week(-1))
        self.w_cur_btn = _btn("本周", 46, 26, self._goto_today_week)
        self.w_next_btn = _btn("›", 26, 26, lambda: self._shift_week(1))
        self.w_sync_pill = _lbl(pt=7.5)
        self.w_sync_pill.setFixedHeight(22)
        self.w_theme_btn, self.w_sync_btn, self.w_seg = self._nav_controls()
        for item in (self.w_title_lbl, self.w_range_lbl, self.w_prev_btn, self.w_cur_btn, self.w_next_btn):
            wh.addWidget(item)
        wh.addStretch()
        for item in (self.w_sync_pill, self.w_theme_btn, self.w_sync_btn, self.w_seg):
            wh.addWidget(item)
        wl.addLayout(wh)

        gw = QVBoxLayout()
        gw.setContentsMargins(14, 2, 18, 14)
        self.w_grid = WeekGrid()
        self.w_grid.course_clicked.connect(self._open_detail)
        self.w_grid.course_context.connect(self._course_menu)
        self.w_grid.blank_context.connect(self._main_menu)
        self.w_grid.wheel_step.connect(self._shift_week)
        gw.addWidget(self.w_grid, 1)
        wl.addLayout(gw, 1)
        self.stack.addWidget(wpage)
        self.stack.setCurrentIndex(0 if self.view == "today" else 1)

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        elif reason == QSystemTrayIcon.ActivationReason.Context:
            self._main_menu(self.cursor().pos())

    def _apply_styles(self):
        t = self.theme
        self.root.set_theme(t)
        self.setStyleSheet(
            f"QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}"
            f"QScrollBar:vertical {{ width: 4px; background: transparent; margin: 4px 1px; }}"
            f"QScrollBar::handle:vertical {{ background: {mix(t['dim'], t['surface'], 0.45)}; border-radius: 2px; min-height: 24px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}"
        )
        for lbl, key in ((self.t_date_lbl, "text"), (self.t_sub_lbl, "sub"), (self.t_foot_lbl, "dim"),
                         (self.w_title_lbl, "text"), (self.w_range_lbl, "sub")):
            lbl.setStyleSheet(f"color: {t[key]};")
        self.t_add_btn.setStyleSheet(
            f"QPushButton {{ background: {t['surface']}; color: {t['sub']}; border: 1px solid {t['border']}; border-radius: 12px; padding: 0 10px; font-size: 7.8pt; }}"
            f"QPushButton:hover {{ color: {t['accent']}; border-color: {t['accent']}; }}"
        )
        for b in (self.w_prev_btn, self.w_next_btn):
            b.setStyleSheet(f"QPushButton {{ background: {t['surface']}; color: {t['sub']}; border: 1px solid {t['border']}; border-radius: 8px; font-size: 11pt; }}"
                            f"QPushButton:hover {{ color: {t['accent']}; border-color: {t['accent']}; }}")

    def _clamp_pos(self, x: int, y: int, w: int, h: int) -> tuple[int, int]:
        screens = QApplication.screens()
        if not screens:
            return x, y
        center = QPoint(x + w // 2, y + h // 2)
        area = next((s.availableGeometry() for s in screens if s.availableGeometry().contains(center)),
                    QApplication.primaryScreen().availableGeometry())
        return max(area.left(), min(x, area.right() - w + 1)), max(area.top(), min(y, area.bottom() - h + 1))

    def _apply_geometry(self, init: bool = False):
        w, h = TODAY_SIZE if self.view == "today" else WEEK_SIZE
        self.setFixedSize(w, h)
        if init:
            sx, sy = self.ctrl.state.get("x"), self.ctrl.state.get("y")
            if sx is None or sy is None:
                ag = QApplication.primaryScreen().availableGeometry()
                sx, sy = ag.right() - w - 24, ag.bottom() - h - 28
            nx, ny = self._clamp_pos(int(sx), int(sy), w, h)
        else:
            nx, ny = self._clamp_pos(self.x(), self.y(), w, h)
        self.move(nx, ny)

    def refresh_ui(self):
        t, today = self.theme, dt.date.today()
        if today != self._last_today:
            self._last_today = self.selected_date = today
        badge_key, badge_text = self.ctrl.sync_badge()
        dot = t.get(badge_key, t["dim"])
        for btn in (self.t_theme_btn, self.w_theme_btn):
            btn.apply_style(t)
            btn.setToolTip(f"切换主题（当前：{t['label']}）")
        for btn in (self.t_sync_btn, self.w_sync_btn):
            btn.apply_style(t, dot)
            btn.setToolTip(f"立即同步（{badge_text}）")
        self.t_seg.set_state(self.view, t)
        self.w_seg.set_state(self.view, t)
        self._render_today(today, badge_text) if self.view == "today" else self._render_week(today, dot, badge_text)

    def _render_today(self, today: dt.date, badge_text: str):
        t, sched, sel = self.theme, self.ctrl.schedule, self.selected_date
        sel_week = S.week_of(sel, S.semester_start(sched)) if sched else self.week
        monday = S.semester_start(sched) + dt.timedelta(weeks=sel_week - 1)
        grid = S.courses_in_week(sched, sel_week, self.ctrl.overrides, monday)
        courses = S.courses_on(sched, sel, self.ctrl.overrides)
        tm = S.courses_on(sched, today + dt.timedelta(days=1), self.ctrl.overrides)
        now = S.now_minutes()

        self.t_date_lbl.setText(f"{sel.month}月{sel.day}日")
        self.t_sub_lbl.setText(f"第 {sel_week} 周 · 周{S.WEEKDAY_CN[sel.weekday()]} · {badge_text}" +
                               ("（右键登录）" if self.ctrl.status == "expired" else ""))
        self.t_cap_bar.set_data(monday, sel, today, grid, t)
        self.t_hero.set_data(sel, today, courses, tm, bool(sched), now, t)

        while self.t_list_lay.count():
            if (w := self.t_list_lay.takeAt(0).widget()) is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if not courses:
            self.t_list_lay.addStretch(1)
            box = QFrame()
            box.setStyleSheet(f"QFrame {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 14px; }}")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 22, 16, 22)
            bl.setSpacing(8)
            msg = _lbl("当天没有课程安排", 9.5, align=Qt.AlignmentFlag.AlignCenter)
            msg.setStyleSheet(f"color: {t['sub']}; border: none;")
            add = _btn("+ 添加临时安排", h=28, cb=lambda: TempScheduleDialog(self, self.ctrl, self.theme, sel).exec())
            add.setStyleSheet(f"QPushButton {{ background: {t['surface2']}; color: {t['accent']}; border: none; border-radius: 8px; padding: 0 14px; font-weight: 600; }}"
                              f"QPushButton:hover {{ background: {mix(t['accent'], t['surface'], 0.85)}; }}")
            bl.addWidget(msg)
            bl.addWidget(add, alignment=Qt.AlignmentFlag.AlignCenter)
            self.t_list_lay.addWidget(box)
        else:
            for idx, co in enumerate(courses):
                st = ("past" if sel < today else ("upcoming" if sel > today else
                      ("live" if co["start"] <= now < co["end"] else ("past" if co["end"] <= now else "upcoming"))))
                row = TimelineRow(co, st, t, idx == 0, idx == len(courses) - 1)
                row.clicked.connect(self._open_detail)
                row.context_requested.connect(self._course_menu)
                self.t_list_lay.addWidget(row)
        self.t_list_lay.addStretch(1)

        meta = (sched or {}).get("meta", {})
        self.t_foot_lbl.setText(" · ".join(v for v in (
            S.semester_short((meta.get("semester") or {}).get("name") or ""),
            (meta.get("student") or {}).get("name") or "",
        ) if v) or "四川师范大学教务课表")

    def _render_week(self, today: dt.date, dot: str, badge_text: str):
        t, sched = self.theme, self.ctrl.schedule
        cur_week = S.week_of(today, S.semester_start(sched)) if sched else 0
        monday = S.semester_start(sched) + dt.timedelta(weeks=self.week - 1)
        grid = S.courses_in_week(sched, self.week, self.ctrl.overrides, monday)

        self.w_title_lbl.setText(f"第 {self.week} 周")
        r_txt = S.week_range_text(sched, self.week)
        if not self.ctrl.is_current_semester():
            r_txt += f" · {S.semester_short(((sched or {}).get('meta', {}).get('semester') or {}).get('name') or '')}"
        self.w_range_lbl.setText(r_txt)

        off = (self.week != cur_week and 1 <= cur_week <= S.total_weeks(sched))
        bg = mix(t["accent"], t["surface"], 0.85 if not t["dark"] else 0.74) if off else t["surface"]
        self.w_cur_btn.setStyleSheet(
            f"QPushButton {{ background: {bg}; color: {t['accent'] if off else t['sub']}; "
            f"border: 1px solid {mix(t['accent'], t['border'], 0.45) if off else t['border']}; border-radius: 8px; font-weight: {'600' if off else '500'}; }}"
        )
        self.w_sync_pill.setText(f" ● {badge_text} ")
        self.w_sync_pill.setStyleSheet(
            f"background: {mix(dot, t['surface'], 0.90 if not t['dark'] else 0.82)}; color: {t['sub'] if not t['dark'] else t['text']}; "
            f"border: 1px solid {mix(dot, t['border'], 0.55)}; border-radius: 11px; padding: 0 6px;"
        )
        self.w_grid.set_data(sched, self.week, cur_week, monday, grid, t)

    # ------------------------------------------------------------ 交互与菜单
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        elif e.button() == Qt.MouseButton.RightButton:
            self._main_menu(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            nx, ny = self._clamp_pos(self.x(), self.y(), self.width(), self.height())
            if (nx, ny) != (self.x(), self.y()):
                self.move(nx, ny)
            self.ctrl.state["x"], self.ctrl.state["y"] = nx, ny
            self.ctrl.save_state()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.set_view("week" if self.view == "today" else "today")

    def set_view(self, view: str):
        self.view = view
        self.ctrl.state["view"] = view
        self.ctrl.save_state()
        self.stack.setCurrentIndex(0 if view == "today" else 1)
        self._apply_geometry(init=False)
        self.refresh_ui()

    def _select_date(self, day: dt.date):
        self.selected_date = day
        self.refresh_ui()

    def _shift_week(self, delta: int):
        nxt = max(1, min(S.total_weeks(self.ctrl.schedule), self.week + delta))
        if nxt != self.week:
            self.week = nxt
            self.refresh_ui()

    def _goto_today_week(self):
        self.week = self._clamped_current_week()
        self.refresh_ui()

    def _on_semester_changed(self, target_week: int, view: str):
        self.week, self.selected_date = target_week, dt.date.today()
        self.set_view(view)

    def _cycle_theme(self):
        self._set_theme(THEME_ORDER[(THEME_ORDER.index(self.theme_name) + 1) % len(THEME_ORDER)])

    def _set_theme(self, name: str):
        self.theme_name = name if name in THEMES else "light"
        self.ctrl.state["theme"] = self.theme_name
        self.ctrl.save_state()
        self._apply_styles()
        self.refresh_ui()

    def _set_topmost(self, enabled: bool):
        self.ctrl.state["topmost"] = bool(enabled)
        self.ctrl.save_state()
        self._apply_flags(bool(enabled))

    def _set_opacity(self, value: float):
        self._opacity = 1.0 if value >= 0.95 else value
        self.setWindowOpacity(self._opacity)
        self.ctrl.state["opacity"] = self._opacity
        self.ctrl.save_state()

    def _styled_menu(self, title: str = "") -> QMenu:
        t = self.theme
        m = QMenu(title, self)
        m.setStyleSheet(
            f"QMenu {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 5px; font-family: '{FONT}'; font-size: 9pt; }}"
            f"QMenu::item {{ padding: 6px 20px 6px 14px; border-radius: 6px; }}"
            f"QMenu::item:selected {{ background: {mix(t['accent'], t['surface'], 0.85 if not t['dark'] else 0.72)}; color: {t['accent']}; }}"
            f"QMenu::item:disabled {{ color: {t['dim']}; }}"
            f"QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 8px; }}"
        )
        return m

    def _main_menu(self, gpos: QPoint):
        m = self._styled_menu()
        m.addAction(("✓ " if self.view == "today" else "   ") + "今日日程", lambda: self.set_view("today"))
        m.addAction(("✓ " if self.view == "week" else "   ") + "整周课表", lambda: self.set_view("week"))
        m.addSeparator()
        if self.view == "week":
            for lbl, fn in (("上一周", lambda: self._shift_week(-1)), ("回到本周", self._goto_today_week), ("下一周", lambda: self._shift_week(1))):
                m.addAction(lbl, fn)
            m.addSeparator()

        sem_m, active_sid = self._styled_menu("学期"), (self.ctrl.config.get("semester") or {}).get("id")
        for item in self.ctrl.semesters:
            sem_m.addAction(("✓ " if item.get("id") == active_sid else "   ") + (item.get("name") or str(item.get("id"))),
                            lambda sid=item.get("id"): self.ctrl.select_semester(sid))
        if not self.ctrl.semesters:
            sem_m.addAction("（登录后自动加载）").setEnabled(False)
        sem_m.addSeparator()
        sem_m.addAction("刷新学期列表", self.ctrl.refresh_semesters_now)
        m.addMenu(sem_m)

        m.addAction("立即同步", self.ctrl.sync_now)
        m.addAction("登录（小窗内）…", self.ctrl.open_login_window)
        m.addAction("手动粘贴 Cookie…", lambda: CookieDialog(self, self.ctrl, self.theme).exec())
        m.addAction("添加临时安排…", lambda: TempScheduleDialog(self, self.ctrl, self.theme, self.selected_date).exec())
        m.addSeparator()

        tm = self._styled_menu("主题")
        for k in THEME_ORDER:
            tm.addAction(("✓ " if self.theme_name == k else "   ") + THEMES[k]["label"], lambda key=k: self._set_theme(key))
        m.addMenu(tm)
        m.addAction(QAction("窗口置顶", m, checkable=True, checked=bool(self.ctrl.state.get("topmost", True)), triggered=self._set_topmost))

        am, cur_pct = self._styled_menu("不透明度"), int(round(self._opacity * 100))
        for pct in (100, 92, 85):
            am.addAction(("✓ " if abs(cur_pct - pct) <= 2 else "   ") + f"{pct}%", lambda p=pct: self._set_opacity(p / 100.0))
        m.addMenu(am)
        m.addAction(QAction("开机自动启动", m, checkable=True, checked=self.ctrl.autostart_enabled(), triggered=self.ctrl.set_autostart))
        m.addSeparator()
        m.addAction("退出", self._quit)
        m.exec(gpos)

    def _course_date(self, course: dict) -> dt.date:
        if raw := course.get("date"):
            try:
                return S.parse_date(raw)
            except ValueError:
                pass
        if self.view == "week":
            return S.semester_start(self.ctrl.schedule) + dt.timedelta(weeks=self.week - 1, days=int(course.get("day") or 1) - 1)
        return self.selected_date

    def _course_menu(self, gpos: QPoint, course: dict):
        day = self._course_date(course)
        cancelled = S.is_cancelled(course, set((self.ctrl.overrides.get(day.isoformat(), {})).get("cancelled") or []))
        m = self._styled_menu()
        m.addAction("查看详情", lambda: self._open_detail(course))
        if course.get("extra") and int(course.get("extra_idx", -1)) >= 0:
            idx = int(course["extra_idx"])
            m.addAction("删除此临时安排", lambda d=day, i=idx: self.ctrl.remove_extra(d, i))
        elif course.get("lesson_id"):
            tag = f"（{day.month}/{day.day}）" if day != dt.date.today() else ""
            m.addAction(f"{'恢复本次课' if cancelled else '本次停课'}{tag}", lambda d=day: self.ctrl.toggle_cancel(d, course))
        m.addAction("添加临时安排…", lambda d=day: TempScheduleDialog(self, self.ctrl, self.theme, d).exec())
        m.exec(gpos)

    def _open_detail(self, course: dict):
        CourseDetailDialog(self, course, self.theme).exec()

    def _quit(self):
        self.tray.hide()
        self.ctrl.shutdown()
        QApplication.quit()
