"""اتصال به دو سرویس رایگان سرعت گوگل با یک کلید API: تجربهٔ کاربران واقعی Chrome (CrUX) و آزمایش یک صفحه (PageSpeed Insights).

کلید در .pagespeed.json می‌ماند، در آدرس درخواست نوشته نمی‌شود، به مرورگر برنمی‌گردد و در نسخهٔ پشتیبان نیست.
این ماژول فقط پاسخ گوگل را به عددهای کوچک تبدیل می‌کند؛ نتیجه‌گیری در speed.py است.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.request
from datetime import date
from urllib.parse import urlencode

import oauth
import workspace as ws

GOOGLE = {"lab": "https://www.googleapis.com/pagespeedonline/v5/runPagespeed", "field": "https://chromeuxreport.googleapis.com/v1/records"}
NAMES = {"lab": "PageSpeed Insights API", "field": "Chrome UX Report API"}
DEVICES = {"phone": ("MOBILE", "PHONE"), "desktop": ("DESKTOP", "DESKTOP")}
WEEKS = 40                   # بیشترین تاریخچه‌ای که گوگل می‌دهد
LIMIT = 30_000_000
ITEMS = 6                    # فایل یا عنصر در هر علت
FIELD = {"lcp": "largest_contentful_paint", "inp": "interaction_to_next_paint", "cls": "cumulative_layout_shift", "ttfb": "experimental_time_to_first_byte", "fcp": "first_contentful_paint"}
PARTS = {"server": "time_to_first_byte", "wait": "resource_load_delay", "load": "resource_load_duration", "draw": "element_render_delay"}
LAB_PARTS = {"timeToFirstByte": "server", "resourceLoadDelay": "wait", "resourceLoadDuration": "load", "elementRenderDelay": "draw"}
_lock = threading.RLock()


class SpeedError(ws.WorkspaceError):
    pass


class NoData(SpeedError):
    """گوگل برای این آدرس بازدید کافی ندارد؛ برای سایت کم‌بازدید عادی است و خطا نیست."""


class Unreachable(SpeedError):
    """آزمایشگر گوگل صفحه را باز نکرد؛ ایراد از کلید نیست."""


# ---------- کلید ----------

def _path():
    return ws.ROOT / ".pagespeed.json"


def _key() -> str:
    return json.loads(_path().read_text("utf-8"))["key"] if _path().exists() else ""


def configured() -> bool:
    return _path().exists()


def status() -> dict:
    return {"connected": configured()}


def connect(text: str) -> dict:
    """هر دو سرویس با همین کلید امتحان می‌شوند و فقط اگر گوگل پذیرفت ذخیره می‌شود."""
    key = text.strip()
    if key.startswith("{"):
        raise SpeedError("این فایل کلید سرویس‌اکانت است. اینجا کلید API لازم است: یک خط متن که از «\u2066Create credentials > API key\u2069» می‌آید.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{20,300}", key):
        raise SpeedError("این متن شبیه کلید API نیست. کل کلید را بدون فاصله کپی کنید؛ معمولاً با AIza شروع می‌شود.")
    missing = []
    for name in NAMES:
        try:
            _try(name, key)
        except _Disabled:
            missing.append(f"«\u2066{NAMES[name]}\u2069»")
    if missing:
        raise SpeedError(f"کلید درست است، ولی {' و '.join(missing)} در پروژهٔ Google Cloud آن روشن نیست یا کلید به سرویس‌های دیگری محدود شده. آن را Enable کنید، محدودیت کلید را ببینید و چند دقیقه بعد دوباره امتحان کنید.")
    with _lock:
        ws.write_secret(_path(), {"key": key})
    return status()


def disconnect() -> dict:
    with _lock:
        _path().unlink(missing_ok=True)
    return status()


class _Disabled(SpeedError):
    pass


def _try(name: str, key: str) -> None:
    """درخواست سبک: گوگل اول کلید و روشن بودن سرویس را می‌سنجد؛ ایراد خود آدرس یعنی کلید پذیرفته شده است."""
    try:
        if name == "field":
            _send(f"{GOOGLE['field']}:queryRecord", {"origin": "https://example.com", "metrics": [FIELD["lcp"]]}, key, 30)
        else:
            _send(f"{GOOGLE['lab']}?{urlencode({'url': 'http://localhost/', 'strategy': 'DESKTOP', 'category': 'PERFORMANCE'})}", None, key, 60)
    except (NoData, Unreachable):
        pass


# ---------- درخواست ----------

def _send(url: str, body: dict | None, key: str, timeout: int) -> dict:
    key = key or _key()
    if not key:
        raise SpeedError("کلید سرعت گوگل هنوز وصل نیست. مدیر آن را در «اتصال‌ها» وصل می‌کند.")
    headers = {"Accept": "application/json", "User-Agent": "seo-workspace", "X-goog-api-key": key, **({"Content-Type": "application/json"} if body else {})}
    request = urllib.request.Request(url, json.dumps(body).encode() if body else None, headers)
    try:
        with oauth.OPENER.open(request, timeout=timeout) as response:  # کلید با ریدایرکت به میزبان دیگری نمی‌رود
            raw = response.read(LIMIT + 1)
    except urllib.error.HTTPError as exc:
        with exc:
            raise _problem(exc.code, exc.read(50_000), url) from None
    except TimeoutError:
        raise Unreachable("آزمایش بیش از حد طول کشید. اگر تکرار شد، صفحه یا سرور سایت خیلی کند است.") from None
    except OSError as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            raise Unreachable("آزمایش بیش از حد طول کشید. اگر تکرار شد، صفحه یا سرور سایت خیلی کند است.") from None
        raise SpeedError("ارتباط با گوگل برقرار نشد. چند دقیقه بعد دوباره امتحان کنید.") from None
    try:
        return json.loads(raw)
    except ValueError:
        raise SpeedError("پاسخ گوگل خوانده نشد. چند دقیقه بعد دوباره امتحان کنید.") from None


def _problem(code: int, raw: bytes, url: str) -> SpeedError:
    try:
        error = json.loads(raw)["error"]
        message, text = str(error.get("message") or ""), json.dumps(error).lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        message, text = "", ""
    lab = url.startswith(GOOGLE["lab"])
    name = NAMES["lab" if lab else "field"]
    if "api_key_invalid" in text or "api key not valid" in text or "api key expired" in text:
        return SpeedError("گوگل این کلید را نپذیرفت؛ شاید ناقص کپی شده، حذف شده یا منقضی است. کلید تازه را در «اتصال‌ها» بگذارید.")
    if "service_disabled" in text or "has not been used in project" in text or "accessnotconfigured" in text or "api_key_service_blocked" in text:
        return _Disabled(f"«\u2066{name}\u2069» برای این کلید روشن نیست. در Google Cloud آن را Enable کنید و محدودیت کلید را ببینید.")
    if "ip_address_blocked" in text or "referrer_blocked" in text or "android_app_blocked" in text or "ios_app_blocked" in text:
        return SpeedError("این کلید به IP یا سایت مشخصی محدود شده و سرور ابزار اجازه ندارد. در Google Cloud بخش «\u2066Application restrictions\u2069» کلید را روی None بگذارید یا IP این سرور را اضافه کنید.")
    if code == 429 or "resource_exhausted" in text or "ratelimitexceeded" in text or "quotaexceeded" in text:
        return SpeedError("سقف رایگان درخواست این کلید فعلاً پر شده است. چند دقیقه بعد دوباره امتحان کنید؛ اگر ادامه داشت، سقف روزانه پر شده و فردا باز می‌شود.")
    if code == 404 and not lab:
        return NoData("گوگل برای این آدرس بازدید کافی از کاربران Chrome ندارد.")
    if code in (401, 403):
        return SpeedError(f"گوگل دسترسی این کلید به «\u2066{name}\u2069» را رد کرد: {message[:200]}")
    if lab and (code == 400 or code >= 500):
        return Unreachable(_blame(text))
    if code >= 500:
        return SpeedError("سرویس سرعت گوگل الان جواب نمی‌دهد. چند دقیقه بعد دوباره امتحان کنید.")
    return SpeedError(f"گوگل درخواست را نپذیرفت ({code}): {message[:200]}")


def _blame(text: str) -> str:
    """چرا Lighthouse صفحه را باز نکرد. کد خطا در پیام گوگل یا runtimeError می‌آید."""
    found = re.search(r"status code:? ?(\d{3})", text)
    if found and found[1] in ("401", "403", "406", "418", "429", "451"):
        return f"سایت آزمایشگر گوگل را راه نداد (کد {found[1]}). این درخواست از سرورهای خود گوگل می‌آید؛ فایروال یا محدودیت کشور سایت را ببینید."
    if found:
        return f"صفحه به آزمایشگر گوگل کد {found[1]} داد."
    if "dns_failure" in text or "dns" in text:
        return "دامنه از شبکهٔ گوگل پیدا نشد."
    if "insecure_document" in text or "certificate" in text or "interstitial" in text:
        return "گواهی HTTPS صفحه از نظر گوگل معتبر نیست یا مرورگر پیش از باز شدن هشدار داد."
    if "not_html" in text:
        return "این آدرس یک صفحهٔ HTML نیست."
    if "no_fcp" in text or "no_lcp" in text or "speedline" in text:
        return "صفحه باز شد ولی چیزی نشان نداد؛ شاید پیش از محتوا صفحهٔ انتظار، بررسی ربات یا خطای JavaScript دارد."
    if "timeout" in text or "timed out" in text or "page_hung" in text or "failed_document" in text or "errored_document" in text:
        return "صفحه برای آزمایشگر گوگل کامل باز نشد. این درخواست از سرورهای گوگل در خارج از کشور می‌آید؛ اگر سایت دسترسی خارج را بسته یا خیلی کند است، همین دیده می‌شود."
    return "آزمایشگر گوگل نتوانست این صفحه را بسنجد. یک بار دیگر امتحان کنید؛ اگر تکرار شد، دسترسی سایت از خارج از کشور را ببینید."


# ---------- کاربران واقعی ----------

def _day(value: dict) -> str:
    return date(value["year"], value["month"], value["day"]).isoformat()


def _number(value) -> float | None:
    """CLS به شکل متن می‌آید و دورهٔ بی‌داده NaN یا خالی است."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _tidy(name: str, value) -> float | None:
    number = _number(value)
    return None if number is None else round(number, 3) if name == "cls" else round(number)


def field(target: str, device: str, whole: bool = False) -> dict:
    """۲۸ روز اخیر یک صفحه یا کل سایت (whole). هر سنجه: p75 و سهم بازدیدهای خوب، متوسط و ضعیف."""
    asked = [*FIELD.values(), *(f"largest_contentful_paint_image_{p}" for p in PARTS.values())]
    record = _send(f"{GOOGLE['field']}:queryRecord", {"origin" if whole else "url": target, "formFactor": DEVICES[device][1], "metrics": asked}, "", 30).get("record") or {}
    found, out = record.get("metrics") or {}, {}
    for name, full in FIELD.items():
        metric = found.get(full) or {}
        value = _tidy(name, (metric.get("percentiles") or {}).get("p75"))
        if value is not None:
            out[name] = {"p75": value, "share": [round(100 * (_number(b.get("density")) or 0)) for b in metric.get("histogram") or []][:3]}
    if "lcp" not in out and "cls" not in out and "inp" not in out:
        raise NoData("گوگل برای این آدرس بازدید کافی از کاربران Chrome ندارد.")
    parts = {k: _tidy("lcp", ((found.get(f"largest_contentful_paint_image_{p}") or {}).get("percentiles") or {}).get("p75")) for k, p in PARTS.items()}
    span = record.get("collectionPeriod") or {}
    return {"span": [_day(span["firstDate"]), _day(span["lastDate"])] if span else [], "metrics": out, "parts": parts if all(v is not None for v in parts.values()) else None}


def history(origin: str, device: str) -> list[dict]:
    """هفته‌به‌هفتهٔ کل سایت؛ هر نقطه ۲۸ روز تا همان تاریخ است."""
    record = _send(f"{GOOGLE['field']}:queryHistoryRecord", {"origin": origin, "formFactor": DEVICES[device][1], "metrics": [FIELD[k] for k in ("lcp", "inp", "cls", "ttfb")], "collectionPeriodCount": WEEKS}, "", 30).get("record") or {}
    spans, found = record.get("collectionPeriods") or [], record.get("metrics") or {}
    series = {k: ((found.get(FIELD[k]) or {}).get("percentilesTimeseries") or {}).get("p75s") or [] for k in ("lcp", "inp", "cls", "ttfb")}
    return [{"date": _day(span["lastDate"]), **{k: _tidy(k, values[i]) if i < len(values) else None for k, values in series.items()}} for i, span in enumerate(spans)]


# ---------- آزمایش یک صفحه ----------

def lab(url: str, device: str) -> dict:
    reply = _send(f"{GOOGLE['lab']}?{urlencode({'url': url, 'strategy': DEVICES[device][0], 'category': 'PERFORMANCE'})}", None, "", 150)
    return reduce(reply.get("lighthouseResult") or {}, url)


def _rows(audit: dict) -> list[dict]:
    items = (audit.get("details") or {}).get("items")
    return [r for r in items if isinstance(r, dict)] if isinstance(items, list) else []


def _part(audit: dict, kind: str) -> dict:
    """بعضی بررسی‌ها فهرستی از چند بخش‌اند: جدول، چک‌لیست و عنصر صفحه."""
    details = audit.get("details") or {}
    return details if details.get("type") == kind else next((r for r in _rows(audit) if r.get("type") == kind), {})


def _spot(row: dict) -> str:
    """نشانی کوتاه یک عنصر برای برنامه‌نویس."""
    node = row.get("node") if isinstance(row.get("node"), dict) else row
    return str(node.get("snippet") or node.get("selector") or "")[:220]


def _failed(audit: dict, name: str) -> bool:
    items = _part(audit, "checklist").get("items")
    return isinstance(items, dict) and (items.get(name) or {}).get("value") is False


def reduce(result: dict, url: str) -> dict:
    """از گزارش چند مگابایتی Lighthouse فقط عددها و علت‌ها می‌ماند."""
    error, audits = result.get("runtimeError") or {}, result.get("audits") or {}
    if error.get("code") and error["code"] != "NO_ERROR":
        raise Unreachable(_blame(f"{error['code']} {error.get('message', '')}".lower()))
    audit = lambda name: audits.get(name) or {}
    value = lambda name: _number(audit(name).get("numericValue"))
    score = _number(((result.get("categories") or {}).get("performance") or {}).get("score"))
    if score is None or value("largest-contentful-paint") is None:
        raise Unreachable(_blame(json.dumps(result.get("runWarnings") or []).lower()))
    saves = lambda name, metric: round(_number((audit(name).get("metricSavings") or {}).get(metric)) or 0)
    whole = lambda number: round(number or 0)
    metrics = {"lcp": whole(value("largest-contentful-paint")), "cls": round(value("cumulative-layout-shift") or 0, 3), "tbt": whole(value("total-blocking-time")), "fcp": whole(value("first-contentful-paint")), "si": whole(value("speed-index")), "ttfb": whole(value("server-response-time"))}
    hero = _part(audit("lcp-breakdown-insight"), "node") or _part(audit("lcp-discovery-insight"), "node")
    parts = {LAB_PARTS[r["subpart"]]: whole(_number(r.get("duration"))) for r in _part(audit("lcp-breakdown-insight"), "table").get("items") or [] if r.get("subpart") in LAB_PARTS}
    causes: dict[str, dict] = {}

    def cause(name: str, rows: list[dict] = (), **more) -> None:
        causes[name] = {"rows": list(rows)[:ITEMS], "count": len(rows), **{k: v for k, v in more.items() if v}}
    link = lambda r: str(r.get("url") or "")[:300]
    total = lambda rows, key: whole(sum(_number(r.get(key)) or 0 for r in rows))

    latency = audit("document-latency-insight")
    if _failed(latency, "serverResponseIsFast") or metrics["ttfb"] > 600:
        cause("server", lcp=saves("server-response-time", "LCP"), ms=metrics["ttfb"])
    hops = [r for r in _rows(audit("redirects")) if link(r)]
    if len(hops) > 1:
        cause("redirect", [{"url": link(r)} for r in hops], lcp=saves("redirects", "LCP"), ms=whole(_number((audit("redirects").get("details") or {}).get("overallSavingsMs"))))
    if _failed(latency, "usesCompression"):
        cause("compress", bytes=whole(_number(((latency.get("details") or {}).get("debugData") or {}).get("wastedBytes"))))
    found = audit("lcp-discovery-insight")
    for name, sign in (("hero_lazy", "eagerlyLoaded"), ("hero_hidden", "requestDiscoverable"), ("hero_priority", "priorityHinted")):
        if _failed(found, sign):  # یکی کافی است؛ راه‌حل هرکدام بعدی را هم می‌پوشاند
            cause(name, [{"spot": _spot(hero)}] if hero else [], lcp=parts.get("wait", 0))
            break
    images = [r for r in _rows(audit("image-delivery-insight")) if (_number(r.get("wastedBytes")) or 0) >= 20_000]
    if total(images, "wastedBytes") >= 80_000:
        cause("images", [{"url": link(r), "bytes": whole(r.get("totalBytes")), "waste": whole(r["wastedBytes"])} for r in images], lcp=saves("image-delivery-insight", "LCP"), bytes=total(images, "wastedBytes"))
    blocking = [r for r in _rows(audit("render-blocking-insight")) if link(r)]
    if saves("render-blocking-insight", "FCP") >= 100:
        cause("blocking", [{"url": link(r), "bytes": whole(_number(r.get("totalBytes"))), "ms": whole(_number(r.get("wastedMs")))} for r in blocking], lcp=max(saves("render-blocking-insight", "LCP"), saves("render-blocking-insight", "FCP")))
    fonts = [r for r in _rows(audit("font-display-insight")) if link(r)]
    if fonts:
        cause("fonts", [{"url": link(r), "ms": whole(_number(r.get("wastedMs")))} for r in fonts], lcp=saves("font-display-insight", "FCP"))
    for name, full, least in (("js_unused", "unused-javascript", 100_000), ("css_unused", "unused-css-rules", 50_000)):
        rows = _rows(audit(full))
        if total(rows, "wastedBytes") >= least:
            cause(name, [{"url": link(r), "bytes": whole(_number(r.get("totalBytes"))), "waste": whole(_number(r.get("wastedBytes")))} for r in rows], lcp=saves(full, "LCP"), bytes=total(rows, "wastedBytes"))
    busy = [r for r in _rows(audit("bootup-time")) if link(r).startswith("http") and (_number(r.get("total")) or 0) >= 100]
    if metrics["tbt"] > 200:
        cause("js_work", [{"url": link(r), "ms": whole(r["total"])} for r in busy], tbt=metrics["tbt"])
    others = [r for r in _rows(audit("third-parties-insight")) if (_number(r.get("mainThreadTime")) or 0) >= 150 or (_number(r.get("transferSize")) or 0) >= 200_000]
    if others:
        cause("third", [{"name": str(r.get("entity") if isinstance(r.get("entity"), str) else (r.get("entity") or {}).get("text", ""))[:80], "ms": whole(_number(r.get("mainThreadTime"))), "bytes": whole(_number(r.get("transferSize")))} for r in others], tbt=min(metrics["tbt"], total(others, "mainThreadTime")))
    if metrics["cls"] > 0.1:
        moved = [{"spot": _spot(r), "shift": round(_number(r.get("score")) or 0, 3), "why": _why(r)} for r in _rows(audit("layout-shifts"))]
        unsized = [] if moved else [{"spot": _spot(r), "why": "size"} for r in _rows(audit("unsized-images"))]
        cause("shift", moved or unsized, cls=metrics["cls"])
    dom = ((audit("dom-size-insight").get("details") or {}).get("debugData") or {}).get("totalElements") or 0
    if audit("dom-size-insight").get("score") == 0 or dom > 5000:
        cause("dom", elements=whole(dom))
    if audit("viewport-insight").get("score") == 0:
        cause("viewport")
    stale = _rows(audit("cache-insight"))
    if total(stale, "wastedBytes") >= 300_000:
        cause("cache", [{"url": link(r), "bytes": whole(_number(r.get("totalBytes")))} for r in stale], bytes=total(stale, "wastedBytes"))
    summary = {r.get("resourceType"): r for r in _rows(audit("resource-summary"))}
    final = str(result.get("finalDisplayedUrl") or result.get("finalUrl") or url)
    return {"score": round(100 * score), "metrics": metrics, "parts": parts, "hero": _spot(hero) if hero else "", "bytes": whole(_number((summary.get("total") or {}).get("transferSize"))) or whole(value("total-byte-weight")), "requests": whole(_number((summary.get("total") or {}).get("requestCount"))),
            "causes": causes, "final": final if final.rstrip("/") != url.rstrip("/") else ""}


def _why(row: dict) -> str:
    """علت پرش به کد کوتاه؛ متن انگلیسی Lighthouse فقط برای تشخیص خوانده می‌شود."""
    text = " ".join(str(r.get("cause") or "") for r in (row.get("subItems") or {}).get("items") or []).lower()
    return "size" if "size" in text else "font" if "font" in text else "frame" if "iframe" in text or "injected" in text else ""
