[app]
title = Tank Controller
package.name = tankcontroller
package.domain = org.example

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,json
source.exclude_dirs = bin,.github,.buildozer,tests,__pycache__

version = 2.0

# ترکیب «پایدار و آزمایش‌شده»: Python 3.11 (پیش‌فرض p4a v2024.01.21) + Kivy 2.3.0.
# عمداً python3 / hostpython3 بدون عدد نسخه نوشته شده‌اند تا همیشه همان نسخهٔ سازگار با p4a انتخاب شود.
requirements = hostpython3,python3,kivy==2.3.0,requests,urllib3,chardet,idna,certifi,openssl,pyjnius

orientation = landscape
fullscreen = 1

android.permissions = INTERNET,ACCESS_NETWORK_STATE,RECORD_AUDIO,VIBRATE

android.api = 33
android.minapi = 24
android.ndk = 25b
android.ndk_api = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

# مجوز ترافیک HTTP و دیدن سرویس تشخیص گفتار (اندروید ۱۱+)
android.extra_manifest_application_arguments = application-attributes.xml
android.extra_manifest_xml = extra_manifest.xml

# حتماً یک «تگ» ثابت؛ شاخهٔ master/develop امروز به Python 3.14 رفته و بیلد را می‌شکند
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0
