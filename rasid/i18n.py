# Copyright (c) 2026 kheetdev. All rights reserved.
# Licensed under the PolyForm Strict License 1.0.0. See LICENSE.

"""Arabic and English interface strings.

One dictionary per language, addressed by dotted keys. Missing keys fall back
to English, then to the key itself, so a new string never breaks a screen.
"""

STRINGS = {
    "en": {
        "app.name": "Rasid",
        "app.tagline": "Open investigation of public data",
        "app.version": "Rasid {version}",

        "boot.config": "loading configuration",
        "boot.sites": "site database: {count} sites",
        "boot.net": "network layer ready (workers={threads})",
        "boot.ui": "interface: {mode}",
        "boot.gui": "graphical",
        "boot.cli": "terminal",
        "boot.ready": "ready",
        "boot.scope": "public pages only, no login, no private data",

        "nav.search": "Username search",
        "nav.email": "Email check",
        "nav.domain": "Domain check",
        "nav.image": "Image analysis",
        "nav.settings": "Settings",
        "nav.about": "About",
        "nav.quit": "Quit",
        "nav.back": "Back",

        "field.username": "Username",
        "field.email": "Email address",
        "field.domain": "Domain",
        "field.image_path": "Image file",
        "field.image_url": "Image URL",
        "field.targets": "Targets",

        "opt.variants": "Generate variants",
        "opt.variants_hint": "Tries leet swaps, digits and affixes to find alternate accounts",
        "opt.threads": "Concurrent workers",
        "opt.timeout": "Timeout (seconds)",
        "opt.retries": "Retries",
        "opt.host_delay": "Delay per host (seconds)",
        "opt.proxy": "Proxy",
        "opt.user_agent": "User agent",
        "opt.hibp": "Have I Been Pwned key",
        "opt.lang": "Language",
        "opt.accent": "Accent",
        "opt.history": "Save history",
        "opt.max_variants": "Max variants",
        "opt.sites_file": "Site database",

        "btn.run": "Run",
        "btn.stop": "Stop",
        "btn.browse": "Browse",
        "btn.report": "Open report",
        "btn.folder": "Open reports folder",
        "btn.about": "About",
        "btn.close": "Close",
        "btn.save": "Save",
        "btn.update_sites": "Update site database",
        "btn.copy": "Copy",
        "btn.clear": "Clear",

        "status.found": "found",
        "status.not_found": "not found",
        "status.blocked": "blocked",
        "status.error": "error",
        "status.private": "private",
        "status.suspended": "suspended",
        "status.public": "public",
        "status.pending": "pending",
        "status.skipped": "skipped",

        "col.site": "Site",
        "col.category": "Category",
        "col.status": "Status",
        "col.name": "Name",
        "col.followers": "Followers",
        "col.url": "URL",
        "col.field": "Field",
        "col.value": "Value",

        "cat.developer": "Development",
        "cat.social": "Social",
        "cat.creative": "Creative",
        "cat.gaming": "Gaming",
        "cat.music": "Music",
        "cat.video": "Video",
        "cat.writing": "Writing",
        "cat.community": "Community",
        "cat.education": "Education",
        "cat.business": "Business",
        "cat.shopping": "Shopping",
        "cat.other": "Other",

        "sum.checked": "Sites checked",
        "sum.found": "Accounts found",
        "sum.blocked": "Blocked",
        "sum.errors": "Errors",
        "sum.duration": "Duration",
        "sum.new": "New since last run",
        "sum.gone": "Gone since last run",
        "sum.variants": "Variants tried",

        "msg.no_target": "Enter at least one target",
        "msg.running": "running",
        "msg.done": "done",
        "msg.stopped": "stopped by user",
        "msg.report_written": "report written",
        "msg.no_key": "Breach check is off: no Have I Been Pwned key set",
        "msg.no_key_hint": "Set the key in settings, or export RASID_HIBP_KEY",
        "msg.first_run": "first run for this target, nothing to compare",
        "msg.update_ok": "site database updated: {count} sites",
        "msg.update_fail": "site database update failed: {error}",
        "msg.image_missing": "file not found: {path}",
        "msg.offline": "network unreachable, showing local data only",
        "msg.saved": "settings saved",
        "msg.loading_sites": "reading site database",

        "about.title": "About Rasid",
        "about.disclaimer": "Use Rasid on your own accounts, or on accounts you have explicit permission to check.",
        "about.no_faces": "Rasid does not detect, compare or identify faces, and it will not name the people in a photo. The image module reports place, time, device and where an image has appeared. Face matching is unreliable and turns a research tool into a surveillance tool, so it is not part of this project.",
        "about.scope": "Rasid reads public pages with plain HTTP requests. It does not log in, does not bypass a block or a paywall, does not touch private data and does not store credentials.",
        "about.copyright": "(c) 2026 kheetdev. All rights reserved.",
        "about.license": "License: PolyForm Strict 1.0.0",
        "about.repo": "Source: github.com/kheetdev/rasid",

        "report.title": "Rasid report",
        "report.generated": "Generated",
        "report.target": "Target",
        "report.summary": "Summary",
        "report.username": "Username accounts",
        "report.email": "Email",
        "report.domain": "Domain",
        "report.image": "Image",
        "report.footer_note": "Produced by Rasid. Data read from public pages at run time.",
        "report.breach": "Breaches",
        "report.no_breach": "No breached records returned",
        "report.mx": "Mail records (MX)",
        "report.gravatar": "Gravatar",
        "report.rdap": "Registration data",
        "report.dns": "DNS records",
        "report.tls": "TLS certificate",
        "report.http": "HTTP response",
        "report.exif": "EXIF data",
        "report.gps": "Coordinates",
        "report.yes": "Yes",
        "report.no": "No",
        "report.place": "Place",
        "report.reverse": "Reverse image search",
        "report.camera": "Camera",
        "report.timestamp": "Captured",
        "report.none": "none",
        "report.blocked_note": "Blocked sites gave no answer. They are listed apart so they are never counted as missing.",
        "report.new_badge": "new",

        "image.no_exif": "No EXIF data in this file",
        "image.unsupported": "Unsupported format: {fmt}",
        "image.reverse_note": "Some services need the file uploaded by hand. Rasid prepares the link and does not upload anything.",
        "image.open_map": "Open map",

        "cli.prompt": "Select",
        "cli.invalid": "invalid choice",
        "cli.press_enter": "Press Enter to continue",
        "cli.hint": "type a number and press Enter",
    },

    "ar": {
        "app.name": "راصد",
        "app.tagline": "استقصاء مفتوح في البيانات العامة",
        "app.version": "راصد {version}",

        "boot.config": "تحميل الإعدادات",
        "boot.sites": "قاعدة المواقع: {count} موقع",
        "boot.net": "طبقة الشبكة جاهزة (مسارات: {threads})",
        "boot.ui": "الواجهة: {mode}",
        "boot.gui": "رسومية",
        "boot.cli": "طرفية",
        "boot.ready": "جاهز",
        "boot.scope": "صفحات عامة فقط، دون تسجيل دخول ودون بيانات خاصة",

        "nav.search": "بحث عن اسم مستخدم",
        "nav.email": "فحص بريد إلكتروني",
        "nav.domain": "فحص نطاق",
        "nav.image": "تحليل صورة",
        "nav.settings": "الإعدادات",
        "nav.about": "حول",
        "nav.quit": "خروج",
        "nav.back": "رجوع",

        "field.username": "اسم المستخدم",
        "field.email": "البريد الإلكتروني",
        "field.domain": "النطاق",
        "field.image_path": "ملف الصورة",
        "field.image_url": "رابط الصورة",
        "field.targets": "الأهداف",

        "opt.variants": "توليد صيغ بديلة",
        "opt.variants_hint": "إبدالات leet وأرقام ولواحق للعثور على حسابات بديلة",
        "opt.threads": "المسارات المتوازية",
        "opt.timeout": "المهلة بالثواني",
        "opt.retries": "إعادة المحاولة",
        "opt.host_delay": "التأخير لكل نطاق بالثواني",
        "opt.proxy": "الوسيط",
        "opt.user_agent": "معرّف المتصفح",
        "opt.hibp": "مفتاح Have I Been Pwned",
        "opt.lang": "اللغة",
        "opt.accent": "اللون",
        "opt.history": "حفظ السجل",
        "opt.max_variants": "أقصى عدد للصيغ",
        "opt.sites_file": "ملف المواقع",

        "btn.run": "تشغيل",
        "btn.stop": "إيقاف",
        "btn.browse": "اختيار",
        "btn.report": "فتح التقرير",
        "btn.folder": "فتح مجلد التقارير",
        "btn.about": "حول",
        "btn.close": "إغلاق",
        "btn.save": "حفظ",
        "btn.update_sites": "تحديث قاعدة المواقع",
        "btn.copy": "نسخ",
        "btn.clear": "مسح",

        "status.found": "موجود",
        "status.not_found": "غير موجود",
        "status.blocked": "محجوب",
        "status.error": "خطأ",
        "status.private": "خاص",
        "status.suspended": "موقوف",
        "status.public": "عام",
        "status.pending": "بالانتظار",
        "status.skipped": "متجاوز",

        "col.site": "الموقع",
        "col.category": "الفئة",
        "col.status": "الحالة",
        "col.name": "الاسم",
        "col.followers": "المتابعون",
        "col.url": "الرابط",
        "col.field": "الحقل",
        "col.value": "القيمة",

        "cat.developer": "تطوير",
        "cat.social": "تواصل",
        "cat.creative": "إبداع",
        "cat.gaming": "ألعاب",
        "cat.music": "موسيقى",
        "cat.video": "فيديو",
        "cat.writing": "كتابة",
        "cat.community": "مجتمعات",
        "cat.education": "تعليم",
        "cat.business": "أعمال",
        "cat.shopping": "تسوق",
        "cat.other": "أخرى",

        "sum.checked": "المواقع المفحوصة",
        "sum.found": "الحسابات الموجودة",
        "sum.blocked": "المحجوبة",
        "sum.errors": "الأخطاء",
        "sum.duration": "المدة",
        "sum.new": "جديد منذ آخر تشغيل",
        "sum.gone": "اختفى منذ آخر تشغيل",
        "sum.variants": "الصيغ المجربة",

        "msg.no_target": "أدخل هدفا واحدا على الأقل",
        "msg.running": "جارٍ الفحص",
        "msg.done": "تم",
        "msg.stopped": "أوقفت التشغيل",
        "msg.report_written": "تم إنشاء التقرير",
        "msg.no_key": "فحص التسريبات متوقف: لا يوجد مفتاح Have I Been Pwned",
        "msg.no_key_hint": "ضع المفتاح في الإعدادات أو في المتغير RASID_HIBP_KEY",
        "msg.first_run": "أول تشغيل لهذا الهدف، لا يوجد سجل للمقارنة",
        "msg.update_ok": "تم تحديث قاعدة المواقع: {count} موقع",
        "msg.update_fail": "تعذر تحديث قاعدة المواقع: {error}",
        "msg.image_missing": "الملف غير موجود: {path}",
        "msg.offline": "تعذر الوصول إلى الشبكة، عرض ما هو متاح محليا",
        "msg.saved": "تم حفظ الإعدادات",
        "msg.loading_sites": "قراءة قاعدة المواقع",

        "about.title": "حول راصد",
        "about.disclaimer": "استخدم راصد على حساباتك، أو على حسابات لديك إذن صريح بفحصها.",
        "about.no_faces": "لا يتعرف راصد على الوجوه ولا يقارنها ولا يحدد هوية من في الصورة. وحدة الصور تذكر المكان والزمان والجهاز وأماكن ظهور الصورة. مطابقة الوجوه غير موثوقة وتحول أداة بحث إلى أداة مراقبة، ولهذا ليست جزءا من هذا المشروع.",
        "about.scope": "راصد يقرأ صفحات عامة بطلبات HTTP عادية. لا يسجل الدخول، ولا يتجاوز حجبا أو جدار دفع، ولا يلمس بيانات خاصة، ولا يحفظ بيانات اعتماد.",
        "about.copyright": "(c) 2026 kheetdev. جميع الحقوق محفوظة.",
        "about.license": "الترخيص: PolyForm Strict 1.0.0",
        "about.repo": "المصدر: github.com/kheetdev/rasid",

        "report.title": "تقرير راصد",
        "report.generated": "تاريخ الإنشاء",
        "report.target": "الهدف",
        "report.summary": "الملخص",
        "report.username": "حسابات اسم المستخدم",
        "report.email": "البريد الإلكتروني",
        "report.domain": "النطاق",
        "report.image": "الصورة",
        "report.footer_note": "أعدّه راصد. البيانات مقروءة من صفحات عامة وقت التشغيل.",
        "report.breach": "التسريبات",
        "report.no_breach": "لا توجد سجلات مسربة",
        "report.mx": "سجلات البريد MX",
        "report.gravatar": "Gravatar",
        "report.rdap": "بيانات التسجيل",
        "report.dns": "سجلات النطاق",
        "report.tls": "شهادة TLS",
        "report.http": "استجابة HTTP",
        "report.exif": "بيانات EXIF",
        "report.gps": "الإحداثيات",
        "report.yes": "نعم",
        "report.no": "لا",
        "report.place": "المكان",
        "report.reverse": "البحث العكسي عن الصورة",
        "report.camera": "الكاميرا",
        "report.timestamp": "وقت التصوير",
        "report.none": "لا شيء",
        "report.blocked_note": "المواقع المحجوبة لم تعط نتيجة، وتظهر منفصلة حتى لا تحسب غير موجودة.",
        "report.new_badge": "جديد",

        "image.no_exif": "لا توجد بيانات EXIF في هذا الملف",
        "image.unsupported": "صيغة غير مدعومة: {fmt}",
        "image.reverse_note": "بعض المواقع تطلب رفع الصورة يدويا. راصد يجهز الرابط ولا يرفع شيئا.",
        "image.open_map": "فتح الخريطة",

        "cli.prompt": "اختر",
        "cli.invalid": "اختيار غير صالح",
        "cli.press_enter": "اضغط Enter للمتابعة",
        "cli.hint": "اكتب رقما ثم اضغط Enter",
    },
}


class Translator:
    """Look up strings for a language, with English as the fallback."""

    def __init__(self, lang="ar"):
        self.lang = "ar" if str(lang).lower().startswith("ar") else "en"

    def set_lang(self, lang):
        self.lang = "ar" if str(lang).lower().startswith("ar") else "en"

    @property
    def is_arabic(self):
        return self.lang == "ar"

    def __call__(self, key, **kwargs):
        table = STRINGS.get(self.lang, STRINGS["en"])
        text = table.get(key)
        if text is None:
            text = STRINGS["en"].get(key, key)
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, IndexError, ValueError):
                return text
        return text

    def t(self, key, **kwargs):
        return self(key, **kwargs)


def category(t, name):
    """Translate a site category name, falling back to the raw value."""
    key = "cat." + (name or "other").lower()
    return t(key)
