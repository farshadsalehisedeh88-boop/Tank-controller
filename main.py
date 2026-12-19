"""Tank Controller - کنترل ربات تانک (ESP) از طریق HTTP با Kivy."""
import ipaddress
import json
import math
import os
import re
import sys
import threading
import time
import traceback
from collections import deque

import kivy  # noqa: F401
import fa  # noqa: F401  ثبت فونت فارسی باید قبل از ساخت ویجت‌ها انجام شود

import requests
from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import (
    Color,
    Ellipse,
    Line,
    PopMatrix,
    PushMatrix,
    Rectangle,
    RoundedRectangle,
    Scale,
    Triangle,
)
from kivy.metrics import dp
from kivy.base import ExceptionHandler, ExceptionManager
from kivy.properties import OptionProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import platform

import droid
import local_ai
from automation import Library, PathTracker, ProgramRunner, Recorder, make_ctx, path_return_events
from fa import FONT_NAME, fa
from fa_widgets import FaLabel
from features import (AIPopup, ConsolePopup, HelpPopup, LineFollowerOverlay, MapPopup, NavMenuModal,
                      RecordsPopup, SettingsPopup)
from tilt import AccelReader, TiltController, screen_rotation
from voice import AndroidSpeech, Command, contains_stop, describe, parse_any

if platform in ("android", "ios"):
    Window.softinput_mode = "pan"
else:
    Window.size = (960, 480)

DEFAULT_IP = "192.168.4.1"
DEFAULT_SPEED = 150
DEFAULT_LINER_SPEED = 130
REQUEST_TIMEOUT = (0.5, 0.5)
HEARTBEAT_SEC = 0.2
PING_SEC = 2.0
SPEED_THROTTLE_SEC = 0.1
MAX_QUEUE = 32

TILT_TICK_SEC = 0.05
VOICE_LANG = "fa-IR"
VOICE_MOVE_SEC = 2.0
NOTIFY_MODES = True
TOGGLE_PATHS = {"tilt": "im", "voice": "vc", "light": "w", "brake": "st"}
DEFAULT_CM_PER_SEC = 20.0
DEFAULT_DEG_PER_SEC = 120.0
TRACK_TICK_SEC = 0.1
AI_LISTEN_TIMEOUT_SEC = 15.0
HORN_REPEAT_SEC = 0.3
GUARD_SEC = 0.3
BACK_EXIT_SEC = 2.0
STICK_DEADZONE = 12000
DEFAULT_OPTS = {
    "haptics": True, "keep_awake": True, "bind_wifi": True, "voice_lang": "fa-IR",
    "tilt_sens": 1.0, "invert_fb": False, "invert_lr": False, "max_speed": 255, "auto_voice_plan": True,
}
CRASH_LOG = []

IP_BG = (0.12, 0.14, 0.19, 1)
IP_BAD_BG = (0.45, 0.12, 0.12, 1)
RING_COLOR = (0.25, 0.85, 0.45, 1)
SELECT_COLOR = (1.0, 0.85, 0.2, 1)

_HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]*[A-Za-z0-9])?(:\d{1,5})?$")

SHAPES = ("circle", "square", "rect", "round")

DEFAULT_LAYOUT = {
    "map":     (0.015, 0.68, 0.058, 0.16),
    "rec":     (0.082, 0.68, 0.058, 0.16),
    "play":    (0.149, 0.68, 0.058, 0.16),
    "ai":      (0.216, 0.68, 0.058, 0.16),
    "help":    (0.283, 0.68, 0.058, 0.16),
    "left":    (0.015, 0.12, 0.115, 0.36),
    "right":   (0.140, 0.12, 0.115, 0.36),
    "back":    (0.710, 0.12, 0.115, 0.36),
    "fwd":     (0.845, 0.12, 0.115, 0.36),
    "brake":   (0.360, 0.10, 0.095, 0.34),
    "spin360": (0.470, 0.10, 0.095, 0.34),
    "spin180": (0.580, 0.10, 0.095, 0.34),
    "tilt":    (0.700, 0.72, 0.065, 0.17),
    "voice":   (0.775, 0.72, 0.065, 0.17),
    "light":   (0.850, 0.72, 0.065, 0.17),
    "horn":    (0.925, 0.72, 0.065, 0.17),
}

DEFAULT_COLORS = {
    "map": (0.14, 0.22, 0.32, 1), "rec": (0.28, 0.13, 0.14, 1),
    "play": (0.14, 0.28, 0.22, 1), "ai": (0.24, 0.18, 0.34, 1),
    "help": (0.28, 0.25, 0.14, 1),
    "left": (0.15, 0.18, 0.24, 1), "right": (0.15, 0.18, 0.24, 1),
    "fwd": (0.15, 0.18, 0.24, 1), "back": (0.15, 0.18, 0.24, 1),
    "brake": (0.24, 0.11, 0.12, 1), "spin360": (0.16, 0.20, 0.26, 1),
    "spin180": (0.16, 0.20, 0.26, 1),
    "tilt": (0.20, 0.24, 0.30, 1), "voice": (0.14, 0.28, 0.22, 1),
    "light": (0.22, 0.21, 0.15, 1), "horn": (0.20, 0.19, 0.26, 1),
}

COLOR_PRESETS = [
    (0.15, 0.18, 0.24, 1), (0.10, 0.11, 0.14, 1),
    (0.28, 0.12, 0.14, 1), (0.12, 0.30, 0.18, 1),
    (0.16, 0.24, 0.36, 1), (0.26, 0.19, 0.36, 1),
    (0.50, 0.32, 0.10, 1), (0.35, 0.42, 0.50, 1),
]


class _ScaledChar(Label):
    """حرف تکی با مقیاس‌دهی ایمن روی Canvas بدون تغییر font_size."""

    def __init__(self, char="", **kwargs):
        super().__init__(text=char, font_size="32sp", bold=True, **kwargs)
        self.scale_val = 0.45
        with self.canvas.before:
            PushMatrix()
            self._scale_inst = Scale(origin=self.center)
        with self.canvas.after:
            PopMatrix()
        self.bind(pos=self._sync_matrix, size=self._sync_matrix)
        self._sync_matrix()

    def _sync_matrix(self, *args):
        self._scale_inst.origin = self.center
        self._scale_inst.x = self.scale_val
        self._scale_inst.y = self.scale_val
        self._scale_inst.z = 1.0

    def set_scale(self, val):
        self.scale_val = float(val)
        self._sync_matrix()


class RoboTankSplash(FloatLayout):
    """صفحه لودینگ: حروف کوچک از کناره‌ها می‌آیند و عبارت بزرگ ROBO TANK را می‌سازند."""

    BRAND = "ROBO TANK"

    def __init__(self, on_done=None, **kwargs):
        super().__init__(size_hint=(1.0, 1.0), pos_hint={"x": 0, "y": 0}, **kwargs)
        self.on_done = on_done
        self._letters = []
        self._anims = []
        self._events = []
        self._started = False

        with self.canvas.before:
            Color(0.05, 0.06, 0.09, 1)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._sync_bg, size=self._sync_bg)

        for idx, ch in enumerate(self.BRAND):
            lbl = _ScaledChar(
                char=ch if ch != " " else "",
                color=(0.30, 0.85, 1.0, 0.0),
                size_hint=(None, None),
                size=(dp(34), dp(54)),
            )
            self._letters.append((idx, ch, lbl))
            self.add_widget(lbl)

    def on_touch_down(self, touch):
        return True  # در زمان نمایش لودینگ، لمس به دکمه‌های زیرین نرسد

    def _sync_bg(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size
        if not self._started and self.width > dp(120) and self.height > dp(90):
            self._started = True
            ev = Clock.schedule_once(lambda dt: self._run_animation(), 0.08)
            self._events.append(ev)

    def _start_letter_anim(self, lbl, tx, target_y, from_left):
        if self.parent is None:
            return
        lbl.x = -dp(45) if from_left else self.width + dp(45)
        lbl.y = target_y
        lbl.set_scale(0.45)
        lbl.color = (0.35, 0.88, 1.0, 0.95)

        anim = Animation(
            x=tx,
            y=target_y,
            scale_val=1.18,
            color=(0.95, 0.98, 1.0, 1.0),
            duration=0.45,
            t="out_cubic",
        )
        anim.bind(on_progress=lambda _a, _w, _p, w=lbl: w.set_scale(w.scale_val))
        self._anims.append(anim)
        anim.start(lbl)

    def _run_animation(self):
        if self.parent is None:
            return
        n = len(self._letters)
        step_w = min(dp(38), (self.width * 0.86) / max(n, 1))
        total_w = step_w * n
        start_x = self.center_x - total_w / 2.0
        target_y = self.center_y - dp(27)

        for idx, ch, lbl in self._letters:
            if not ch.strip():
                continue
            tx = start_x + idx * step_w
            from_left = (idx % 2 == 0)
            delay = idx * 0.06
            ev = Clock.schedule_once(
                lambda dt, w=lbl, x_pos=tx, y_pos=target_y, side=from_left: (
                    self._start_letter_anim(w, x_pos, y_pos, side)
                ),
                delay,
            )
            self._events.append(ev)

        finish_ev = Clock.schedule_once(self._finish_splash, n * 0.06 + 0.85)
        self._events.append(finish_ev)

    def _finish_splash(self, dt):
        if self.parent is None:
            return
        fade = Animation(opacity=0.0, duration=0.25, t="out_quad")
        fade.bind(on_complete=lambda *_: self._remove_self())
        self._anims.append(fade)
        fade.start(self)

    def _remove_self(self):
        for ev in self._events:
            try:
                ev.cancel()
            except Exception:
                pass
        self._events.clear()
        for anim in self._anims:
            try:
                anim.cancel_all(self)
                for _, _, lbl in self._letters:
                    anim.cancel_all(lbl)
            except Exception:
                pass
        self._anims.clear()
        if self.parent is not None:
            self.parent.remove_widget(self)
        if callable(self.on_done):
            self.on_done()


def is_valid_host(value):
    if not _HOST_RE.match(value):
        return False
    host = value.split(":")[0]
    if re.fullmatch(r"[\d.]+", host):
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            return False
    return True


def load_settings(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass


def _cfg_float(cfg, key, default, lo, hi):
    try:
        value = float(cfg.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, value)) if value == value else default


class RobotLink:
    """ارتباط HTTP با ESP: صف اولویت‌دار، توقف قابل‌اعتماد، تاخیر (ping) و بازیابی خودکار."""

    def __init__(self, host, on_status=None, on_response=None, on_log=None):
        self.host = host
        self.on_status = on_status
        self.on_response = on_response
        self.on_log = on_log
        self._queue = deque(maxlen=MAX_QUEUE)
        self._cond = threading.Condition()
        self._session = requests.Session()
        self._running = True
        self._connected = None
        self._busy = False
        self._fails = 0
        self._last_log = ("", 0.0)
        self.latency_ms = None
        threading.Thread(target=self._run, daemon=True).start()

    def _url(self, path):
        return f"http://{self.host}/{path}"

    @property
    def connected(self):
        return self._connected

    def send(self, path, key=None, front=False):
        with self._cond:
            if key is not None:
                self._queue = deque(
                    (item for item in self._queue if item[0] != key),
                    maxlen=MAX_QUEUE,
                )
            if front:
                self._queue.appendleft((key, path))
            else:
                self._queue.append((key, path))
            self._cond.notify()

    def send_stop(self, still_stopped=None):
        """توقف فوری (اول صف) + دو بار تکرار برای اطمینان؛ هرگز UI را بلاک نمی‌کند."""
        self.send("sf", key="drive", front=True)
        for delay in (0.12, 0.35):
            Clock.schedule_once(
                lambda dt: self.send("sf", key="drive", front=True)
                if (still_stopped is None or still_stopped()) else None,
                delay,
            )

    def flush(self, timeout=0.8):
        """منتظر خالی شدن صف می‌ماند (فقط هنگام pause/خروج استفاده شود)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._cond:
                if not self._queue and not self._busy:
                    return True
            time.sleep(0.02)
        return False

    def send_now(self, path, tries=2):
        """سازگاری با کد قدیمی: به‌جای بلاک کردن، در اول صف می‌گذارد."""
        self.send(path, key=None, front=True)

    def set_host(self, host):
        with self._cond:
            self.host = host
            self._queue.clear()
            self._connected = None
            self._fails = 0
            self._cond.notify()
        self._reset_session()

    def stop(self):
        with self._cond:
            self._running = False
            self._cond.notify_all()
        try:
            self._session.close()
        except Exception:
            pass

    def _reset_session(self):
        try:
            self._session.close()
        except Exception:
            pass
        self._session = requests.Session()

    def _run(self):
        while True:
            try:
                with self._cond:
                    if not self._queue and self._running:
                        self._cond.wait(PING_SEC)
                    if not self._running:
                        return
                    item = self._queue.popleft() if self._queue else None
                    self._busy = True
                path = item[1] if item else ""
                self._log_tx(path)
                t0 = time.monotonic()
                ok, body = self._fetch(path)
                if ok:
                    self.latency_ms = int((time.monotonic() - t0) * 1000)
                if ok and body and self.on_response:
                    Clock.schedule_once(lambda dt, txt=body[:120]: self.on_response(txt), 0)
                self._report(ok)
            except Exception:
                time.sleep(0.2)
            finally:
                self._busy = False

    def _log_tx(self, path):
        if not self.on_log or not path:
            return
        now = time.monotonic()
        last_path, last_t = self._last_log
        if path == last_path and now - last_t < 1.0:
            return
        self._last_log = (path, now)
        Clock.schedule_once(lambda dt, p=path: self.on_log("TX", p), 0)

    def _fetch(self, path):
        try:
            r = self._session.get(self._url(path), timeout=REQUEST_TIMEOUT)
            return True, r.text if r.text else ""
        except Exception:
            self._reset_session()
            return False, ""

    def _report(self, ok):
        if ok:
            self._fails = 0
            new = True
        else:
            self._fails += 1
            if self._fails < 2 and self._connected is not None:
                return
            new = False
        if new != self._connected:
            self._connected = new
            if self.on_status:
                Clock.schedule_once(lambda dt: self.on_status(new), 0)


def arc_points(cx, cy, r, start_deg, end_deg, step=8):
    pts = []
    n = max(2, int(abs(end_deg - start_deg) / step))
    for i in range(n + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / n)
        pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


class StatusDot(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ok = None
        self.bind(pos=self._redraw, size=self._redraw)

    def set_status(self, ok):
        self.ok = ok
        self._redraw()

    def _redraw(self, *args):
        self.canvas.clear()
        d = min(self.width, self.height) * 0.52
        if d <= 2:
            return
        with self.canvas:
            if self.ok is None:
                Color(0.55, 0.58, 0.65, 1)
            elif self.ok:
                Color(0.22, 0.88, 0.46, 1)
            else:
                Color(0.92, 0.26, 0.28, 1)
            Ellipse(pos=(self.center_x - d / 2, self.center_y - d / 2), size=(d, d))


class CircleIconButton(Widget):
    """دکمه آیکونی با شکل قابل تغییر؛ press/release قابل‌اعتماد حتی با چندلمسی و حرکت انگشت."""

    state = OptionProperty("normal", options=("normal", "down"))
    __events__ = ("on_press", "on_release")

    def __init__(
        self,
        icon_type,
        base_color=(0.16, 0.19, 0.25, 1),
        icon_color=(0.96, 0.98, 1.0, 1),
        active=False,
        is_toggle=False,
        shape="circle",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.icon_type = icon_type
        self.base_color = list(base_color)
        self.icon_color = list(icon_color)
        self.active = active
        self.is_toggle = is_toggle
        self.shape = shape if shape in SHAPES else "circle"
        self.dim = False
        self.ring_color = RING_COLOR
        self.panel = None
        self._grab_dx = 0.0
        self._grab_dy = 0.0
        self._dragged = False
        self._touch_ids = set()
        self._edit_touch = None
        self.bind(pos=self._redraw, size=self._redraw, state=self._redraw)

    def on_press(self):
        pass

    def on_release(self):
        pass

    def force_release(self):
        """رها کردن اجباری (مثلاً توقف اضطراری یا لمس گم‌شده)."""
        self._touch_ids.clear()
        if self.state == "down":
            self.state = "normal"
            self.dispatch("on_release")

    def set_active(self, is_active):
        self.active = is_active
        self._redraw()

    def set_dim(self, dim):
        self.dim = dim
        self._redraw()

    def collide_point(self, x, y):
        if self.shape == "circle":
            r = min(self.width, self.height) / 2.0
            cx, cy = self.center
            return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
        return super().collide_point(x, y)

    def _current_bg(self):
        r, g, b, a = self.base_color
        if self.state == "down":
            k = 0.28
        elif self.active:
            k = 0.16
        else:
            return (r, g, b, a)
        return (min(1.0, r + k), min(1.0, g + k), min(1.0, b + k), a)

    def _redraw(self, *args):
        self.canvas.clear()
        d = min(self.width, self.height)
        if d <= 4:
            return
        cx = self.x + self.width / 2.0
        cy = self.y + self.height / 2.0
        rad = d / 2.0 - 2.0

        with self.canvas:
            Color(*self._current_bg())
            if self.shape == "circle":
                Ellipse(pos=(cx - rad, cy - rad), size=(rad * 2.0, rad * 2.0))
                ring_r = rad
            elif self.shape == "square":
                side = rad * 1.72
                Rectangle(pos=(cx - side / 2, cy - side / 2), size=(side, side))
                ring_r = None
            elif self.shape == "rect":
                Rectangle(pos=(self.x + 2, self.y + 2), size=(self.width - 4, self.height - 4))
                ring_r = None
            else:
                RoundedRectangle(pos=(self.x + 2, self.y + 2), size=(self.width - 4, self.height - 4),
                                 radius=[dp(12)])
                ring_r = None

            if self.is_toggle and self.active:
                Color(*self.ring_color)
                width = 2.6
            else:
                Color(0.38, 0.44, 0.56, 1)
                width = 1.2
            if self.shape == "circle":
                Line(circle=(cx, cy, ring_r), width=width)
            elif self.shape == "square":
                side = rad * 1.72
                Line(rectangle=(cx - side / 2, cy - side / 2, side, side), width=width)
            else:
                Line(rectangle=(self.x + 2, self.y + 2, self.width - 4, self.height - 4), width=width)
            self._draw_icon(cx, cy, rad * 0.48)

    def on_touch_down(self, touch):
        panel = self.panel
        if panel is not None and panel.edit_mode:
            if self.collide_point(*touch.pos):
                panel.select_button(self)
                touch.grab(self)
                self._edit_touch = touch.uid
                self._grab_dx = touch.x - self.x
                self._grab_dy = touch.y - self.y
                self._dragged = False
                return True
            return False
        if self.disabled or not self.collide_point(*touch.pos):
            return False
        if getattr(touch, "is_mouse_scrolling", False):
            return False
        if touch.uid in self._touch_ids:
            return True
        touch.grab(self)
        self._touch_ids.add(touch.uid)
        if len(self._touch_ids) == 1:
            self.state = "down"
            if panel is not None:
                panel.haptic()
            self.dispatch("on_press")
        return True

    def on_touch_move(self, touch):
        if touch.grab_current is not self:
            return False
        if touch.uid == self._edit_touch:
            if self.panel is not None and self.panel.edit_mode:
                self._dragged = True
                self.panel.drag_button(self, touch.x - self._grab_dx, touch.y - self._grab_dy)
            return True
        return True  # حرکت جزئی انگشت نباید لمس را از دکمه جدا کند (علت گیر کردن قبلی)

    def on_touch_up(self, touch):
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        if touch.uid == self._edit_touch:
            self._edit_touch = None
            self._dragged = False
            return True
        self._touch_ids.discard(touch.uid)
        if not self._touch_ids and self.state == "down":
            self.state = "normal"
            self.dispatch("on_release")
        return True

    def _draw_icon(self, cx, cy, s):
        t = self.icon_type
        r, g, b, a = self.icon_color
        Color(r, g, b, a * (0.35 if self.dim else 1.0))

        if t == "menu":
            Line(points=[cx - s * 0.75, cy + s * 0.45, cx + s * 0.75, cy + s * 0.45], width=2.2)
            Line(points=[cx - s * 0.75, cy, cx + s * 0.75, cy], width=2.2)
            Line(points=[cx - s * 0.75, cy - s * 0.45, cx + s * 0.75, cy - s * 0.45], width=2.2)
        elif t == "left":
            Triangle(points=[cx - s * 0.8, cy, cx + s * 0.55, cy + s * 0.75, cx + s * 0.55, cy - s * 0.75])
        elif t == "right":
            Triangle(points=[cx + s * 0.8, cy, cx - s * 0.55, cy + s * 0.75, cx - s * 0.55, cy - s * 0.75])
        elif t == "up":
            Triangle(points=[cx, cy + s * 0.8, cx - s * 0.75, cy - s * 0.55, cx + s * 0.75, cy - s * 0.55])
        elif t == "down":
            Triangle(points=[cx, cy - s * 0.8, cx - s * 0.75, cy + s * 0.55, cx + s * 0.75, cy + s * 0.55])
        elif t == "stop":
            sq = s * 1.15
            Rectangle(pos=(cx - sq / 2, cy - sq / 2), size=(sq, sq))
        elif t == "check":
            Line(points=[cx - s * 0.6, cy, cx - s * 0.15, cy - s * 0.45, cx + s * 0.65, cy + s * 0.5], width=2.4)
        elif t == "spin360":
            rr = s * 0.78
            Line(points=arc_points(cx, cy, rr, 40, 330), width=2.0)
            end = math.radians(330)
            ex, ey = cx + rr * math.cos(end), cy + rr * math.sin(end)
            tx, ty = -math.sin(end), math.cos(end)
            nx, ny = math.cos(end), math.sin(end)
            Triangle(points=[
                ex + tx * s * 0.38, ey + ty * s * 0.38,
                ex + nx * s * 0.25, ey + ny * s * 0.25,
                ex - nx * s * 0.25, ey - ny * s * 0.25,
            ])
        elif t == "spin180":
            rr = s * 0.78
            Line(points=arc_points(cx, cy, rr, 0, 180), width=2.0)
            end = math.radians(180)
            ex, ey = cx + rr * math.cos(end), cy + rr * math.sin(end)
            tx, ty = -math.sin(end), math.cos(end)
            nx, ny = math.cos(end), math.sin(end)
            Triangle(points=[
                ex + tx * s * 0.38, ey + ty * s * 0.38,
                ex + nx * s * 0.25, ey + ny * s * 0.25,
                ex - nx * s * 0.25, ey - ny * s * 0.25,
            ])
            Ellipse(pos=(cx + rr * 0.7, cy - s * 0.12), size=(s * 0.24, s * 0.24))
        elif t == "horn":
            Line(
                points=[
                    cx - s * 0.65, cy - s * 0.22, cx - s * 0.15, cy - s * 0.22,
                    cx + s * 0.45, cy - s * 0.62, cx + s * 0.45, cy + s * 0.62,
                    cx - s * 0.15, cy + s * 0.22, cx - s * 0.65, cy + s * 0.22,
                ],
                close=True, width=1.8,
            )
            Line(points=arc_points(cx + s * 0.45, cy, s * 0.38, -50, 50), width=1.6)
        elif t == "light":
            Color(*(1.0, 0.85, 0.2, 1) if self.active else (0.78, 0.82, 0.90, 1))
            Line(circle=(cx, cy + s * 0.15, s * 0.52), width=1.8)
            Line(
                points=[
                    cx - s * 0.25, cy - s * 0.45, cx + s * 0.25, cy - s * 0.45,
                    cx + s * 0.20, cy - s * 0.75, cx - s * 0.20, cy - s * 0.75,
                ],
                close=True, width=1.6,
            )
            if self.active:
                yc = cy + s * 0.15
                for deg in range(0, 360, 60):
                    ang = math.radians(deg)
                    Line(
                        points=[
                            cx + s * 0.72 * math.cos(ang), yc + s * 0.72 * math.sin(ang),
                            cx + s * 0.96 * math.cos(ang), yc + s * 0.96 * math.sin(ang),
                        ],
                        width=1.6,
                    )
        elif t == "tilt":
            pw, ph = s * 0.78, s * 1.25
            Line(rectangle=(cx - pw / 2, cy - ph / 2, pw, ph), width=2.2)
            Line(points=[cx - pw * 0.22, cy - ph * 0.35, cx + pw * 0.22, cy - ph * 0.35], width=1.8)
        elif t == "mic":
            Line(rounded_rectangle=(cx - s * 0.25, cy - s * 0.05, s * 0.5, s * 0.9, s * 0.25), width=1.8)
            Line(points=arc_points(cx, cy + s * 0.1, s * 0.55, 200, 340), width=1.8)
            Line(points=[cx, cy - s * 0.45, cx, cy - s * 0.75], width=1.8)
            Line(points=[cx - s * 0.35, cy - s * 0.75, cx + s * 0.35, cy - s * 0.75], width=1.8)
        elif t == "map":
            Line(
                points=[cx - s * 0.8, cy - s * 0.5, cx - s * 0.25, cy + s * 0.15,
                        cx + s * 0.2, cy - s * 0.35, cx + s * 0.8, cy + s * 0.55],
                width=2.0,
            )
            rr = s * 0.16
            Ellipse(pos=(cx - s * 0.8 - rr, cy - s * 0.5 - rr), size=(rr * 2, rr * 2))
            Ellipse(pos=(cx + s * 0.8 - rr, cy + s * 0.55 - rr), size=(rr * 2, rr * 2))
        elif t == "rec":
            Color(0.95, 0.25, 0.28, 1)
            Ellipse(pos=(cx - s * 0.7, cy - s * 0.7), size=(s * 1.4, s * 1.4))
        elif t == "play":
            Triangle(points=[cx - s * 0.5, cy + s * 0.8, cx - s * 0.5, cy - s * 0.8, cx + s * 0.85, cy])
        elif t == "ai":
            a, b = s * 0.95, s * 0.28
            Triangle(points=[cx, cy + a, cx - b, cy, cx + b, cy])
            Triangle(points=[cx, cy - a, cx - b, cy, cx + b, cy])
            Triangle(points=[cx + a, cy, cx, cy - b, cx, cy + b])
            Triangle(points=[cx - a, cy, cx, cy - b, cx, cy + b])
        elif t == "help":
            Line(points=arc_points(cx, cy + s * 0.18, s * 0.6, 150, -30), width=2.2)
            ex = cx + s * 0.6 * math.cos(math.radians(-30))
            ey = cy + s * 0.18 + s * 0.6 * math.sin(math.radians(-30))
            Line(points=[ex, ey, cx - s * 0.05, cy - s * 0.42], width=2.2)
            Ellipse(pos=(cx - s * 0.1, cy - s * 0.85), size=(s * 0.22, s * 0.22))


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class TankPanel(FloatLayout):
    def __init__(self, settings_path, **kwargs):
        super().__init__(**kwargs)
        self.settings_path = settings_path

        with self.canvas.before:
            Color(0.06, 0.07, 0.10, 1)
            self._root_bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=lambda w, p: setattr(self._root_bg, "pos", p),
                  size=lambda w, s: setattr(self._root_bg, "size", s))

        cfg = load_settings(settings_path)
        host = str(cfg.get("ip", DEFAULT_IP))
        if not is_valid_host(host):
            host = DEFAULT_IP
        try:
            self.speed = max(0, min(255, int(cfg.get("speed", DEFAULT_SPEED))))
        except (TypeError, ValueError):
            self.speed = DEFAULT_SPEED
        try:
            self.liner_speed = max(0, min(255, int(cfg.get("liner_speed", DEFAULT_LINER_SPEED))))
        except (TypeError, ValueError):
            self.liner_speed = DEFAULT_LINER_SPEED

        self.opts = dict(DEFAULT_OPTS)
        for key, default in DEFAULT_OPTS.items():
            if key in cfg:
                try:
                    if isinstance(default, bool):
                        self.opts[key] = bool(cfg[key])
                    elif isinstance(default, float):
                        self.opts[key] = float(cfg[key])
                    elif isinstance(default, int):
                        self.opts[key] = int(cfg[key])
                    else:
                        self.opts[key] = str(cfg[key])
                except (TypeError, ValueError):
                    pass
        self.opts["tilt_sens"] = _clamp(self.opts["tilt_sens"], 0.4, 2.5)
        self.opts["max_speed"] = int(_clamp(self.opts["max_speed"], 30, 255))
        self.speed = min(self.speed, self.opts["max_speed"])
        self.console = deque(maxlen=300)
        self._live_touches = set()
        self._guard_empty = 0
        self._tilt_last = 0.0
        self._back_last = 0.0
        self._speed_backup = None
        self.key_dir = {"fb": "", "lr": ""}
        self.pad_dir = {"fb": "", "lr": ""}
        self.line_mode = cfg.get("line_mode", "white_on_black")
        if self.line_mode not in ("white_on_black", "black_on_white"):
            self.line_mode = "white_on_black"
        self.liner_mode = False
        self.liner_running = False
        self.sensor_status = "IR sensors ready"
        self._liner_overlay = None

        self.held = {"fb": [], "lr": []}
        self.voice_dir = {"fb": "", "lr": ""}
        self.tilt_dir = {"fb": "", "lr": ""}
        self.last_drive = None

        self.toggles = {"tilt": False, "voice": False, "light": False, "brake": False}
        self.toggle_btns = {}
        self.hold_buttons = []
        self.prog_dir = {"fb": "", "lr": ""}

        self.edit_mode = False
        self.selected = None
        self.buttons = {}
        self.layout_cfg = {}

        self.accel = AccelReader()
        self.tilt = TiltController()
        self.tilt.set_sensitivity(self.opts["tilt_sens"])
        self.tilt.invert_fb = self.opts["invert_fb"]
        self.tilt.invert_lr = self.opts["invert_lr"]
        self._tilt_ev = None
        self._tilt_busy = False
        self.speech = AndroidSpeech(
            on_text=self._on_voice_text,
            on_info=self._set_info,
            on_stopped=self._on_voice_stopped,
            lang=self.opts["voice_lang"],
        )

        self.status = StatusDot(pos_hint={"x": 0.405, "y": 0.875}, size_hint=(0.032, 0.085))
        self.link = RobotLink(host, on_status=self._on_status, on_response=self._on_robot_response,
                              on_log=self._log)
        self._speed_trigger = Clock.create_trigger(self._send_speed, SPEED_THROTTLE_SEC)
        self._horn_ev = None

        self.api_key = str(cfg.get("api_key", ""))
        self.ai_provider = str(cfg.get("ai_provider", "local"))
        self.ai_custom_url = str(cfg.get("ai_custom_url", ""))
        self.ai_model = str(cfg.get("ai_model", "")).strip()
        raw_keys = cfg.get("api_keys")
        self.api_keys = {str(k): str(v) for k, v in raw_keys.items()} if isinstance(raw_keys, dict) else {}
        if self.api_key and self.ai_provider not in self.api_keys:
            self.api_keys[self.ai_provider] = self.api_key

        self.tracker = PathTracker(
            _cfg_float(cfg, "cm_per_sec", DEFAULT_CM_PER_SEC, 1.0, 500.0),
            _cfg_float(cfg, "deg_per_sec", DEFAULT_DEG_PER_SEC, 10.0, 720.0),
        )
        self.recorder = Recorder()
        self.library = Library(os.path.join(os.path.dirname(settings_path), "library.json"))
        self.runner = ProgramRunner(Clock, self._on_program_event, self._on_program_done)
        self._ai_cb = None
        self._ai_timeout_ev = None

        self._load_layout(cfg.get("layout"))

        self.ui = FloatLayout(size_hint=(1.0, 1.0), pos_hint={"x": 0, "y": 0})
        self.add_widget(self.ui)

        self._build_ui(host)
        self.splash = RoboTankSplash()
        self.add_widget(self.splash)

        Clock.schedule_interval(self._heartbeat, HEARTBEAT_SEC)
        Clock.schedule_interval(self._track_tick, TRACK_TICK_SEC)
        Clock.schedule_interval(self._stuck_guard, GUARD_SEC)
        Clock.schedule_interval(self._ping_tick, 1.0)
        Window.bind(
            on_touch_down=self._win_touch_down, on_touch_up=self._win_touch_up,
            on_key_down=self._on_key_down, on_key_up=self._on_key_up,
            on_keyboard=self._on_back,
        )
        for ev_name in ("on_joy_axis", "on_joy_hat", "on_joy_button_down", "on_joy_button_up"):
            try:
                Window.bind(**{ev_name: getattr(self, "_" + ev_name)})
            except Exception:
                pass
        Clock.schedule_once(lambda dt: self.refresh_network(), 0.5)

    def _on_robot_response(self, text):
        cleaned = " ".join(text.strip().split())
        if cleaned:
            self.sensor_status = cleaned[:70]
            self._log("RX", cleaned[:100])

    def _log(self, direction, text):
        self.console.append(f"{time.strftime('%H:%M:%S')} {direction} {text}")

    def haptic(self):
        if self.opts.get("haptics"):
            droid.vibrate(14)

    def ai_ctx(self):
        return make_ctx(self.tracker.cm_per_sec, self.tracker.deg_per_sec, self.speed)

    def refresh_network(self):
        """ترافیک را به Wi-Fi ربات می‌بندد تا اندروید آن را روی موبایل‌دیتا نفرستد."""
        host = self.link.host.split(":")[0]
        private = bool(re.match(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", host))
        if self.opts.get("bind_wifi") and private:
            if droid.bind_wifi():
                self._log("NET", "bound to Wi-Fi")
        else:
            droid.unbind()

    # ---- محافظ گیر کردن دکمه‌ها: اگر هیچ لمسی روی صفحه نیست، همه چیز رها می‌شود
    def _win_touch_down(self, win, touch):
        self._live_touches.add(touch.uid)
        return False

    def _win_touch_up(self, win, touch):
        self._live_touches.discard(touch.uid)
        return False

    def _stuck_guard(self, dt):
        if self._live_touches:
            self._guard_empty = 0
            return
        busy = any(b.state == "down" for b in self.hold_buttons) or any(self.held.values()) \
            or self._horn_ev is not None
        if not busy:
            self._guard_empty = 0
            return
        self._guard_empty += 1
        if self._guard_empty >= 2:
            self._guard_empty = 0
            self.release_all_touch_state()

    def release_all_touch_state(self):
        for btn in list(self.buttons.values()):
            btn.force_release()
        for stack in self.held.values():
            stack.clear()
        self._horn_stop()
        self._refresh_drive()

    def _ping_tick(self, dt):
        ms = self.link.latency_ms
        if self.link.connected:
            self.ping_lbl.text = f"{ms} ms" if ms is not None else ""
        else:
            self.ping_lbl.text = "—"

    # ---- کیبورد و دسته بازی (اختیاری)
    def _typing(self):
        return bool(getattr(self, "ip_input", None) is not None and self.ip_input.focus)

    def _on_key_down(self, win, key, scancode=None, codepoint=None, modifiers=None, *args):
        if self._typing() or self.liner_mode:
            return False
        mapping = {273: ("fb", "f"), 119: ("fb", "f"), 274: ("fb", "b"), 115: ("fb", "b"),
                   276: ("lr", "l"), 97: ("lr", "l"), 275: ("lr", "r"), 100: ("lr", "r")}
        if key in mapping:
            axis, d = mapping[key]
            self.key_dir[axis] = d
            self._refresh_drive()
            return True
        if key == 32:
            self.emergency_stop()
            return True
        if key == 104:
            self._horn_start()
            return True
        return False

    def _on_key_up(self, win, key, *args):
        mapping = {273: "fb", 119: "fb", 274: "fb", 115: "fb", 276: "lr", 97: "lr", 275: "lr", 100: "lr"}
        if key in mapping:
            self.key_dir[mapping[key]] = ""
            self._refresh_drive()
            return True
        if key == 104:
            self._horn_stop()
            return True
        return False

    def _on_back(self, win, key, *args):
        if key != 27:
            return False
        if self.liner_mode:
            self.set_liner_mode(False)
            return True
        if self.edit_mode:
            self.set_edit_mode(False)
            return True
        now = time.monotonic()
        if now - self._back_last < BACK_EXIT_SEC:
            App.get_running_app().stop()
            return True
        self._back_last = now
        self._set_info("برای خروج یک بار دیگر Back را بزنید")
        return True

    def _on_joy_axis(self, win, stickid, axisid, value):
        if axisid == 1:
            self.pad_dir["fb"] = "f" if value < -STICK_DEADZONE else ("b" if value > STICK_DEADZONE else "")
        elif axisid == 0:
            self.pad_dir["lr"] = "l" if value < -STICK_DEADZONE else ("r" if value > STICK_DEADZONE else "")
        else:
            return
        self._refresh_drive()

    def _on_joy_hat(self, win, stickid, hatid, value):
        try:
            x, y = value
        except (TypeError, ValueError):
            return
        self.pad_dir = {"fb": "f" if y > 0 else ("b" if y < 0 else ""), "lr": "r" if x > 0 else ("l" if x < 0 else "")}
        self._refresh_drive()

    def _on_joy_button_down(self, win, stickid, buttonid):
        if buttonid == 0:
            self._horn_start()
        elif buttonid == 1:
            self.emergency_stop()
        elif buttonid == 2:
            self._set_toggle("light", not self.toggles["light"])
        elif buttonid == 3:
            self._cmd("s3")

    def _on_joy_button_up(self, win, stickid, buttonid):
        if buttonid == 0:
            self._horn_stop()

    def open_menu(self):
        NavMenuModal(self).open()

    def open_settings(self):
        SettingsPopup(self).open()

    def open_console(self):
        ConsolePopup(self, CRASH_LOG).open()

    def apply_options(self):
        self.tilt.set_sensitivity(self.opts["tilt_sens"])
        self.tilt.invert_fb = self.opts["invert_fb"]
        self.tilt.invert_lr = self.opts["invert_lr"]
        self.speech.lang = self.opts["voice_lang"]
        self.speed = min(self.speed, self.opts["max_speed"])
        self.slider.max = self.opts["max_speed"]
        if self.opts["keep_awake"]:
            droid.keep_screen_on()
        self.refresh_network()
        self.save()

    def set_liner_mode(self, active):
        self.liner_mode = bool(active)
        if self.liner_mode:
            if self.edit_mode:
                self.set_edit_mode(False)
            if self._liner_overlay is None:
                self._liner_overlay = LineFollowerOverlay(self)
            else:
                self._liner_overlay.stop_ticker()
                self._liner_overlay._ev = Clock.schedule_interval(self._liner_overlay._tick, 0.3)
            if self._liner_overlay.parent is None:
                self.add_widget(self._liner_overlay)
            self.link.send("line?v=1", key="liner_enter")
            self._set_info("حالت لاینر فعال شد")
        else:
            self.set_liner_running(False)
            if self._liner_overlay is not None:
                self._liner_overlay.stop_ticker()
                if self._liner_overlay.parent is not None:
                    self.remove_widget(self._liner_overlay)
            self.link.send("line?v=0", key="liner_enter")
            self._set_info("بازگشت به حالت عادی")

    def set_line_mode(self, mode):
        if mode not in ("white_on_black", "black_on_white"):
            return
        self.line_mode = mode
        self.link.send(f"line?mode={mode}", key="line_mode")
        self.save()

    def set_liner_speed(self, val):
        self.liner_speed = max(0, min(255, int(val)))
        self.link.send(f"linesp?v={self.liner_speed}", key="line_sp")
        self.save()

    def set_liner_running(self, run):
        self.liner_running = bool(run)
        self.link.send(f"linerun?v={int(self.liner_running)}", key="line_run")

    def _load_layout(self, saved):
        saved = saved if isinstance(saved, dict) else {}
        for btn_id, default in DEFAULT_LAYOUT.items():
            entry = dict(zip(("x", "y", "w", "h"), default))
            entry["color"] = list(DEFAULT_COLORS.get(btn_id, (0.16, 0.19, 0.25, 1)))
            entry["shape"] = "circle"
            raw = saved.get(btn_id)
            if isinstance(raw, dict):
                for key in ("x", "y", "w", "h"):
                    try:
                        entry[key] = _clamp(float(raw.get(key, entry[key])), 0.0, 1.0)
                    except (TypeError, ValueError):
                        pass
                color = raw.get("color")
                if isinstance(color, (list, tuple)) and len(color) >= 3:
                    try:
                        entry["color"] = [float(c) for c in color[:3]] + [1.0]
                    except (TypeError, ValueError):
                        pass
                if raw.get("shape") in SHAPES:
                    entry["shape"] = raw["shape"]
            self.layout_cfg[btn_id] = entry

    def _place(self, btn, btn_id):
        entry = self.layout_cfg[btn_id]
        btn.pos_hint = {"x": entry["x"], "y": entry["y"]}
        btn.size_hint = (entry["w"], entry["h"])
        btn.base_color = list(entry["color"])
        btn.shape = entry["shape"]
        btn.panel = self
        self.buttons[btn_id] = btn
        self.ui.add_widget(btn)
        return btn

    def select_button(self, btn):
        prev = self.selected
        self.selected = btn
        if prev is not None and prev is not btn:
            prev.ring_color = RING_COLOR
            prev._redraw()
        if btn is not None:
            btn.ring_color = SELECT_COLOR
            btn._redraw()
        self._update_edit_bar()

    def drag_button(self, btn, x, y):
        if not self.edit_mode:
            return
        btn_id = self._btn_id(btn)
        if btn_id is None:
            return
        entry = self.layout_cfg[btn_id]
        ui = self.ui
        w = max(ui.width, 1)
        h = max(ui.height, 1)
        entry["x"] = _clamp((x - ui.x) / w, 0.0, 1.0 - entry["w"])
        entry["y"] = _clamp((y - ui.y) / h, 0.0, 1.0 - entry["h"])
        btn.pos_hint = {"x": entry["x"], "y": entry["y"]}

    def _btn_id(self, btn):
        for btn_id, b in self.buttons.items():
            if b is btn:
                return btn_id
        return None

    def _resize_selected(self, factor):
        if not self.edit_mode or self.selected is None:
            return
        btn_id = self._btn_id(self.selected)
        if btn_id is None:
            return
        entry = self.layout_cfg[btn_id]
        entry["w"] = _clamp(entry["w"] * factor, 0.04, 0.6)
        entry["h"] = _clamp(entry["h"] * factor, 0.06, 0.9)
        entry["x"] = _clamp(entry["x"], 0.0, 1.0 - entry["w"])
        entry["y"] = _clamp(entry["y"], 0.0, 1.0 - entry["h"])
        self.selected.size_hint = (entry["w"], entry["h"])
        self.selected.pos_hint = {"x": entry["x"], "y": entry["y"]}
        self.selected._redraw()

    def _recolor_selected(self, color):
        if not self.edit_mode or self.selected is None:
            return
        btn = self.selected
        btn_id = self._btn_id(btn)
        if btn_id is None:
            return
        rgba = [float(color[0]), float(color[1]), float(color[2]), 1.0]
        self.layout_cfg[btn_id]["color"] = list(rgba)
        btn.base_color = list(rgba)
        btn.ring_color = SELECT_COLOR
        btn._redraw()

    def _cycle_shape_selected(self):
        if not self.edit_mode or self.selected is None:
            return
        btn_id = self._btn_id(self.selected)
        if btn_id is None:
            return
        entry = self.layout_cfg[btn_id]
        entry["shape"] = SHAPES[(SHAPES.index(entry["shape"]) + 1) % len(SHAPES)]
        self.selected.shape = entry["shape"]
        self.selected._redraw()
        self._update_edit_bar()

    def _reset_selected(self):
        if not self.edit_mode or self.selected is None:
            return
        btn_id = self._btn_id(self.selected)
        if btn_id is None:
            return
        entry = self.layout_cfg[btn_id]
        default = dict(zip(("x", "y", "w", "h"), DEFAULT_LAYOUT[btn_id]))
        entry.update(default)
        entry["color"] = list(DEFAULT_COLORS.get(btn_id, (0.16, 0.19, 0.25, 1)))
        entry["shape"] = "circle"
        self.selected.pos_hint = {"x": entry["x"], "y": entry["y"]}
        self.selected.size_hint = (entry["w"], entry["h"])
        self.selected.base_color = list(entry["color"])
        self.selected.shape = "circle"
        self.selected.ring_color = SELECT_COLOR
        self.selected._redraw()

    def _reset_layout_all(self):
        for btn_id, btn in self.buttons.items():
            entry = self.layout_cfg[btn_id]
            default = dict(zip(("x", "y", "w", "h"), DEFAULT_LAYOUT[btn_id]))
            entry.update(default)
            entry["color"] = list(DEFAULT_COLORS.get(btn_id, (0.16, 0.19, 0.25, 1)))
            entry["shape"] = "circle"
            btn.pos_hint = {"x": entry["x"], "y": entry["y"]}
            btn.size_hint = (entry["w"], entry["h"])
            btn.base_color = list(entry["color"])
            btn.shape = "circle"
            btn.ring_color = RING_COLOR
            btn._redraw()
        self.selected = None
        self._update_edit_bar()

    def set_edit_mode(self, on):
        self.edit_mode = bool(on)
        if not self.edit_mode:
            for btn in self.buttons.values():
                btn._dragged = False
            self.select_button(None)
            self.save()
        if hasattr(self, "edit_bar"):
            self.edit_bar.opacity = 1.0 if self.edit_mode else 0.0
            self.edit_bar.disabled = not self.edit_mode
        self.ui.size_hint_y = 0.88 if self.edit_mode else 1.0
        self.ui.pos_hint = {"x": 0, "y": 0.12 if self.edit_mode else 0}
        self._set_info(
            "حالت ویرایش فعال: دکمه‌ها را بکشید و ثابت کنید"
            if self.edit_mode
            else "چینش ثابت شد"
        )

    def _update_edit_bar(self):
        if not hasattr(self, "shape_btn"):
            return
        btn_id = self._btn_id(self.selected) if self.selected is not None else None
        if btn_id is not None:
            shape = self.layout_cfg[btn_id]["shape"]
            self.shape_btn.text = f"SHAPE: {shape.upper()}"
            self.shape_btn.disabled = False
            self.size_minus.disabled = False
            self.size_plus.disabled = False
            self.reset_btn.disabled = False
        else:
            self.shape_btn.text = "SHAPE: -"
            self.shape_btn.disabled = True
            self.size_minus.disabled = True
            self.size_plus.disabled = True
            self.reset_btn.disabled = True

    def _build_ui(self, host):
        bar = BoxLayout(orientation="horizontal", spacing=dp(4), padding=dp(4),
                        size_hint=(1.0, 0.12), opacity=0.0, disabled=True,
                        pos_hint={"x": 0, "y": 0})
        self.edit_bar = bar
        self.size_minus = Button(text="-", size_hint_x=None, width=dp(44),
                                 on_release=lambda *_: self._resize_selected(1 / 1.12))
        self.size_plus = Button(text="+", size_hint_x=None, width=dp(44),
                                on_release=lambda *_: self._resize_selected(1.12))
        self.shape_btn = Button(text="SHAPE", size_hint_x=None, width=dp(72),
                                on_release=lambda *_: self._cycle_shape_selected())
        self.reset_btn = Button(text="R1", size_hint_x=None, width=dp(44),
                                on_release=lambda *_: self._reset_selected())
        reset_all = Button(text="ALL", size_hint_x=None, width=dp(52),
                           on_release=lambda *_: self._reset_layout_all())
        done = Button(text="LOCK", background_normal="", background_color=(0.14, 0.36, 0.22, 1),
                      size_hint_x=None, width=dp(74),
                      on_release=lambda *_: self.set_edit_mode(False))
        for w in (self.size_minus, self.size_plus, self.shape_btn, self.reset_btn, reset_all):
            bar.add_widget(w)
        for color in COLOR_PRESETS:
            c = Button(text="", background_normal="", background_color=color, size_hint_x=0.35,
                       on_release=lambda _btn, col=color: self._recolor_selected(col))
            bar.add_widget(c)
        bar.add_widget(done)
        self.add_widget(bar)

        menu_btn = CircleIconButton(
            "menu",
            base_color=(0.14, 0.20, 0.28, 1),
            pos_hint={"x": 0.015, "y": 0.875},
            size_hint=(0.062, 0.105),
        )
        menu_btn.bind(on_release=lambda *_: self.open_menu())
        self.ui.add_widget(menu_btn)

        self._place(CircleIconButton("map"), "map").bind(on_release=lambda *_: MapPopup(self).open())
        self.rec_btn = CircleIconButton("rec", is_toggle=True)
        self.rec_btn.ring_color = (0.95, 0.25, 0.25, 1)
        self.rec_btn.bind(on_press=lambda *_: self.toggle_recording())
        self._place(self.rec_btn, "rec")
        self._place(CircleIconButton("play"), "play").bind(on_release=lambda *_: RecordsPopup(self).open())
        self._place(CircleIconButton("ai"), "ai").bind(on_release=lambda *_: self._open_ai())
        self._place(CircleIconButton("help"), "help").bind(on_release=lambda *_: HelpPopup(self).open())

        self._place_hold("left", "lr", "l")
        self._place_hold("right", "lr", "r")
        self._place_hold("back", "fb", "b")
        self._place_hold("fwd", "fb", "f")

        brake_btn = CircleIconButton("stop", is_toggle=True)
        brake_btn.bind(on_press=lambda *_: self._on_brake_press())
        self.toggle_btns["brake"] = brake_btn
        self._place(brake_btn, "brake")

        self._place(CircleIconButton("spin360"), "spin360").bind(on_press=lambda *_: self._cmd("s3"))
        self._place(CircleIconButton("spin180"), "spin180").bind(on_press=lambda *_: self.rotate_deg(180))

        tilt_btn = self._toggle_button("tilt", "tilt", supported=self.accel.available())
        self._place(tilt_btn, "tilt")
        voice_btn = self._toggle_button("mic", "voice", supported=self.speech.available())
        self._place(voice_btn, "voice")
        self._place(self._toggle_button("light", "light"), "light")

        horn_btn = CircleIconButton("horn")
        horn_btn.bind(on_press=lambda *_: self._horn_start())
        horn_btn.bind(on_release=lambda *_: self._horn_stop())
        self._place(horn_btn, "horn")

        self.ip_input = TextInput(
            text=host, multiline=False, font_size="14sp",
            background_normal="", background_color=IP_BG, foreground_color=(1, 1, 1, 1),
            pos_hint={"x": 0.442, "y": 0.885}, size_hint=(0.17, 0.075),
        )
        self.ip_input.bind(on_text_validate=self._apply_ip)
        btn_ip = CircleIconButton("check", base_color=(0.12, 0.32, 0.20, 1),
                                  pos_hint={"x": 0.62, "y": 0.875}, size_hint=(0.045, 0.095))
        btn_ip.bind(on_release=self._apply_ip)

        self.info_lbl = FaLabel(raw="", wrap=False, align="center", valign="middle", font_size="13sp",
                                color=(0.72, 0.92, 0.78, 1),
                                pos_hint={"x": 0.365, "y": 0.79}, size_hint=(0.30, 0.07))
        self.ping_lbl = Label(text="", font_size="11sp", color=(0.62, 0.78, 0.92, 1),
                              pos_hint={"x": 0.668, "y": 0.885}, size_hint=(0.06, 0.075))
        self.sp_lbl = Label(text=f"SP: {self.speed}", font_size="13sp", color=(0.92, 0.95, 1.0, 1),
                            pos_hint={"x": 0.360, "y": 0.71}, size_hint=(0.062, 0.07))
        self.slider = Slider(min=0, max=255, value=self.speed, step=1,
                             pos_hint={"x": 0.422, "y": 0.71}, size_hint=(0.135, 0.07))
        self.slider.bind(value=self._on_speed)

        for idx, (preset_lbl, preset_val) in enumerate((("SLOW", 85), ("MED", 150), ("TURBO", 230))):
            p_btn = Button(
                text=preset_lbl,
                font_size="10sp",
                background_normal="",
                background_color=(0.15, 0.21, 0.29, 1),
                color=(0.94, 0.97, 1.0, 1),
                pos_hint={"x": 0.562 + idx * 0.045, "y": 0.713},
                size_hint=(0.042, 0.064),
            )
            p_btn.bind(on_release=lambda _b, v=preset_val: self._set_speed_preset(v))
            self.ui.add_widget(p_btn)

        for w in (self.status, self.ip_input, btn_ip, self.info_lbl, self.ping_lbl, self.sp_lbl, self.slider):
            self.ui.add_widget(w)

    def _set_speed_preset(self, value):
        self._apply_speed(value)
        self.save()

    def _place_hold(self, btn_id, axis, direction):
        icons = {"left": "left", "right": "right", "fwd": "up", "back": "down"}
        btn = CircleIconButton(icons[btn_id], base_color=(0.15, 0.18, 0.24, 1))
        btn.bind(on_press=lambda *_: self._set_axis(axis, direction, True))
        btn.bind(on_release=lambda *_: self._set_axis(axis, direction, False))
        self.hold_buttons.append(btn)
        return self._place(btn, btn_id)

    def _toggle_button(self, icon, name, supported=True, **style):
        btn = CircleIconButton(icon, is_toggle=True, **style)
        btn.set_dim(not supported)
        btn.bind(on_press=lambda *_: self._on_toggle_btn(name))
        self.toggle_btns[name] = btn
        return btn

    def _on_toggle_btn(self, name):
        if name == "tilt":
            now = time.monotonic()
            if self._tilt_busy or now - self._tilt_last < 0.5:
                return  # فشردن‌های پشت‌سرهم نادیده گرفته می‌شود (ایمنی در برابر کرش)
            self._tilt_last = now
        self._set_toggle(name, not self.toggles[name])

    def _axis_dir(self, axis):
        stack = self.held[axis]
        if stack:
            return stack[-1]
        return (self.prog_dir[axis] or self.voice_dir[axis] or self.key_dir[axis]
                or self.pad_dir[axis] or self.tilt_dir[axis])

    def _drive_code(self):
        return (self._axis_dir("fb") + self._axis_dir("lr")) or "sf"

    def _refresh_drive(self):
        code = self._drive_code()
        if code != self.last_drive:
            self.last_drive = code
            self.link.send(code, key="drive")
            self.recorder.log("drive", code)

    def _set_axis(self, axis, direction, pressed):
        if pressed and self.runner.running:
            self.runner.stop()
        stack = self.held[axis]
        if direction in stack:
            stack.remove(direction)
        if pressed:
            stack.append(direction)
        self._refresh_drive()

    def _heartbeat(self, dt):
        if self.last_drive and self.last_drive != "sf":
            self.link.send(self.last_drive, key="drive")

    def emergency_stop(self):
        self._ai_cb = None
        if self.runner.running:
            self.runner.stop()
        if self.recorder.active:
            self.toggle_recording()
        for name in ("tilt", "voice"):
            if self.toggles[name]:
                self._set_toggle(name, False, notify=False)
        for stack in self.held.values():
            stack.clear()
        self.tilt_dir = {"fb": "", "lr": ""}
        self.voice_dir = {"fb": "", "lr": ""}
        Clock.unschedule(self._voice_timeout)
        self._horn_stop()
        self.key_dir = {"fb": "", "lr": ""}
        self.pad_dir = {"fb": "", "lr": ""}
        self.prog_dir = {"fb": "", "lr": ""}
        for btn in list(self.buttons.values()):
            btn.force_release()
        if self.liner_running:
            self.set_liner_running(False)
        self.last_drive = "sf"
        self.link.send_stop(lambda: self.last_drive == "sf")

    def _set_toggle(self, name, value, notify=True):
        if name == "tilt" and self._tilt_busy:
            return
        try:
            if name == "tilt":
                self._tilt_busy = True
                value = self._enable_tilt(value)
            elif name == "voice":
                value = self._enable_voice(value)
        except Exception as exc:
            self._set_info(f"{name.upper()}: error {exc}")
            value = False
        finally:
            if name == "tilt":
                self._tilt_busy = False
        self.toggles[name] = value
        if name in self.toggle_btns:
            self.toggle_btns[name].set_active(value)
        if name == "light":
            self.recorder.log("light", int(value))
        if notify and (name == "light" or NOTIFY_MODES):
            self.link.send(f"{TOGGLE_PATHS[name]}?v={int(value)}", key=name)

    def _enable_tilt(self, on):
        if not on:
            if self._tilt_ev is not None:
                try:
                    self._tilt_ev.cancel()
                except Exception:
                    pass
                self._tilt_ev = None
            try:
                self.accel.stop()
            except Exception:
                pass
            self.tilt_dir = {"fb": "", "lr": ""}
            if self.last_drive != "sf":
                self._refresh_drive()
            return False
        if not self.accel.available():
            self._set_info("TILT: Android only")
            return False
        try:
            self.accel.start()
        except Exception:
            self._set_info("TILT: no accelerometer")
            return False
        try:
            self.tilt.recalibrate()
            if self._tilt_ev is not None:
                self._tilt_ev.cancel()
            self._tilt_ev = Clock.schedule_interval(self._tilt_tick, TILT_TICK_SEC)
        except Exception:
            try:
                self.accel.stop()
            except Exception:
                pass
            return False
        self._set_info("شیب گوشی: ثابت نگه دارید...")
        return True

    def _tilt_tick(self, dt):
        if not self.toggles.get("tilt"):
            return
        try:
            vals = self.accel.read()
            if vals is None:
                return
            was_ready = self.tilt.calibrated
            fb, lr = self.tilt.update(vals[0], vals[1], vals[2], screen_rotation())
            if self.tilt.calibrated and not was_ready:
                self._set_info("شیب گوشی: آماده")
            if (fb, lr) != (self.tilt_dir["fb"], self.tilt_dir["lr"]):
                self.tilt_dir = {"fb": fb, "lr": lr}
                self._refresh_drive()
        except Exception:
            pass

    def _enable_voice(self, on):
        if not on:
            try:
                self.speech.stop()
            except Exception:
                pass
            self._clear_voice_move()
            return False
        if not self.speech.available():
            self._set_info("VOICE: Android only")
            return False
        try:
            self.speech.start()
        except Exception as exc:
            self._set_info(f"VOICE: {exc}")
            return False
        self._set_info("در حال فعال‌سازی میکروفون...")
        return True

    def _on_voice_stopped(self, message):
        self._ai_cb = None
        self._set_info(message)
        if self.toggles["voice"]:
            self.toggles["voice"] = False
            try:
                self.toggle_btns["voice"].set_active(False)
            except Exception:
                pass

    def _on_voice_text(self, texts, final):
        heard = texts[0] if texts else ""
        if self._ai_cb is not None:
            if final and texts:
                callback, self._ai_cb = self._ai_cb, None
                if self._ai_timeout_ev is not None:
                    self._ai_timeout_ev.cancel()
                if not self.toggles["voice"]:
                    self.speech.stop()
                callback(texts[0])
            return
        if contains_stop(texts):
            self._apply_voice(Command(stop=True), heard)
            return
        if not final:
            if heard:
                self._set_info(f"شنیده شد: {heard}")
            return
        if self.opts.get("auto_voice_plan") and self._voice_plan(texts):
            return
        cmd = parse_any(texts)
        if cmd is None:
            self._set_info(f"نامفهوم: {heard}" if heard else "VOICE: ?")
            return
        self._apply_voice(cmd, heard)

    def _voice_plan(self, texts):
        """جمله‌های مرکب/عددی («۲ ثانیه جلو بعد چپ ۹۰ درجه») با موتور آفلاین اجرا می‌شوند."""
        for text in texts[:3]:
            toks = local_ai.tokenize(text)
            compound = any(
                _t.isdigit() or _t in local_ai.NUMW or _t in local_ai.UNITS
                or local_ai.LOOKUP.get(_t, ("", ""))[0] in ("sep", "shape", "rep")
                for _t in toks)
            if not compound:
                continue
            plan = local_ai.make_local_plan(text, self.ai_ctx())
            if plan.action == "home":
                self._set_info("فرمان: بازگشت به مبدأ")
                self.return_home()
                return True
            if plan.events:
                self._set_info(f"فرمان: {text}")
                self.run_events(plan.events, info=f"VOICE PLAN: {text[:40]}")
                return True
        return False

    def _apply_voice(self, cmd, heard=""):
        tag = f" ({heard})" if heard else ""
        self._set_info(f"فرمان: {describe(cmd)}{tag}")
        if cmd.stop:
            self._clear_voice_move()
            self._cmd("st")
            return
        if cmd.angle:
            self._clear_voice_move()
            self.rotate_deg(cmd.angle, cmd.angle_dir or "l")
            return
        if cmd.fb or cmd.lr:
            self.voice_dir = {"fb": cmd.fb, "lr": cmd.lr}
            Clock.unschedule(self._voice_timeout)
            Clock.schedule_once(self._voice_timeout, VOICE_MOVE_SEC)
            self._refresh_drive()
        if cmd.spin:
            self._cmd("s3")
        if cmd.horn:
            self._cmd("h")
        if cmd.light:
            target = (not self.toggles["light"]) if cmd.light == "toggle" else cmd.light == "on"
            self._set_toggle("light", target)

    def _voice_timeout(self, dt):
        self._clear_voice_move()

    def _clear_voice_move(self):
        Clock.unschedule(self._voice_timeout)
        self.voice_dir = {"fb": "", "lr": ""}
        self._refresh_drive()

    def _on_brake_press(self):
        if not self.toggles["brake"]:
            self.link.send("st", key="brake_cmd", front=True)
            self.link.send("st?v=1", key="brake")
            self.toggles["brake"] = True
            self.toggle_btns["brake"].set_active(True)
        else:
            self._set_toggle("brake", False)

    def _horn_start(self):
        self._horn_stop()
        self._cmd("h")
        self._horn_ev = Clock.schedule_interval(lambda dt: self.link.send("h", key="horn"),
                                                HORN_REPEAT_SEC)

    def _horn_stop(self, *args):
        if self._horn_ev is not None:
            self._horn_ev.cancel()
            self._horn_ev = None

    def rotate_deg(self, deg, direction="l"):
        speed = max(self.speed, 60)
        rate = max(self.tracker.deg_per_sec * speed / 255.0, 10.0)
        sec = _clamp(abs(deg) / rate, 0.2, 10.0)
        events = [(0.0, "drive", direction), (round(sec, 2), "drive", "sf")]
        self.run_events(events, info=f"TURN {deg}deg {direction.upper()}", keep_recording=True)

    def return_home(self):
        events = path_return_events(
            list(self.tracker.points) + [(self.tracker.x, self.tracker.y)],
            cm_per_sec=self.tracker.cm_per_sec,
            deg_per_sec=self.tracker.deg_per_sec,
            start_heading=self.tracker.heading,
            speed=self.speed,
        )
        if not events:
            self._set_info("RETURN: no path yet")
            return
        self.run_events(events, info="RETURN: retracing path")

    def _on_status(self, ok):
        self.status.set_status(ok)
        if ok:
            self._sync_state()

    def _sync_state(self):
        self._send_speed()
        for name, path in TOGGLE_PATHS.items():
            if name == "light" or NOTIFY_MODES:
                self.link.send(f"{path}?v={int(self.toggles[name])}", key=name)

    def _set_info(self, text):
        self.info_lbl.raw = str(text)

    def _on_speed(self, _, val):
        self.speed = min(int(val), self.opts["max_speed"])
        self.sp_lbl.text = f"SP: {self.speed}"
        self._speed_trigger()

    def _send_speed(self, *args):
        self.link.send(f"sp?v={self.speed}", key="sp")
        self.recorder.log("speed", self.speed)

    def _apply_ip(self, *args):
        host = self.ip_input.text.strip()
        if is_valid_host(host):
            self.link.set_host(host)
            self.status.set_status(None)
            self.save()
            self.refresh_network()
        else:
            self.ip_input.background_color = IP_BAD_BG
            Clock.schedule_once(
                lambda dt: setattr(self.ip_input, "background_color", IP_BG), 1.0
            )

    def _cmd(self, path):
        self.link.send(path)
        self.recorder.log("cmd", path)

    def _track_tick(self, dt):
        if self.link.connected is False:
            return
        self.tracker.step(self.last_drive or "sf", self.speed, min(dt, 0.5))

    def set_calibration(self, cm_text, deg_text):
        try:
            cm = max(1.0, min(500.0, float(cm_text)))
            deg = max(10.0, min(720.0, float(deg_text)))
        except ValueError:
            return
        self.tracker.cm_per_sec = cm
        self.tracker.deg_per_sec = deg
        self.save()

    def toggle_recording(self):
        if self.recorder.active:
            events = self.recorder.stop()
            self.rec_btn.set_active(False)
            if self.recorder.is_meaningful(events):
                name = self.library.add("REC", events, "rec")
                self._set_info(f"REC saved: {name}")
            else:
                self._set_info("REC: nothing recorded")
            return
        if self.runner.running:
            self.runner.stop()
        self.recorder.start(self.speed)
        if self.last_drive and self.last_drive != "sf":
            self.recorder.log("drive", self.last_drive)
        self.rec_btn.set_active(True)
        self._set_info("REC: recording...")

    def run_events(self, events, info="PROG: running (touch a drive button to stop)", keep_recording=False):
        if self.recorder.active and not keep_recording:
            self.toggle_recording()
        if not self.runner.running:
            self._speed_backup = self.speed
        if self.runner.run(events):
            self._set_info(info)

    def stop_program(self):
        self.runner.stop()

    @staticmethod
    def _split(code):
        if not code or code == "sf":
            return {"fb": "", "lr": ""}
        return {
            "fb": code[0] if code[0] in "fb" else "",
            "lr": code[-1] if code[-1] in "lr" else "",
        }

    def _on_program_event(self, kind, arg):
        if kind == "drive":
            self.prog_dir = self._split(arg)
            self._refresh_drive()
        elif kind == "cmd":
            self._cmd(arg)
        elif kind == "light":
            self._set_toggle("light", bool(arg))
        elif kind == "speed":
            self._apply_speed(arg)

    def _on_program_done(self, finished):
        self.prog_dir = {"fb": "", "lr": ""}
        self._refresh_drive()
        if self._speed_backup is not None and self._speed_backup != self.speed:
            self._apply_speed(self._speed_backup)
        self._speed_backup = None
        self._set_info("PROG: done" if finished else "PROG: stopped")

    def _apply_speed(self, value):
        self.speed = max(0, min(self.opts["max_speed"], int(value)))
        self.slider.value = self.speed
        self.sp_lbl.text = f"SP: {self.speed}"
        self._send_speed()

    def _open_ai(self):
        AIPopup(self).open()

    def ai_listen(self, callback):
        if not self.speech.available():
            self._set_info("VOICE: Android only")
            return False
        self._ai_cb = callback
        if not self.toggles["voice"]:
            try:
                self.speech.start()
            except Exception as exc:
                self._ai_cb = None
                self._set_info(f"VOICE: {exc}")
                return False
        if self._ai_timeout_ev is not None:
            self._ai_timeout_ev.cancel()
        self._ai_timeout_ev = Clock.schedule_once(self._ai_listen_timeout, AI_LISTEN_TIMEOUT_SEC)
        self._set_info("AI: listening...")
        return True

    def _ai_listen_timeout(self, dt):
        if self._ai_cb is not None:
            self._ai_cb = None
            if not self.toggles["voice"]:
                self.speech.stop()
            self._set_info("AI: no speech heard")

    def save(self):
        save_settings(self.settings_path, {
            "ip": self.link.host,
            "speed": self.speed,
            "liner_speed": self.liner_speed,
            "line_mode": self.line_mode,
            "api_key": self.api_key,
            "api_keys": self.api_keys,
            "ai_provider": self.ai_provider,
            "ai_model": self.ai_model,
            "ai_custom_url": self.ai_custom_url,
            "cm_per_sec": self.tracker.cm_per_sec,
            "deg_per_sec": self.tracker.deg_per_sec,
            "layout": self.layout_cfg,
            **self.opts,
        })

    def shutdown(self):
        Clock.unschedule(self._heartbeat)
        Clock.unschedule(self._track_tick)
        if self._liner_overlay is not None:
            self._liner_overlay.stop_ticker()
        try:
            self.speech.stop()
        except Exception:
            pass
        try:
            self.accel.stop()
        except Exception:
            pass
        self.link.flush(0.6)
        self.link.stop()


class _CrashHandler(ExceptionHandler):
    """خطاهای پایتون در callbackها برنامه را نمی‌بندند؛ فقط لاگ می‌شوند."""

    def handle_exception(self, inst):
        try:
            text = "".join(traceback.format_exception(type(inst), inst, inst.__traceback__))
            CRASH_LOG.append(f"{time.strftime('%H:%M:%S')} {text[-600:]}")
            del CRASH_LOG[:-30]
            app = App.get_running_app()
            path = os.path.join(app.user_data_dir, "crash.log") if app else None
            if path:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(f"--- {time.ctime()}\n{text}\n")
                if os.path.getsize(path) > 200000:
                    os.remove(path)
        except Exception:
            pass
        return ExceptionManager.PASS


class TankApp(App):
    title = "Tank Controller"

    def build(self):
        path = os.path.join(self.user_data_dir, "settings.json")
        self.panel = TankPanel(path)
        return self.panel

    def on_start(self):
        ExceptionManager.add_handler(_CrashHandler())
        try:
            threading.excepthook = lambda a: CRASH_LOG.append(f"thread: {a.exc_type.__name__}: {a.exc_value}")
        except Exception:
            pass
        if platform == "android":
            try:
                self._android_setup()
            except Exception:
                pass
            droid.immersive()
            if self.panel.opts.get("keep_awake"):
                droid.keep_screen_on()

    @staticmethod
    def _android_setup():
        try:
            from android.permissions import Permission, request_permissions

            request_permissions([Permission.RECORD_AUDIO])
        except Exception:
            pass
        try:
            from android.runnable import run_on_ui_thread
            from jnius import autoclass

            @run_on_ui_thread
            def keep_screen_on():
                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                params = autoclass("android.view.WindowManager$LayoutParams")
                activity.getWindow().addFlags(params.FLAG_KEEP_SCREEN_ON)

            keep_screen_on()
        except Exception:
            pass

    def on_pause(self):
        self.panel.emergency_stop()
        self.panel.save()
        return True

    def on_resume(self):
        if platform == "android":
            droid.immersive()
        self.panel.refresh_network()

    def on_stop(self):
        self.panel.emergency_stop()
        self.panel.save()
        self.panel.shutdown()


if __name__ == "__main__":
    TankApp().run()
