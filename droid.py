"""ابزارهای اندروید (همه ایمن: روی دسکتاپ یا هنگام خطا هیچ کاری نمی‌کنند)."""
import os
import threading
from contextlib import contextmanager

IS_ANDROID = "ANDROID_ARGUMENT" in os.environ
_lock = threading.RLock()
_state = {"wifi": False}


def _autoclass(name):
    from jnius import autoclass
    return autoclass(name)


def _activity():
    return _autoclass("org.kivy.android.PythonActivity").mActivity


def _find_network(wifi_only=False, validated_internet=False):
    Context = _autoclass("android.content.Context")
    NC = _autoclass("android.net.NetworkCapabilities")
    cm = _activity().getSystemService(Context.CONNECTIVITY_SERVICE)
    for net in cm.getAllNetworks():
        caps = cm.getNetworkCapabilities(net)
        if caps is None:
            continue
        if wifi_only and not caps.hasTransport(NC.TRANSPORT_WIFI):
            continue
        if validated_internet and not (caps.hasCapability(NC.NET_CAPABILITY_INTERNET)
                                       and caps.hasCapability(NC.NET_CAPABILITY_VALIDATED)):
            continue
        return cm, net
    return cm, None


def bind_wifi():
    """ترافیک برنامه را به Wi-Fi می‌بندد (وگرنه اندروید روی Wi-Fi بدون اینترنتِ ESP، از موبایل‌دیتا می‌فرستد)."""
    if not IS_ANDROID:
        return False
    with _lock:
        try:
            cm, net = _find_network(wifi_only=True)
            if net is None:
                return False
            cm.bindProcessToNetwork(net)
            _state["wifi"] = True
            return True
        except Exception:
            return False


def unbind():
    if not IS_ANDROID:
        return
    with _lock:
        try:
            _autoclass("android.content.Context")
            cm = _activity().getSystemService(_autoclass("android.content.Context").CONNECTIVITY_SERVICE)
            cm.bindProcessToNetwork(None)
            _state["wifi"] = False
        except Exception:
            pass


@contextmanager
def internet_scope():
    """موقتاً از شبکه‌ای که اینترنت دارد استفاده می‌کند (برای درخواست هوش مصنوعی آنلاین)."""
    switched = False
    if IS_ANDROID:
        with _lock:
            try:
                cm, net = _find_network(validated_internet=True)
                if net is not None:
                    cm.bindProcessToNetwork(net)
                    switched = True
            except Exception:
                switched = False
    try:
        yield
    finally:
        if switched:
            with _lock:
                try:
                    if _state["wifi"]:
                        bind_wifi()
                    else:
                        cm, _ = _find_network()
                        cm.bindProcessToNetwork(None)
                except Exception:
                    pass


def vibrate(ms=18):
    if not IS_ANDROID:
        return
    try:
        Context = _autoclass("android.content.Context")
        vib = _activity().getSystemService(Context.VIBRATOR_SERVICE)
        if vib is not None:
            vib.vibrate(int(ms))
    except Exception:
        pass


def immersive():
    """مخفی کردن نوار ناوبری و وضعیت (تمام‌صفحه واقعی)."""
    if not IS_ANDROID:
        return
    try:
        from android.runnable import run_on_ui_thread

        @run_on_ui_thread
        def _apply():
            try:
                flags = 0x1000 | 0x2 | 0x4 | 0x100 | 0x200 | 0x400
                _activity().getWindow().getDecorView().setSystemUiVisibility(flags)
            except Exception:
                pass

        _apply()
    except Exception:
        pass


def keep_screen_on():
    if not IS_ANDROID:
        return
    try:
        from android.runnable import run_on_ui_thread

        @run_on_ui_thread
        def _apply():
            try:
                params = _autoclass("android.view.WindowManager$LayoutParams")
                _activity().getWindow().addFlags(params.FLAG_KEEP_SCREEN_ON)
            except Exception:
                pass

        _apply()
    except Exception:
        pass
