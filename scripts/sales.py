"""فروش و لید هر صفحه: بازدید ارگانیک و رویدادهای GA4 کنار کلیک و جایگاه سرچ کنسول.

دادهٔ هر مقایسه در projects/<slug>/sales می‌ماند. همهٔ نتیجه‌گیری‌ها در همین فایل و با عدد انجام می‌شود، نه در مدل؛
صفحه‌ای که فروش یا لیدش کم است نتیجهٔ قطعی نمی‌گیرد، چون چند سفارش بالا و پایین شانسی هم پیش می‌آید.
"""
from __future__ import annotations

import json
import math
import re
import threading
from datetime import date, datetime, timedelta, timezone

import actions
import fetch
import followup
import ga4
import keywords as kw
import mcp_client
import normalize as nz
import review
import workspace as ws

ORGANIC = "Organic Search"
WEEKS = 26
RETRY_HOURS = 4
KEEP = 4                    # تازه‌ترین مقایسه‌ها؛ به‌علاوهٔ اولین مقایسهٔ هر ماه برای گزارش
MOST = 20
SHOWN = 300
FEW = 10                    # فروش و لید دو دوره با هم؛ کمتر از این، تغییر معنا ندارد
SEEN = 30                   # کلیک گوگل که نبودنش در GA4 دیگر اتفاقی نیست
EXPECT = 5                  # صفحه‌ای که با نرخ معمول باید دست‌کم این تعداد فروش یا لید داشت
PRIOR = 150                 # وزن میانگین صفحه‌های هم‌نوع در برآورد ارزش هر بازدید
NOT_SET = "(not set)"
# قدم‌های میانی خرید و رویدادهای خودکار GA4 لید نیستند
STEPS = {"purchase", "add_to_cart", "remove_from_cart", "view_cart", "begin_checkout", "add_payment_info", "add_shipping_info", "view_item", "view_item_list", "select_item", "select_content", "page_view", "first_visit",
         "session_start", "user_engagement", "scroll", "view_search_results", "refund", "ads_conversion_purchase"}
# برگشت از درگاه پرداخت گاهی بازدید تازه‌ای می‌سازد و فروش به اسم خود درگاه ثبت می‌شود
GATES = re.compile(r"shaparak|zarinpal|idpay|payping|nextpay|pay\.ir|vandar|sadadpsp|behpardakht|sepehrpay|pec\.ir|asanpardakht|digipay|snapppay|torob\s?pay|paypal|klarna|stripe|sofort|mollie|giropay|adyen|saferpay|3dsecure|3ds|secure\w*\.", re.I)
BLOG = re.compile(r"^/(blog|mag|magazine?|articles?|news|ratgeber|magazin|journal|بلاگ|وبلاگ|مقاله|مقالات|مجله|اخبار)(/|$)")
# مقاله‌ای که در پوشهٔ بلاگ نیست، از واژهٔ آدرسش شناخته می‌شود
GUIDE = re.compile(r"راهنما|آموزش|چیست|چگونه|چطور|تفاوت|نکات|معرفی|(^|[/-])(guide|how-to|what-is|vs|tips|ratgeber|anleitung|was-ist|wie|unterschied|tipps)([/-]|$)")
PLAIN = re.compile(r"^/(contact|kontakt|about|ueber-uns|über-uns|impressum|datenschutz|agb|privacy|terms|faq|cart|warenkorb|checkout|kasse|my-account|account|login|search|thank|danke|تماس|درباره|سبد|حساب|ورود|قوانین|سوالات)")
UNITS = {"": "همان واحد GA4", "toman": "عددها تومان است", "rial": "عددها ریال است؛ به تومان نشان بده"}
_lock = threading.RLock()


class SalesError(ws.WorkspaceError):
    pass


# ---------- ذخیره ----------

def _dir(slug: str):
    return ws.project_dir(slug) / "sales"


def load(slug: str) -> dict:
    path = _dir(slug) / "settings.json"
    data = json.loads(path.read_text("utf-8")) if path.exists() else {}
    return {"property": "", "name": "", "hosts": [], "events": None, "unit": "", "lead_value": 0, "last": {"days": 28, "compare": "previous"}, "tried": "", "error": "", **data}


def _save(slug: str, data: dict) -> None:
    ws.write_text(_dir(slug) / "settings.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _change(slug: str, **values) -> dict:
    with _lock:
        data = {**load(slug), **values}
        _save(slug, data)
    return data


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _name(now: list[str], before: list[str]) -> str:
    return "_".join([*now, *before]) if before else "_".join(now)


def _files(slug: str) -> list:
    return sorted(_dir(slug).glob("20*.json"), reverse=True)


def _read(path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _sets(slug: str) -> list[dict]:
    """مقایسه‌های ذخیره‌شده، تازه‌ترین اول. دادهٔ Property قبلی بعد از عوض شدن Property کنار می‌رود."""
    chosen = load(slug)["property"]
    found = [d for d in map(_read, _files(slug)) if d["source"] != "ga4" or d["property"] == chosen]
    return sorted(found, key=lambda d: (d["spans"]["now"][1], d["at"]), reverse=True)


def _set(slug: str, now: list[str] | None, before: list[str] | None) -> dict | None:
    if not now:
        return None
    path = _dir(slug) / f"{_name(now, before or [])}.json"
    if not path.exists():
        return None
    data = _read(path)
    return data if data["source"] != "ga4" or data["property"] == load(slug)["property"] else None


def ready(slug: str) -> bool:
    return bool(_files(slug)) and bool(_sets(slug))


def _write(slug: str, data: dict) -> None:
    with _lock:
        ws.write_text(_dir(slug) / f"{_name(data['spans']['now'], data['spans']['before'])}.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        months: dict[str, str] = {}
        kept = sorted(((d["at"], p) for p in _files(slug) if (d := _read(p))["source"] == "ga4"), reverse=True)  # فایل دستی کاربر هرگز پاک نمی‌شود
        for at, path in kept:
            months[at[:7]] = path.name
        for place, (_, path) in enumerate(kept):
            if place >= MOST or (place >= KEEP and path.name not in months.values()):
                path.unlink(missing_ok=True)


# ---------- تنظیم ----------

def setup(slug: str, given: dict) -> dict:
    project = followup._connected(slug)
    changes: dict = {}
    if "property" in given:
        pid = ga4.check(given["property"]) if given["property"] else ""
        hosts = ga4.sites(pid) if pid else []
        name = next((p["name"] for p in ga4.properties() if p["id"] == pid), "") if pid else ""
        changes.update(property=pid, hosts=hosts, name=name, error="", tried="")
        if pid != load(slug)["property"]:
            changes["events"] = None
    if "events" in given:
        names = given["events"]
        if names is not None and not (isinstance(names, list) and all(isinstance(n, str) and re.fullmatch(r"[^\x00-\x1f]{1,100}", n) for n in names) and len(names) <= 30):
            raise SalesError("فهرست رویدادها درست نیست.")
        changes["events"] = None if names is None else sorted(set(names))
    if "unit" in given:
        if given["unit"] not in UNITS:
            raise SalesError("واحد پول شناخته نشد.")
        changes["unit"] = given["unit"]
    if "lead_value" in given:
        value = ga4._amount(given["lead_value"] or 0)
        if not 0 <= value <= 1e12:
            raise SalesError("ارزش هر لید باید عددی مثبت باشد.")
        changes["lead_value"] = value
    data = _change(slug, **changes)
    return {"settings": data, "strange": _strange(project, data)}


def _strange(project: dict, settings: dict) -> bool:
    """دامنهٔ این Property با سایت پروژه نمی‌خواند."""
    own = kw._domain(project)
    return bool(settings["hosts"] and own and not any(h == own or h.endswith("." + own) or own.endswith("." + h) for h in settings["hosts"]))


# ---------- گرفتن داده ----------

def _default(catalog: list[dict]) -> list[str]:
    return [e["name"] for e in catalog if e["key"] and e["name"] not in STEPS]


def refresh(slug: str, days: int = 28, compare: str = "previous", spans: dict | None = None, remember: bool = False) -> dict:
    """یک مقایسه از GA4 و همان دو دوره از سرچ کنسول. خطای سرچ کنسول جلوی ذخیرهٔ فروش را نمی‌گیرد."""
    project, settings = followup._connected(slug), load(slug)
    if not settings["property"]:
        raise SalesError("اول Property سایت را در «فروش و لید» انتخاب کنید.")
    spans = spans or fetch.periods(days, compare)
    try:
        data = _google(settings, spans["current"], spans["previous"])
    except ws.WorkspaceError as exc:
        _change(slug, tried=_now(), error=str(exc))
        raise
    data["search"], errors = _search(project, spans["current"], spans["previous"])
    _write(slug, data)
    _change(slug, tried=_now(), error="", **({"last": {"days": days, "compare": compare}} if remember else {}))
    return {"errors": errors, "id": _name(*data["spans"].values())}


def _google(settings: dict, now: list[str], before: list[str]) -> dict:
    pid, organic = settings["property"], ga4.exactly("sessionDefaultChannelGroup", ORGANIC)
    first = ga4.reports(pid, {
        "events": ga4.ask(["eventName"], ["eventCount", "keyEvents"], now, [organic], 200, "eventCount"),
        "events_before": ga4.ask(["eventName"], ["eventCount", "keyEvents"], before, [organic], 200, "eventCount"),
        "gates": ga4.ask(["sessionSource"], ["ecommercePurchases", "purchaseRevenue"], now, [ga4.exactly("sessionDefaultChannelGroup", "Referral")], 50, "ecommercePurchases"),
    })
    catalog: dict[str, dict] = {}
    for r in [*first["events"]["rows"], *first["events_before"]["rows"]]:
        slot = catalog.setdefault(r["eventName"], {"name": r["eventName"], "key": False, "count": 0})
        slot["key"] = slot["key"] or r["keyEvents"] > 0
    for r in first["events"]["rows"]:
        catalog[r["eventName"]]["count"] = r["eventCount"]
    chosen = settings["events"] if settings["events"] is not None else _default(list(catalog.values()))
    counts = ["sessions", "engagedSessions", "ecommercePurchases", "purchaseRevenue"]
    start = [(date.fromisoformat(now[1]) - timedelta(days=7 * WEEKS - 1)).isoformat(), now[1]]
    asked = {"now": ga4.ask(["landingPage"], counts, now, [organic], order="sessions"), "before": ga4.ask(["landingPage"], counts, before, [organic], order="sessions"),
             "from_now": ga4.ask(["sessionDefaultChannelGroup"], counts, now), "from_before": ga4.ask(["sessionDefaultChannelGroup"], counts, before), "days": ga4.ask(["date"], counts, start, [organic])}
    if chosen:
        named, two = ga4.among("eventName", chosen), ["eventCount", "keyEvents"]
        asked |= {"leads_now": ga4.ask(["landingPage", "eventName"], two, now, [organic, named], order="eventCount"), "leads_before": ga4.ask(["landingPage", "eventName"], two, before, [organic, named], order="eventCount"),
                  "from_leads_now": ga4.ask(["sessionDefaultChannelGroup", "eventName"], two, now, [named]), "from_leads_before": ga4.ask(["sessionDefaultChannelGroup", "eventName"], two, before, [named]),
                  "leads_days": ga4.ask(["date", "eventName"], two, start, [organic, named], 20_000)}
    got = ga4.reports(pid, asked)

    def gather(rows: str, leads: str, field: str, key) -> dict:
        out: dict[str, list] = {}
        for r in got[rows]["rows"]:
            slot = out.setdefault(key(r[field]), [0, 0, 0, 0, 0])
            for i, m in enumerate(counts):
                slot[i] += r[m]
        for r in got.get(leads, {"rows": []})["rows"]:
            # رویداد کلیدی با همان شمارشی می‌آید که در GA4 انتخاب شده (هر بازدید یک بار یا هر بار)
            out.setdefault(key(r[field]), [0, 0, 0, 0, 0])[4] += r["keyEvents"] or r["eventCount"]
        return out

    page = lambda text: NOT_SET if not text or text == NOT_SET else ga4.path_key(text)
    main = got["now"]
    return {"at": _now(), "source": "ga4", "property": pid, "spans": {"now": now, "before": before}, "events": chosen, "catalog": sorted(catalog.values(), key=lambda e: (not e["key"], -e["count"]))[:60],
            "pages": {"now": gather("now", "leads_now", "landingPage", page), "before": gather("before", "leads_before", "landingPage", page)},
            "channels": {"now": gather("from_now", "from_leads_now", "sessionDefaultChannelGroup", str), "before": gather("from_before", "from_leads_before", "sessionDefaultChannelGroup", str)},
            "days": {f"{d[:4]}-{d[4:6]}-{d[6:]}": v for d, v in gather("days", "leads_days", "date", str).items()},
            "gates": [{"name": r["sessionSource"], "orders": r["ecommercePurchases"], "revenue": r["purchaseRevenue"]} for r in first["gates"]["rows"] if r["ecommercePurchases"] and GATES.search(r["sessionSource"])],
            "currency": main["currency"], "hidden": main["hidden"], "sampled": main["sampled"], "cut": main["count"] > ga4.ROWS or main["other"]}


def _search(project: dict, now: list[str], before: list[str] | None) -> tuple[dict | None, list[str]]:
    """کلیک، نمایش و جایگاه هر صفحه در همان دو دوره؛ اگر سرچ کنسول وصل نباشد None."""
    if not project["gsc"] or not mcp_client.configured():
        return None, []
    out = {}
    try:
        for when, span in (("now", now), ("before", before)):
            pages: dict[str, list] = {}
            for r in followup._ask(project, ["page"], *map(date.fromisoformat, span)) if span else []:
                slot = pages.setdefault(ga4.path_key(r["page"]), [0, 0, 0.0, nz.strip_fragment(r["page"])])
                slot[0] += r["clicks"]
                if r["impressions"] > slot[1]:  # لینک‌های # همان نمایش صفحه‌اند و جمع نمی‌شوند
                    slot[1:] = r["impressions"], r["position"], nz.strip_fragment(r["page"])
            out[when] = pages
    except ws.WorkspaceError as exc:
        return None, [f"کلیک و جایگاه از سرچ کنسول گرفته نشد: {exc}"]
    return out, []


def bring(slug: str, given: dict) -> dict:
    """ورود دستی گزارش Landing page؛ برای وقتی که ساختن کلید سرویس‌اکانت ممکن نیست."""
    project = followup._connected(slug)
    parts = {when: ga4.read_csv(str(given[when])) for when in ("now", "before") if str(given.get(when) or "").strip()}
    if "now" not in parts:
        raise SalesError("فایل دورهٔ فعلی را انتخاب کنید.")
    spans = {}
    for when, part in parts.items():
        span = part["span"] or [str(given.get(f"{when}_{end}") or "") for end in ("from", "to")]
        try:
            first, last = map(date.fromisoformat, span)
        except ValueError:
            raise SalesError("تاریخ این گزارش داخل فایل نبود؛ تاریخ شروع و پایان را وارد کنید." if when == "now" else "تاریخ شروع و پایان دورهٔ قبل را وارد کنید.") from None
        if first > last or last > date.today():
            raise SalesError("بازهٔ گزارش درست نیست.")
        spans[when] = [first.isoformat(), last.isoformat()]
    if "before" in spans and not spans["before"][1] < spans["now"][0]:
        raise SalesError("دورهٔ قبل باید پیش از دورهٔ فعلی تمام شده باشد.")
    pages = {}
    for when in ("now", "before"):
        pages[when] = {}
        for r in parts.get(when, {"rows": []})["rows"]:
            slot = pages[when].setdefault(NOT_SET if r["page"] == NOT_SET else ga4.path_key(r["page"]), [0, 0, 0, 0, 0])
            for i, name in ((0, "sessions"), (2, "orders"), (3, "revenue"), (4, "leads")):
                slot[i] += r.get(name, 0)
    search, errors = _search(project, spans["now"], spans.get("before"))
    total = lambda rows: {ORGANIC: [sum(v[i] for v in rows.values()) for i in range(5)]} if rows else {}
    _write(slug, {"at": _now(), "source": "csv", "property": "", "spans": {"now": spans["now"], "before": spans.get("before") or []}, "events": [], "catalog": [], "pages": pages, "channels": {k: total(v) for k, v in pages.items()},
                  "days": {}, "gates": [], "currency": "", "hidden": False, "sampled": False, "cut": False, "columns": parts["now"]["columns"], "all": given.get("organic") is not True, "search": search})
    return {"errors": errors, "id": _name(spans["now"], spans.get("before") or []), "rows": len(pages["now"])}


# ---------- سنجش ----------

def _unit(settings: dict, data: dict) -> tuple[str, float]:
    if settings["unit"]:
        return "TOMAN", 0.1 if settings["unit"] == "rial" else 1
    return data["currency"] or "", 1


def _measure(v: list | None, settings: dict, factor: float) -> dict:
    sessions, engaged, orders, revenue, leads = v or [0, 0, 0, 0, 0]
    revenue *= factor
    return {"sessions": sessions, "engaged": engaged, "orders": orders, "revenue": round(revenue, 2), "leads": leads, "wins": orders + leads, "value": round(revenue + leads * settings["lead_value"], 2)}


def _pct(now: float, before: float) -> float | None:
    return nz.pct_change(now, before)


def _sure(now: float, before: float) -> bool:
    """آیا تغییر شمار فروش و لید از بالا و پایین شانسی بیشتر است؟ (تقریب پواسون، ۹۵٪)"""
    return now + before >= FEW and abs(now - before) >= 1.96 * math.sqrt(now + before)


def _causes(now: dict, before: dict, main: str) -> list[dict]:
    """تغییر به چند ضریب شکسته می‌شود: بازدید، نرخ تبدیل و (اگر پول هست) ارزش هر سفارش. جمعشان دقیقاً برابر کل تغییر است."""
    a, b = now[main], before[main]
    if not (a > 0 and b > 0 and now["sessions"] and before["sessions"] and now["wins"] and before["wins"]):
        return []
    weight = a if a == b else (a - b) / math.log(a / b)
    parts = [("visits", now["sessions"] / before["sessions"]), ("rate", (now["wins"] / now["sessions"]) / (before["wins"] / before["sessions"]))]
    if main == "value":
        parts.append(("size", (a / now["wins"]) / (b / before["wins"])))
    return sorted(({"kind": k, "change": round(weight * math.log(r), 2), "pct": round((r - 1) * 100)} for k, r in parts), key=lambda p: p["change"] if a < b else -p["change"])


class _Sheet:
    """یک مقایسه، آمادهٔ نمایش."""

    def __init__(self, slug: str, data: dict):
        self.slug, self.project, self.settings, self.data = slug, ws.load_project(slug), load(slug), data
        self.unit, self.factor = _unit(self.settings, data)
        measure = lambda v: _measure(v, self.settings, self.factor)
        self.compared = bool(data["spans"]["before"])
        channel = lambda when: data["channels"].get(when, {})
        self.totals = {when: measure(channel(when).get(ORGANIC)) for when in ("now", "before")}
        self.everything = {when: measure([sum(v[i] for v in channel(when).values()) for i in range(5)] if channel(when) else None) for when in ("now", "before")}
        pages, search = data["pages"], data["search"] or {"now": {}, "before": {}}
        # پول وقتی معیار است که پولی ثبت شده باشد؛ وگرنه خود لید
        both = [self.totals["now"], self.totals["before"]]
        self.main = "value" if any(t["value"] for t in both) else "wins"
        self.any = any(t["wins"] or t["value"] for t in both)
        self.sections = self._sections()
        self.rows = []
        known = next((v[3] for v in search["now"].values()), "") or (self.project["site_url"] if self.project["site_url"].startswith("http") else f"https://{kw._domain(self.project)}/")
        self.home = "/".join(known.split("/", 3)[:3])
        for path in {*pages["now"], *pages["before"], *(p for p, v in search["now"].items() if v[0] >= SEEN)} - {NOT_SET}:
            found = search["now"].get(path) or search["before"].get(path)
            url = found[3] if found else self._url(path)
            look = lambda when: {"clicks": s[0], "impressions": s[1], "position": s[2]} if (s := search[when].get(path)) else {"clicks": 0, "impressions": 0, "position": None}
            self.rows.append({"path": path, "url": url, "label": "صفحهٔ اصلی" if path == "/" else nz.short_page(url, self.project["site_url"]), "type": self._type(path), "now": {**measure(pages["now"].get(path)), **look("now")}, "before": {**measure(pages["before"].get(path)), **look("before")}})
        self.kinds = {kind: self._sum([r for r in self.rows if r["type"] == kind]) for kind in {r["type"] for r in self.rows}}
        self.whole = self._sum(self.rows)

    def _url(self, path: str) -> str:
        return kw.canonical(self.home + path + ("" if path == "/" or "." in path.rsplit("/", 1)[-1] else "/"))

    def _sections(self) -> dict[str, str]:
        out = {}
        for c in kw.build(self.project, kw.load(self.slug))["clusters"]:
            if c["target_url"]:
                out[ga4.path_key(c["target_url"])] = c["section"]
        return out

    def _type(self, path: str) -> str:
        section = self.sections.get(path, "")
        return "home" if path == "/" else "blog" if section == "بلاگ" or (not section and (BLOG.match(path) or GUIDE.search(path))) else "plain" if not section and PLAIN.match(path) else "shop"

    @staticmethod
    def _sum(rows: list[dict]) -> dict:
        total = {k: sum(r["now"][k] for r in rows) for k in ("sessions", "wins", "value", "clicks")}
        return {**total, "rate": total["wins"] / total["sessions"] if total["sessions"] else 0}

    # ---------- ارزش هر بازدید ----------

    def worth(self, row: dict | None, kind: str = "shop") -> float:
        """ارزش هر بازدید این صفحه؛ صفحهٔ کم‌بازدید به میانگین صفحه‌های هم‌نوع نزدیک می‌شود تا یک سفارش اتفاقی آن را گران نشان ندهد."""
        kind = row["type"] if row else kind
        group = self.kinds.get(kind) or self.whole
        usual = group[self.main] / group["sessions"] if group["sessions"] else 0
        return ((row["now"][self.main] if row else 0) + PRIOR * usual) / ((row["now"]["sessions"] if row else 0) + PRIOR)

    # ---------- کار بعدی ----------

    def step(self, r: dict, gain: int) -> dict:
        """فقط یک کار، با دلیل؛ اول چیزی که عددها را غلط می‌کند، بعد افت، بعد فرصت."""
        now, before = r["now"], r["before"]
        make = lambda level, kind, title, why, size=0.0: {"level": level, "kind": kind, "title": title, "why": why, "size": round(size, 2)}
        n = _plain
        ratio = self.whole["sessions"] / self.whole["clicks"] if self.whole["clicks"] else 0
        if self.data["search"] and not self.data.get("all") and now["clicks"] >= SEEN and ratio >= 0.2 and now["sessions"] < 0.3 * ratio * now["clicks"]:
            return make("bad", "tag", "تگ GA4 این صفحه را بررسی کنید", f"گوگل {n(now['clicks'])} کلیک به این صفحه فرستاده ولی GA4 فقط {n(now['sessions'])} بازدید دیده است؛ خیلی کمتر از بقیهٔ صفحه‌ها. یا تگ روی این قالب نیست یا آدرس ریدایرکت می‌شود.", now["clicks"] * self.worth(None, r["type"]))
        if self.compared and now["wins"] < before["wins"] and _sure(now["wins"], before["wins"]):
            lost = max(0.0, before[self.main] - now[self.main])
            causes = _causes(now, before, "wins")
            top = causes[0]["kind"] if causes else "visits" if now["sessions"] < 0.6 * before["sessions"] else "rate"
            fell = f"فروش و لید از {n(before['wins'])} به {n(now['wins'])} رسیده"
            if top == "visits":
                place = f" و جایگاهش از {n(before['position'])} به {n(now['position'])} رفته است" if before["position"] and now["position"] and now["position"] - before["position"] >= 1 else ""
                return make("bad", "review", "کلیک ازدست‌رفته را برگردانید", f"{fell}، چون بازدید از {n(before['sessions'])} به {n(now['sessions'])} کم شده{place}. نرخ تبدیل علت اصلی نیست.", lost)
            return make("bad", "offer", "خود صفحه و مسیر خرید یا فرم را بررسی کنید", f"{fell}، ولی بازدید علت اصلی نیست ({n(before['sessions'])} به {n(now['sessions'])}). موجودی، قیمت، فرم، دکمهٔ تماس و درگاه پرداخت را امتحان کنید.", lost)
        group = self.kinds[r["type"]]
        rest, left = group["sessions"] - now["sessions"], group["wins"] - now["wins"]
        expected = now["sessions"] * left / rest if rest > 0 else 0
        if gain and now["wins"] >= 3 and now["position"] and 3 < now["position"] <= 20:
            return make("todo", "grow", "این صفحه می‌فروشد؛ جایگاهش را بهتر کنید", f"در جایگاه {n(now['position'])} است و {n(now['wins'])} فروش یا لید آورده. رسیدن به بالای صفحهٔ اول حدود {n(gain)} کلیک بیشتر در همین مدت است.", gain * self.worth(r))
        if r["type"] in ("shop", "blog") and expected >= EXPECT and now["wins"] <= expected - 2 * math.sqrt(expected):
            why = f"{n(now['sessions'])} بازدید و {n(now['wins'])} فروش یا لید؛ با نرخ صفحه‌های هم‌نوع باید حدود {n(round(expected))} می‌شد."
            size = (expected - now["wins"]) / expected * now["sessions"] * self.worth(None, r["type"])
            if r["type"] == "blog":
                return make("todo", "bridge", "به صفحهٔ فروش مرتبط لینک بدهید", f"{why} در متن، لینک و دکمه به محصول یا خدمت مرتبط بگذارید.", size)
            return make("todo", "offer", "پیشنهاد صفحه را روشن‌تر کنید", f"{why} ببینید صفحه جواب همان چیزی را می‌دهد که جست‌وجو شده؛ بعد قیمت، موجودی و دکمهٔ خرید یا تماس را بررسی کنید.", size)
        if gain and (value := gain * self.worth(r)) and now["position"] and 3 < now["position"] <= 20 and r["type"] == "shop" and now["impressions"] >= 200:
            return make("todo", "grow", "جایگاهش را بهتر کنید", f"در جایگاه {n(now['position'])} است و فروشش هنوز کم است. حدود {n(gain)} کلیک بیشتر در دسترس است؛ ارزش آن با میانگین صفحه‌های هم‌نوع برآورد شده.", value)
        if now["wins"] + before["wins"] < 3:
            return make("wait", "", "دادهٔ کم", "فروش و لید این صفحه هنوز آن‌قدر نیست که بشود نتیجه گرفت.")
        return make("good", "", "کار فوری ندارد", "تغییر مهم یا فرصت روشنی دیده نمی‌شود.")


def _plain(value) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def _gains(slug: str) -> dict[str, int]:
    """کلیک در دسترس هر صفحه از «اقدام‌ها»."""
    return {ga4.path_key(i["url"]): i["gain"] for i in actions.suggest(slug)} if ws.load_project(slug)["gsc"] else {}


def _sheet(slug: str, now: list[str] | None = None, before: list[str] | None = None) -> _Sheet | None:
    data = _set(slug, now, before) if now else next(iter(_sets(slug)), None)
    return _Sheet(slug, data) if data else None


def _steps(sheet: _Sheet) -> list[dict]:
    if not sheet.any:
        return sheet.rows
    gains = _gains(sheet.slug)
    for r in sheet.rows:
        r["step"] = sheet.step(r, gains.get(r["path"], 0))
        r["causes"] = _causes(r["now"], r["before"], sheet.main) if sheet.compared and _sure(r["now"]["wins"], r["before"]["wins"]) else []
    return sheet.rows


def _notices(s: _Sheet) -> list[dict]:
    """چیزهایی که عددها را ناقص یا غلط می‌کند؛ پیش از هر تصمیمی باید دیده شود."""
    out, data, now = [], s.data, s.totals["now"]
    add = lambda level, text, kind="": out.append({"level": level, "text": text, "kind": kind})
    n = _plain
    if _strange(s.project, s.settings) and data["source"] == "ga4":
        add("bad", f"این Property برای {'، '.join(s.settings['hosts'][:3])} ساخته شده، نه {kw._domain(s.project)}. اگر اشتباه انتخاب شده، از «تنظیم» عوضش کنید.", "settings")
    if not s.any:
        if now["sessions"]:
            add("bad", "در این دو دوره هیچ فروش یا لیدی از گوگل ثبت نشده است. اگر سایت سفارش یا تماس می‌گیرد، GA4 آن را نمی‌بیند: یا رویدادش ساخته نشده یا به‌عنوان Key event علامت نخورده. در «تنظیم» رویداد لید را انتخاب کنید.", "settings")
        else:
            add("bad", "GA4 در این دوره هیچ بازدیدی از گوگل ندیده است. Property یا تگ سایت را بررسی کنید.", "settings")
    if data["gates"]:
        lost = sum(g["orders"] for g in data["gates"])
        add("bad", f"{n(lost)} سفارش به اسم درگاه پرداخت ثبت شده ({'، '.join(g['name'] for g in data['gates'][:3])})، نه منبع واقعی‌اش؛ پس فروش گوگل کمتر از واقعیت دیده می‌شود. در GA4، بخش \u2066Admin > Data streams > Configure tag settings > List unwanted referrals\u2069، دامنهٔ درگاه را اضافه کنید.")
    if now["orders"] >= 3 and not now["revenue"] and data["source"] == "ga4":
        add("bad", f"{n(now['orders'])} سفارش ثبت شده ولی مبلغش صفر است؛ رویداد purchase پارامتر value و currency ندارد.")
    lost = data["pages"]["now"].get(NOT_SET, [0])[0]
    if now["sessions"] and lost >= 0.1 * now["sessions"] and lost >= SEEN:
        add("info", f"صفحهٔ ورود {n(round(100 * lost / now['sessions']))}٪ بازدیدها معلوم نیست (not set) و در جدول صفحه‌ها نیامده است.")
    clicks = sum(v[0] for v in data["search"]["now"].values()) if data["search"] else 0
    if clicks >= 100 and not data.get("all") and now["sessions"] < 0.5 * clicks:
        add("info", f"گوگل {n(clicks)} کلیک فرستاده ولی GA4 {n(now['sessions'])} بازدید از گوگل دیده است. بنر رضایت کوکی، مسدودکنندهٔ تبلیغ یا نبودن تگ در بعضی صفحه‌ها این فاصله را می‌سازد؛ فروش واقعی از این عدد بیشتر است.")
    if data["hidden"]:
        add("info", "گوگل به‌خاطر حریم خصوصی بعضی ردیف‌های کم‌تعداد را نشان نمی‌دهد؛ جمع صفحه‌ها شاید از کل کمتر باشد.")
    if data["sampled"]:
        add("info", "GA4 این گزارش را از نمونه‌ای از داده ساخته است؛ عددها تقریبی‌اند.")
    if data["cut"]:
        add("info", "سایت صفحه‌های زیادی دارد و GA4 بخشی را یک‌جا کرده است؛ صفحه‌های کم‌بازدید کامل نیستند.")
    if data.get("all"):
        add("info", "این عددها از فایل دستی است و همهٔ کانال‌ها را دارد، نه فقط گوگل. برای جدا کردن گوگل، پیش از دانلود در GA4 فیلتر Session default channel group = Organic Search بگذارید.")
    return out


def _weeks(s: _Sheet) -> list[dict]:
    days = {d: _measure(v, s.settings, s.factor) for d, v in s.data["days"].items()}
    if not days:
        return []
    end, out = date.fromisoformat(s.data["spans"]["now"][1]), []
    for i in reversed(range(WEEKS)):
        first = end - timedelta(days=7 * i + 6)
        week = [days[d] for d in ((first + timedelta(days=j)).isoformat() for j in range(7)) if d in days]
        out.append({"date": first.isoformat(), **{k: round(sum(m[k] for m in week), 2) for k in ("sessions", "orders", "revenue", "leads", "wins", "value")}})
    while out and not out[0]["sessions"]:  # پیش از نصب تگ
        out.pop(0)
    return out


ORDER = {"bad": 0, "todo": 1, "wait": 3, "good": 2}


def view(slug: str, chosen: str = "", staff: bool = True) -> dict:
    project, settings, sets = ws.load_project(slug), load(slug), _sets(slug)
    base = {"sample": bool(project.get("sample")), "gsc": bool(project["gsc"]), "connected": ga4.configured(), "settings": {k: settings[k] for k in ("property", "name", "events", "unit", "lead_value", "last", "error")}, "units": UNITS,
            "views": [{"id": _name(*d["spans"].values()), **d["spans"], "source": d["source"]} for d in sets]}
    data = next((d for d in sets if _name(*d["spans"].values()) == chosen), sets[0] if sets else None)
    if not data:
        return {**base, "empty": True}
    s = _Sheet(slug, data)
    rows = _steps(s)
    if s.any and staff:
        rows = sorted(rows, key=lambda r: (ORDER[r["step"]["level"]], -r["step"]["size"], -r["now"][s.main], -r["now"]["sessions"], r["path"]))
    else:
        rows = sorted(rows, key=lambda r: (-r["now"][s.main], -r["now"]["sessions"], r["path"]))
    if not staff:
        rows = [{k: v for k, v in r.items() if k not in ("step", "causes")} for r in rows]
    channels = sorted(({"name": name, "now": _measure(v, settings, s.factor)} for name, v in data["channels"]["now"].items()), key=lambda c: (-c["now"][s.main], -c["now"]["sessions"]))
    return {**base, "empty": False, "view": _name(*data["spans"].values()), "spans": data["spans"], "at": data["at"], "source": data["source"], "organic": not data.get("all"), "unit": s.unit, "main": s.main, "any": s.any, "compared": s.compared, "search": bool(data["search"]),
            "totals": s.totals, "all": s.everything, "channels": channels if data["source"] == "ga4" else [], "causes": _causes(s.totals["now"], s.totals["before"], s.main) if _sure(s.totals["now"]["wins"], s.totals["before"]["wins"]) else [],
            "weeks": _weeks(s), "marks": _marks(slug) if staff else [], "events": data["events"], "catalog": data["catalog"] if staff else [], "notices": _notices(s) if staff else [], "rows": rows[:SHOWN], "count": len(rows)}


def _marks(slug: str) -> list[dict]:
    return [{"date": i["done_at"]} for i in actions.load(slug).values() if i["status"] == "done" and i.get("done_at")]


# ---------- برای بقیهٔ بخش‌ها ----------

def digest(slug: str, now: list[str], before: list[str]) -> dict | None:
    """یک نوار برای داشبورد؛ فقط وقتی همان دو دوره گرفته شده باشد."""
    if not ready(slug):
        return None
    s = _sheet(slug, now, before)
    if not s:
        return {"ready": False}
    return {"ready": True, "unit": s.unit, "main": s.main, "any": s.any, "totals": s.totals, "all": s.everything, "view": _name(now, before)}


def price(slug: str, items: list[dict]) -> dict | None:
    """به هر اقدام ارزش کلیک‌های در دسترسش اضافه می‌شود تا کار پول‌ساز جلوتر بیفتد."""
    s = _sheet(slug) if ready(slug) else None
    if not s or not s.any:
        return None
    rows = {r["path"]: r for r in s.rows}
    for item in items:
        path = ga4.path_key(item["url"])
        row = rows.get(path)
        item["money"] = round(item["gain"] * s.worth(row, s._type(path)), 2) if item["gain"] else 0
        item["earned"] = {"value": row["now"][s.main], "wins": row["now"]["wins"]} if row else None
    return {"unit": s.unit, "main": s.main, "span": s.data["spans"]["now"]}


def summary(slug: str, now: list[str], before: list[str], limit: int = 5) -> dict | None:
    """برای گزارش کارفرما: جمع فروش و لید گوگل و صفحه‌هایی که بیشترین سهم را دارند."""
    s = _sheet(slug, now, before) if ready(slug) else None
    if not s or not s.any or s.data.get("all"):  # فایل همهٔ کانال‌ها را به اسم سئو گزارش نمی‌کنیم
        return None
    rows = sorted((r for r in s.rows if r["now"][s.main] > 0), key=lambda r: -r["now"][s.main])[:limit]
    return {"unit": s.unit, "main": s.main, "totals": s.totals, "all": s.everything, "ga4": s.data["source"] == "ga4", "rows": [{"url": r["url"], "now": r["now"], "before": r["before"]} for r in rows]}


def earned(slug: str) -> dict[str, float]:
    """فروش یا لید هر مسیر در تازه‌ترین دوره؛ برای مرتب کردن صفحه‌ها در بخش‌های دیگر."""
    s = _sheet(slug) if ready(slug) else None
    return {r["path"]: r["now"][s.main] for r in s.rows if r["now"][s.main]} if s and s.any else {}


def _latest(slug: str) -> _Sheet | None:
    """تازه‌ترین مقایسهٔ ۲۸ روز با ۲۸ روز قبل از آن."""
    for d in _sets(slug):
        now, before = d["spans"]["now"], d["spans"]["before"]
        if d["source"] == "ga4" and before and date.fromisoformat(now[0]) - date.fromisoformat(before[1]) == timedelta(days=1):
            return _Sheet(slug, d)
    return None


def alerts(slug: str) -> list[dict]:
    s = _latest(slug) if load(slug)["property"] else None
    if not s or not s.any:
        return []
    weeks, out = _weeks(s), []
    now, before = s.totals["now"], s.totals["before"]
    usual = sum(w["wins"] for w in weeks[-5:-1]) / 4 if len(weeks) >= 5 else 0
    if usual >= 6 and not weeks[-1]["wins"]:
        return [{"level": "bad", "tab": "sales", "text": f"در هفتهٔ آخر هیچ فروش یا لیدی از گوگل ثبت نشده، با اینکه معمولاً هفته‌ای حدود {round(usual)} مورد بود؛ اول تگ GA4 و فرم یا درگاه را امتحان کنید"}]
    pct = _pct(now["wins"], before["wins"])
    if pct is not None and pct <= -20 and _sure(now["wins"], before["wins"]):
        causes = _causes(now, before, "wins")
        why = {"visits": "علت اصلی کم شدن بازدید است", "rate": "علت اصلی کم شدن نرخ تبدیل است، نه بازدید"}[causes[0]["kind"]] if causes else ""
        out.append({"level": "bad", "tab": "sales", "text": f"فروش و لید از گوگل {abs(pct)}٪ کمتر شده است ({_plain(before['wins'])} به {_plain(now['wins'])})" + (f"؛ {why}" if why else "")})
    return out


def brief(slug: str, limit: int = 10) -> dict | None:
    """برای کانکتور مدل‌ها."""
    s = _sheet(slug) if ready(slug) else None
    if not s or not s.any:
        return None
    todo = sorted((r for r in _steps(s) if r["step"]["level"] in ("bad", "todo")), key=lambda r: (ORDER[r["step"]["level"]], -r["step"]["size"]))
    slim = lambda m: {k: m[k] for k in ("sessions", "orders", "leads", "revenue")}
    return {"span": s.data["spans"]["now"], "compared_with": s.data["spans"]["before"], "source": "Google organic only" if not s.data.get("all") else "all channels", "currency": s.unit or "unknown", "lead_events": s.data["events"], "now": slim(s.totals["now"]), "before": slim(s.totals["before"]) if s.compared else None,
            "warnings": [n["text"] for n in _notices(s) if n["level"] == "bad"], "pages_needing_work": [{"page": r["label"], **slim(r["now"]), "next": r["step"]["title"], "why": r["step"]["why"]} for r in todo[:limit]]}


def markdown(slug: str, now: list[str] | None, before: list[str] | None, scope: str = "", limit: int = 25) -> str | None:
    """بخش «فروش و لید» بستهٔ مدل؛ با scope فقط صفحه‌های همان محدوده."""
    import pack_context as pc  # noqa: PLC0415 - آن فایل هم این را می‌خواند
    s = (_sheet(slug, now, before) if now else None) or _sheet(slug)
    if not s:
        return None
    if not s.any:
        return "در GA4 برای این سایت هیچ فروش یا لیدی از گوگل ثبت نشده است. این را «فروش صفر» ننویس؛ به احتمال زیاد اندازه‌گیری تنظیم نشده."
    rows = [r for r in _steps(s) if not scope or review.covers(scope, r["url"])]
    if not rows:
        return "این صفحه در دو دوره بازدیدی از گوگل در GA4 نداشته است."
    unit = {"TOMAN": "تومان", "": "واحد پول سایت"}.get(s.unit, s.unit)
    spans, money = s.data["spans"], s.main == "value"
    parts = [f"بازهٔ این بخش `{spans['now'][0]}` تا `{spans['now'][1]}`" + (f" در مقایسه با `{spans['before'][0]}` تا `{spans['before'][1]}`" if s.compared else "") + f" است و {'همهٔ کانال‌ها' if s.data.get('all') else 'فقط بازدید از جست‌وجوی گوگل و موتورهای دیگر (Organic Search)'} را می‌شمارد. فروش و لید به صفحهٔ ورود همان بازدید داده شده است."
             + (f" لید یعنی رویدادهای {'، '.join(f'`{e}`' for e in s.data['events'])}." if s.data["events"] else "") + " عدد کوچک را روند حساب نکن: چند سفارش بالا و پایین شانسی هم پیش می‌آید."]
    parts += [f"هشدار: {n['text']}" for n in _notices(s) if n["level"] == "bad"]
    line = lambda name, m: [name, pc.num(m["sessions"]), pc.num(m["orders"]), pc.num(m["leads"]), *([pc.num(m["value"])] if money else []), f"{round(100 * m['wins'] / m['sessions'], 2)}%" if m["sessions"] else "-"]
    head = ["بازدید", "سفارش", "لید", *([f"ارزش ({unit})"] if money else []), "نرخ تبدیل"]
    if not scope:
        parts.append(pc.table(["دوره", *head], [line("فعلی", s.totals["now"]), *([line("قبل", s.totals["before"])] if s.compared else [])]))
    rows.sort(key=lambda r: (-max(r["now"][s.main], r["before"][s.main]), -r["now"]["sessions"]))
    parts.append(pc.table(["صفحه", *head, "فروش و لید دورهٔ قبل", "جایگاه", "تشخیص ابزار"],
                          [[f"`{r['label']}`".replace("|", "%7C"), *line("", r["now"])[1:], pc.num(r["before"]["wins"]) if s.compared else "-", pc.num(r["now"]["position"]), f"{r['step']['title']}: {r['step']['why']}" if r["step"]["level"] in ("bad", "todo") else r["step"]["title"]] for r in rows[:limit]]))
    if len(rows) > limit:
        parts.append(f"{pc.num(len(rows) - limit)} صفحهٔ دیگر در این بسته نیامده است.")
    return "\n\n".join(parts)


# ---------- دور خودکار ----------

def due(project: dict, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if project.get("sample") or not project["auto_fetch"] or not ga4.configured():
        return False
    settings = load(project["slug"])
    if not settings["property"]:
        return False
    if not settings["tried"]:
        return True
    at = datetime.fromisoformat(settings["tried"])
    return now - at > timedelta(hours=RETRY_HOURS) if settings["error"] else at.date() < now.date()


def daily(slug: str) -> None:
    """مقایسهٔ ۲۸ روزه برای داشبورد و هشدار، و مقایسه‌ای که کاربر آخرین بار خواسته است."""
    refresh(slug)
    last = load(slug)["last"]
    if last != {"days": 28, "compare": "previous"}:
        refresh(slug, last["days"], last["compare"])
