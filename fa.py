"""پشتیبانی ایمن فارسی برای Kivy بدون ریسک کرش در زمان اجرا."""
import os
import re

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_FONT_CANDIDATES = [
    os.path.join(_BASE_DIR, "fonts", "Vazirmatn.ttf"),
    os.path.join(_BASE_DIR, "Vazirmatn.ttf"),
    "/system/fonts/NotoNaskhArabic-Regular.ttf",
    "/system/fonts/DroidSansFallback.ttf",
]

FONT_PATH = next((p for p in _FONT_CANDIDATES if os.path.isfile(p)), "")
FONT_NAME = "Roboto"

try:
    from kivy.core.text import LabelBase

    if FONT_PATH:
        LabelBase.register(
            name="FaFont",
            fn_regular=FONT_PATH,
            fn_bold=FONT_PATH,
        )
        FONT_NAME = "FaFont"
except Exception:
    FONT_NAME = "Roboto"

try:
    from bidi_fa import to_display as _to_display
except Exception:
    _to_display = None

_FA_RE = re.compile(r"[\u0600-\u06FF]")


def fa(text):
    if text is None:
        return ""
    s = str(text)
    if not s or not _FA_RE.search(s):
        return s
    if _to_display is not None:
        try:
            return _to_display(s)
        except Exception:
            return s
    return s
