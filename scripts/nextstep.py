"""قاعده‌های «کار بعدی» یک صفحهٔ منتشرشده: یک وضعیت، یک دلیل و کارهای مشخص به ترتیب اولویت.

مرزها (روز، جایگاه، نمایش) تجربی‌اند، نه قانون گوگل؛ برای همین یک‌جا نوشته شده‌اند. اینجا نه چیزی خوانده می‌شود و نه ذخیره.
تاریخ وسط متن به شکل {2026-01-31} می‌آید تا داشبورد آن را خوانا نشان دهد.
"""
from __future__ import annotations

from datetime import date, timedelta

import normalize as nz

PATIENCE = 3                 # روز؛ ایندکس نشدن تا این مدت عادی است
READ_AGAIN = 7               # روز؛ «خوانده ولی ایندکس نشده» پیش از این قضاوت نمی‌شود
LATE = 14                    # روز؛ از این به بعد ایندکس نشدن یا دیده نشدن کار لازم دارد
SETTLE = 28                  # روز؛ جایگاه صفحهٔ تازه تا این مدت بالا و پایین می‌شود
DECIDE = 90                  # روز؛ صفحهٔ بی‌کلیک بعد از این تصمیم می‌خواهد
COOL = 14                    # روز بعد از هر کار، تا اثرش دیده شود
ASKED = 7                    # روز بعد از درخواست ایندکس
FEW = 10                     # نمایش کمتر از این برای قضاوت دربارهٔ جایگاه کافی نیست
TOP, FIRST, SECOND = 3.5, 10.5, 20.5
CTR_MIN, CTR_SHARE = 100, 0.5  # نمایش لازم، و سهمی از CTR معمول همان جایگاه
FALL_MIN, FALL = 20, -30
LEVELS = ("bad", "todo", "wait", "good")

# چیزی که خود ابزار هنگام باز کردن صفحه دیده، یا گوگل هنگام خزش
FAULTS = {
    "missing": ("صفحه باز نمی‌شود", "این آدرس کد ۴۰۴ می‌دهد. یا هنوز منتشر نشده یا آدرسش عوض شده است."),
    "unreachable": ("صفحه باز نشد", "سایت هنگام بررسی پاسخ نداد. یک بار خودتان بازش کنید؛ اگر باز شد، «بررسی الان» را بزنید."),
    "server": ("سایت خطا می‌دهد", "سرور برای این صفحه خطا برمی‌گرداند. تا درست نشود، گوگل نمی‌تواند آن را بخواند."),
    "redirect": ("به آدرس دیگری می‌رود", "گوگل مقصد را ایندکس می‌کند، نه این آدرس را. اگر آدرس اصلی همان است، آن را به‌جای این یکی زیر نظر بگیرید."),
    "noindex": ("noindex دارد", "تا noindex برداشته نشود، صفحه در گوگل نمی‌آید. در وردپرس، «تنظیمات ← خواندن» و افزونهٔ سئوی همین صفحه را ببینید."),
    "robots": ("robots.txt آن را بسته است", "گوگل اجازهٔ خواندن این صفحه را ندارد. قانون مربوط را در robots.txt بردارید."),
    "canonical": ("canonical به آدرس دیگری است", "با این تگ به گوگل می‌گویید صفحهٔ دیگری را نشان بدهد. canonical این صفحه باید آدرس خودش باشد."),
    "thin": ("صفحه هنوز متن ندارد", "در HTML صفحه کمتر از ۵۰ واژه هست. یا متن هنوز گذاشته نشده، یا فقط با JavaScript نمایش داده می‌شود."),
    "duplicate": ("گوگل صفحهٔ دیگری را اصلی می‌داند", "محتوای این صفحه برای گوگل تکراری است. canonical را ببینید و متن را از صفحهٔ مشابهش جدا کنید."),
    "soft404": ("گوگل صفحه را خالی می‌داند", "صفحه برای گوگل شبیه «پیدا نشد» است؛ معمولاً چون متن کمی دارد یا محصولی در آن نیست."),
    "denied": ("سایت گوگل را راه نداده است", "گوگل هنگام خواندن صفحه کد 401 یا 403 گرفته است. فایروال، CDN یا رمز سایت را بررسی کنید."),
}
BY_TEXT = ("duplicate", "soft404")  # این‌ها با اصلاح متن حل می‌شوند، نه با تنظیم سایت


def _say(level: str, code: str, title: str, why: str, do: list[str], until: date | None = None) -> dict:
    return {"level": level, "code": code, "title": title, "why": why, "do": do, "until": until.isoformat() if until else ""}


def _place(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _path(url: str, f: dict) -> str:
    """مسیر صفحه، جدا از جهت متن فارسی؛ آدرس سایت دیگر کامل می‌ماند."""
    path = nz.short_page(url, f["site"])
    return "صفحهٔ اصلی" if path == "/" else f"\u2066{path}\u2069"


def _fault(f: dict) -> dict | None:
    live, index = f["live"] or {}, f["index"] or {}
    seen, said = live.get("fault", ""), index.get("state", "") if index.get("state") in FAULTS else ""
    if seen == "thin" and f["indexed"]:
        seen = ""
    if seen:
        title, why = FAULTS[seen]
        if live.get("to") and seen in ("redirect", "canonical"):
            why = f"{'مقصد' if seen == 'redirect' else 'canonical فعلی'}: {_path(live['to'], f)}. {why}"
        return _say("todo" if seen == "unreachable" else "bad", seen, title, why, ["open", "edit", "check"])
    if not said:
        return None
    title, why = FAULTS[said]
    if said in BY_TEXT:
        other = f"انتخاب گوگل: {_path(index['canonical'], f)}. " if index.get("canonical") else ""
        return _say("bad", said, title, other + why, ["revise", "links", "gsc"])
    if live.get("state") == "ok":  # همین حالا از بیرون سالم است؛ گوگل نسخهٔ قدیمی‌تر را دیده
        return None if f["asked_age"] is not None and f["asked_age"] < ASKED else _say("todo", "fixed", "مشکل رفع شده؛ گوگل هنوز خبر ندارد", f"گوگل آخرین بار{_on(index)} این را دیده بود: {title}. الان صفحه از بیرون درست باز می‌شود؛ درخواست ایندکس بدهید تا دوباره بخواند.", ["gsc", "check"])
    return _say("bad", said, title, why, ["open", "edit", "check"])


def _on(index: dict) -> str:
    return f" در {{{index['crawled'][:10]}}}" if index.get("crawled") else ""


def _cooled(f: dict, step: dict) -> dict:
    """بعد از یک کار، همان کار دوباره پیشنهاد نمی‌شود تا اثرش دیده شود."""
    acted = f["acted"]
    if step["level"] not in ("bad", "todo") or not acted or acted["age"] >= COOL:
        return step
    return _say("wait", "acted", "کار انجام شد؛ منتظر اثرش", f"{acted['note'] or 'تغییر ثبت شده'}، {{{acted['date']}}}. اثر تغییر معمولاً بعد از دو هفته دیده می‌شود.", ["gsc"] if not f["indexed"] else [], date.fromisoformat(acted["date"]) + timedelta(days=COOL))


def decide(f: dict) -> dict:
    """یک کار بعدی از روی واقعیت‌های صفحه؛ مشکل فنی همیشه اول است."""
    fault = _fault(f)
    if fault:  # اصلاح متن فوری دیده نمی‌شود؛ مشکل سایت با بررسی بعدی معلوم می‌شود
        return _cooled(f, fault) if fault["code"] in BY_TEXT else fault
    if not f["gsc"]:
        if not f["live"]:
            return _say("wait", "unchecked", "هنوز بررسی نشده", "«بررسی الان» صفحه را مثل یک بازدیدکننده باز می‌کند و مشکل‌های فنی را می‌گوید.", ["check"])
        return _say("wait", "no_gsc", "سرچ کنسول وصل نیست", ("صفحه از بیرون درست باز می‌شود. " if f["live"].get("state") == "ok" else "") + "برای دیدن ایندکس، نمایش و جایگاه، سرچ کنسول را وصل کنید.", ["launch"])
    if not f["index"] and f["numbers"] is None:
        return _say("wait", "unchecked", "هنوز بررسی نشده", "اولین بررسی با «بررسی الان» یا در به‌روزرسانی خودکار روزانه انجام می‌شود.", ["check"])
    return _cooled(f, _indexing(f) or _showing(f))


def _indexing(f: dict) -> dict | None:
    index, age, since = f["index"] or {}, f["age"], f["since"]
    asked = f["asked_age"] is not None and f["asked_age"] < ASKED
    waiting = lambda: _say("wait", "asked", "درخواست ایندکس فرستاده شد", "گوگل زمان مشخصی نمی‌دهد؛ معمولاً چند روز طول می‌کشد.", [], f["today"] + timedelta(days=ASKED - f["asked_age"]))
    if f["indexed"]:
        if not f["updated"] or not index or index.get("fresh"):
            return None
        if asked:
            return waiting()
        late = (f["today"] - f["version"]).days >= PATIENCE
        return _say("todo" if late else "wait", "stale", "گوگل هنوز نسخهٔ تازه را ندیده", f"آخرین بازدید گوگل{_on(index)} بوده، پیش از به‌روزرسانی شما. تا دوباره نخواند، تغییرها اثری ندارند.", ["gsc", "links"], None if late else f["version"] + timedelta(days=PATIENCE))
    if index.get("error") and not index.get("state"):
        return _say("wait", "unread", "وضعیت ایندکس خوانده نشد", index["error"], ["check"])
    if not index:
        return _say("wait", "unchecked", "ایندکس هنوز بررسی نشده", "«بررسی الان» وضعیت این صفحه را از سرچ کنسول می‌پرسد.", ["check"])
    known = "گوگل آدرس را می‌شناسد ولی هنوز صفحه را نخوانده است." if index["state"] == "discovered" else "گوگل هنوز از وجود این صفحه خبر ندارد." if index["state"] == "unknown" else "گوگل صفحه را خوانده ولی ایندکس نکرده است." if index["state"] == "crawled" else f"وضعیت در سرچ کنسول: {index.get('coverage') or 'نامشخص'}."
    if f["undated"] and not asked and age < LATE:
        return _say("todo", "undated", "ایندکس نشده؛ تاریخ انتشار را بنویسید", f"{known} با تاریخ انتشار معلوم می‌شود این برای صفحهٔ تازه عادی است یا دیر شده.", ["date", "gsc"])
    if index["state"] == "crawled":
        if age < READ_AGAIN:
            return _say("wait", "crawled", "گوگل خوانده؛ هنوز تصمیم نگرفته", "صفحه خوانده شده ولی هنوز در نتیجه‌ها نیست. برای صفحهٔ چندروزه عادی است.", [], since + timedelta(days=READ_AGAIN))
        return _say("todo", "crawled", "گوگل خوانده ولی ایندکس نکرده", "درخواست دوباره معمولاً کمکی نمی‌کند. متن را مشخص‌تر و متفاوت از صفحه‌های مشابه کنید و از صفحه‌های مرتبط به آن لینک بدهید.", ["revise", "links"])
    if asked:
        return waiting()
    if age < PATIENCE:
        return _say("wait", "early", "منتظر گوگل", "ایندکس صفحهٔ تازه از چند روز تا چند هفته طول می‌کشد. اگر عجله دارید، در سرچ کنسول درخواست ایندکس بدهید.", ["gsc"], since + timedelta(days=PATIENCE))
    absent = " آدرسش در نقشهٔ سایت هم نیست؛ اضافه‌اش کنید." if f["in_map"] is False else ""
    if age < LATE:
        return _say("todo", "introduce", "به گوگل معرفی‌اش کنید", f"{known}{absent} درخواست ایندکس بدهید و از یک صفحهٔ پربازدید به آن لینک بدهید.", ["gsc", "links"])
    return _say("bad", "late", f"{age} روز گذشته و ایندکس نشده", f"{known}{absent} از چند صفحهٔ مرتبط و پربازدید لینک بدهید، بعد درخواست ایندکس را تکرار کنید.", ["links", "gsc"])


def _showing(f: dict) -> dict:
    now, main, age, since, position = f["numbers"], f["main"], f["age"], f["since"], f["position"]
    first = f"«{f['primary']}»" if f["primary"] else "عبارت اصلی"
    if now is None:
        return _say("wait", "unchecked", "ایندکس شده؛ عددها هنوز نیامده", "سرچ کنسول با حدود دو روز تأخیر عدد می‌دهد.", [])
    before = f["trend"]
    if before and before["before"] >= FALL_MIN and (nz.pct_change(before["now"], before["before"]) or 0) <= FALL:
        return _say("todo", "falling", "کلیک رو به افت است", f"{before['before']} کلیک در ۲۸ روز قبل و {before['now']} کلیک در ۲۸ روز اخیر.", ["review"])
    if f["effect"] == "bad":
        return _say("todo", "worse", "بعد از به‌روزرسانی بدتر شده", "کلیک این صفحه بیشتر از کل سایت افت کرده است. تغییرها را مرور کنید؛ اگر علت همان‌هاست، متن قبلی را برگردانید.", ["review", "content"])
    if age >= DECIDE and not now["clicks"] and (position is None or position > SECOND):
        return _say("todo", "decide", "وقت تصمیم است", f"بعد از {age} روز کلیکی نگرفته است. بازنویسی‌اش کنید یا در صفحهٔ قوی‌تری ادغام شود؛ اگر دیگر اولویت نیست، از پیگیری بردارید.", ["review", "revise"])
    if now["impressions"] < FEW:
        waited = f["indexed_age"] if f["indexed_age"] is not None else age
        if waited < LATE or age < SETTLE:
            title = "تازه دیده شده" if now["impressions"] else "ایندکس شده؛ منتظر اولین نمایش"
            return _say("wait", "quiet", title, f"{now['impressions']} نمایش؛ هنوز برای قضاوت کم است." if now["impressions"] else "چند هفته طول می‌کشد تا گوگل صفحه را برای عبارت‌ها امتحان کند.", [], since + timedelta(days=max(SETTLE, LATE)))
        cause = f"{first} جست‌وجو می‌شود ولی گوگل این صفحه را برایش نشان نمی‌دهد." if f["volume"] else f"شاید {first} کم جست‌وجو می‌شود؛ اول حجمش را در «کلمات کلیدی» ببینید."
        return _say("todo", "unseen", "ایندکس شده ولی دیده نمی‌شود", f"{cause} Title، H1 و پاراگراف اول را با عبارت اصلی هماهنگ کنید و لینک داخلی بدهید.", ["revise", "links"])
    rival = f["rival"]
    if rival and age >= LATE and (position is None or rival["position"] <= position - 1):
        mine = f"این صفحه در جایگاه {_place(position)}" if position is not None else "این صفحه دیده نمی‌شود"
        return _say("todo", "rival", "صفحهٔ دیگری از سایت جلوتر است", f"برای {first}، {_path(rival['url'], f)} در جایگاه {_place(rival['position'])} است و {mine}. یکی را مقصد اصلی کنید و از دیگری به آن لینک بدهید.", ["cannibal", "links"])
    if main and main["kind"] == "off":
        if age < SETTLE:
            return _say("wait", "off", "هنوز برای عبارت اصلی دیده نمی‌شود", f"گوگل فعلاً صفحه را برای «{main['keyword']}» امتحان می‌کند.", [], since + timedelta(days=SETTLE))
        return _say("todo", "off", "برای عبارت اصلی دیده نمی‌شود", f"گوگل این صفحه را بیشتر برای «{main['keyword']}» نشان می‌دهد، نه {first}. Title، H1 و پاراگراف اول را روی عبارت اصلی متمرکز کنید؛ یا اگر آن یکی مناسب‌تر است، عبارت اصلی را عوض کنید.", ["revise", "review"])
    if position is None:
        return _say("wait", "quiet", "دیده می‌شود؛ جایگاه هنوز معلوم نیست", "گوگل برای عبارت‌های این صفحه هنوز عدد کافی نداده است.", [])
    spot, extra = _place(position), f"، و {f['missing']} عبارت جاافتاده را به متن اضافه کنید" if f["missing"] else ""
    if position > FIRST:
        far = position > SECOND
        if age < (SETTLE if far else LATE):
            return _say("wait", "settling", "جایگاه هنوز تثبیت نشده", f"جایگاه {spot}. در چهار هفتهٔ اول بالا و پایین شدن عادی است.", ["links"], since + timedelta(days=SETTLE if far else LATE))
        if far:
            return _say("todo", "far", "هنوز از صفحهٔ دوم پایین‌تر است", f"جایگاه {spot} بعد از {age} روز. اول لینک داخلی بدهید{extra}؛ اگر رقابت سنگین است، رپورتاژ کمک می‌کند.", ["links", "revise", "reportage"])
        return _say("todo", "second", "در صفحهٔ دوم است", f"جایگاه {spot} با {now['impressions']} نمایش؛ نزدیک‌ترین فرصت همین است. لینک داخلی بدهید{extra}.", ["links", "revise", "reportage"])
    usual = nz.CURVE[max(1, min(10, round(position)))]
    if main and main["impressions"] >= CTR_MIN and main["ctr"] < usual * CTR_SHARE:
        return _say("todo", "ctr", "در صفحهٔ اول است ولی کم کلیک می‌گیرد", f"«{main['keyword']}» در جایگاه {spot} با {main['impressions']} نمایش، CTR {main['ctr']}٪ دارد؛ معمول این جایگاه حدود {usual}٪ است. Title و Meta را دقیق‌تر و جذاب‌تر کنید.", ["revise", "review"])
    if position <= TOP:
        return _say("good", "top", "در سه نتیجهٔ اول است", f"جایگاه {spot}. فعلاً فقط زیر نظر بماند.", [])
    return _say("good", "first", "به صفحهٔ اول رسید", f"جایگاه {spot}. برای سه نتیجهٔ اول، لینک داخلی بدهید{extra}.", ["links", *(["revise"] if f["missing"] else [])])


def wish(code: str, f: dict, missing: list[str]) -> str:
    """بازخورد آمادهٔ مدل برای اصلاح همان متن؛ کاربر پیش از فرستادن ویرایشش می‌کند."""
    name = f"«{f['primary']}»" if f["primary"] else "عبارت اصلی"
    keep = "بخش‌های درست، لینک‌ها و ساختار فعلی را نگه دار."
    asked = f"گوگل صفحه را برای این عبارت‌ها هم نشان می‌دهد ولی متن جواب روشنی به آن‌ها ندارد: {'، '.join(f'«{m}»' for m in missing)}. هر کدام را که به موضوع همین صفحه می‌خورد در یک بخش کوتاه یا پرسش و پاسخ جواب بده و بقیه را کنار بگذار." if missing else ""
    if code == "ctr" and f["main"]:
        return f"صفحه برای «{f['main']['keyword']}» در جایگاه {_place(f['position'])} است ولی CTR آن {f['main']['ctr']}٪ و کمتر از معمول است. فقط Title و Meta Description را بازنویسی کن: عبارت اصلی اول بیاید و یک مزیت مشخص و واقعی گفته شود. متن صفحه را عوض نکن."
    if code in ("crawled", "duplicate", "soft404"):
        return f"گوگل این صفحه را خوانده ولی ایندکس نکرده است. متن را مشخص‌تر و متفاوت‌تر کن: جواب مستقیم به {name} در همان ابتدا، جزئیات واقعی که در صفحه‌های مشابه سایت نیست، و حذف جمله‌های کلی و تکراری. اگر اطلاعات کارفرما لازم است، جایش را با [تکمیل شود: …] مشخص کن."
    if code in ("unseen", "off", "decide"):
        other = f" و فعلاً بیشتر برای «{f['main']['keyword']}» می‌آورد" if f["main"] and f["main"]["kind"] == "off" else ""
        return " ".join(filter(None, [f"گوگل این صفحه را برای {name} نشان نمی‌دهد{other}. Title، H1 و پاراگراف اول را روی {name} متمرکز کن و نیت جست‌وجوی آن را کامل جواب بده.", asked, keep]))
    if asked:
        return " ".join([f"این صفحه حالا در جایگاه {_place(f['position'])} است." if f["position"] is not None else "", asked, keep]).strip()
    return f"این صفحه برای {name} به تقویت نیاز دارد{' و در جایگاه ' + _place(f['position']) + ' است' if f['position'] is not None else ''}. جواب {name} را در ابتدای متن روشن‌تر کن، بخشی را که خواننده برای تصمیم لازم دارد و نیست اضافه کن و جمله‌های کلی را بردار. {keep}"
