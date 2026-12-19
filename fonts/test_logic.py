"""تست‌های منطق خالص (بدون Kivy): اجرا با  python tests/test_logic.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import automation as A  # noqa: E402
import bidi_fa  # noqa: E402
import local_ai  # noqa: E402
import voice  # noqa: E402


def drive_codes(events):
    return [a for _, k, a in events if k == "drive" and a != "sf"]


def test_local_ai():
    ctx = A.make_ctx(20, 120, 255)
    r = local_ai.make_local_plan("۲ ثانیه برو جلو بعد ۹۰ درجه به چپ بپیچ", ctx)
    assert drive_codes(r.events) == ["f", "l"], r.events
    assert abs(r.events[1][0] - 2.0) < 0.01
    r = local_ai.make_local_plan("یک مربع ۵۰ سانتی بزن", ctx)
    assert drive_codes(r.events) == ["f", "l"] * 4
    r = local_ai.make_local_plan("۳ بار جلو و عقب برو", ctx)
    assert drive_codes(r.events) == ["f", "b"] * 3
    assert local_ai.make_local_plan("برگرد به نقطه شروع", ctx).action == "home"
    r = local_ai.make_local_plan("چراغ رو خاموش کن", ctx)
    assert ("light", 0) == (r.events[0][1], r.events[0][2])
    r = local_ai.make_local_plan("turn left 90 degrees then forward 2 seconds", ctx)
    assert drive_codes(r.events) == ["l", "f"]
    assert not local_ai.make_local_plan("blah blah", ctx).events


def test_compile_and_return():
    ctx = A.make_ctx(20, 120, 255)
    ev, _ = A.compile_plan({"steps": [{"do": "drive", "dir": "forward", "cm": 100},
                                      {"do": "turn", "dir": "left", "deg": 90},
                                      {"do": "drive", "dir": "forward", "cm": 50}]}, ctx)
    tr = A.simulate_path(ev, 20, 120, 255)
    assert abs(tr.x + 50) < 1 and abs(tr.y - 100) < 1, (tr.x, tr.y)
    ret = A.path_return_events(tr.points + [(tr.x, tr.y)], 20, 120, tr.heading, 255)
    t2 = A.PathTracker(20, 120)
    t2.x, t2.y, t2.heading = tr.x, tr.y, tr.heading
    code, prev = "sf", 0.0
    for t, _k, a in ret:
        if t > prev:
            t2.step(code, 255, t - prev)
            prev = t
        code = a
    assert abs(t2.x) < 2 and abs(t2.y) < 2, (t2.x, t2.y)


def test_reverse_and_sanitize():
    ev = [(0.0, "drive", "f"), (2.0, "drive", "l"), (3.0, "drive", "sf")]
    rev = A.reverse_events(ev)
    assert [a for _, k, a in rev if k == "drive"][:2] == ["r", "b"], rev
    assert A.sanitize_events([(0, "drive", "zzz"), (1, "drive", "f")]) == [(1.0, "drive", "f")]
    assert A.extract_json('```json\n{"steps":[],}\n```') == {"steps": []}


def test_persian_shaping():
    out = bidi_fa.to_display("سلام")
    assert out == "\uFEE1\uFEFC\uFEB3", [hex(ord(c)) for c in out]
    assert bidi_fa.to_display("AI: ok") == "AI: ok"


def test_voice_light():
    assert voice.parse_command("چراغ رو خاموش کن").light == "off"
    assert voice.parse_command("چراغ رو روشن کن").light == "on"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
