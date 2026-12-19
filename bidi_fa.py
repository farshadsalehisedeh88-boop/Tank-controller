"""شکل‌دهی حروف فارسی (چسباندن) و مرتب‌سازی راست‌به‌چپ برای Kivy.

بدون وابستگی به Kivy؛ فقط پایتون خالص (روی اندروید هم بدون کتابخانهٔ اضافه کار می‌کند).
"""
import unicodedata

# فرم‌ها: (منفرد، ابتدا، وسط، انتها)
_FA_FORMS = {
    "ا": ("\uFE8D", "\uFE8D", "\uFE8E", "\uFE8E"),
    "آ": ("\uFE81", "\uFE81", "\uFE82", "\uFE82"),
    "أ": ("\uFE83", "\uFE83", "\uFE84", "\uFE84"),
    "إ": ("\uFE87", "\uFE87", "\uFE88", "\uFE88"),
    "ب": ("\uFE8F", "\uFE91", "\uFE92", "\uFE90"),
    "پ": ("\uFB56", "\uFB58", "\uFB59", "\uFB57"),
    "ت": ("\uFE95", "\uFE97", "\uFE98", "\uFE96"),
    "ث": ("\uFE99", "\uFE9B", "\uFE9C", "\uFE9A"),
    "ج": ("\uFE9D", "\uFE9F", "\uFEA0", "\uFE9E"),
    "چ": ("\uFB7A", "\uFB7C", "\uFB7D", "\uFB7B"),
    "ح": ("\uFEA1", "\uFEA3", "\uFEA4", "\uFEA2"),
    "خ": ("\uFEA5", "\uFEA7", "\uFEA8", "\uFEA6"),
    "د": ("\uFEA9", "\uFEA9", "\uFEAA", "\uFEAA"),
    "ذ": ("\uFEAB", "\uFEAB", "\uFEAC", "\uFEAC"),
    "ر": ("\uFEAD", "\uFEAD", "\uFEAE", "\uFEAE"),
    "ز": ("\uFEAF", "\uFEAF", "\uFEB0", "\uFEB0"),
    "ژ": ("\uFB8A", "\uFB8A", "\uFB8B", "\uFB8B"),
    "س": ("\uFEB1", "\uFEB3", "\uFEB4", "\uFEB2"),
    "ش": ("\uFEB5", "\uFEB7", "\uFEB8", "\uFEB6"),
    "ص": ("\uFEB9", "\uFEBB", "\uFEBC", "\uFEBA"),
    "ض": ("\uFEBD", "\uFEBF", "\uFEC0", "\uFEBE"),
    "ط": ("\uFEC1", "\uFEC3", "\uFEC4", "\uFEC2"),
    "ظ": ("\uFEC5", "\uFEC7", "\uFEC8", "\uFEC6"),
    "ع": ("\uFEC9", "\uFECB", "\uFECC", "\uFECA"),
    "غ": ("\uFECD", "\uFECF", "\uFED0", "\uFECE"),
    "ف": ("\uFED1", "\uFED3", "\uFED4", "\uFED2"),
    "ق": ("\uFED5", "\uFED7", "\uFED8", "\uFED6"),
    "ک": ("\uFB8E", "\uFB90", "\uFB91", "\uFB8F"),
    "گ": ("\uFB92", "\uFB94", "\uFB95", "\uFB93"),
    "ل": ("\uFEDD", "\uFEDF", "\uFEE0", "\uFEDE"),
    "م": ("\uFEE1", "\uFEE3", "\uFEE4", "\uFEE2"),
    "ن": ("\uFEE5", "\uFEE7", "\uFEE8", "\uFEE6"),
    "و": ("\uFEED", "\uFEED", "\uFEEE", "\uFEEE"),
    "ؤ": ("\uFE85", "\uFE85", "\uFE86", "\uFE86"),
    "ه": ("\uFEE9", "\uFEEB", "\uFEEC", "\uFEEA"),
    "ی": ("\uFBFC", "\uFBFE", "\uFBFF", "\uFBFD"),
    "ي": ("\uFEF1", "\uFEF3", "\uFEF4", "\uFEF2"),
    "ئ": ("\uFE89", "\uFE8B", "\uFE8C", "\uFE8A"),
}

_NON_JOIN_AFTER = set("اآأإدذرزژوؤ")
_HARAKAT = set(range(0x064B, 0x0660)) | {0x0670}
_ZWNJ = "\u200c"
_LAM_ALEF = {
    "ا": ("\uFEFB", "\uFEFC"),
    "آ": ("\uFEF5", "\uFEF6"),
    "أ": ("\uFEF7", "\uFEF8"),
    "إ": ("\uFEF9", "\uFEFA"),
}
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")


def _connects_forward(ch):
    """آیا این حرف به حرف بعدی می‌چسبد؟"""
    return ch in _FA_FORMS and ch not in _NON_JOIN_AFTER


def reshape_persian(text):
    """حروف فارسی را بر اساس جایگاه در کلمه به شکل‌های ابتدا/وسط/انتها تبدیل می‌کند."""
    chars = [c for c in str(text) if ord(c) not in _HARAKAT and c != "ـ"]
    items = []  # ("C", char) یا ("L", الف) برای لام‌الف
    i, n = 0, len(chars)
    while i < n:
        c = chars[i]
        if c == "ل" and i + 1 < n and chars[i + 1] in _LAM_ALEF:
            items.append(("L", chars[i + 1]))
            i += 2
        else:
            items.append(("C", c))
            i += 1

    out = []
    for k, (kind, ch) in enumerate(items):
        prev_ok = False
        if k > 0:
            pk, pc = items[k - 1]
            prev_ok = pk == "C" and _connects_forward(pc)
        if kind == "L":
            iso, fin = _LAM_ALEF[ch]
            out.append(fin if prev_ok else iso)
            continue
        if ch == _ZWNJ:
            continue  # نیم‌فاصله: فقط اتصال را قطع می‌کند
        if ch not in _FA_FORMS:
            out.append(ch)
            continue
        next_ok = False
        if k + 1 < len(items) and _connects_forward(ch):
            nk, nc = items[k + 1]
            next_ok = nk == "L" or nc in _FA_FORMS
        iso, ini, mid, fin = _FA_FORMS[ch]
        if prev_ok and next_ok:
            out.append(mid)
        elif prev_ok:
            out.append(fin)
        elif next_ok:
            out.append(ini)
        else:
            out.append(iso)
    return "".join(out)


def _is_rtl_char(ch):
    """حرف قوی راست‌به‌چپ (عربی/فارسی/عبری، شامل فرم‌های نمایشی)."""
    if not ch or ch.isspace():
        return False
    code = ord(ch)
    if not ((0x0590 <= code <= 0x08FF) or (0xFB1D <= code <= 0xFDFF) or (0xFE70 <= code <= 0xFEFF)):
        return False
    return unicodedata.category(ch)[0] in ("L", "M")


def has_rtl(text):
    return any(_is_rtl_char(c) for c in str(text))


def _char_type(ch):
    if _is_rtl_char(ch):
        return "R"
    if ch.isalnum():
        return "L"
    return "N"


def _bidi_line(line):
    types = [_char_type(c) for c in line]
    if "R" not in types:
        return line
    base = "R"
    n = len(types)
    i = 0
    while i < n:  # حل بی‌طرف‌ها (فاصله، علائم)
        if types[i] != "N":
            i += 1
            continue
        j = i
        while j < n and types[j] == "N":
            j += 1
        left = types[i - 1] if i > 0 else base
        right = types[j] if j < n else base
        d = left if left == right else base
        for k in range(i, j):
            types[k] = d
        i = j
    runs = []
    for ch, t in zip(line, types):
        if runs and runs[-1][0] == t:
            runs[-1][1].append(ch)
        else:
            runs.append((t, [ch]))
    runs.reverse()
    out = []
    for t, chars in runs:
        s = "".join(chars)
        out.append(s[::-1].translate(_MIRROR) if t == "R" else s)
    return "".join(out)


def to_display(text):
    """متن منطقی (فارسی/انگلیسی) را برای نمایش در Kivy آماده می‌کند (چسباندن + راست‌به‌چپ)."""
    shaped = reshape_persian(text)
    return "\n".join(_bidi_line(line) for line in shaped.split("\n"))


def wrap_logical(text, measure, max_width):
    """متن منطقی را قبل از وارونه‌سازی به خط‌های کوتاه‌تر از max_width می‌شکند.

    measure(str) -> عرض پیکسلی رشتهٔ شکل‌گرفته.
    """
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for word in para.split(" "):
            cand = word if not cur else cur + " " + word
            if cur and measure(reshape_persian(cand)) > max_width:
                lines.append(cur)
                cur = word
            else:
                cur = cand
        lines.append(cur)
    return lines
