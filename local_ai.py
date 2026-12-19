"""هوش مصنوعی آفلاین: درک زبان طبیعی فارسی/انگلیسی بدون اینترنت و بدون کلید API.

جمله → (واژه‌یاب) → عبارت‌ها → اسلات‌ها → برنامهٔ JSON (همان قالب هوش مصنوعی آنلاین) → رویدادها.
پشتیبانی: جهت‌ها، مسافت (سانتی/متر)، زمان، زاویه، تکرار، زنجیرهٔ دستورها (بعد/سپس/و)،
چراغ/چشمک/بوق، سرعت، شکل‌ها (مربع، مثلث، N‌ضلعی، دایره، هشت، زیگزاگ)، بازگشت به مبدأ.
"""
import math
import re

from automation import PlanResult, compile_plan, make_ctx

_FIX = str.maketrans({
    "ي": "ی", "ك": "ک", "ة": "ه", "أ": "ا", "إ": "ا", "ؤ": "و", "ۀ": "ه",
    "\u200c": " ", "\u200f": " ", "\u200e": " ", "ـ": "",
})
_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def tokenize(text):
    t = str(text or "").lower().translate(_FIX).translate(_DIG)
    t = t.replace("٫", ".").replace("°", " درجه ").replace("%", " درصد ")
    t = re.sub(r"[\u064B-\u065F\u0670]", "", t)
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " | ", t)
    t = re.sub(r"[,،;؛\n\r!؟?]+", " | ", t)
    t = re.sub(r"[^\w\s.|]", " ", t)
    return t.split()


def _n(words):
    return {w.translate(_FIX) for w in words.split()}


NUMW = {}
for _i, _w in enumerate("صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده".split()):
    NUMW[_w] = _i
NUMW.update({"یه": 1, "شیش": 6, "پونزده": 15, "شونزده": 16, "بیست": 20, "سی": 30, "چهل": 40, "پنجاه": 50,
             "شصت": 60, "هفتاد": 70, "هشتاد": 80, "نود": 90, "صد": 100, "یکصد": 100, "دویست": 200,
             "سیصد": 300, "چهارصد": 400, "پانصد": 500, "ششصد": 600, "هفتصد": 700, "هشتصد": 800, "نهصد": 900})
for _i, _w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                        "fifteen sixteen seventeen eighteen nineteen".split()):
    NUMW[_w] = _i
NUMW.update({"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
             "eighty": 80, "ninety": 90, "hundred": 100})
QUICK = {"twice": 2, "once": 1, "thrice": 3, "دوبار": 2, "یکبار": 1, "سهبار": 3}
HALF = {"نیم", "نصف", "half"}
QUARTER = {"ربع", "quarter"}

UNITS = {}
for _w in "ثانیه ثانيه sec secs second seconds s ث".split():
    UNITS[_w.translate(_FIX)] = ("time", 1.0)
for _w in "دقیقه min mins minute minutes".split():
    UNITS[_w] = ("time", 60.0)
for _w in "سانتی سانتیمتر سانت cm centimeter centimeters".split():
    UNITS[_w] = ("len", 1.0)
for _w in "متر m meter meters metre".split():
    UNITS[_w] = ("len", 100.0)
for _w in "درجه deg degree degrees درج".split():
    UNITS[_w] = ("ang", 1.0)
for _w in "بار مرتبه دفعه times time x".split():
    UNITS[_w] = ("cnt", 1.0)
for _w in "درصد percent pct".split():
    UNITS[_w] = ("pct", 1.0)
for _w in "دور round rounds lap laps".split():
    UNITS[_w] = ("ang", 360.0)

SPEED_ADJ = {}
for _w in "تند تندتر سریع سریعتر turbo fast quick quickly".split():
    SPEED_ADJ[_w] = 230
for _w in "آهسته آرام آروم کند slow slowly".split():
    SPEED_ADJ[_w] = 85
for _w in "متوسط medium normal".split():
    SPEED_ADJ[_w] = 150
for _w in "حداکثر max maximum full".split():
    SPEED_ADJ[_w] = 255
SPEED_ADJ["نصف"] = 128

WORDS = {
    ("dir", "f"): _n("جلو جلوتر مستقیم forward forwards ahead straight"),
    ("dir", "b"): _n("عقب عقبتر back backward backwards reverse پشت برگرد"),
    ("dir", "l"): _n("چپ left"),
    ("dir", "r"): _n("راست right"),
    ("turnv", None): _n("بپیچ بپیچید turn pivot بگرد"),
    ("spinv", None): _n("بچرخ بچرخون بچرخان چرخش چرخ دور spin rotate"),
    ("mv", None): _n("برو بر برید بیا حرکت go move drive"),
    ("horn", None): _n("بوق horn beep honk"),
    ("light", None): _n("چراغ چراغو چراغا چراغها نور لامپ light lights lamp led"),
    ("on", None): _n("روشن on فعال"),
    ("off", None): _n("خاموش off غیرفعال"),
    ("blink", None): _n("چشمک blink flash فلش"),
    ("wait", None): _n("صبر منتظر مکث wait pause استراحت"),
    ("stop", None): _n("ایست توقف stop halt بایست وایسا وایستا بس نگهدار ترمز brake استپ متوقف"),
    ("sep", None): _n("بعد سپس بعدش آنگاه بعدا then next after afterwards"),
    ("rep", None): _n("تکرار repeat دوباره again"),
    ("speedw", None): _n("سرعت speed"),
    ("shape", "square"): _n("مربع square"),
    ("shape", "triangle"): _n("مثلث triangle"),
    ("shape", "rect"): _n("مستطیل rectangle"),
    ("shape", "circle"): _n("دایره circle"),
    ("shape", "eight"): _n("هشت eight8"),
    ("shape", "zigzag"): _n("زیگزاگ zigzag"),
}
LOOKUP = {}
for _key, _set in WORDS.items():
    for _w in _set:
        LOOKUP.setdefault(_w, _key)
FILLER = _n("را رو کن کنید کنین لطفا ربات تانک به از با تا برای که این اون آن در ای می شو بشو بشه بزن "
            "گرد کامل خودت خود و the a an to of for by it me now please robot tank and that at in with "
            "یه تر هم باز اول شروع خانه home start مبدا نقطه بکش")
HOME_WORDS = _n("خانه شروع اول home start origin مبدا")
HOME_VERBS = _n("برگرد بازگشت return go بیا")


def _lookup(tok):
    if tok in LOOKUP:
        return LOOKUP[tok]
    for suf in ("ها", "رو", "را", "ی", "ه", "و"):
        if tok.endswith(suf) and tok[:-len(suf)] in LOOKUP:
            return LOOKUP[tok[:-len(suf)]]
    return None


def _isnum(t):
    return bool(re.fullmatch(r"\d+(?:\.\d+)?", t))


def _read_number(tok, i):
    n = len(tok)
    if i >= n:
        return None
    t = tok[i]
    if _isnum(t):
        val, j = float(t), i + 1
    elif t in NUMW:
        val, j = float(NUMW[t]), i + 1
        if 20 <= val < 100 and j < n and tok[j] in NUMW and 0 < NUMW[tok[j]] < 10:  # twenty five
            val += NUMW[tok[j]]
            j += 1
    elif t in HALF and not (i + 1 < n and tok[i + 1] == "سرعت"):
        return 0.5, i + 1
    else:
        return None
    while j + 1 < n and tok[j] == "و":
        nxt = tok[j + 1]
        if nxt in HALF:
            val, j = val + 0.5, j + 2
            break
        if nxt in QUARTER:
            val, j = val + 0.25, j + 2
            break
        low = NUMW.get(nxt)
        if low is None or low == 0:
            break
        if (val >= 100 and val % 100 == 0 and low < 100) or (val >= 20 and val % 10 == 0 and low < 10):
            val, j = val + low, j + 2
        else:
            break
    return val, j


def _read_unit(tok, j):
    if j < len(tok) and tok[j] in UNITS:
        kind, mult = UNITS[tok[j]]
        j += 1
        if tok[j - 1] == "سانتی" and j < len(tok) and tok[j] == "متر":
            j += 1
        return kind, mult, j
    return "none", 1.0, j


def lex(tokens):
    els, unknown = [], []
    i, n = 0, len(tokens)
    while i < n:
        t = tokens[i]
        if t == "|":
            els.append(("SEP", "soft"))
            i += 1
            continue
        if t in QUICK:
            els.append(("Q", "cnt", float(QUICK[t])))
            i += 1
            continue
        if t.endswith("ضلعی") and len(t) > 4 and (t[:-4] in NUMW or _isnum(t[:-4])):
            pre = t[:-4]
            els.append(("SHAPE", "polygon", int(NUMW.get(pre, 0) or float(pre))))
            i += 1
            continue
        num = _read_number(tokens, i)
        if num:
            val, j = num
            kind, mult, j = _read_unit(tokens, j)
            if j < n and tokens[j] == "ضلعی":
                els.append(("SHAPE", "polygon", int(val)))
                i = j + 1
                continue
            els.append(("Q", kind, val * mult))
            i = j
            continue
        if t in SPEED_ADJ and not (t == "نصف" and not (i + 1 < n and tokens[i + 1] == "سرعت")):
            els.append(("SPD", SPEED_ADJ[t]))
        else:
            key = _lookup(t)
            if key:
                if key[0] == "sep":
                    els.append(("SEP", "hard"))
                elif key[0] == "shape":
                    els.append(("SHAPE", key[1], 0))
                else:
                    els.append(("H", key[0], key[1]))
            elif t == "و":
                els.append(("SEP", "soft"))
            elif t.endswith("ضلعی"):
                pass
            elif t not in FILLER:
                unknown.append(t)
        i += 1
    return els, unknown


def _slot(fam):
    return {"fam": fam, "dirs": [], "q": [], "spd": None, "turnv": False, "spin": False, "on": None,
            "blink": False, "shape": None, "poly": 0, "lead_cnt": False, "any_head": False}


def build_slots(els):
    """عناصر یک عبارت را به اسلات‌های عملیاتی تبدیل می‌کند."""
    els = [e for e in els if e[0] != "SEP"]
    if not els:
        return []
    pre = els[0][0] == "Q"
    slots, cur, pend, pend_spd = [], None, [], None

    def new(fam):
        nonlocal cur, pend, pend_spd
        cur = _slot(fam)
        slots.append(cur)
        cur["q"].extend(pend)
        if pend and pre and not len(slots) > 1 and pend[0][0] == "cnt":
            cur["lead_cnt"] = True
        pend = []
        if pend_spd is not None:
            cur["spd"] = pend_spd
            pend_spd = None
        return cur

    for e in els:
        tag = e[0]
        if tag == "Q":
            q = (e[1], e[2])
            if pre or cur is None:
                pend.append(q)
            else:
                cur["q"].append(q)
        elif tag == "SPD":
            if cur is not None and cur["fam"] in ("move", "turn", "shape"):
                cur["spd"] = e[1]
            else:
                pend_spd = e[1]
        elif tag == "SHAPE":
            s = new("shape")
            s["shape"], s["poly"] = e[1], e[2]
        else:
            cat, val = e[1], e[2]
            if cat == "dir":
                if cur is not None and cur["fam"] in ("move", "turn") and not (pre and pend):
                    clash = any(d in "fb" for d in cur["dirs"]) and val in "fb" or \
                            any(d in "lr" for d in cur["dirs"]) and val in "lr"
                    if cur["fam"] == "turn" or not clash:
                        cur["dirs"].append(val)
                        continue
                new("move")["dirs"].append(val)
            elif cat == "mv":
                if cur is None or cur["fam"] not in ("move", "turn") or (pre and pend):
                    new("move")
                cur["any_head"] = True
            elif cat in ("turnv", "spinv"):
                mergeable = cur is not None and cur["fam"] == "move" and \
                    all(d in "lr" for d in cur["dirs"]) and not (pre and pend)
                if mergeable:
                    cur["fam"] = "turn"
                elif cur is None or cur["fam"] != "turn" or (pre and pend):
                    new("turn")
                cur["turnv" if cat == "turnv" else "spin"] = True
            elif cat in ("light", "on", "off", "blink"):
                if cur is None or cur["fam"] != "light":
                    new("light")
                if cat == "on":
                    cur["on"] = True
                elif cat == "off":
                    cur["on"] = False
                elif cat == "blink":
                    cur["blink"] = True
            elif cat == "speedw":
                if cur is None or cur["fam"] != "speed":
                    new("speed")
            elif cat == "rep":
                new("rep")
            else:  # horn / wait / stop
                if cur is None or cur["fam"] != cat or (pre and pend):
                    new(cat)
    if pend and cur is not None:
        cur["q"].extend(pend)
    if pend_spd is not None:
        if cur is None:
            new("speed")["spd"] = pend_spd
        elif cur["fam"] not in ("move", "turn", "shape"):
            new("speed")["spd"] = pend_spd
    non_empty = [s for s in slots if s["fam"] != "move" or s["dirs"] or s["q"]]
    if len(slots) > 1 and len(non_empty) < len(slots):
        slots = non_empty
    for s in slots:
        if s["fam"] == "move" and not s["dirs"]:
            s["dirs"] = ["f"]
        if s["fam"] == "turn" and s["spd"] is None:
            pass
    return slots


def _q(slot, kind):
    for k, v in slot["q"]:
        if k == kind:
            return v
    return None


def _wrap_times(steps, times):
    times = int(max(1, min(50, round(times))))
    return steps if times <= 1 else [{"do": "repeat", "times": times, "steps": steps}]


def slot_steps(s, warns):
    fam = s["fam"]
    sec, cm, deg, cnt = _q(s, "time"), _q(s, "len"), _q(s, "ang"), _q(s, "cnt")
    pct, bare = _q(s, "pct"), _q(s, "none")
    out = []
    if s["spd"] is not None and fam in ("move", "turn", "shape"):
        out.append({"do": "speed", "value": s["spd"]})

    if fam == "move":
        dirs = s["dirs"]
        fb = next((d for d in dirs if d in "fb"), "")
        lr = next((d for d in dirs if d in "lr"), "")
        code = fb + lr
        if code in ("l", "r") and (deg or (bare and not sec and not cm and s["turnv"])):
            out.append({"do": "turn", "dir": "left" if code == "l" else "right", "deg": deg or bare})
        elif code in ("l", "r") and sec is None and cm is None and bare is None and s["turnv"]:
            out.append({"do": "turn", "dir": "left" if code == "l" else "right", "deg": 90})
        elif code in ("fl", "fr") and deg:
            out.append({"do": "arc", "dir": "left" if code == "fl" else "right", "deg": deg})
        else:
            name = {"f": "forward", "b": "back", "l": "left", "r": "right", "fl": "forward_left",
                    "fr": "forward_right", "bl": "back_left", "br": "back_right"}[code]
            step = {"do": "drive", "dir": name}
            if cm:
                step["cm"] = cm
            elif sec:
                step["sec"] = sec
            elif bare is not None:
                step["sec" if bare <= 10 else "cm"] = bare
            else:
                step["sec"] = 1.0 if code in ("l", "r") else 1.5
            out.append(step)
        return out[:1] + _wrap_times(out[1:], cnt or 1) if out and out[0]["do"] == "speed" else _wrap_times(out, cnt or 1)

    if fam == "turn":
        lr = next((d for d in s["dirs"] if d in "lr"), "")
        total = deg if deg else None
        if total is None and bare is not None:
            total = bare
        if total is None:
            total = 360.0 if (s["spin"] and not lr) else 90.0
        if lr:
            out.append({"do": "turn", "dir": "left" if lr == "l" else "right", "deg": min(total, 3600.0)})
        else:
            full, rem = int(total // 360), total % 360
            for _ in range(min(full, 10)):
                out.append({"do": "spin", "deg": 360})
            if rem >= 20 or not out:
                out.append({"do": "spin", "deg": rem if rem >= 20 else 360, "dir": "left"} if rem != 0 or not out
                           else {"do": "spin"})
        return out[:1] + _wrap_times(out[1:], cnt or 1) if out and out[0]["do"] == "speed" else _wrap_times(out, cnt or 1)

    if fam == "horn":
        times = int(max(1, min(10, cnt or bare or 1)))
        for k in range(times):
            out.append({"do": "horn"})
            if k < times - 1:
                out.append({"do": "wait", "sec": 0.4})
        return out

    if fam == "light":
        if s["blink"]:
            times = int(max(1, min(50, cnt or bare or 3)))
            period = max(0.1, min(5.0, sec or 0.5))
            return [{"do": "repeat", "times": times, "steps": [
                {"do": "light", "value": True}, {"do": "wait", "sec": period},
                {"do": "light", "value": False}, {"do": "wait", "sec": period}]}]
        return [{"do": "light", "value": s["on"] is not False}]

    if fam == "wait":
        return [{"do": "wait", "sec": max(0.1, min(10.0, sec or bare or 1.0))}]

    if fam == "stop":
        if sec or bare:
            return [{"do": "wait", "sec": max(0.1, min(10.0, sec or bare))}]
        return [{"do": "stop"}]

    if fam == "speed":
        if pct is not None:
            return [{"do": "speed", "percent": pct}]
        if bare is not None:
            return [{"do": "speed", "value": bare}]
        if s["spd"] is not None:
            return [{"do": "speed", "value": s["spd"]}]
        warns.append("speed value missing")
        return []

    if fam == "shape":
        side = cm if cm else (bare if bare else 50.0)
        side = max(5.0, min(500.0, side if (cm or (bare and bare > 10)) else 50.0))
        turn_dir = "right" if "r" in s["dirs"] else "left"
        kind = s["shape"]
        leg = [{"do": "drive", "dir": "forward", "cm": side}]
        if kind == "square":
            steps = [{"do": "repeat", "times": 4, "steps": leg + [{"do": "turn", "dir": turn_dir, "deg": 90}]}]
        elif kind == "triangle":
            steps = [{"do": "repeat", "times": 3, "steps": leg + [{"do": "turn", "dir": turn_dir, "deg": 120}]}]
        elif kind == "polygon":
            n = max(3, min(12, s["poly"] or 5))
            steps = [{"do": "repeat", "times": n, "steps": leg + [{"do": "turn", "dir": turn_dir, "deg": 360.0 / n}]}]
        elif kind == "rect":
            steps = [{"do": "repeat", "times": 2, "steps": leg + [
                {"do": "turn", "dir": turn_dir, "deg": 90},
                {"do": "drive", "dir": "forward", "cm": side / 2.0},
                {"do": "turn", "dir": turn_dir, "deg": 90}]}]
        elif kind == "circle":
            steps = [{"do": "arc", "dir": turn_dir, "deg": 360}]
        elif kind == "eight":
            steps = [{"do": "arc", "dir": "left", "deg": 360}, {"do": "arc", "dir": "right", "deg": 360}]
        else:  # zigzag
            steps = [{"do": "repeat", "times": int(max(1, min(20, cnt or 3))), "steps": [
                {"do": "drive", "dir": "forward_left", "sec": 0.8},
                {"do": "drive", "dir": "forward_right", "sec": 0.8}]}]
        return out + steps
    return out


def _all_motion(slots):
    return all(s["fam"] in ("move", "turn", "wait") for s in slots)


def parse_command_text(text):
    """خروجی: (steps, warnings, action) — action مثلاً 'home'."""
    tokens = tokenize(text)
    warns = []
    if any(t in HOME_VERBS for t in tokens) and any(t in HOME_WORDS for t in tokens) \
            and not any(_isnum(t) or t in NUMW for t in tokens):
        return [], warns, "home"

    els, unknown = lex(tokens)
    # تقسیم به عبارت‌ها و زنجیره‌ها
    chains, cur_chain, cur_phrase = [], [], []
    for e in els + [("SEP", "end")]:
        if e[0] != "SEP":
            cur_phrase.append(e)
            continue
        if cur_phrase:
            cur_chain.append(cur_phrase)
            cur_phrase = []
        if e[1] in ("hard", "end") and cur_chain:
            chains.append(cur_chain)
            cur_chain = []

    steps = []
    for chain in chains:
        chain_slots, chain_steps_parts = [], []
        for phrase in chain:
            for s in build_slots(phrase):
                chain_slots.append(s)
        if not chain_slots:
            continue
        # شمارش ابتدای زنجیره (مثل «۳ بار جلو و عقب برو») برای کل زنجیره
        chain_times = 1
        first = chain_slots[0]
        if first["lead_cnt"] and len(chain_slots) >= 2 and _all_motion(chain_slots):
            cnt = _q(first, "cnt")
            first["q"] = [(k, v) for k, v in first["q"] if k != "cnt"]
            chain_times = int(max(1, min(50, round(cnt or 1))))
        part = []
        for s in chain_slots:
            if s["fam"] == "rep":
                cnt = _q(s, "cnt") or _q(s, "none")
                times = int(max(2, min(50, round(cnt)))) if cnt else 2
                prior = steps + part
                if prior:
                    steps = [{"do": "repeat", "times": times, "steps": prior}]
                    part = []
                else:
                    warns.append("nothing to repeat")
                continue
            part.extend(slot_steps(s, warns))
        steps.extend(_wrap_times(part, chain_times))

    if unknown and steps:
        warns.append("نامفهوم نادیده گرفته شد: " + " ".join(unknown[:5]))
    return steps, warns, ""


def make_local_plan(text, ctx=None):
    """تبدیل دستور ساده/مرکب به برنامه بدون اینترنت."""
    if not tokenize(text):
        return PlanResult([], [], "empty offline prompt")
    steps, warns, action = parse_command_text(text)
    if action == "home":
        return PlanResult([], warns, "بازگشت به نقطهٔ شروع", action="home")
    if not steps:
        return PlanResult([], warns + ["offline parser: unrecognized command"],
                          "مثال: «۲ ثانیه برو جلو بعد ۹۰ درجه به چپ بپیچ» یا «یک مربع ۵۰ سانتی بزن»")
    events, cw = compile_plan({"steps": steps}, ctx or make_ctx())
    warns = warns + cw
    warns.append("offline local plan")
    return PlanResult(events, warns, "generated locally (offline)")
