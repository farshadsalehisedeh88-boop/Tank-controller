"""ویجت‌های فارسی‌ساز Kivy: برچسب با شکستن خط راست‌به‌چپ و ورودی متن که فارسی را درست نشان می‌دهد."""
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Rectangle
from kivy.metrics import dp
from kivy.properties import BooleanProperty, StringProperty
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput

from bidi_fa import has_rtl, reshape_persian, to_display, wrap_logical
from fa import FONT_NAME


class FaLabel(Label):
    """برچسب فارسی/انگلیسی. متن را با ‎.raw‎ (متن منطقی و معمولی) بدهید، نه ‎.text‎.

    - حروف فارسی به هم می‌چسبند و ترتیب راست‌به‌چپ درست می‌شود.
    - شکستن خط قبل از وارونه‌سازی انجام می‌شود (ترتیب خط‌ها درست می‌ماند).
    """

    raw = StringProperty("")
    wrap = BooleanProperty(True)
    auto_height = BooleanProperty(False)

    def __init__(self, text="", **kwargs):
        kwargs.setdefault("font_name", FONT_NAME)
        raw = kwargs.pop("raw", text)
        wrap = kwargs.pop("wrap", True)
        auto_height = kwargs.pop("auto_height", False)
        self._align = kwargs.pop("align", "auto")
        super().__init__(**kwargs)
        self.wrap = wrap
        self.auto_height = auto_height
        self._pending = None
        self.bind(width=self._schedule, height=self._schedule, font_size=self._schedule,
                  raw=self._schedule, texture_size=self._fit_height)
        self.raw = raw
        self._relayout()

    def _schedule(self, *args):
        if self._pending is None:
            self._pending = Clock.schedule_once(self._relayout, 0)

    def _fit_height(self, *args):
        if self.auto_height and self.size_hint_y is None:
            h = self.texture_size[1] + dp(6)
            if abs(self.height - h) > 1:
                self.height = max(dp(20), h)

    def _relayout(self, *args):
        self._pending = None
        raw = str(self.raw or "")
        width = self.width
        if self.wrap and width > dp(30):
            core = CoreLabel(font_name=self.font_name, font_size=self.font_size)
            lines = wrap_logical(raw, lambda s: core.get_extents(s)[0], width - dp(6) - self.padding_x_total())
        else:
            lines = raw.split("\n")
        rtl = has_rtl(raw)
        self.halign = self._align if self._align != "auto" else ("right" if rtl else "left")
        if width > 1:
            self.text_size = (width, self.height if not self.auto_height else None)
        else:
            self.text_size = (None, None)
        self.text = "\n".join(to_display(line) for line in lines)

    def padding_x_total(self):
        p = self.padding
        try:
            return float(p[0]) + float(p[2 if len(p) > 2 else 0])
        except Exception:
            return 0.0


class FaInput(FloatLayout):
    """ورودی تک‌خطی که متن منطقی را نگه می‌دارد و فارسی را درست (چسبیده و راست‌به‌چپ) نمایش می‌دهد."""

    text = StringProperty("")
    hint_text = StringProperty("")
    focus = BooleanProperty(False)
    __events__ = ("on_text_validate",)

    def __init__(self, hint_text="", font_size="14sp", **kwargs):
        initial = kwargs.pop("text", "")
        super().__init__(**kwargs)
        self.ti = TextInput(
            multiline=False, font_size=font_size, font_name=FONT_NAME, write_tab=False,
            background_normal="", background_active="", background_color=(0.12, 0.14, 0.19, 1),
            foreground_color=(0, 0, 0, 0), cursor_color=(0, 0, 0, 0), hint_text="",
            padding=[dp(10), dp(10), dp(10), dp(10)],
            size_hint=(1, 1), pos_hint={"x": 0, "y": 0},
        )
        self.lbl = FaLabel(raw="", font_size=font_size, wrap=False, color=(1, 1, 1, 1),
                           valign="middle", padding=(dp(10), 0), shorten=True, max_lines=1,
                           size_hint=(1, 1), pos_hint={"x": 0, "y": 0})
        self.add_widget(self.ti)
        self.add_widget(self.lbl)
        self._caret_on = False
        self._blink_ev = None
        with self.lbl.canvas.after:
            self._caret_color = Color(1, 1, 1, 0)
            self._caret = Rectangle(pos=(0, 0), size=(dp(1.6), dp(16)))

        self.ti.bind(text=self._from_ti, focus=self._on_ti_focus, cursor=self._lock_cursor,
                     on_text_validate=lambda *_: self.dispatch("on_text_validate"))
        self.bind(text=self._to_ti, hint_text=self._refresh, focus=self._focus_to_ti,
                  pos=self._reposition, size=self._reposition)
        self.hint_text = hint_text
        self.text = initial
        self._refresh()

    def on_text_validate(self):
        pass

    def _from_ti(self, _w, value):
        if self.text != value:
            self.text = value
        self._refresh()

    def _to_ti(self, _w, value):
        if self.ti.text != value:
            self.ti.text = value
        self._refresh()

    def _focus_to_ti(self, _w, value):
        if self.ti.focus != value:
            self.ti.focus = value

    def _on_ti_focus(self, _w, value):
        self.focus = value
        if value:
            if self._blink_ev is None:
                self._blink_ev = Clock.schedule_interval(self._blink, 0.5)
            self._caret_on = True
        else:
            if self._blink_ev is not None:
                self._blink_ev.cancel()
                self._blink_ev = None
            self._caret_on = False
        self._reposition()

    def _blink(self, dt):
        self._caret_on = not self._caret_on
        self._reposition()

    def _lock_cursor(self, *args):
        ti = self.ti
        try:
            if ti.cursor_index() != len(ti.text):
                Clock.schedule_once(lambda dt: setattr(ti, "cursor", ti.get_cursor_from_index(len(ti.text))), 0)
        except Exception:
            pass

    def _refresh(self, *args):
        if self.text:
            self.lbl.color = (1, 1, 1, 1)
            self.lbl.raw = self.text
        else:
            self.lbl.color = (0.58, 0.64, 0.74, 1)
            self.lbl.raw = self.hint_text
        rtl = has_rtl(self.lbl.raw)
        self.lbl.shorten_from = "right" if rtl else "left"
        Clock.schedule_once(self._reposition, 0)

    def _reposition(self, *args):
        lbl = self.lbl
        if not self.focus or not self._caret_on:
            self._caret_color.a = 0
            return
        text = self.text
        pad = dp(10)
        core = CoreLabel(font_name=lbl.font_name, font_size=lbl.font_size)
        w = core.get_extents(reshape_persian(text))[0] if text else 0
        if has_rtl(text):
            x = max(lbl.x + pad, lbl.right - pad - w - dp(2))
        else:
            x = min(lbl.right - pad, lbl.x + pad + w + dp(1))
        h = lbl.font_size * 1.3
        self._caret.pos = (x, lbl.center_y - h / 2)
        self._caret.size = (dp(1.6), h)
        self._caret_color.rgba = (0.55, 0.85, 1.0, 1)
