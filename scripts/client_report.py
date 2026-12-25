"""گزارش کارفرما: یک صفحهٔ HTML مستقل و آمادهٔ چاپ به فارسی، آلمانی یا انگلیسی. مدل زبانی لازم ندارد.

عددها از همان دادهٔ داشبورد می‌آیند. خلاصه، کارهای انجام‌شده و قدم‌های بعدی خودکار پر می‌شوند و کاربر می‌تواند هر سه را بازنویسی کند؛
متن بازنویسی‌شده برای هر بازه و زبان جدا می‌ماند. ابزار علت تغییرها را حدس نمی‌زند.
"""
from __future__ import annotations

import base64
import html
import json
import math
import re
import threading
from datetime import date, timedelta
from pathlib import Path

import actions
import audit
import content
import followup
import normalize as nz
import ranks
import reportage
import sales
import schedule
import speed
import workspace as ws

FONT = Path(__file__).resolve().parent.parent / "app" / "static" / "fonts" / "Vazirmatn.woff2"
PARTS = ("summary", "chart", "sales", "ranks", "winners", "firsts", "losers", "speed", "work", "published", "results", "next")
TEXTS = ("summary", "work", "next")
ROWS, FIRST_MIN = 5, 10
PUBLISHED_ROWS, RANK_ROWS = 12, 12
RESULT_DAYS = 120
MAX_TEXT = 6000
_lock = threading.RLock()

WORDS = {
    "fa": {"title": "گزارش سئو", "versus": "در مقایسه با", "by": "تهیه‌کننده", "summary": "خلاصه", "chart": "کلیک روزانه از گوگل", "sales": "فروش و لید از جست‌وجوی گوگل", "visits": "بازدید", "orders": "سفارش", "leads": "لید و تماس", "revenue": "فروش", "wins": "فروش و لید", "rate": "نرخ تبدیل", "worth": "ارزش",
           "v_sales": "صفحه‌هایی که بیشترین سهم را داشتند:", "v_share": "{p} از {all} ثبت‌شده در کل سایت از جست‌وجوی گوگل آمده است.", "v_note": "عددهای این بخش از Google Analytics است و فروش به صفحه‌ای نسبت داده شده که بازدید از آن شروع شده. خریدار بدون رضایت کوکی یا خرید تلفنی در آن نیست.",
           "v_line": "جست‌وجوی گوگل {what} آورد{old}.", "and": " و ", "worth_of": "به ارزش", "now": "این دوره", "before": "دورهٔ قبل", "speed": "سرعت سایت برای کاربران", "p_lcp": "نمایش محتوای اصلی", "p_inp": "واکنش به لمس و کلیک", "p_cls": "جابه‌جایی صفحه", "p_metric": "سنجه", "p_good": "خوب", "p_mid": "جا برای بهتر شدن دارد", "p_poor": "ضعیف", "p_state": "وضعیت", "p_s": "{n} ثانیه", "p_ms": "{n} میلی‌ثانیه", "p_note": "کاربران واقعی Chrome در موبایل، ۲۸ روز تا {day}. سه‌چهارم بازدیدها همین عدد یا بهتر از آن را داشته‌اند.",
           "ranks": "رتبهٔ کلمه‌های هدف", "winners": "صفحه‌هایی که رشد کردند",
           "r_first": "{n} از {all} کلمهٔ هدف در صفحهٔ اول گوگل است{old}.", "r_old": " (دورهٔ قبل {n})", "r_clicks": "همهٔ این کلمه‌ها با هم {n} کلیک گرفتند{old}.", "r_top": "{n} کلمهٔ پرنمایش‌تر:", "r_none": "هنوز در نتیجه‌ها دیده نمی‌شود: {n} کلمه.", "r_only": "در این بخش فقط جست‌وجوهای {land} شمرده شده و در بقیهٔ گزارش همهٔ کشورها.", "unseen": "دیده نشد", "was": "قبلاً",
           "firsts": "عبارت‌هایی که به صفحهٔ اول گوگل رسیدند", "losers": "صفحه‌هایی که کلیک کمتری گرفتند", "work": "کارهای انجام‌شده", "published": "صفحه‌های تازه و نتیجهٔ آن‌ها", "live_on": "انتشار", "stage": "تا کجا رسیده", "rungs": followup.RUNGS, "results": "اثر کارهای قبلی", "next": "قدم‌های بعدی",
           "clicks": "کلیک", "impressions": "نمایش", "position": "میانگین جایگاه", "ctr": "نرخ کلیک", "page": "صفحه", "query": "عبارت", "change": "تغییر", "from": "از", "home": "صفحهٔ اصلی", "week": "کلیک هفتگی", "site": "کل سایت در همین مدت",
           "s_clicks": "سایت در این دوره {n} کلیک از جست‌وجوی گوگل گرفت؛ {change}.", "s_more": "{p} بیشتر از دورهٔ قبل", "s_less": "{p} کمتر از دورهٔ قبل", "s_same": "تقریباً برابر دورهٔ قبل", "s_new": "دورهٔ قبل کلیکی ثبت نشده بود",
           "s_seen": "{n} بار در نتیجه‌ها دیده شد و میانگین جایگاهش {pos} بود (دورهٔ قبل {old}).", "s_firsts": "{n} عبارت از صفحهٔ دوم به بعد، به صفحهٔ اول رسیدند.", "s_first": "یک عبارت از صفحهٔ دوم به بعد، به صفحهٔ اول رسید.", "link": "یک لینک داخلی اضافه شد", "links": "{n} لینک داخلی اضافه شد", "new_text": "محتوای تازه منتشر شد", "reportage": "رپورتاژ در {host}",
           "note": "عددها از Google Search Console هستند و فقط جست‌وجوی گوگل را نشان می‌دهند. گوگل بخشی از عبارت‌های کم‌تکرار را گزارش نمی‌کند. هم‌زمانی یک کار و یک تغییر به‌تنهایی علت را ثابت نمی‌کند؛ فصل، رقیب و به‌روزرسانی‌های گوگل هم اثر دارند.",
           "do": {"technical": "رفع مشکل فنی", "recover": "برگرداندن کلیک ازدست‌رفته", "title": "بهبود عنوان و توضیح نتیجه", "strengthen": "تقویت برای رسیدن به نتیجه‌های بالاتر", "cannibal": "رفع هم‌خوری صفحه‌ها", "content": "تکمیل محتوا", "create": "ساخت صفحه"}, "write": "محتوای صفحهٔ {name}", "cases": " ({n} مورد)",
           "tech": {"robots": "تنظیم robots.txt اصلاح شد", "host": "تنظیم HTTPS و آدرس اصلی سایت اصلاح شد", "errors": "خطاهای سرور و صفحه‌های ناموجود اصلاح شد", "redirects": "ریدایرکت آدرس‌های قدیمی اصلاح شد", "broken": "لینک‌های داخلی خراب اصلاح شد", "index": "مشکل ایندکس صفحه‌ها رفع شد", "canonical": "آدرس اصلی صفحه‌ها (canonical) اصلاح شد",
                    "map": "نقشهٔ سایت مرتب شد", "links": "به صفحه‌های کم‌لینک، لینک داخلی داده شد", "text": "صفحه‌های کم‌محتوا کامل یا ادغام شد", "titles": "عنوان و توضیح صفحه‌ها اصلاح شد", "schema": "دادهٔ ساختاریافته اصلاح شد", "images": "تصویرها و فایل‌ها اصلاح شد", "speed": "سرعت پاسخ سایت بهتر شد", "sp_images": "تصویرها برای باز شدن سریع‌تر صفحه سبک شد", "sp_server": "سرور و کش برای پاسخ سریع‌تر تنظیم شد", "sp_code": "کد قالب و افزونه‌ها برای سرعت اصلاح شد", "sp_hero": "نمایش تصویر اصلی صفحه‌ها جلو انداخته شد", "sp_layout": "جابه‌جایی صفحه هنگام باز شدن اصلاح شد"},
           "good": "بهتر از کل سایت", "bad": "پایین‌تر از کل سایت", "info": "هم‌سو با کل سایت"},
    "de": {"title": "SEO-Bericht", "versus": "im Vergleich zu", "by": "Erstellt von", "summary": "Zusammenfassung", "chart": "Klicks pro Tag aus der Google-Suche", "sales": "Umsatz und Anfragen aus der Google-Suche", "visits": "Sitzungen", "orders": "Bestellungen", "leads": "Anfragen", "revenue": "Umsatz", "wins": "Bestellungen und Anfragen", "rate": "Conversion-Rate", "worth": "Wert",
           "v_sales": "Einstiegsseiten mit dem größten Anteil:", "v_share": "{p} von {all} auf der gesamten Website kamen über die Suche.", "v_note": "Die Zahlen stammen aus Google Analytics. Bestellungen und Anfragen sind der Seite zugeordnet, auf der der Besuch begann. Besuche ohne Cookie-Einwilligung und telefonische Bestellungen fehlen.",
           "v_line": "Über die Google-Suche kamen {what}{old}.", "and": " und ", "worth_of": "im Wert von", "now": "Dieser Zeitraum", "before": "Vorheriger Zeitraum", "speed": "Ladezeit für echte Nutzer", "p_lcp": "Anzeige des Hauptinhalts (LCP)", "p_inp": "Reaktion auf Eingaben (INP)", "p_cls": "Layoutverschiebung (CLS)", "p_metric": "Messwert", "p_good": "gut", "p_mid": "verbesserungswürdig", "p_poor": "schlecht", "p_state": "Bewertung", "p_s": "{n} s", "p_ms": "{n} ms", "p_note": "Echte Chrome-Nutzer auf Mobilgeräten, 28 Tage bis {day}. Bei drei Vierteln der Besuche war der Wert gleich gut oder besser.",
           "ranks": "Positionen der wichtigsten Suchbegriffe", "winners": "Seiten mit mehr Klicks",
           "r_first": "Auf Seite 1 von Google: {n} von {all} Ziel-Suchbegriffen{old}.", "r_old": " (zuvor {n})", "r_clicks": "Alle Ziel-Suchbegriffe zusammen brachten {n} Klicks{old}.", "r_top": "Die {n} Suchbegriffe mit den meisten Impressionen:", "r_none": "Noch nicht in den Suchergebnissen: {n}.", "r_only": "Hier zählen nur Suchen aus {land}, im übrigen Bericht alle Länder.", "unseen": "nicht sichtbar", "was": "zuvor",
           "firsts": "Suchbegriffe, die es auf Seite 1 geschafft haben", "losers": "Seiten mit weniger Klicks", "work": "Erledigte Arbeiten", "published": "Neue Seiten und ihr Stand", "live_on": "Veröffentlicht", "stage": "Stand bei Google", "rungs": ("Veröffentlicht", "Indexiert", "In den Suchergebnissen", "Seite 1", "Top 3"), "results": "Wirkung früherer Arbeiten", "next": "Nächste Schritte",
           "clicks": "Klicks", "impressions": "Impressionen", "position": "Ø Position", "ctr": "Klickrate", "page": "Seite", "query": "Suchbegriff", "change": "Veränderung", "from": "von", "home": "Startseite", "week": "Klicks pro Woche", "site": "Gesamte Website im selben Zeitraum",
           "s_clicks": "Die Website erhielt in diesem Zeitraum {n} Klicks aus der Google-Suche, {change}.", "s_more": "{p} mehr als im vorherigen Zeitraum", "s_less": "{p} weniger als im vorherigen Zeitraum", "s_same": "etwa so viele wie im vorherigen Zeitraum", "s_new": "im vorherigen Zeitraum gab es keine Klicks",
           "s_seen": "Sie erschien {n}-mal in den Suchergebnissen, die durchschnittliche Position lag bei {pos} (zuvor {old}).", "s_firsts": "{n} Suchbegriffe sind von Seite 2 oder tiefer auf Seite 1 gestiegen.", "s_first": "Ein Suchbegriff ist von Seite 2 oder tiefer auf Seite 1 gestiegen.", "link": "Ein interner Link ergänzt", "links": "{n} interne Links ergänzt", "new_text": "Neuer Inhalt veröffentlicht", "reportage": "Fachbeitrag auf {host}",
           "note": "Die Zahlen stammen aus der Google Search Console und zeigen nur die Google-Suche. Google weist einen Teil der seltenen Suchanfragen nicht aus. Dass eine Arbeit und eine Veränderung zeitlich zusammenfallen, beweist noch keine Ursache; auch Saison, Wettbewerb und Google-Updates wirken mit.",
           "do": {"technical": "Technisches Problem beheben", "recover": "Verlorene Klicks zurückholen", "title": "Titel und Beschreibung verbessern", "strengthen": "Für bessere Positionen ausbauen", "cannibal": "Überschneidung von Seiten auflösen", "content": "Inhalt ergänzen", "create": "Seite erstellen"}, "write": "Inhalt für die Seite {name}", "cases": " ({n} Fälle)",
           "tech": {"robots": "robots.txt korrigiert", "host": "HTTPS und Weiterleitung auf die Hauptadresse korrigiert", "errors": "Serverfehler und Fehlerseiten korrigiert", "redirects": "Weiterleitungen alter Adressen korrigiert", "broken": "Fehlerhafte interne Links korrigiert", "index": "Indexierungsprobleme behoben", "canonical": "Kanonische URLs korrigiert",
                    "map": "XML-Sitemap bereinigt", "links": "Wenig verlinkte Seiten intern verlinkt", "text": "Inhaltsarme Seiten ergänzt oder zusammengelegt", "titles": "Seitentitel und Beschreibungen überarbeitet", "schema": "Strukturierte Daten korrigiert", "images": "Bilder und Dateien korrigiert", "speed": "Antwortzeit der Website verbessert", "sp_images": "Bilder für schnellere Ladezeiten verkleinert", "sp_server": "Server und Cache für schnellere Antworten eingestellt", "sp_code": "Code von Theme und Plugins für die Ladezeit überarbeitet", "sp_hero": "Hauptbilder werden früher geladen", "sp_layout": "Springende Seitenelemente beim Laden korrigiert"},
           "good": "besser als die gesamte Website", "bad": "schwächer als die gesamte Website", "info": "im Rahmen der gesamten Website"},
    "en": {"title": "SEO report", "versus": "compared with", "by": "Prepared by", "summary": "Summary", "chart": "Daily clicks from Google Search", "sales": "Sales and leads from Google Search", "visits": "Sessions", "orders": "Orders", "leads": "Leads", "revenue": "Revenue", "wins": "Orders and leads", "rate": "Conversion rate", "worth": "Value",
           "v_sales": "Landing pages that contributed most:", "v_share": "{p} of all {all} recorded on the site came from search.", "v_note": "These figures come from Google Analytics. Orders and leads are credited to the page where the visit began. Visits without cookie consent and phone orders are not included.",
           "v_line": "Google Search brought {what}{old}.", "and": " and ", "worth_of": "worth", "now": "This period", "before": "Previous period", "speed": "Page speed for real users", "p_lcp": "Main content shown (LCP)", "p_inp": "Response to taps and clicks (INP)", "p_cls": "Layout movement (CLS)", "p_metric": "Measure", "p_good": "good", "p_mid": "needs improvement", "p_poor": "poor", "p_state": "Rating", "p_s": "{n} s", "p_ms": "{n} ms", "p_note": "Real Chrome users on mobile, 28 days to {day}. Three quarters of visits were this fast or faster.",
           "ranks": "Target keyword positions", "winners": "Pages that gained clicks",
           "r_first": "On page one of Google: {n} of {all} target keywords{old}.", "r_old": " (previously {n})", "r_clicks": "All target keywords together brought {n} clicks{old}.", "r_top": "The {n} keywords with the most impressions:", "r_none": "Not in the search results yet: {n}.", "r_only": "Only searches from {land} count here; the rest of the report covers all countries.", "unseen": "not visible", "was": "was",
           "firsts": "Search terms that reached page one", "losers": "Pages that lost clicks", "work": "Work completed", "published": "New pages and how they are doing", "live_on": "Published", "stage": "Status in Google", "rungs": ("Published", "Indexed", "Appearing in results", "Page one", "Top three"), "results": "Effect of earlier work", "next": "Next steps",
           "clicks": "Clicks", "impressions": "Impressions", "position": "Average position", "ctr": "Click-through rate", "page": "Page", "query": "Search term", "change": "Change", "from": "from", "home": "Home page", "week": "Clicks per week", "site": "Whole site over the same time",
           "s_clicks": "The site received {n} clicks from Google Search in this period, {change}.", "s_more": "{p} more than in the previous period", "s_less": "{p} fewer than in the previous period", "s_same": "about the same as in the previous period", "s_new": "with none recorded in the previous period",
           "s_seen": "It appeared {n} times in search results at an average position of {pos} (previously {old}).", "s_firsts": "{n} search terms moved up to page one.", "s_first": "One search term moved up to page one.", "link": "One internal link added", "links": "{n} internal links added", "new_text": "New content published", "reportage": "Sponsored article on {host}",
           "note": "Figures come from Google Search Console and cover Google Search only. Google does not report some rare queries. Work and a change happening at the same time does not prove a cause; season, competitors and Google updates also play a part.",
           "do": {"technical": "Fix a technical problem", "recover": "Win back lost clicks", "title": "Improve title and description", "strengthen": "Strengthen for higher positions", "cannibal": "Resolve overlapping pages", "content": "Complete the content", "create": "Create the page"}, "write": "Content for the page {name}", "cases": " ({n} cases)",
           "tech": {"robots": "robots.txt corrected", "host": "HTTPS and main-address redirects corrected", "errors": "Server errors and error pages corrected", "redirects": "Redirects from old addresses corrected", "broken": "Broken internal links repaired", "index": "Indexing problems resolved", "canonical": "Canonical URLs corrected",
                    "map": "XML sitemap cleaned up", "links": "Internal links added to poorly linked pages", "text": "Thin pages expanded or merged", "titles": "Page titles and descriptions revised", "schema": "Structured data corrected", "images": "Images and files corrected", "speed": "Site response time improved", "sp_images": "Images made lighter so pages load faster", "sp_server": "Server and cache tuned for faster responses", "sp_code": "Theme and plugin code revised for speed", "sp_hero": "Main images now load earlier", "sp_layout": "Page movement during loading corrected"},
           "good": "better than the whole site", "bad": "weaker than the whole site", "info": "in line with the whole site"},
}
MONTHS = {"fa": "فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند".split(), "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split(),
          "en": "January February March April May June July August September October November December".split()}


# ---------- قالب عدد و تاریخ ----------

def number(value, lang: str, places: int = 0) -> str:
    if value is None:
        return "–"
    text = f"{value:,.{places}f}"
    if places:
        text = text.rstrip("0").rstrip(".")
    if lang == "de":
        return text.translate(str.maketrans(",.", ".,"))
    return text.translate(str.maketrans("0123456789,.", "۰۱۲۳۴۵۶۷۸۹٬٫")) if lang == "fa" else text


def percent(value, lang: str, places: int = 0) -> str:
    return number(value, lang, places) + {"fa": "٪", "de": " %", "en": "%"}[lang]


CURRENCY = {"fa": {"TOMAN": "تومان", "IRR": "ریال", "EUR": "یورو", "USD": "دلار"}, "de": {"TOMAN": "Toman", "EUR": "€"}, "en": {"TOMAN": "Toman"}}
BIG = {"fa": ("میلیون", "میلیارد"), "de": ("Mio.", "Mrd."), "en": ("million", "billion")}


def money(value, lang: str, unit: str) -> str:
    """مبلغ بزرگ گرد و با واژه می‌آید؛ «۱۲٫۵ میلیون تومان»."""
    scale, word = (1e9, BIG[lang][1]) if abs(value) >= 1e9 else (1e6, BIG[lang][0]) if abs(value) >= 1e6 else (1, "")
    text = number(value / scale, lang, 1 if word else 0)
    return " ".join(filter(None, (text, word, CURRENCY[lang].get(unit, unit))))


def signed(value, lang: str, places: int = 0, pct: bool = False) -> str:
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return sign + (percent if pct else number)(abs(value), lang, places)


def day(iso: str, lang: str, year: bool = False) -> str:
    y, m, d = map(int, (schedule.jalali(iso) if lang == "fa" else iso.replace("-", "/")).split("/"))
    plain = lambda n: number(n, lang).translate(str.maketrans("", "", ".,٬"))
    name, end = MONTHS[lang][m - 1], f" {plain(y)}" if year else ""
    return f"{plain(d)}. {name}{end}" if lang == "de" else f"{plain(d)} {name}{end}"


def span(pair: list[str], lang: str) -> str:
    return f"{day(pair[0], lang)} {dict(fa='تا', de='bis', en='to')[lang]} {day(pair[1], lang, True)}"


# ---------- تنظیم و متن‌ها ----------

def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "report.json"
    return {"by": "", "hide": [], "texts": {}, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def save(slug: str, given: dict) -> dict:
    """متنی که با نسخهٔ خودکار یکی باشد ذخیره نمی‌شود، تا با دادهٔ تازه عوض شود."""
    lang = _lang(slug, given.get("lang"))
    data = nz.build_dashboard(slug, str(given.get("view") or ""))
    if not data["view"]:
        raise ws.WorkspaceError("هنوز داده‌ای برای گزارش نیست.")
    ready, key = drafts(slug, data, lang), f"{data['view']['id']}|{lang}"
    with _lock:
        saved = load(slug)
        if "by" in given:
            saved["by"] = str(given["by"] or "").strip()[:120]
        if isinstance(given.get("hide"), list):
            saved["hide"] = [p for p in PARTS if p in given["hide"]]
        texts = saved["texts"].setdefault(key, {})
        for name in TEXTS:
            if name in given:
                text = str(given[name] or "").strip()[:MAX_TEXT]
                texts.pop(name, None)
                if text != ready[name].strip():
                    texts[name] = text
        if not texts:
            del saved["texts"][key]
        ws.write_text(ws.project_dir(slug) / "report.json", json.dumps(saved, ensure_ascii=False, indent=1) + "\n")
    return {"ok": True}


def _lang(slug: str, lang) -> str:
    lang = str(lang or "") or ws.load_project(slug)["language"]
    if lang not in WORDS:
        raise ws.WorkspaceError("زبان گزارش شناخته نشد.")
    return lang


def firsts(data: dict) -> list[dict]:
    """عبارت‌هایی که از پایین‌تر از ۱۰ به صفحهٔ اول رسیده‌اند؛ عبارت کم‌نمایش حساب نمی‌شود."""
    rows = {r["label"]: r for name in ("winners", "losers", "new") for r in data["queries"][name]}
    return sorted((r for r in rows.values() if r["pos_cur"] and r["pos_prev"] and r["pos_prev"] > 10.5 >= r["pos_cur"] and r["impr_cur"] >= FIRST_MIN), key=lambda r: -r["impr_cur"])


def targets(slug: str, data: dict) -> dict | None:
    """کلمه‌های هدف در همین دو دوره. دوره‌ای که سرچ کنسول در آن داده ندارد به کارفرما افت رتبه نشان داده نمی‌شود."""
    found = ranks.compare(slug, data["view"]["current"], data["view"]["previous"]) if data["view"] else None
    return found if found and found["rows"] and found["quiet"] != "now" else None


def _first(found: dict, lang: str) -> str:
    return WORDS[lang]["r_first"].format(n=number(ranks.first_page(found["now"]), lang), all=number(len(found["rows"]), lang), old=_was(ranks.first_page(found["before"]), lang))


def _was(before: int | None, lang: str) -> str:
    return "" if before is None else WORDS[lang]["r_old"].format(n=number(before, lang))


def _low(text: str, lang: str) -> str:
    return text.lower() if lang == "en" else text


def _sold(found: dict, lang: str) -> str:
    """یک جملهٔ خلاصه: چند سفارش، چه مبلغی و چند لید؛ فقط چیزی که واقعاً ثبت شده."""
    w = WORDS[lang]

    def say(m: dict) -> str:
        count = lambda key: f"{number(m[key], lang)} {_low(w[key], lang)}"
        parts = [count("orders") + (f" {w['worth_of']} {money(m['revenue'], lang, found['unit'])}" if m["revenue"] else "")] * bool(m["orders"]) + [money(m["revenue"], lang, found["unit"])] * bool(m["revenue"] and not m["orders"]) + [count("leads")] * bool(m["leads"])
        return w["and"].join(parts)
    now, before = say(found["totals"]["now"]), say(found["totals"]["before"])
    return w["v_line"].format(what=now or f"{number(0, lang)} {_low(w['wins'], lang)}", old=w["r_old"].format(n=before) if before else "")


def _path(url: str, data: dict, lang: str) -> str:
    path = nz.short_page(url, data["project"]["site_url"])
    return WORDS[lang]["home"] if path in ("", "/") else f"\u2066{path}\u2069"  # مسیر وسط متن راست‌به‌چپ به هم نمی‌ریزد


def _note(text: str, lang: str) -> str:
    """یادداشت‌های خودکار ابزار ترجمه دارند؛ نوشتهٔ خود کاربر همان‌طور می‌ماند."""
    text = text.replace("محتوای تازه از همین ابزار منتشر شد", WORDS[lang]["new_text"])
    return re.sub(r"(\d+) لینک داخلی اضافه شد", lambda m: WORDS[lang]["link"] if m[1] == "1" else WORDS[lang]["links"].format(n=number(int(m[1]), lang)), text)


def drafts(slug: str, data: dict, lang: str) -> dict:
    """متن خودکار سه بخش قابل ویرایش؛ هر سطر یک مورد."""
    w, totals = WORDS[lang], data["totals"]
    lines = []
    if totals:
        now, before = totals["current"], totals["previous"]
        pct = nz.pct_change(now["clicks"], before["clicks"])
        change = w["s_new"] if pct is None else w["s_same"] if abs(pct) < 1 else w["s_more" if pct > 0 else "s_less"].format(p=percent(abs(pct), lang))
        lines.append(w["s_clicks"].format(n=number(now["clicks"], lang), change=change))
        lines.append(w["s_seen"].format(n=number(now["impressions"], lang), pos=number(now["position"], lang, 1), old=number(before["position"], lang, 1)))
        if risen := len(firsts(data)):
            lines.append(w["s_first"] if risen == 1 else w["s_firsts"].format(n=number(risen, lang)))
        if aimed := targets(slug, data):
            lines.append(_first(aimed, lang))
        if sold := sales.summary(slug, data["view"]["current"], data["view"]["previous"]):
            lines.append(_sold(sold, lang))
    kept = actions.load(slug)
    since = data["view"]["current"][0] if data["view"] else ""
    work = [(i["done_at"], f"{_path(i['url'], data, lang)}: {_note(i['note'], lang) or '، '.join(w['do'][k] for k in i.get('kinds', []) if k in w['do']) or w['do']['content']}") for i in kept.values() if i["status"] == "done" and i["done_at"] >= since]
    for entry in reportage.load(slug)["items"]:
        work += [(m["published_at"], w["reportage"].format(host=m["host"])) for m in entry.get("media", []) if m.get("published") and m.get("published_at", "") >= since]
    work += [(r["at"], w["tech"][r["work"]] + (w["cases"].format(n=number(r["count"], lang)) if r["count"] > 1 else "")) for r in audit.fixed(slug, since)]
    work += [(r["at"], w["tech"][f"sp_{r['work']}"]) for r in speed.fixed(slug, since)]
    todo = [i for i in actions.suggest(slug, data) if kept.get(i["id"], {}).get("status", "todo") in ("todo", "doing")]
    todo.sort(key=lambda i: kept.get(i["id"], {}).get("status") != "doing")
    steps = [f"{_path(i['url'], data, lang)}: {w['do'][i['kinds'][0]]}" for i in todo[:3]]
    try:
        plan = schedule.view(slug)["tracks"]
    except ws.WorkspaceError:
        plan = {}
    soon = sorted((r for rows in plan.values() for r in rows if r["state"] != "live" and r["date"]), key=lambda r: r["date"])
    steps += [w["write"].format(name=f"«{r['title']}»" if lang == "fa" else f"„{r['title']}“" if lang == "de" else f"“{r['title']}”") for r in soon[:2]]
    return {"summary": "\n".join(lines), "work": "\n".join(f"{day(at, lang)}: {text}" for at, text in sorted(work)), "next": "\n".join(steps)}


# ---------- صفحه ----------

def _results(slug: str, lang: str, data: dict, today: date | None = None) -> list[dict]:
    after = ((today or date.today()) - timedelta(days=RESULT_DAYS)).isoformat()
    out = []
    for item in actions.load(slug).values():
        if item["status"] == "done" and item.get("impact") and item["done_at"] >= after:
            v = actions.verdict(item["impact"])
            if v["page_pct"] is not None and "کافی نیست" not in v["text"]:
                out.append({"page": _path(item["url"], data, lang), "note": _note(item["note"], lang), "at": item["done_at"], **v})
    return sorted(out, key=lambda r: ({"good": 0, "info": 1, "bad": 2}[r["level"]], -(r["page_pct"] or 0)))[:ROWS]


def _published(slug: str, data: dict, lang: str) -> list[list]:
    """صفحه‌هایی که در چهار ماه اخیر منتشر شده‌اند، بهترین نتیجه اول. وضعیت امروز است، پس فقط در تازه‌ترین دوره می‌آید."""
    if data["view"]["id"] != data["views"][0]["id"]:
        return []
    found = followup.view(slug)
    after = (date.fromisoformat(found["today"]) - timedelta(days=RESULT_DAYS)).isoformat()
    rows = sorted((r for r in found["rows"] if r["there"] and r["since"] >= after), key=lambda r: (-r["rung"], -(r["numbers"] or {}).get("clicks", 0), r["since"]))
    return [[_path(r["url"], data, lang), day(r["since"], lang) if r["about"] in ("", "seen") else "–", WORDS[lang]["rungs"][r["rung"]], number(r["position"], lang, 1) if r["rung"] > 1 else "–", number((r["numbers"] or {}).get("clicks"), lang)] for r in rows[:PUBLISHED_ROWS]]


def _nice(value: float) -> int:
    step = 10 ** (len(str(int(max(value, 1)))) - 1)
    return next(m * step for m in (1, 2, 4, 5, 8, 10) if m * step >= value) if value > 4 else 4


def _chart(data: dict, lang: str) -> str:
    """کلیک روزانه: دورهٔ فعلی پررنگ، دورهٔ قبل خاکستری، روز به روز روی هم؛ زمان از چپ به راست."""
    rows = [sorted(data["daily"][k], key=lambda r: r["date"]) for k in ("current", "previous")]
    if len(rows[0]) < 7:
        return ""
    wide, high, left, right, top, bottom = 760, 210, 46, 8, 12, 26
    count, most = max(map(len, rows)), _nice(max(r["clicks"] for part in rows for r in part))
    x = lambda i: left + i * (wide - left - right) / max(1, count - 1)
    y = lambda v: high - bottom - v * (high - top - bottom) / most
    line = lambda part: "".join(f"{'L' if i else 'M'}{x(i):.1f} {y(r['clicks']):.1f}" for i, r in enumerate(part))
    out = [f'<svg viewBox="0 0 {wide} {high}" role="img" aria-label="{html.escape(WORDS[lang]["chart"])}">']
    for part in (0, 0.5, 1):
        out.append(f'<line x1="{left}" x2="{wide - right}" y1="{y(most * part):.1f}" y2="{y(most * part):.1f}" class="grid"/><text x="{left - 8}" y="{y(most * part) + 4:.1f}" text-anchor="end">{number(most * part, lang)}</text>')
    step = -(-len(rows[0]) // 5)
    out += _ticks(rows[0], x, high, step, lang)
    out.append(f'<path d="{line(rows[1])}" class="old"/><path d="{line(rows[0])}" class="new"/>')
    w = WORDS[lang]
    return "".join(out) + "</svg>" + f'<p class="legend"><i class="new"></i>{w["now"]} <i class="old"></i>{w["before"]}</p>'


def _ticks(rows: list[dict], x, high: int, step: int, lang: str) -> list[str]:
    way = ' direction="rtl"' if lang == "fa" else ""
    return [f'<text x="{x(i):.1f}" y="{high - 5}" text-anchor="middle"{way}>{day(rows[i]["date"], lang)}</text>' for i in range(0, len(rows) - step // 2, step)]


STYLE = """:root{--ink:#1b1a17;--soft:#605e57;--line:#e5e3dd;--accent:#5f5b16;--old:#8f8b7e;--up:#36713a;--down:#a93a24}*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:15px/1.75 Vazirmatn,"Segoe UI",Tahoma,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
main{max-width:800px;margin:0 auto;padding:44px 20px 32px}h1{font-size:30px;line-height:1.35;margin:0}h2{font-size:17px;margin:0 0 .5rem}p{margin:0 0 .35rem}bdi.num{unicode-bidi:isolate}
header{border-bottom:3px solid var(--accent);padding-bottom:18px;margin-bottom:26px;display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap}header p{color:var(--soft);margin:0}.by{text-align:end}
section{margin:0 0 30px;break-inside:avoid}.long{break-inside:auto}h2,.long>p,thead{break-after:avoid}tr{break-inside:avoid}.long tr:nth-child(-n+2){break-after:avoid}.after{break-before:avoid}.figures{display:grid;grid-template-columns:repeat(4,1fr);gap:0;border-block:1px solid var(--line);margin-bottom:30px}.figures.sold{margin-bottom:14px}.figures.sold strong{font-size:21px}.figures div{padding:14px 16px 12px 0;padding-inline:0 16px}
.figures div+div{border-inline-start:1px solid var(--line);padding-inline-start:16px}.figures span{color:var(--soft);font-size:13px;display:block}.figures strong{font-size:27px;line-height:1.35;display:block}.figures small{color:var(--soft);font-size:12.5px}
.up{color:var(--up)}.down{color:var(--down)}table{width:100%;border-collapse:collapse}th{font-weight:500;color:var(--soft);font-size:13px;text-align:start;padding:4px 0}td{border-top:1px solid var(--line);padding:7px 0;vertical-align:top;overflow-wrap:anywhere}
th.n,td.n{text-align:end;white-space:nowrap;padding-inline-start:18px}.url{unicode-bidi:isolate}.after{color:var(--soft);margin-top:.5rem}ul,ol{margin:0;padding-inline-start:1.3em}li{margin:.2rem 0}li small,td small{color:var(--soft)}
svg{width:100%;height:auto;display:block;direction:ltr}svg text{font:12px Vazirmatn,"Segoe UI",Tahoma,sans-serif;fill:var(--soft)}.grid{stroke:var(--line)}path{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
path.new{stroke:var(--accent)}path.old{stroke:var(--old)}.legend{color:var(--soft);font-size:13px;margin-top:6px}.legend i{display:inline-block;width:18px;height:3px;border-radius:2px;vertical-align:middle;margin-inline:0 6px}.legend i+i,.legend i.old{margin-inline-start:16px}
i.new{background:var(--accent)}i.old{background:var(--old)}.note{color:var(--soft);font-size:12.5px;border-top:1px solid var(--line);padding-top:14px}
@media(max-width:560px){main{padding:26px 16px}.figures{grid-template-columns:1fr 1fr}.figures div:nth-child(3){border-inline-start:0;padding-inline-start:0}.figures div:nth-child(n+3){border-top:1px solid var(--line)}h1{font-size:25px}}
@page{size:A4;margin:14mm 13mm}@media print{main{padding:0;max-width:none}}"""


def render(slug: str, view: str = "", lang: str = "", embed: bool = False) -> tuple[str, dict]:
    lang = _lang(slug, lang)
    data = nz.build_dashboard(slug, view)
    if not data["view"] or not data["totals"]:
        raise ws.WorkspaceError("برای گزارش، مقایسهٔ دو دوره لازم است. از «داده‌ها» دادهٔ سرچ کنسول را بگیرید.")
    w, saved, esc = WORDS[lang], load(slug), html.escape
    ready = drafts(slug, data, lang)
    texts = {**ready, **saved["texts"].get(f"{data['view']['id']}|{lang}", {})}
    show = lambda part: part not in saved["hide"]
    now, before = data["totals"]["current"], data["totals"]["previous"]

    def moved(value, good: bool = True, places: int = 0, pct: bool = False) -> str:
        cls = "" if not value else " up" if (value > 0) == good else " down"
        return f'<bdi class="num{cls}">{signed(value, lang, places, pct)}</bdi>'

    def figure(key: str, good: bool = True, places: int = 0, pct: bool = False) -> str:
        a, b = now[key], before[key]
        change = None if a is None or b is None else nz.pct_change(a, b) if key in ("clicks", "impressions") else round(a - b, places)
        first = percent(a, lang, places) if pct else number(a, lang, places)
        return f'<div><span>{w[key]}</span><strong>{first}</strong><small>{moved(change, good, places if key not in ("clicks", "impressions") else 0, key in ("clicks", "impressions")) if change is not None else ""} {w["from"]} {percent(b, lang, places) if pct else number(b, lang, places)}</small></div>'

    def table(head: list, rows: list[list]) -> str:
        def line(tag: str, row: list) -> str:
            return "<tr>" + "".join(f'<{tag}{" class=n" if i else ""}>{c}</{tag}>' for i, c in enumerate(row)) + "</tr>"
        return "<table><thead>" + line("th", head) + "</thead><tbody>" + "".join(line("td", row) for row in rows) + "</tbody></table>"

    def result(row: dict) -> list[str]:
        note = f"<br><small>{esc(row['note'])}</small>" if row["note"] else ""
        weekly = [number(v, lang, 1) for v in row["clicks"]]
        return [f'<bdi class="url">{esc(row["page"])}</bdi>{note}', f'<bdi>{weekly[1]}</bdi> <small>{w["was"]} {weekly[0]}</small>', f'{moved(row["page_pct"], pct=True)}<br><small>{w[row["level"]]}</small>']

    def aims(found: dict | None) -> str:
        if not found:
            return ""
        spot = lambda m: number(m["position"], lang, 1) if m["impressions"] else w["unseen"]
        old = lambda r: f' <small>{w["was"]} {spot(r["before"])}</small>' if found["before"] else ""
        cls = lambda r: {"up": " up", "new": " up", "down": " down", "lost": " down"}.get(r["move"], "")
        seen = [r for r in found["rows"] if r["now"]["impressions"] or found["before"] and r["before"]["impressions"]]
        rows = [[f'<bdi>{esc(r["keyword"])}</bdi>', f'<bdi class="num{cls(r)}">{spot(r["now"])}</bdi>{old(r)}', number(r["now"]["impressions"], lang), number(r["now"]["clicks"], lang)] for r in seen[:RANK_ROWS]]
        missing = len(found["rows"]) - len(seen)
        after = [w["r_none"].format(n=number(missing, lang))] * bool(missing) + [w["r_only"].format(land=ranks.lands(found["only"], lang))] * bool(found["only"])
        clicks = w["r_clicks"].format(n=number(found["clicks"]["now"], lang), old=_was(found["clicks"]["before"], lang))
        return f'<p>{_first(found, lang)} {clicks}{" " + w["r_top"].format(n=number(RANK_ROWS, lang)) if len(seen) > RANK_ROWS else ""}</p>' + (table([w["query"], w["position"], w["impressions"], w["clicks"]], rows) if rows else "") + (f'<p class="after">{" ".join(after)}</p>' if after else "")

    def sold(found: dict | None) -> str:
        if not found:
            return ""
        a, b = found["totals"]["now"], found["totals"]["before"]
        cash = lambda v: money(v, lang, found["unit"])
        rate = lambda m: 100 * m["wins"] / m["sessions"] if m["sessions"] else 0
        old = lambda text: f'{w["from"]} {text}'

        def cell(name: str, now_, was_, show=lambda v: number(v, lang)) -> str:
            pct = math.floor(100 * (now_ - was_) / was_ + 0.5) if was_ else None
            return f'<div><span>{w[name]}</span><strong>{show(now_)}</strong><small>{moved(pct, pct=True) if pct is not None else ""} {old(show(was_)) if was_ else ""}</small></div>'
        used = [cell("visits", a["sessions"], b["sessions"])]
        if a["orders"] or b["orders"]:
            used.append(cell("orders", a["orders"], b["orders"]))
        if a["revenue"] or b["revenue"]:
            used.append(cell("revenue", a["revenue"], b["revenue"], cash))
        if a["leads"] or b["leads"]:
            used.append(cell("leads", a["leads"], b["leads"]))
        if len(used) < 4:
            used.append(cell("rate", rate(a), rate(b), lambda v: percent(v, lang, 2)))
        coin = found["main"] == "value"
        rows = [[f'<bdi class="url">{esc(_path(r["url"], data, lang))}</bdi>', number(r["now"]["sessions"], lang), f'{number(r["now"]["wins"], lang)} <small>{w["was"]} {number(r["before"]["wins"], lang)}</small>', *([cash(r["now"]["value"])] if coin else [])] for r in found["rows"]]
        whole = found["all"]["now"]["wins"]
        share = f'<p class="after">{w["v_share"].format(p=percent(100 * a["wins"] / whole, lang), all=number(whole, lang) + " " + _low(w["wins"], lang))}</p>' if found["ga4"] and whole > a["wins"] else ""
        return f'<div class="figures sold">{"".join(used)}</div>' + (f'<p>{w["v_sales"]}</p>' + table([w["page"], w["visits"], w["wins"], *([w["worth"]] if coin else [])], rows) if rows else "") + share + f'<p class="after"><small>{w["v_note"]}</small></p>'

    def quick(found: dict | None) -> str:
        if not found:
            return ""
        show_ = lambda k, v: "–" if v is None else f"<bdi>{number(v, lang, 2)}</bdi>" if k == "cls" else w["p_ms"].format(n=number(v, lang)) if v < 950 else w["p_s"].format(n=number(v / 1000, lang, 1))
        rows = [[w[f"p_{r['id']}"], show_(r["id"], r["now"]) + (f' <small>{w["was"]} {show_(r["id"], r["before"])}</small>' if r["before"] is not None else ""), w[f"p_{r['grade']}"]] for r in found["rows"]]
        return table([w["p_metric"], w["now"], w["p_state"]], rows) + f'<p class="after"><small>{w["p_note"].format(day=day(found["date"], lang))}</small></p>'

    def block(name: str, body: str, long: bool = False) -> str:
        return f'<section{" class=long" if long else ""}><h2>{w[name]}</h2>{body}</section>' if show(name) and body else ""
    lines = lambda text: [esc(t.strip().lstrip("-•* ")) for t in text.splitlines() if t.strip()]
    bullets = lambda text: f"<ul>{''.join(f'<li>{t}</li>' for t in lines(text))}</ul>" if lines(text) else ""
    page = lambda r: f'<bdi class="url">{esc(_path(r["url"], data, lang))}</bdi>'
    pages = lambda rows: table([w["page"], w["clicks"], w["change"]], [[page(r), number(r["clicks_cur"], lang), moved(r["clicks_delta"])] for r in rows[:ROWS]]) if rows else ""
    risen = firsts(data)
    results, fresh = _results(slug, lang, data), _published(slug, data, lang)
    body = [
        f'<header><div><h1>{w["title"]}{"، " if lang == "fa" else ": "}{esc(data["project"]["name"])}</h1><p>{span(data["view"]["current"], lang)}{"، " if lang == "fa" else ", "}{w["versus"]} {span(data["view"]["previous"], lang)}</p></div>'
        + (f'<p class="by">{w["by"]}: {esc(saved["by"])}</p>' if saved["by"] else "") + "</header>",
        block("summary", "".join(f"<p>{t}</p>" for t in lines(texts["summary"])), True),
        f'<div class="figures">{figure("clicks")}{figure("impressions")}{figure("position", False, 1)}{figure("ctr", True, 2, True)}</div>',
        block("chart", _chart(data, lang)),
        block("sales", sold(sales.summary(slug, data["view"]["current"], data["view"]["previous"])), True),
        block("ranks", aims(targets(slug, data)), True),
        block("winners", pages([r for r in data["pages"]["winners"] if r["clicks_delta"] > 0])),
        block("firsts", table([w["query"], w["impressions"], w["position"]], [[f'<bdi>{esc(r["label"])}</bdi>', number(r["impr_cur"], lang), f'{number(r["pos_cur"], lang, 1)} <small>{w["was"]} {number(r["pos_prev"], lang, 1)}</small>'] for r in risen[:ROWS + 3]]) if risen else ""),
        block("losers", pages([r for r in data["pages"]["losers"] if r["clicks_delta"] < 0])),
        block("speed", quick(speed.summary(slug, data["view"]["current"][1], data["view"]["previous"][1]))),
        block("work", bullets(texts["work"]), True),
        block("published", table([w["page"], w["live_on"], w["stage"], w["position"], w["clicks"]], [[f'<bdi class="url">{esc(row[0])}</bdi>', *map(esc, row[1:])] for row in fresh]) if fresh else "", True),
        block("results", table([w["page"], w["week"], w["change"]], [result(r) for r in results]) if results else ""),
        block("next", bullets(texts["next"]), True),
        f'<p class="note">{w["note"]}</p>',
    ]
    font = f'url(data:font/woff2;base64,{base64.b64encode(FONT.read_bytes()).decode()})' if embed else "url(/fonts/Vazirmatn.woff2)"
    title = f'{w["title"]} {data["project"]["name"]} {data["view"]["current"][1]}'
    page_html = f'<!doctype html>\n<html lang="{lang}" dir="{"rtl" if lang == "fa" else "ltr"}">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta name="robots" content="noindex">\n<title>{esc(title)}</title>\n<style>@font-face{{font-family:Vazirmatn;src:{font} format("woff2");font-weight:100 900}}\n{STYLE}</style>\n</head>\n<body><main>\n' + "\n".join(filter(None, body)) + "\n</main></body>\n</html>\n"
    return page_html, {"ready": ready, "texts": texts, "data": data, "lang": lang, "saved": saved}


def view(slug: str, chosen: str = "", lang: str = "") -> dict:
    data = nz.build_dashboard(slug, chosen)
    if not data["view"] or not data["totals"]:
        return {"empty": True}
    page, more = render(slug, chosen, lang)
    found = targets(slug, data)
    doubt = found and ranks._flat(found) and {"way": ranks._flat(found), "first": [ranks.first_page(found["before"]), ranks.first_page(found["now"])], "clicks": [found["clicks"]["before"], found["clicks"]["now"]]}
    sold = sales.digest(slug, data["view"]["current"], data["view"]["previous"])
    return {"empty": False, "doubt": doubt or None, "unsold": bool(sales.load(slug)["property"]) and not (sold or {}).get("ready"), "html": page, "view": data["view"], "views": data["views"], "lang": more["lang"], "languages": ws.LANGUAGES, "by": more["saved"]["by"], "hide": more["saved"]["hide"], "texts": more["texts"], "ready": more["ready"],
            "parts": {p: WORDS["fa"][p] for p in PARTS}}


def download(slug: str, chosen: str = "", lang: str = "") -> tuple[bytes, str]:
    page, more = render(slug, chosen, lang, embed=True)
    return page.encode(), f"{slug}-seo-report-{more['data']['view']['current'][1]}-{more['lang']}.html"
