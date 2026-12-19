"""پنجره‌های منو، لاینر (Line Follower)، نقشه، مسیرهای ذخیره‌شده، راهنما و هوش مصنوعی."""
import math
import threading

from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle, Triangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.slider import Slider
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

import ai
from automation import reverse_events, simulate_path, summarize
from fa import FONT_NAME, fa
from fa_widgets import FaInput, FaLabel

MIN_SPAN_CM = 100.0


def _fa_label(text="", **kwargs):
    kwargs.setdefault("wrap", False)
    return FaLabel(raw=text, **kwargs)


def _button(text, callback, bg=(0.16, 0.19, 0.25, 1), **kwargs):
    if "font_name" not in kwargs:
        kwargs["font_name"] = FONT_NAME
    btn = Button(
        text=fa(text),
        background_normal="",
        background_color=bg,
        color=(0.95, 0.97, 1.0, 1),
        **kwargs,
    )
    btn.bind(on_release=lambda _: callback())
    return btn


def _wrap_label(text="", **kwargs):
    kwargs.setdefault("wrap", True)
    return _fa_label(text, **kwargs)


class NavMenuModal(ModalView):
    """منوی کشویی ۳ خط (☰) بالا سمت چپ."""

    def __init__(self, panel, **kwargs):
        super().__init__(
            size_hint=(0.36, 0.94),
            pos_hint={"x": 0.015, "y": 0.03},
            background_color=(0.04, 0.05, 0.08, 0.72),
            auto_dismiss=True,
            **kwargs
        )
        self.panel = panel
        box = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(10))
        with box.canvas.before:
            Color(0.09, 0.10, 0.14, 0.98)
            self._bg = RoundedRectangle(pos=box.pos, size=box.size, radius=[dp(14)])
            Color(0.24, 0.30, 0.40, 1)
            self._bd = Line(rounded_rectangle=(box.x, box.y, box.width, box.height, dp(14)), width=1.2)
        box.bind(pos=self._sync_bg, size=self._sync_bg)

        box.add_widget(_fa_label("منوی کنترل ربات", font_size="16sp", bold=True,
                                 color=(0.88, 0.94, 1.0, 1), size_hint_y=None, height=dp(30)))
        scroll = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=1, spacing=dp(6), size_hint_y=None)
        grid.bind(minimum_height=grid.setter("height"))

        edit_label = "ثابت کردن چینش (قفل)" if panel.edit_mode else "تغییر چینش دکمه‌ها"
        edit_bg = (0.14, 0.34, 0.20, 1) if panel.edit_mode else (0.17, 0.21, 0.28, 1)
        liner_active = panel.liner_mode
        liner_txt = "حالت لاینر (فعال)" if liner_active else "لاینر (Line Follower)"
        liner_bg = (0.14, 0.32, 0.42, 1) if liner_active else (0.17, 0.21, 0.28, 1)
        items = [
            (edit_label, self._toggle_edit, edit_bg),
            (liner_txt, self._open_liner, liner_bg),
            ("هوش مصنوعی", self._open_ai, None),
            ("نقشه مسیر", self._open_map, None),
            ("مسیرهای ذخیره‌شده", self._open_records, None),
            ("تنظیمات", self._open_settings, None),
            ("کنسول و گزارش خطا", self._open_console, None),
            ("راهنمای اپ", self._open_help, None),
        ]
        for text, cb, bg in items:
            kw = {"bg": bg} if bg else {}
            grid.add_widget(_button(text, cb, size_hint_y=None, height=dp(40), **kw))
        scroll.add_widget(grid)
        box.add_widget(scroll)
        box.add_widget(_button("بستن منو", self.dismiss, bg=(0.30, 0.13, 0.14, 1),
                               size_hint_y=None, height=dp(38)))
        self.add_widget(box)

    def _sync_bg(self, inst, *args):
        self._bg.pos = inst.pos
        self._bg.size = inst.size
        self._bd.rounded_rectangle = (inst.x, inst.y, inst.width, inst.height, dp(14))

    def _toggle_edit(self):
        self.dismiss()
        self.panel.set_edit_mode(not self.panel.edit_mode)

    def _open_liner(self):
        self.dismiss()
        self.panel.set_liner_mode(True)

    def _open_help(self):
        self.dismiss()
        HelpPopup(self.panel).open()

    def _open_ai(self):
        self.dismiss()
        self.panel._open_ai()

    def _open_map(self):
        self.dismiss()
        MapPopup(self.panel).open()

    def _open_records(self):
        self.dismiss()
        RecordsPopup(self.panel).open()

    def _open_settings(self):
        self.dismiss()
        self.panel.open_settings()

    def _open_console(self):
        self.dismiss()
        self.panel.open_console()


class LineFollowerOverlay(BoxLayout):
    """صفحه اختصاصی حالت لاینر (Line Follower) با وضعیت سنسورها، پروفایل سرعت، نوع خط و مپ."""

    def __init__(self, panel, **kwargs):
        super().__init__(orientation="vertical", spacing=dp(8), padding=dp(10), **kwargs)
        self.panel = panel
        with self.canvas.before:
            Color(0.06, 0.07, 0.10, 0.99)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=lambda w, p: setattr(self._bg, "pos", p),
                  size=lambda w, s: setattr(self._bg, "size", s))

        top = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        top.add_widget(_button("☰", self.panel.open_menu, bg=(0.16, 0.20, 0.28, 1),
                               size_hint_x=None, width=dp(48)))
        top.add_widget(_fa_label("حالت لاینر (Line Follower)", font_size="16sp", bold=True,
                                 color=(0.90, 0.96, 1.0, 1)))
        top.add_widget(_button("حالت عادی", lambda: self.panel.set_liner_mode(False),
                               bg=(0.14, 0.34, 0.20, 1), size_hint_x=None, width=dp(116)))
        self.add_widget(top)

        mid = BoxLayout(spacing=dp(10), size_hint_y=0.66)
        self.map_view = MapView(lambda: panel.tracker, size_hint_x=0.44)
        mid.add_widget(self.map_view)

        ctrl = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_x=0.56)

        status_card = BoxLayout(orientation="vertical", padding=dp(8), size_hint_y=0.30)
        with status_card.canvas.before:
            Color(0.11, 0.13, 0.18, 1)
            self._sc_bg = RoundedRectangle(pos=status_card.pos, size=status_card.size, radius=[dp(10)])
        status_card.bind(pos=lambda w, p: setattr(self._sc_bg, "pos", p),
                         size=lambda w, s: setattr(self._sc_bg, "size", s))
        self.liner_state_lbl = _fa_label("وضعیت لاینر: آماده", font_size="14sp", wrap=True,
                                         color=(0.45, 0.92, 0.65, 1))
        self.sensor_lbl = _fa_label("وضعیت سنسورها: در انتظار اتصال / فرمان", wrap=True,
                                    font_size="13sp", color=(0.82, 0.87, 0.95, 1))
        status_card.add_widget(self.liner_state_lbl)
        status_card.add_widget(self.sensor_lbl)
        ctrl.add_widget(status_card)

        mode_row = BoxLayout(size_hint_y=0.22, spacing=dp(8))
        self.btn_wb = _button(
            "خط سفید / زمینه مشکی",
            lambda: self._set_line_mode("white_on_black"),
            bg=(0.18, 0.22, 0.30, 1),
        )
        self.btn_bw = _button(
            "خط مشکی / زمینه روشن",
            lambda: self._set_line_mode("black_on_white"),
            bg=(0.18, 0.22, 0.30, 1),
        )
        mode_row.add_widget(self.btn_wb)
        mode_row.add_widget(self.btn_bw)
        ctrl.add_widget(mode_row)

        sp_row = BoxLayout(size_hint_y=0.22, spacing=dp(6))
        self.sp_lbl = Label(text=f"SP: {panel.liner_speed}", size_hint_x=None, width=dp(82),
                            font_size="13sp")
        self.sp_slider = Slider(min=0, max=255, value=panel.liner_speed, step=1, size_hint_x=0.45)
        self.sp_slider.bind(value=self._on_speed)
        sp_row.add_widget(self.sp_lbl)
        sp_row.add_widget(self.sp_slider)
        for label_txt, val in (("SLOW", 85), ("MED", 145), ("TURBO", 225)):
            sp_row.add_widget(_button(
                label_txt, lambda v=val: self._apply_preset_speed(v),
                bg=(0.15, 0.21, 0.29, 1), size_hint_x=None, width=dp(58), font_size="11sp",
            ))
        ctrl.add_widget(sp_row)

        act_row = BoxLayout(size_hint_y=0.22, spacing=dp(8))
        self.btn_run = _button("شروع لاینر", self._start_liner, bg=(0.13, 0.36, 0.22, 1))
        self.btn_stop = _button("توقف لاینر", self._stop_liner, bg=(0.38, 0.14, 0.15, 1))
        self.btn_ai = _button("هوش مصنوعی", self.panel._open_ai, bg=(0.24, 0.18, 0.34, 1))
        self.btn_map = _button("نقشه کامل", lambda: MapPopup(self.panel).open(),
                               bg=(0.16, 0.24, 0.36, 1))
        for b in (self.btn_run, self.btn_stop, self.btn_ai, self.btn_map):
            act_row.add_widget(b)
        ctrl.add_widget(act_row)

        mid.add_widget(ctrl)
        self.add_widget(mid)

        self._sync_mode_buttons()
        self._ev = Clock.schedule_interval(self._tick, 0.3)

    def stop_ticker(self):
        if hasattr(self, "_ev") and self._ev is not None:
            self._ev.cancel()
            self._ev = None

    def _sync_mode_buttons(self):
        mode = self.panel.line_mode
        self.btn_wb.background_color = (0.14, 0.36, 0.50, 1) if mode == "white_on_black" else (0.17, 0.20, 0.26, 1)
        self.btn_bw.background_color = (0.14, 0.36, 0.50, 1) if mode == "black_on_white" else (0.17, 0.20, 0.26, 1)

    def _set_line_mode(self, mode):
        self.panel.set_line_mode(mode)
        self._sync_mode_buttons()

    def _on_speed(self, _, val):
        self.panel.set_liner_speed(int(val))
        self.sp_lbl.text = f"SP: {self.panel.liner_speed}"

    def _apply_preset_speed(self, val):
        self.sp_slider.value = val
        self.panel.set_liner_speed(val)
        self.sp_lbl.text = f"SP: {self.panel.liner_speed}"

    def _start_liner(self):
        self.panel.set_liner_running(True)
        self._tick(0)

    def _stop_liner(self):
        self.panel.set_liner_running(False)
        self._tick(0)

    def _tick(self, dt):
        self.map_view.redraw()
        running_txt = "فعال (در حال حرکت روی خط)" if self.panel.liner_running else "متوقف / آماده"
        mode_txt = "خط سفید / زمینه مشکی" if self.panel.line_mode == "white_on_black" else "خط مشکی / زمینه روشن"
        self.liner_state_lbl.raw = f"وضعیت لاینر: {running_txt} | {mode_txt}"
        self.sensor_lbl.raw = f"وضعیت سنسورها: {self.panel.sensor_status}"

    def on_parent(self, widget, parent):
        if parent is None:
            self.stop_ticker()

    # این صفحه روی دکمه‌های اصلی است؛ لمس نباید از آن عبور کند
    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return self.collide_point(*touch.pos)

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return self.collide_point(*touch.pos)

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return self.collide_point(*touch.pos)


class MapView(Widget):
    """مسیر تخمینی ربات: نقطه سبز = شروع، مثلث قرمز = ربات."""

    def __init__(self, get_state, **kwargs):
        super().__init__(**kwargs)
        self.get_state = get_state
        self.grid_cm = 0
        self.bind(pos=self.redraw, size=self.redraw)

    @staticmethod
    def _nice_step(scale):
        for step in (5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000):
            if step * scale >= dp(40):
                return step
        return 5000

    def redraw(self, *args):
        self.canvas.clear()
        with self.canvas:
            Color(0.08, 0.09, 0.12, 1)
            Rectangle(pos=self.pos, size=self.size)
        tr = self.get_state()
        if tr is None or self.width < 20 or self.height < 20:
            return

        pts = list(tr.points) + [(tr.x, tr.y)]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        span = max(max(xs) - min(xs), max(ys) - min(ys), MIN_SPAN_CM)
        pad = dp(24)
        scale = max(1e-6, (min(self.width, self.height) - 2 * pad) / span)
        mx = (max(xs) + min(xs)) / 2.0
        my = (max(ys) + min(ys)) / 2.0

        def tx(x):
            return self.center_x + (x - mx) * scale

        def ty(y):
            return self.center_y + (y - my) * scale

        step = self._nice_step(scale)
        self.grid_cm = step
        half_w = self.width / 2.0 / scale
        half_h = self.height / 2.0 / scale

        with self.canvas:
            Color(0.18, 0.20, 0.26, 1)
            k = math.floor((mx - half_w) / step)
            count = 0
            while k * step <= mx + half_w and count < 80:
                x = tx(k * step)
                Line(points=[x, self.y, x, self.y + self.height], width=1)
                k += 1
                count += 1
            k = math.floor((my - half_h) / step)
            count = 0
            while k * step <= my + half_h and count < 80:
                y = ty(k * step)
                Line(points=[self.x, y, self.x + self.width, y], width=1)
                k += 1
                count += 1

            flat = []
            for px, py in tr.points:
                flat += [tx(px), ty(py)]
            flat += [tx(tr.x), ty(tr.y)]
            Color(0.30, 0.78, 1.0, 1)
            Line(points=flat, width=2.2)

            r = dp(5)
            Color(0.25, 0.88, 0.48, 1)
            Ellipse(pos=(tx(0) - r, ty(0) - r), size=(2 * r, 2 * r))

            rx, ry = tx(tr.x), ty(tr.y)
            h = math.radians(tr.heading)
            dx, dy = math.cos(h), math.sin(h)
            size = dp(9)
            Color(1.0, 0.36, 0.32, 1)
            Triangle(points=[
                rx + dx * size, ry + dy * size,
                rx - dx * size * 0.6 - dy * size * 0.6, ry - dy * size * 0.6 + dx * size * 0.6,
                rx - dx * size * 0.6 + dy * size * 0.6, ry - dy * size * 0.6 - dx * size * 0.6,
            ])


class MapPopup(Popup):
    def __init__(self, panel, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title="MAP (estimated path)", content=body, size_hint=(0.95, 0.95),
                         auto_dismiss=False, **kwargs)
        self.panel = panel
        self.map = MapView(lambda: panel.tracker, size_hint_y=0.62)
        self.info = Label(text="", font_size="13sp", size_hint_y=0.1)

        cal = BoxLayout(size_hint_y=0.12, spacing=dp(6))
        cal.add_widget(Label(text="cm/s", size_hint_x=None, width=dp(48)))
        self.cm_in = TextInput(text=f"{panel.tracker.cm_per_sec:g}", multiline=False,
                               input_filter="float", font_size="14sp")
        cal.add_widget(self.cm_in)
        cal.add_widget(Label(text="deg/s", size_hint_x=None, width=dp(52)))
        self.deg_in = TextInput(text=f"{panel.tracker.deg_per_sec:g}", multiline=False,
                                input_filter="float", font_size="14sp")
        cal.add_widget(self.deg_in)
        cal.add_widget(_button("SET", self._apply_cal, size_hint_x=None, width=dp(64)))

        buttons = BoxLayout(size_hint_y=0.16, spacing=dp(8))
        buttons.add_widget(_button("RETURN", self._return_home))
        buttons.add_widget(_button("CLEAR", self._clear))
        buttons.add_widget(_button("CLOSE", self.dismiss))

        for w in (self.map, self.info, cal, buttons):
            body.add_widget(w)
        self._ev = Clock.schedule_interval(self._tick, 0.25)
        self._tick(0)

    def _tick(self, dt):
        tr = self.panel.tracker
        self.map.redraw()
        turned = (tr.heading - 90.0 + 180.0) % 360.0 - 180.0
        self.info.text = (f"dist {tr.distance:.0f} cm   pos ({tr.x:.0f}, {tr.y:.0f})   "
                          f"turn {turned:.0f} deg   grid {self.map.grid_cm} cm")

    def _apply_cal(self):
        self.panel.set_calibration(self.cm_in.text, self.deg_in.text)
        self.cm_in.text = f"{self.panel.tracker.cm_per_sec:g}"
        self.deg_in.text = f"{self.panel.tracker.deg_per_sec:g}"

    def _return_home(self):
        self.dismiss()
        self.panel.return_home()

    def _clear(self):
        self.panel.tracker.reset()
        self._tick(0)

    def on_dismiss(self):
        if hasattr(self, "_ev") and self._ev is not None:
            self._ev.cancel()
            self._ev = None
        return super().on_dismiss()


class SavedPathPopup(Popup):
    """نقشه‌ی تخمینی یک مسیر ذخیره‌شده."""

    def __init__(self, panel, name, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title=f"PATH: {name}", content=body, size_hint=(0.95, 0.95),
                         auto_dismiss=False, **kwargs)
        self.panel = panel
        self._name = name
        events = panel.library.get(name)
        sim = simulate_path(events, panel.tracker.cm_per_sec, panel.tracker.deg_per_sec,
                            base_speed=panel.speed)
        self.map = MapView(lambda: sim, size_hint_y=0.78)
        info = Label(text=f"{len(events)} events   dist ~{sim.distance:.0f} cm",
                     font_size="13sp", size_hint_y=0.10)
        buttons = BoxLayout(size_hint_y=0.12, spacing=dp(8))
        buttons.add_widget(_button("PLAY", self._play))
        buttons.add_widget(_button("BACK (return)", self._back))
        buttons.add_widget(_button("CLOSE", self.dismiss))
        for w in (self.map, info, buttons):
            body.add_widget(w)
        self.map.redraw()

    def _play(self):
        self.dismiss()
        self.panel.run_events(self.panel.library.get(self._name))

    def _back(self):
        events = reverse_events(self.panel.library.get(self._name))
        if events:
            self.dismiss()
            self.panel.run_events(events, info="BACK: returning...")


class RecordsPopup(Popup):
    def __init__(self, panel, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title="SAVED PATHS", content=body, size_hint=(0.95, 0.95),
                         auto_dismiss=False, **kwargs)
        self.panel = panel

        top = BoxLayout(size_hint_y=0.13, spacing=dp(8))
        top.add_widget(_button("STOP PLAYING", self.panel.stop_program))
        top.add_widget(_button("IMPORT", self._import))
        top.add_widget(_button("CLOSE", self.dismiss))
        self._confirm = None

        scroll = ScrollView()
        self.grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
        self.grid.bind(minimum_height=self.grid.setter("height"))
        scroll.add_widget(self.grid)

        body.add_widget(top)
        body.add_widget(scroll)
        self.refresh()

    def refresh(self):
        self.grid.clear_widgets()
        lib = self.panel.library
        names = lib.names()
        if not names:
            self.grid.add_widget(Label(text="Nothing saved yet. Use REC or AI.",
                                       size_hint_y=None, height=dp(48)))
        for name in names:
            row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
            row.add_widget(Label(text=name, size_hint_x=0.22))
            row.add_widget(Label(text=f"{lib.duration(name):.1f}s", size_hint_x=0.12))
            row.add_widget(_button("PLAY", lambda n=name: self._play(n), size_hint_x=0.14))
            row.add_widget(_button("BACK", lambda n=name: self._back(n), size_hint_x=0.14))
            row.add_widget(_button("MAP", lambda n=name: self._map(n), size_hint_x=0.12))
            row.add_widget(_button("COPY", lambda n=name: self._copy(n), size_hint_x=0.13))
            sure = self._confirm == name
            row.add_widget(_button("SURE?" if sure else "DEL", lambda n=name: self._delete(n), size_hint_x=0.13,
                                   bg=(0.55, 0.14, 0.14, 1) if sure else (0.16, 0.19, 0.25, 1)))
            self.grid.add_widget(row)

    def _play(self, name):
        events = self.panel.library.get(name)
        if events:
            self.dismiss()
            self.panel.run_events(events)

    def _back(self, name):
        events = reverse_events(self.panel.library.get(name))
        if events:
            self.dismiss()
            self.panel.run_events(events, info="BACK: returning...")

    def _map(self, name):
        SavedPathPopup(self.panel, name).open()

    def _delete(self, name):
        if self._confirm != name:
            self._confirm = name
            self.refresh()
            return
        self._confirm = None
        self.panel.library.delete(name)
        self.refresh()

    def _copy(self, name):
        try:
            Clipboard.copy(self.panel.library.export_text(name))
            self.panel._set_info(f"کپی شد: {name}")
        except Exception:
            pass

    def _import(self):
        try:
            text = Clipboard.paste() or ""
        except Exception:
            text = ""
        name = self.panel.library.import_text(text)
        self.panel._set_info(f"وارد شد: {name}" if name else "متن کلیپ‌بورد مسیر معتبر نیست")
        self.refresh()


HELP_SECTIONS = [
    ("شروع سریع", [
        "۱) در تنظیمات Wi-Fi گوشی به شبکهٔ ربات (ESP) وصل شوید؛ آی‌پی پیش‌فرض 192.168.4.1 است.",
        "۲) بالای صفحه آی‌پی را بنویسید و ✓ را بزنید. نقطهٔ سبز یعنی ربات پاسخ می‌دهد، قرمز یعنی قطع، خاکستری یعنی هنوز بررسی نشده؛ عدد کنارش تاخیر (ms) است.",
        "۳) دکمه‌های جهت را نگه دارید تا ربات حرکت کند؛ با رها کردن، می‌ایستد. با اسلایدر یا SLOW/MED/TURBO سرعت را تنظیم کنید.",
        "۴) دکمهٔ قرمز ■ ترمز است. در هر شرایطی اگر چیزی عجیب شد، ■ را بزنید یا برنامه را به پس‌زمینه ببرید (ربات خودکار متوقف می‌شود).",
    ]),
    ("دکمه‌ها و دستور آن‌ها", [
        "▲ جلو: f | ▼ عقب: b | ◀ چپ: l | ▶ راست: r | ترکیب دو جهت: fl, fr, bl, br | رها کردن: sf",
        "■ ترمز: st و st?v=1 (دوباره بزنید تا آزاد شود: st?v=0)",
        "چرخش ۳۶۰ (s3): یک دور کامل | چرخش ۱۸۰: چرخش زمان‌بندی‌شده بر اساس کالیبراسیون",
        "بوق (h): نگه دارید تا تکرار شود | چراغ: w?v=1 / w?v=0 | شیب گوشی: im?v=1/0 | صدا: vc?v=1/0 | سرعت: sp?v=0..255",
        "دکمهٔ ● ضبط مسیر، ▶ مسیرهای ذخیره‌شده، ◆ هوش مصنوعی، ? راهنما، نقشه: مسیر تخمینی ربات.",
    ]),
    ("شیب گوشی (Tilt)", [
        "دکمه را بزنید و گوشی را حدود یک ثانیه ثابت نگه دارید تا کالیبره شود؛ سپس با کج کردن گوشی حرکت می‌کند.",
        "حساسیت و برعکس کردن محورها در «تنظیمات» است. برای خاموش کردن دوباره همان دکمه را بزنید.",
    ]),
    ("فرمان صوتی", [
        "دکمهٔ میکروفون را بزنید (نیاز به سرویس گفتار گوگل و بستهٔ زبان فارسی). مثال‌ها:",
        "«جلو»، «عقب»، «چپ»، «راست»، «جلو چپ»، «ایست»، «بوق»، «چراغ روشن»، «چراغ رو خاموش کن»، «بچرخ»، «بچرخ ۹۰ درجه».",
        "جمله‌های مرکب هم اجرا می‌شوند: «۲ ثانیه برو جلو بعد ۹۰ درجه به چپ بپیچ» یا «برگرد به نقطه شروع».",
    ]),
    ("هوش مصنوعی (آفلاین و آنلاین)", [
        "حالت Offline / Local بدون اینترنت و بدون کلید کار می‌کند و فارسی و انگلیسی را می‌فهمد: جهت‌ها، زمان (ثانیه/دقیقه)، مسافت (سانتی/متر)، زاویه (درجه/دور)، تکرار (۳ بار)، زنجیرهٔ دستورها (بعد، سپس، و)، چراغ/چشمک/بوق، سرعت، شکل‌ها (مربع، مثلث، دایره، هشت، زیگزاگ، N ضلعی) و «برگرد به نقطه شروع».",
        "مثال‌ها: «۲ و نیم ثانیه برو جلو»، «۵۰ سانتی عقب برو»، «یک مربع ۴۰ سانتی بزن»، «۳ بار جلو و عقب برو»، «چراغ را ۵ بار چشمک بزن»، «تند برو جلو ۲ ثانیه بعد آهسته برگرد»، «سرعت را ۵۰ درصد کن».",
        "حالت آنلاین: سرویس را انتخاب کنید (Gemini، OpenAI، Claude، OpenRouter، Groq، DeepSeek، Mistral یا آدرس دلخواه سازگار با OpenAI) و کلید API را وارد کنید؛ برای هر سرویس کلید جدا ذخیره می‌شود. اگر اینترنت یا سرویس قطع بود، خودکار از موتور آفلاین استفاده می‌شود.",
        "بعد از PLAN خلاصهٔ برنامه را ببینید؛ RUN اجرا می‌کند و SAVE در «مسیرهای ذخیره‌شده» نگه می‌دارد.",
    ]),
    ("ضبط، پخش و بازگشت", [
        "دکمهٔ ● را بزنید، رانندگی کنید، دوباره ● را بزنید تا ذخیره شود. در «مسیرهای ذخیره‌شده»: PLAY اجرا، BACK برنامهٔ برعکس (برگشت)، MAP نمایش مسیر، COPY کپی متن مسیر و IMPORT وارد کردن.",
        "با لمس هر دکمهٔ حرکت، برنامهٔ در حال اجرا متوقف می‌شود. در نقشه، RETURN ربات را از روی مسیر رفته به مبدأ برمی‌گرداند.",
    ]),
    ("نقشه و کالیبراسیون", [
        "نقشه تخمینی است (بدون سنسور موقعیت). برای دقت بیشتر در پنجرهٔ نقشه مقدار cm/s (سرعت خطی در حداکثر سرعت) و deg/s (سرعت چرخش) واقعی ربات را وارد و SET کنید.",
        "روش: ربات را ۵ ثانیه با سرعت ۲۵۵ جلو بفرستید و مسافت را بر ۵ تقسیم کنید؛ برای چرخش، زمان یک دور کامل را اندازه بگیرید (۳۶۰ تقسیم بر ثانیه).",
    ]),
    ("لاینر (Line Follower)", [
        "از منو وارد شوید، نوع خط (سفید روی مشکی یا برعکس) و سرعت را انتخاب و «شروع لاینر» را بزنید. دستورهای ارسالی: line?v=1، line?mode=…، linesp?v=…، linerun?v=…",
    ]),
    ("صفحه‌کلید و دستهٔ بازی", [
        "صفحه‌کلید: WASD یا فلش‌ها برای حرکت، Space توقف، H بوق. دستهٔ بلوتوث: آنالوگ چپ یا D-Pad حرکت، A بوق، B توقف، X چراغ، Y چرخش.",
        "دکمهٔ Back اندروید: یک بار پیام می‌دهد، دوبار پشت‌سرهم از برنامه خارج می‌شود.",
    ]),
    ("عیب‌یابی", [
        "وصل نمی‌شود: به Wi-Fi ربات وصل باشید، آی‌پی را بررسی کنید، VPN را خاموش کنید. برنامه ترافیک را روی Wi-Fi ربات می‌بندد (در تنظیمات قابل خاموش شدن است).",
        "صدا کار نمی‌کند: اجازهٔ میکروفون، نصب بودن Google Speech Services و بستهٔ آفلاین فارسی را بررسی کنید.",
        "خطای هوش مصنوعی: کلید یا نام مدل را بررسی کنید یا حالت Offline را انتخاب کنید.",
        "هر خطای غیرمنتظره در «کنسول و گزارش خطا» ثبت می‌شود و برنامه نمی‌بندد؛ می‌توانید متن آن را کپی و برای پشتیبانی بفرستید.",
    ]),
]


class HelpPopup(Popup):
    def __init__(self, panel, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title=fa("راهنمای کامل برنامه"), title_font=FONT_NAME,
                         content=body, size_hint=(0.96, 0.96), auto_dismiss=False, **kwargs)
        self.panel = panel
        top = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        top.add_widget(_button("ویرایش چیدمان دکمه‌ها", self._edit))
        top.add_widget(_button("CLOSE", self.dismiss, bg=(0.30, 0.13, 0.14, 1)))

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(4), padding=[dp(4), dp(2)])
        grid.bind(minimum_height=grid.setter("height"))
        for title, lines in HELP_SECTIONS:
            grid.add_widget(FaLabel(raw=title, bold=True, font_size="15sp", color=(0.55, 0.85, 1.0, 1),
                                    size_hint_y=None, height=dp(30), wrap=False))
            for line in lines:
                grid.add_widget(FaLabel(raw=line, font_size="13sp", color=(0.88, 0.92, 0.97, 1),
                                        size_hint_y=None, height=dp(30), auto_height=True))
            grid.add_widget(Widget(size_hint_y=None, height=dp(6)))
        scroll.add_widget(grid)
        body.add_widget(top)
        body.add_widget(scroll)

    def _edit(self):
        self.dismiss()
        self.panel.set_edit_mode(True)


class SettingsPopup(Popup):
    def __init__(self, panel, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title=fa("تنظیمات"), title_font=FONT_NAME, content=body,
                         size_hint=(0.9, 0.95), auto_dismiss=False, **kwargs)
        self.panel = panel
        self._ev = None
        scroll = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=1, size_hint_y=None, spacing=dp(6), padding=[dp(4), dp(2)])
        grid.bind(minimum_height=grid.setter("height"))
        self.toggle_btns = {}
        for key, title in (
            ("haptics", "لرزش هنگام لمس دکمه‌ها"),
            ("keep_awake", "روشن ماندن صفحه"),
            ("bind_wifi", "اتصال ترافیک به Wi-Fi ربات (پیشنهادی)"),
            ("auto_voice_plan", "اجرای جمله‌های مرکب صوتی با هوش مصنوعی آفلاین"),
            ("invert_fb", "معکوس کردن جلو/عقب در حالت شیب"),
            ("invert_lr", "معکوس کردن چپ/راست در حالت شیب"),
        ):
            grid.add_widget(self._toggle_row(key, title))
        grid.add_widget(self._slider_row("tilt_sens", "حساسیت شیب", 0.4, 2.5, 0.1, "{:.1f}x"))
        grid.add_widget(self._slider_row("max_speed", "سقف سرعت", 30, 255, 1, "{:.0f}"))

        lang_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        lang_row.add_widget(_fa_label("زبان تشخیص گفتار", wrap=False))
        self.lang = Spinner(text=panel.opts["voice_lang"], values=("fa-IR", "en-US", "ar-SA", "tr-TR"),
                            size_hint_x=0.4)
        self.lang.bind(text=lambda _w, v: self._set("voice_lang", v))
        lang_row.add_widget(self.lang)
        grid.add_widget(lang_row)

        act = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        act.add_widget(_button("کالیبرهٔ دوبارهٔ شیب", self._recal))
        act.add_widget(_button("بازنشانی چیدمان دکمه‌ها", self._reset_layout))
        grid.add_widget(act)
        scroll.add_widget(grid)
        body.add_widget(scroll)
        body.add_widget(_button("CLOSE", self.dismiss, bg=(0.30, 0.13, 0.14, 1), size_hint_y=None, height=dp(42)))

    def _toggle_row(self, key, title):
        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        row.add_widget(_fa_label(title, wrap=True))
        btn = _button("", lambda k=key: self._flip(k), size_hint_x=None, width=dp(72))
        self.toggle_btns[key] = btn
        self._paint(key)
        row.add_widget(btn)
        return row

    def _paint(self, key):
        on = bool(self.panel.opts[key])
        btn = self.toggle_btns[key]
        btn.text = "ON" if on else "OFF"
        btn.background_color = (0.14, 0.38, 0.22, 1) if on else (0.30, 0.16, 0.17, 1)

    def _flip(self, key):
        self._set(key, not self.panel.opts[key])
        self._paint(key)

    def _slider_row(self, key, title, lo, hi, step, fmt):
        row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        row.add_widget(_fa_label(title, wrap=False, size_hint_x=0.35))
        val = Label(text=fmt.format(self.panel.opts[key]), size_hint_x=None, width=dp(56), font_size="13sp")
        sl = Slider(min=lo, max=hi, value=self.panel.opts[key], step=step)

        def on_val(_w, v):
            val.text = fmt.format(v)
            self._set(key, float(v) if isinstance(self.panel.opts[key], float) else int(v))

        sl.bind(value=on_val)
        row.add_widget(sl)
        row.add_widget(val)
        return row

    def _set(self, key, value):
        self.panel.opts[key] = value
        if self._ev is not None:
            self._ev.cancel()
        self._ev = Clock.schedule_once(lambda dt: self.panel.apply_options(), 0.4)

    def _recal(self):
        self.panel.tilt.recalibrate()
        self.panel._set_info("کالیبره مجدد شیب انجام می‌شود...")

    def _reset_layout(self):
        self.panel._reset_layout_all()
        self.panel.save()
        self.panel._set_info("چیدمان به حالت پیش‌فرض برگشت")

    def on_dismiss(self):
        if self._ev is not None:
            self._ev.cancel()
            self.panel.apply_options()
        return super().on_dismiss()


class ConsolePopup(Popup):
    """لاگ ارتباط با ربات، ارسال دستور خام و گزارش خطاهای برنامه."""

    def __init__(self, panel, crash_log, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6))
        super().__init__(title="CONSOLE", content=body, size_hint=(0.95, 0.95), auto_dismiss=False, **kwargs)
        self.panel = panel
        self.crash_log = crash_log
        self.log = Label(text="", font_size="11sp", halign="left", valign="top", markup=False,
                         size_hint_y=None)
        self.log.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                      texture_size=lambda w, ts: setattr(w, "height", ts[1] + dp(8)))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(self.log)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.cmd = TextInput(multiline=False, hint_text="raw command, e.g. sp?v=120", font_size="14sp",
                             write_tab=False)
        self.cmd.bind(on_text_validate=lambda *_: self._send())
        row.add_widget(self.cmd)
        row.add_widget(_button("SEND", self._send, size_hint_x=None, width=dp(70)))
        btns = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        btns.add_widget(_button("COPY", self._copy))
        btns.add_widget(_button("CLEAR", self._clear))
        btns.add_widget(_button("CLOSE", self.dismiss, bg=(0.30, 0.13, 0.14, 1)))
        for w in (scroll, row, btns):
            body.add_widget(w)
        self._ev = Clock.schedule_interval(self._tick, 0.5)
        self._tick(0)

    def _text(self):
        lines = list(self.panel.console)[-120:]
        if self.crash_log:
            lines.append("--- ERRORS ---")
            lines.extend(self.crash_log[-5:])
        link = self.panel.link
        head = f"host={link.host} connected={link.connected} ping={link.latency_ms}ms"
        return head + "\n" + "\n".join(lines)

    def _tick(self, dt):
        self.log.text = self._text()

    def _send(self):
        text = self.cmd.text.strip().lstrip("/")
        if text:
            self.panel.link.send(text, front=True)
            self.cmd.text = ""

    def _copy(self):
        try:
            Clipboard.copy(self._text())
        except Exception:
            pass

    def _clear(self):
        self.panel.console.clear()
        del self.crash_log[:]
        self._tick(0)

    def on_dismiss(self):
        if self._ev is not None:
            self._ev.cancel()
            self._ev = None
        return super().on_dismiss()


AI_EXAMPLES = [
    "۲ ثانیه برو جلو", "۹۰ درجه به چپ بپیچ", "یک مربع ۵۰ سانتی بزن", "۳ بار جلو و عقب برو",
    "چراغ را ۵ بار چشمک بزن", "جلو برو بعد بچرخ", "یک دایره بزن", "سه بار بوق بزن",
    "برگرد به نقطه شروع",
]


class AIPopup(Popup):
    def __init__(self, panel, **kwargs):
        body = BoxLayout(orientation="vertical", spacing=dp(5), padding=dp(6))
        super().__init__(title=fa("هوش مصنوعی"), title_font=FONT_NAME, content=body,
                         size_hint=(0.96, 0.96), auto_dismiss=False, **kwargs)
        self.panel = panel
        self.events = None
        self.home = False
        prov = panel.ai_provider if panel.ai_provider in ai.PROVIDERS else ai.PROVIDER_LOCAL

        prov_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
        prov_row.add_widget(Label(text="API", size_hint_x=None, width=dp(36)))
        self.provider = Spinner(text=prov, values=list(ai.PROVIDERS), size_hint_x=0.4)
        self.model_in = TextInput(text=panel.ai_model, multiline=False, font_size="13sp",
                                  hint_text="model (empty = default)", size_hint_x=0.6, write_tab=False)
        prov_row.add_widget(self.provider)
        prov_row.add_widget(self.model_in)

        self.url_row = BoxLayout(size_hint_y=None, height=0, spacing=dp(6), opacity=0, disabled=True)
        self.url_in = TextInput(text=panel.ai_custom_url, multiline=False, font_size="13sp", write_tab=False,
                                hint_text="https://.../v1/chat/completions (OpenAI-compatible)")
        self.url_row.add_widget(Label(text="URL", size_hint_x=None, width=dp(36)))
        self.url_row.add_widget(self.url_in)

        self.key_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6))
        self.key_row.add_widget(Label(text="KEY", size_hint_x=None, width=dp(36)))
        self.key_in = TextInput(text="", multiline=False, password=True, font_size="14sp", write_tab=False,
                                hint_text="API key (not required for local)")
        self.key_row.add_widget(self.key_in)

        chips = BoxLayout(size_hint_x=None, spacing=dp(6))
        for example in AI_EXAMPLES:
            chips.add_widget(_button(example, lambda e=example: self._use_example(e),
                                     bg=(0.15, 0.21, 0.29, 1), size_hint_x=None, width=dp(170), font_size="12sp"))
        chip_scroll = ScrollView(size_hint_y=None, height=dp(36), do_scroll_y=False)
        chips.width = dp(176) * len(AI_EXAMPLES)
        chip_scroll.add_widget(chips)

        prompt_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.prompt = FaInput(hint_text="دستور را فارسی یا انگلیسی بنویسید...", font_size="15sp")
        self.prompt.bind(on_text_validate=lambda *_: self._plan())
        self.mic_btn = _button("MIC", self._mic, size_hint_x=None, width=dp(62))
        self.plan_btn = _button("PLAN", self._plan, size_hint_x=None, width=dp(70), bg=(0.14, 0.30, 0.42, 1))
        for w in (self.prompt, self.mic_btn, self.plan_btn):
            prompt_row.add_widget(w)

        self.status = FaLabel(raw="", font_size="13sp", size_hint_y=None, height=dp(24), wrap=False,
                              color=(0.75, 0.90, 1.0, 1))
        sum_scroll = ScrollView(do_scroll_x=False)
        self.summary = FaLabel(raw="", font_size="13sp", size_hint_y=None, height=dp(30), auto_height=True)
        sum_scroll.add_widget(self.summary)

        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        self.run_btn = _button("RUN", self._run, bg=(0.13, 0.36, 0.22, 1))
        self.save_btn = _button("SAVE", self._save)
        self.run_btn.disabled = True
        self.save_btn.disabled = True
        buttons.add_widget(self.run_btn)
        buttons.add_widget(self.save_btn)
        buttons.add_widget(_button("STOP", self.panel.stop_program, bg=(0.38, 0.14, 0.15, 1)))
        buttons.add_widget(_button("CLOSE", self.dismiss))

        for w in (prov_row, self.url_row, self.key_row, chip_scroll, prompt_row, self.status, sum_scroll, buttons):
            body.add_widget(w)
        self.provider.bind(text=self._provider_changed)
        self._provider_changed(self.provider, prov, first=True)

    # --- نمایش/پنهان‌کردن ردیف‌ها
    @staticmethod
    def _show(widget, shown, height):
        widget.height = height if shown else 0
        widget.opacity = 1.0 if shown else 0.0
        widget.disabled = not shown

    def _provider_changed(self, spinner, text, first=False):
        is_custom, is_local = text == ai.PROVIDER_CUSTOM, text == ai.PROVIDER_LOCAL
        self._show(self.url_row, is_custom, dp(38))
        self._show(self.key_row, not is_local, dp(38))
        self.key_in.text = self.panel.api_keys.get(text, "")
        if not first:
            defaults = ai.default_models(text)
            self.model_in.text = defaults[0] if defaults and not is_local else ""
        if is_local:
            self.status.raw = "حالت آفلاین فعال است: بدون اینترنت و کلید؛ دستور بنویس و PLAN بزن"
        else:
            self.status.raw = "دستور را بنویس یا MIC بزن، بعد PLAN"

    def _use_example(self, text):
        self.prompt.text = text

    def _post(self, func):
        Clock.schedule_once(lambda dt: func(), 0)

    def _set_events(self, events):
        self.events = events
        ok = bool(events) or self.home
        self.run_btn.disabled = not ok
        self.save_btn.disabled = not bool(events)

    def _mic(self):
        if self.panel.ai_listen(self._on_heard):
            self.status.raw = "در حال گوش دادن... حالا صحبت کن"

    def _on_heard(self, text):
        self.prompt.text = text
        self._plan()

    def _plan(self):
        prov = self.provider.text
        key = self.key_in.text.strip()
        text = self.prompt.text.strip()
        model = self.model_in.text.strip()
        custom_url = self.url_in.text.strip()
        if not text:
            self.status.raw = "یک دستور تایپ کن یا با MIC بگو"
            return
        if prov != ai.PROVIDER_LOCAL and not key:
            self.status.raw = "کلید API را وارد کن یا حالت local را انتخاب کن (در نبود کلید، آفلاین اجرا می‌شود)"
        panel = self.panel
        if key:
            panel.api_keys[prov] = key
        panel.api_key = key
        panel.ai_provider = prov
        panel.ai_model = model
        panel.ai_custom_url = custom_url
        panel.save()
        self.home = False
        self._set_events(None)
        self.summary.raw = ""
        self.status.raw = "در حال پردازش دستور..."
        self.plan_btn.disabled = True
        ctx = panel.ai_ctx()
        threading.Thread(target=self._worker, args=(key, text, prov, model, custom_url, ctx), daemon=True).start()

    def _worker(self, key, text, prov, model, custom_url, ctx):
        try:
            result = ai.make_plan(key, text, provider=prov, model=model, custom_url=custom_url,
                                  allow_local_fallback=True, ctx=ctx)
        except ai.AIError as exc:
            message = str(exc)
            self._post(lambda: self._failed(message))
        except Exception as exc:
            message = f"AI: {exc}"
            self._post(lambda: self._failed(message))
        else:
            self._post(lambda: self._done(result))

    def _failed(self, message):
        self.plan_btn.disabled = False
        self.status.raw = message
        if "no internet" in message:
            self.summary.raw = "بدون اینترنت می‌توانید حالت local را انتخاب کنید."

    def _done(self, result):
        self.plan_btn.disabled = False
        self.home = result.action == "home"
        self._set_events(result.events)
        lines = []
        if result.note:
            lines.append(result.note)
        lines += [f"! {w}" for w in result.warnings if "offline local plan" not in w]
        if self.home:
            self.status.raw = "RUN: بازگشت از روی مسیر رفته به نقطهٔ شروع"
        elif result.events:
            self.status.raw = "برنامه آماده است؛ RUN بزن"
            lines.append(summarize(result.events, limit=14))
        else:
            self.status.raw = "برنامه‌ای ساخته نشد؛ دستور را ساده‌تر یا واضح‌تر بنویس"
        self.summary.raw = "\n".join(lines)

    def _run(self):
        if self.home:
            self.dismiss()
            self.panel.return_home()
        elif self.events:
            self.dismiss()
            self.panel.run_events(self.events)

    def _save(self):
        if self.events:
            name = self.panel.library.add("AI", self.events, "ai")
            self.status.raw = f"ذخیره شد: {name}"
