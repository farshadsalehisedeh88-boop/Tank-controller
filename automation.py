"""منطق خالص (بدون Kivy) برای برنامه‌ها، ضبط، کتابخانه، ردیابی مسیر و کامپایل برنامهٔ هوش مصنوعی."""
import json
import math
import os
import re
import time
from collections import OrderedDict, namedtuple

DIRS = {
    "forward": "f", "back": "b", "left": "l", "right": "r",
    "forward_left": "fl", "forward_right": "fr", "back_left": "bl", "back_right": "br",
}
DIR_NAMES = {v: k for k, v in DIRS.items()}
DIR_FA = {
    "f": "جلو", "b": "عقب", "l": "چپ", "r": "راست",
    "fl": "جلو-چپ", "fr": "جلو-راست", "bl": "عقب-چپ", "br": "عقب-راست", "sf": "توقف",
}

MOTION = {
    "f": (1.0, 0.0), "b": (-1.0, 0.0), "l": (0.0, 1.0), "r": (0.0, -1.0),
    "fl": (0.7, 0.5), "fr": (0.7, -0.5), "bl": (-0.7, -0.5), "br": (-0.7, 0.5),
}
VALID_CMDS = {"h", "s3", "st"}

MIN_STEP_SEC = 0.1
MAX_STEP_SEC = 10.0
MAX_TOTAL_SEC = 120.0
MAX_REPEAT = 50
MAX_EVENTS = 600
MAX_DEPTH = 2
SPIN_SEC = 2.0
MAX_STORED_EVENTS = 5000
DEFAULT_CTX = {"cm_per_sec": 20.0, "deg_per_sec": 120.0, "speed": 150}


class AIError(Exception):
    """پیام کوتاه برای نمایش در برنامه."""


class PlanResult(namedtuple("PlanResult", "events warnings note action")):
    __slots__ = ()

    def __new__(cls, events, warnings, note="", action=""):
        return super().__new__(cls, events, warnings, note, action)


def _num(value, default, lo, hi):
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = default
    if v != v:
        v = default
    return max(lo, min(hi, v))


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes", "روشن")
    return bool(value)


def make_ctx(cm_per_sec=None, deg_per_sec=None, speed=None):
    ctx = dict(DEFAULT_CTX)
    if cm_per_sec:
        ctx["cm_per_sec"] = max(1.0, float(cm_per_sec))
    if deg_per_sec:
        ctx["deg_per_sec"] = max(10.0, float(deg_per_sec))
    if speed is not None:
        ctx["speed"] = max(1, min(255, int(speed)))
    return ctx


def _k(ctx):
    return max(0.05, min(1.0, ctx["speed"] / 255.0))


def _emit_drive(code, total, out):
    """یک حرکت طولانی را به تکه‌های حداکثر MAX_STEP_SEC می‌شکند."""
    total = max(MIN_STEP_SEC, total)
    while total > 1e-6:
        part = min(MAX_STEP_SEC, total)
        out.append(("drive", code, part))
        total -= part


def _flatten(steps, depth, out, warnings, ctx):
    for step in steps:
        if len(out) >= MAX_EVENTS:
            warnings.append("too many steps, plan was cut")
            return False
        if not isinstance(step, dict):
            warnings.append("bad step skipped")
            continue
        do = str(step.get("do", "")).strip().lower()
        if do == "drive":
            code = DIRS.get(str(step.get("dir", "")).strip().lower())
            if not code:
                warnings.append("drive step with unknown direction skipped")
                continue
            if step.get("cm") is not None:
                cm = _num(step.get("cm"), 0.0, 0.0, 5000.0)
                if cm <= 0:
                    continue
                _emit_drive(code, cm / (ctx["cm_per_sec"] * _k(ctx)), out)
            else:
                out.append(("drive", code, _num(step.get("sec"), 1.0, MIN_STEP_SEC, MAX_STEP_SEC)))
        elif do in ("turn", "spin", "arc"):
            deg = _num(step.get("deg"), 360.0 if do == "spin" else 90.0, 1.0, 3600.0)
            d = str(step.get("dir", "left")).strip().lower()
            right = d in ("right", "r", "cw")
            if do == "spin" and not step.get("dir") and abs(deg - 360.0) < 1.0:
                out.append(("cmd", "s3", SPIN_SEC))
                continue
            if do == "arc":
                code = "fr" if right else "fl"
                rate = abs(MOTION[code][1]) * ctx["deg_per_sec"] * _k(ctx)
            else:
                code = "r" if right else "l"
                rate = ctx["deg_per_sec"] * _k(ctx)
            _emit_drive(code, deg / rate, out)
        elif do == "wait":
            out.append(("wait", None, _num(step.get("sec"), 1.0, MIN_STEP_SEC, MAX_STEP_SEC)))
        elif do == "light":
            out.append(("light", 1 if _truthy(step.get("value", True)) else 0, 0.0))
        elif do == "horn":
            out.append(("cmd", "h", 0.0))
        elif do == "brake":
            out.append(("cmd", "st", 0.0))
        elif do == "speed":
            if step.get("percent") is not None:
                val = int(round(_num(step.get("percent"), 50, 0, 100) * 2.55))
            else:
                val = int(_num(step.get("value"), ctx["speed"], 0, 255))
            ctx["speed"] = max(1, val)
            out.append(("speed", val, 0.0))
        elif do == "stop":
            out.append(("drive", "sf", 0.0))
        elif do == "home":
            warnings.append("home step ignored in plans")
        elif do == "repeat":
            if depth >= MAX_DEPTH:
                warnings.append("nested repeat too deep, skipped")
                continue
            inner = step.get("steps")
            if not isinstance(inner, list):
                warnings.append("repeat without steps skipped")
                continue
            times = int(_num(step.get("times"), 1, 1, MAX_REPEAT))
            for _ in range(times):
                if not _flatten(inner, depth + 1, out, warnings, ctx):
                    return False
        else:
            warnings.append(f"unknown step '{do[:20]}' skipped")
    return True


def compile_plan(plan, ctx=None):
    """برنامهٔ JSON را به رویدادهای زمان‌بندی‌شده (t, kind, arg) تبدیل می‌کند."""
    warnings = []
    ctx = dict(ctx) if ctx else dict(DEFAULT_CTX)
    steps = plan.get("steps") if isinstance(plan, dict) else plan
    if not isinstance(steps, list):
        return [], ["plan has no steps"]

    flat = []
    _flatten(steps, 0, flat, warnings, ctx)
    if not flat:
        return [], warnings

    events = []
    t = 0.0
    for idx, (kind, arg, dur) in enumerate(flat):
        if t + dur > MAX_TOTAL_SEC:
            warnings.append(f"plan cut at {MAX_TOTAL_SEC:.0f}s")
            break
        if kind == "wait":
            t += dur
            continue
        events.append((round(t, 2), kind, arg))
        t += dur
        if kind == "drive" and arg != "sf":
            nxt = flat[idx + 1] if idx + 1 < len(flat) else None
            if not (nxt and nxt[0] == "drive" and nxt[1] != "sf"):
                events.append((round(t, 2), "drive", "sf"))
        elif kind == "cmd" and dur > 0:
            pass

    end = (round(t, 2), "drive", "sf")
    if not events or events[-1] != end:
        events.append(end)
    return events, warnings


def _repair_json(t):
    t = re.sub(r",\s*([}\]])", r"\1", t)  # کاماهای اضافه
    return t


def extract_json(text):
    t = str(text).strip()
    if t.startswith("```"):
        t = re.sub(r"^```[A-Za-z]*\s*", "", t)
        t = re.sub(r"```\s*$", "", t).strip()
    candidates = [t]
    i, j = t.find("{"), t.rfind("}")
    if i != -1 and j > i:
        candidates.append(t[i:j + 1])
    i, j = t.find("["), t.rfind("]")
    if i != -1 and j > i:
        candidates.append(t[i:j + 1])
    last = None
    for c in candidates:
        for variant in (c, _repair_json(c)):
            try:
                return json.loads(variant)
            except ValueError as exc:
                last = exc
    raise last if last else ValueError("no json")


def sanitize_events(raw):
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        try:
            t, kind, arg = item
            t = float(t)
        except (TypeError, ValueError):
            continue
        if t != t or t < 0:
            continue
        if kind == "drive" and isinstance(arg, str) and (arg == "sf" or arg in MOTION):
            pass
        elif kind == "cmd" and isinstance(arg, str) and arg in VALID_CMDS:
            pass
        elif kind == "light" and arg in (0, 1, True, False):
            arg = int(bool(arg))
        elif kind == "speed":
            try:
                arg = max(0, min(255, int(arg)))
            except (TypeError, ValueError):
                continue
        else:
            continue
        out.append((round(min(t, 3600.0), 2), kind, arg))
        if len(out) >= MAX_STORED_EVENTS:
            break
    out.sort(key=lambda e: e[0])
    return out


def duration(events):
    return events[-1][0] if events else 0.0


def describe_event(ev):
    t, kind, arg = ev
    if kind == "drive":
        text = DIR_FA.get(arg, arg)
        text = text if arg == "sf" else f"حرکت {text}"
    elif kind == "cmd":
        text = {"h": "بوق", "s3": "چرخش کامل", "st": "ترمز"}.get(arg, arg)
    elif kind == "light":
        text = "چراغ روشن" if arg else "چراغ خاموش"
    else:
        text = f"سرعت {arg}"
    return f"{t:5.1f}s  {text}"


def summarize(events, limit=7):
    if not events:
        return "(خالی)"
    lines = [describe_event(e) for e in events[:limit]]
    if len(events) > limit:
        lines.append(f"... +{len(events) - limit}")
    return f"{len(events)} رویداد، {duration(events):.1f} ثانیه\n" + "\n".join(lines)


class Recorder:
    def __init__(self, now=time.monotonic):
        self._now = now
        self.active = False
        self.events = []
        self._t0 = 0.0
        self._last_drive = "sf"
        self._last_speed = None

    def start(self, speed):
        self.active = True
        self.events = []
        self._t0 = self._now()
        self._last_drive = "sf"
        self._last_speed = None
        self.log("speed", int(speed))

    def elapsed(self):
        return self._now() - self._t0 if self.active else 0.0

    def log(self, kind, arg):
        if not self.active:
            return
        if kind == "drive":
            if arg == self._last_drive:
                return
            self._last_drive = arg
        elif kind == "speed":
            if arg == self._last_speed:
                return
            self._last_speed = arg
        if len(self.events) < MAX_STORED_EVENTS:
            self.events.append((round(self._now() - self._t0, 2), kind, arg))

    def stop(self):
        if not self.active:
            return []
        self.log("drive", "sf")
        self.active = False
        end = (round(self._now() - self._t0, 2), "drive", "sf")
        events = list(self.events)
        if not events or events[-1] != end:
            events.append(end)
        return events

    @staticmethod
    def is_meaningful(events):
        return any(
            kind in ("drive", "cmd", "light") and not (kind == "drive" and arg == "sf")
            for _, kind, arg in events
        )


class Library:
    def __init__(self, path):
        self.path = path
        self.data = OrderedDict()
        self.load()

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            for name, rec in raw.items():
                if isinstance(rec, dict):
                    events = sanitize_events(rec.get("events"))
                    if events:
                        self.data[str(name)] = {"kind": str(rec.get("kind", "rec")), "events": events}

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def names(self):
        return list(self.data.keys())

    def new_name(self, prefix):
        i = 1
        while f"{prefix} {i}" in self.data:
            i += 1
        return f"{prefix} {i}"

    def add(self, prefix, events, kind):
        name = self.new_name(prefix)
        self.data[name] = {"kind": kind, "events": [list(e) for e in events]}
        self.save()
        return name

    def get(self, name):
        rec = self.data.get(name)
        return sanitize_events(rec["events"]) if rec else []

    def duration(self, name):
        return duration(self.get(name))

    def delete(self, name):
        if name in self.data:
            del self.data[name]
            self.save()

    def rename(self, old, new):
        new = str(new).strip()[:40]
        if not new or old not in self.data or (new in self.data and new != old):
            return False
        self.data = OrderedDict((new if k == old else k, v) for k, v in self.data.items())
        self.save()
        return True

    def export_text(self, name):
        rec = self.data.get(name)
        if not rec:
            return ""
        return json.dumps({"name": name, "kind": rec.get("kind", "rec"), "events": rec["events"]})

    def import_text(self, text):
        try:
            obj = json.loads(text)
            events = sanitize_events(obj.get("events") if isinstance(obj, dict) else obj)
        except (ValueError, AttributeError):
            return None
        if not events:
            return None
        return self.add("IMP", events, "imp")


class ProgramRunner:
    def __init__(self, clock, on_event, on_done):
        self.clock = clock
        self.on_event = on_event
        self.on_done = on_done
        self.running = False
        self._handles = []

    def run(self, events):
        self.stop(silent=True)
        clean = sanitize_events(events)
        if not clean:
            return False
        self.running = True
        groups = OrderedDict()
        for t, kind, arg in clean:
            delay = max(0.0, float(t))
            groups.setdefault(delay, []).append((kind, arg))
        for delay, group in groups.items():
            self._handles.append(self.clock.schedule_once(lambda dt, g=group: self._fire(g), delay))
        end = max(groups) + 0.05
        self._handles.append(self.clock.schedule_once(lambda dt: self._finish(), end))
        return True

    def _fire(self, group):
        if not self.running:
            return
        for kind, arg in group:
            self.on_event(kind, arg)

    def _finish(self):
        if not self.running:
            return
        self.running = False
        self._handles = []
        self.on_done(True)

    def stop(self, silent=False):
        if not self.running:
            return
        for handle in self._handles:
            handle.cancel()
        self._handles = []
        self.running = False
        if not silent:
            self.on_done(False)


_INVERT_DIR = {
    "f": "b", "b": "f", "l": "r", "r": "l",
    "fl": "br", "fr": "bl", "bl": "fr", "br": "fl", "sf": "sf",
}


def _drive_segments(events):
    clean = sanitize_events(events)
    if not clean:
        return [], 0.0
    total = duration(clean)
    times = sorted({t for t, _, _ in clean})
    code = "sf"
    ti = 0
    segments = []
    for i, t in enumerate(times):
        end = times[i + 1] if i + 1 < len(times) else total
        while ti < len(clean) and clean[ti][0] <= t:
            if clean[ti][1] == "drive":
                code = clean[ti][2]
            ti += 1
        if end > t:
            segments.append((t, end, code))
    return segments, total


def reverse_events(events):
    """برنامهٔ برگشت: همان حرکت‌ها با ترتیب و جهت معکوس (سرعت هر بخش حفظ می‌شود)."""
    clean = sanitize_events(events)
    if not clean:
        return []
    segments, total = _drive_segments(clean)
    out = []
    cur = 0.0
    prev = "sf"
    for start, end, code in reversed(segments):
        inv = _INVERT_DIR.get(code, "sf")
        if inv != prev:
            out.append((round(cur, 2), "drive", inv))
            prev = inv
        cur += end - start
    speeds = [(t, a) for t, k, a in clean if k == "speed"]
    for i, (t, val) in enumerate(speeds):
        t_end = speeds[i + 1][0] if i + 1 < len(speeds) else total
        out.append((round(max(0.0, total - t_end), 2), "speed", val))
    out.sort(key=lambda e: (e[0], 0 if e[1] == "speed" else 1))
    end_ev = (round(cur, 2), "drive", "sf")
    if not out or out[-1] != end_ev:
        out.append(end_ev)
    return out


def simulate_path(events, cm_per_sec=20.0, deg_per_sec=120.0, base_speed=255):
    clean = sanitize_events(events)
    tr = PathTracker(cm_per_sec, deg_per_sec)
    tr.reset()
    if not clean:
        return tr
    code = "sf"
    cur_speed = max(1, min(255, int(base_speed)))
    prev_t = 0.0
    for t, kind, arg in clean:
        if t > prev_t:
            tr.step(code, cur_speed, t - prev_t)
            prev_t = t
        if kind == "drive":
            code = arg
        elif kind == "speed":
            cur_speed = max(1, min(255, int(arg)))
    total = duration(clean)
    if total > prev_t:
        tr.step(code, cur_speed, total - prev_t)
    return tr


def _rdp(points, eps):
    """سادمسازی مسیر (Ramer–Douglas–Peucker) تا برگشت پر از توقف‌های ریز نشود."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = points[a], points[b]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy)
        far, far_d = -1, 0.0
        for i in range(a + 1, b):
            px, py = points[i]
            if norm < 1e-9:
                d = math.hypot(px - x1, py - y1)
            else:
                d = abs(dy * (px - x1) - dx * (py - y1)) / norm
            if d > far_d:
                far, far_d = i, d
        if far_d > eps and far != -1:
            keep[far] = True
            stack.append((a, far))
            stack.append((far, b))
    return [p for p, k in zip(points, keep) if k]


def path_return_events(points, cm_per_sec=20.0, deg_per_sec=120.0, start_heading=90.0, speed=255,
                       eps_cm=4.0):
    """رویدادهای بازگشت به نقطهٔ شروع: points مسیر رفته (از مبدأ تا موقعیت فعلی) است."""
    pts = [(float(x), float(y)) for x, y in (points or [])]
    if len(pts) < 2:
        return []
    pts = _rdp(list(reversed(pts)), eps_cm)
    speed = max(60, min(255, int(speed)))
    v = max(1.0, cm_per_sec) * speed / 255.0
    w = max(10.0, deg_per_sec) * speed / 255.0
    heading = float(start_heading) % 360.0
    events = []
    t = 0.0
    moving = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist < 1.0:
            continue
        seg_heading = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 360.0
        turn = (seg_heading - heading + 180.0) % 360.0 - 180.0
        if abs(turn) > 6.0:
            if moving:
                events.append((round(t, 2), "drive", "sf"))
                t += 0.2
                moving = False
            events.append((round(t, 2), "drive", "l" if turn > 0 else "r"))
            t += abs(turn) / w
            heading = seg_heading
        events.append((round(t, 2), "drive", "f"))
        moving = True
        t += dist / v
    events.append((round(t, 2), "drive", "sf"))
    return events


class PathTracker:
    MIN_POINT_CM = 0.5
    MAX_POINTS = 4000

    def __init__(self, cm_per_sec=20.0, deg_per_sec=120.0):
        self.cm_per_sec = cm_per_sec
        self.deg_per_sec = deg_per_sec
        self.reset()

    def reset(self):
        self.x = 0.0
        self.y = 0.0
        self.heading = 90.0
        self.distance = 0.0
        self.points = [(0.0, 0.0)]

    def step(self, code, speed, dt):
        v_f, w_f = MOTION.get(code, (0.0, 0.0))
        if not v_f and not w_f:
            return False
        k = max(0, min(255, speed)) / 255.0
        v = self.cm_per_sec * k * v_f
        w = self.deg_per_sec * k * w_f
        mid = math.radians(self.heading + w * dt / 2.0)
        self.x += v * dt * math.cos(mid)
        self.y += v * dt * math.sin(mid)
        self.heading = (self.heading + w * dt) % 360.0
        self.distance += abs(v) * dt
        lx, ly = self.points[-1]
        if math.hypot(self.x - lx, self.y - ly) >= self.MIN_POINT_CM:
            self.points.append((self.x, self.y))
            if len(self.points) > self.MAX_POINTS:
                self.points = self.points[::2]
        return True
