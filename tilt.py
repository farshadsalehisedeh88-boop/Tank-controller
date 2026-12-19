"""کنترل حرکت با شیب گوشی و خواندن شتاب‌سنج.

نکتهٔ مهم (علت کرش قبلی): شنونده (listener) جاوا باید تا آخر برنامه در پایتون زنده بماند.
اگر بعد از unregister آزاد شود و یک رویداد در صف جاوا مانده باشد، pyjnius کرش می‌کند.
پس فقط یک شنونده ساخته می‌شود و هرگز نگه‌داشتنش رها نمی‌شود.
"""
import math
import os
import threading
import time

IS_ANDROID = "ANDROID_ARGUMENT" in os.environ

if IS_ANDROID:
    try:
        from jnius import PythonJavaClass, autoclass, java_method

        _Activity = autoclass("org.kivy.android.PythonActivity").mActivity
        _Context = autoclass("android.content.Context")
        _Sensor = autoclass("android.hardware.Sensor")
        _SensorManager = autoclass("android.hardware.SensorManager")
        _Surface = autoclass("android.view.Surface")
    except Exception:
        IS_ANDROID = False

_LOCK = threading.Lock()
_STATE = {"active": False, "sample": None, "stamp": 0.0}
_LISTENER = [None]  # مرجع دائمی
_WM = [None]


if IS_ANDROID:
    class _AccelListener(PythonJavaClass):
        __javainterfaces__ = ["android/hardware/SensorEventListener"]
        __javacontext__ = "app"

        @java_method("(Landroid/hardware/SensorEvent;)V")
        def onSensorChanged(self, event):
            try:
                if event is None or not _STATE["active"]:
                    return
                vals = event.values
                if vals is not None and len(vals) >= 3:
                    sample = (float(vals[0]), float(vals[1]), float(vals[2]))
                    with _LOCK:
                        _STATE["sample"] = sample
                        _STATE["stamp"] = time.monotonic()
            except Exception:
                pass

        @java_method("(Landroid/hardware/Sensor;I)V")
        def onAccuracyChanged(self, sensor, accuracy):
            pass


def screen_rotation():
    if not IS_ANDROID:
        return 0
    try:
        if _WM[0] is None:
            _WM[0] = _Activity.getSystemService(_Context.WINDOW_SERVICE)
        rot = _WM[0].getDefaultDisplay().getRotation()
        return {_Surface.ROTATION_0: 0, _Surface.ROTATION_90: 90,
                _Surface.ROTATION_180: 180, _Surface.ROTATION_270: 270}.get(rot, 0)
    except Exception:
        return 0


class AccelReader:
    def __init__(self):
        self._sm = None
        self._sensor = None
        self._registered = False
        self._guard = threading.Lock()

    @staticmethod
    def available():
        return IS_ANDROID

    def start(self):
        if not IS_ANDROID:
            raise RuntimeError("accelerometer is only available on Android")
        with self._guard:
            if self._sm is None:
                self._sm = _Activity.getSystemService(_Context.SENSOR_SERVICE)
                if self._sm is None:
                    raise RuntimeError("sensor service unavailable")
                self._sensor = self._sm.getDefaultSensor(_Sensor.TYPE_ACCELEROMETER)
                if self._sensor is None:
                    raise RuntimeError("no accelerometer sensor found")
            if _LISTENER[0] is None:
                _LISTENER[0] = _AccelListener()
            with _LOCK:
                _STATE["sample"] = None
                _STATE["active"] = True
            if not self._registered:
                ok = self._sm.registerListener(_LISTENER[0], self._sensor, _SensorManager.SENSOR_DELAY_GAME)
                if ok is False:
                    _STATE["active"] = False
                    raise RuntimeError("registerListener returned false")
                self._registered = True

    def read(self):
        with _LOCK:
            if not _STATE["active"] or _STATE["sample"] is None:
                return None
            if time.monotonic() - _STATE["stamp"] > 1.0:
                return None
            return _STATE["sample"]

    def stop(self):
        with _LOCK:
            _STATE["active"] = False
            _STATE["sample"] = None
        with self._guard:
            if self._registered and self._sm is not None and _LISTENER[0] is not None:
                try:
                    self._sm.unregisterListener(_LISTENER[0])
                except Exception:
                    pass
                self._registered = False


class TiltController:
    def __init__(self, pitch_thresh=14.0, roll_thresh=14.0, cal_sec=0.8, alpha=0.4):
        self.base_pitch_thresh = float(pitch_thresh)
        self.base_roll_thresh = float(roll_thresh)
        self.sensitivity = 1.0      # بزرگ‌تر = حساس‌تر
        self.invert_fb = False
        self.invert_lr = False
        self.cal_sec = float(cal_sec)
        self.alpha = alpha
        self.calibrated = False
        self._cal_start = None
        self._samples = []
        self._base_pitch = 0.0
        self._base_roll = 0.0
        self._fp = None
        self._fr = None
        self._fb = ""
        self._lr = ""

    def set_sensitivity(self, value):
        self.sensitivity = max(0.4, min(2.5, float(value)))

    @property
    def pitch_thresh(self):
        return self.base_pitch_thresh / self.sensitivity

    @property
    def roll_thresh(self):
        return self.base_roll_thresh / self.sensitivity

    def recalibrate(self):
        self.calibrated = False
        self._cal_start = time.monotonic()
        self._samples = []
        self._fp = self._fr = None
        self._fb = self._lr = ""

    @staticmethod
    def _angles(ax, ay, az, rot_deg):
        if rot_deg == 90:
            x, y = -ay, ax
        elif rot_deg == 180:
            x, y = -ax, -ay
        elif rot_deg == 270:
            x, y = ay, -ax
        else:
            x, y = ax, ay
        pitch = math.degrees(math.atan2(y, math.sqrt(x * x + az * az)))
        roll = math.degrees(math.atan2(x, math.sqrt(y * y + az * az)))
        return pitch, roll

    @staticmethod
    def _axis(delta, thr, current, pos, neg):
        """هیسترزیس: ورود در آستانه، خروج در ۶۵٪ آستانه (جلوگیری از لرزش بین حالت‌ها)."""
        leave = thr * 0.65
        if current == pos:
            return pos if delta >= leave else ""
        if current == neg:
            return neg if delta <= -leave else ""
        if delta >= thr:
            return pos
        if delta <= -thr:
            return neg
        return ""

    def update(self, ax, ay, az, rot_deg=0):
        pitch, roll = self._angles(ax, ay, az, rot_deg)
        now = time.monotonic()
        if not self.calibrated:
            if self._cal_start is None:
                self._cal_start = now
            self._samples.append((pitch, roll))
            if now - self._cal_start >= self.cal_sec and self._samples:
                n = len(self._samples)
                self._base_pitch = sum(p for p, _ in self._samples) / n
                self._base_roll = sum(r for _, r in self._samples) / n
                self.calibrated = True
            return "", ""

        self._fp = pitch if self._fp is None else self._fp + self.alpha * (pitch - self._fp)
        self._fr = roll if self._fr is None else self._fr + self.alpha * (roll - self._fr)
        d_pitch = self._fp - self._base_pitch
        d_roll = self._fr - self._base_roll
        if self.invert_fb:
            d_pitch = -d_pitch
        if self.invert_lr:
            d_roll = -d_roll
        self._fb = self._axis(d_pitch, self.pitch_thresh, self._fb, "f", "b")
        self._lr = self._axis(-d_roll, self.roll_thresh, self._lr, "l", "r")
        return self._fb, self._lr
