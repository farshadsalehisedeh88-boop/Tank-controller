# Tank Controller v2.0

اپ کنترل ربات تانک (ESP) با Kivy.

## ساخت APK با گیت‌هاب
۱. همهٔ فایل‌ها را در ریشهٔ مخزن بگذارید (به‌همراه پوشهٔ `.github/workflows/build-apk.yml` و `Vazirmatn.ttf`).
۲. Push به شاخهٔ `main` یا Actions ← Build APK ← Run workflow.
۳. فایل APK در بخش Artifacts (نام `apk-output`) است. اگر بیلد خطا داد، artifact به نام `build-log` را ببینید.

### چرا پایتون ۳.۱۴ نه؟
Kivy 2.3.0 و Cython 0.29 (لازم برای pyjnius) با ۳.۱۴ سازگار نیستند و شاخهٔ `develop`/`master` ی python-for-android به ۳.۱۴ رفته است.
پس: پایتون میزبان ۳.۱۱، `p4a.branch = v2024.01.21` (تگ ثابت)، NDK 25b، API 33.
کد برنامه با ۳.۱۱ تا ۳.۱۴ سازگار است؛ اگر روزی خواستید به ۳.۱۴ بروید باید Kivy 2.3.2+ و p4a جدید (v2026.05.09 به بعد) را هم‌زمان عوض کنید.

## تست منطق (بدون Kivy)
`python tests/test_logic.py`

## ساختار
- `main.py` پنل اصلی، ارتباط با ربات، دکمه‌ها، ضبط/پخش
- `features.py` منو، لاینر، نقشه، مسیرها، راهنما، تنظیمات، کنسول، هوش مصنوعی
- `local_ai.py` هوش مصنوعی آفلاین فارسی/انگلیسی | `ai.py` هوش مصنوعی آنلاین (Gemini, OpenAI, Claude, OpenRouter, Groq, DeepSeek, Mistral, Custom)
- `automation.py` کامپایل برنامه، ضبط، کتابخانه، مسیر | `tilt.py` شیب | `voice.py` صدا
- `bidi_fa.py` / `fa.py` / `fa_widgets.py` نمایش درست فارسی | `droid.py` ابزار اندروید (Wi-Fi، لرزش، تمام‌صفحه)
