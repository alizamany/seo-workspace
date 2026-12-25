"""خواندن Google Analytics 4 با کلید سرویس‌اکانت؛ فقط دسترسی خواندن.

امضای درخواست با کتابخانهٔ استاندارد ساخته می‌شود. کلید در .analytics.json می‌ماند، به مرورگر برنمی‌گردد و در نسخهٔ پشتیبان نیست.
نشانی‌های گوگل ثابت‌اند و از فایل کلید خوانده نمی‌شوند.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote, unquote, urlencode, urlsplit

import oauth
import workspace as ws

GOOGLE = {"token": "https://oauth2.googleapis.com/token", "data": "https://analyticsdata.googleapis.com/v1beta", "admin": "https://analyticsadmin.googleapis.com/v1beta"}
AUDIENCE = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
ROWS = 10_000               # صفحه در هر دوره؛ به ترتیب بازدید
LIMIT = 40_000_000
_DIGEST = bytes.fromhex("3031300d060960864801650304020105000420")  # DigestInfo برای SHA-256
_lock = threading.RLock()
_token: dict = {}


class AnalyticsError(ws.WorkspaceError):
    pass


# ---------- کلید و امضا ----------

def _path():
    return ws.ROOT / ".analytics.json"


def _load() -> dict:
    return json.loads(_path().read_text("utf-8")) if _path().exists() else {}


def configured() -> bool:
    return bool(_load())


def status() -> dict:
    """برای صفحهٔ اتصال‌ها؛ خود کلید هیچ‌وقت در آن نیست."""
    key = _load()
    return {"connected": bool(key), "email": key.get("email", ""), "project": key.get("project", "")}


def _der(data: bytes, at: int = 0) -> tuple[int, bytes, int]:
    """یک عضو DER: نوع، محتوا و جای عضو بعدی."""
    kind, size, at = data[at], data[at + 1], at + 2
    if size & 0x80:
        count = size & 0x7F
        size, at = int.from_bytes(data[at:at + count], "big"), at + count
    if at + size > len(data):
        raise ValueError
    return kind, data[at:at + size], at + size


def _numbers(pem: str) -> tuple[int, int]:
    """n و d از کلید PKCS#8 (یا PKCS#1) بدون رمز."""
    body = re.fullmatch(r"\s*-----BEGIN (RSA )?PRIVATE KEY-----([A-Za-z0-9+/=\s]+)-----END (RSA )?PRIVATE KEY-----\s*", pem)
    if not body:
        raise ValueError
    _, inner, _ = _der(base64.b64decode(re.sub(r"\s", "", body[2]), validate=True))
    if not body[1]:
        at = 0
        for _ in range(3):  # نسخه، الگوریتم، خود کلید
            kind, part, at = _der(inner, at)
        if kind != 4:
            raise ValueError
        _, inner, _ = _der(part)
    values, at = [], 0
    for _ in range(4):  # نسخه، n، e، d
        kind, part, at = _der(inner, at)
        if kind != 2:
            raise ValueError
        values.append(int.from_bytes(part, "big"))
    if values[1].bit_length() < 1024 or pow(pow(2, values[2], values[1]), values[3], values[1]) != 2:
        raise ValueError
    return values[1], values[3]


def _sign(message: bytes, n: int, d: int) -> bytes:
    """RS256 همان RSASSA-PKCS1-v1_5 با SHA-256."""
    size = (n.bit_length() + 7) // 8
    tail = _DIGEST + hashlib.sha256(message).digest()
    block = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
    return pow(int.from_bytes(block, "big"), d, n).to_bytes(size, "big")


def _assertion(key: dict, now: float) -> str:
    part = lambda data: base64.urlsafe_b64encode(data).rstrip(b"=").decode()
    claims = {"iss": key["email"], "scope": SCOPE, "aud": AUDIENCE, "iat": int(now) - 30, "exp": int(now) + 3000}
    text = f"{part(json.dumps({'alg': 'RS256', 'typ': 'JWT', 'kid': key['id']}).encode())}.{part(json.dumps(claims).encode())}"
    return f"{text}.{part(_sign(text.encode(), *_numbers(key['key'])))}"


def read_key(text: str) -> dict:
    """فایل JSON کلید؛ خطا می‌گوید چه چیزی اشتباه است چون چند فایل شبیه هم در Google Cloud هست."""
    try:
        data = json.loads(text)
    except ValueError:
        raise AnalyticsError("این متن فایل JSON کلید نیست. همان فایلی را بدهید که Google Cloud بعد از «Create new key» دانلود کرد.") from None
    if isinstance(data, dict) and ("installed" in data or "web" in data):
        raise AnalyticsError("این فایل OAuth client است، نه کلید سرویس‌اکانت. از «\u2066Service Accounts > Keys > Create new key > JSON\u2069» فایل بگیرید.")
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise AnalyticsError("این فایل کلید سرویس‌اکانت نیست. باید داخلش \"type\": \"service_account\" باشد.")
    key = {"email": str(data.get("client_email") or ""), "key": str(data.get("private_key") or ""), "id": str(data.get("private_key_id") or ""), "project": str(data.get("project_id") or "")}
    if not re.fullmatch(r"[A-Za-z0-9._-]+@[A-Za-z0-9.-]+\.gserviceaccount\.com", key["email"]) or not re.fullmatch(r"[a-z0-9.:-]{0,80}", key["project"]):
        raise AnalyticsError("ایمیل یا نام پروژهٔ داخل فایل کامل نیست. فایل را دوباره دانلود کنید.")
    try:
        _numbers(key["key"])
    except (ValueError, IndexError):
        raise AnalyticsError("private_key داخل فایل خوانده نشد. کل فایل را بدون تغییر بدهید.") from None
    return key


def connect(text: str) -> dict:
    """کلید را واقعاً با گرفتن فهرست Propertyها آزمایش می‌کند و فقط اگر گوگل پذیرفت ذخیره می‌کند."""
    key = read_key(text)
    found = _properties(key)
    with _lock:
        ws.write_secret(_path(), key)
    return {**status(), "properties": len(found)}


def disconnect() -> dict:
    with _lock:
        _path().unlink(missing_ok=True)
        _token.clear()
    return status()


# ---------- درخواست ----------

def _access(key: dict) -> str:
    with _lock:
        if _token.get("for") == key["id"] + key["email"] and _token["until"] > time.time() + 60:
            return _token["value"]
        now = time.time()
        body = urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": _assertion(key, now)}).encode()
        reply = _send(GOOGLE["token"], body, {"Content-Type": "application/x-www-form-urlencoded"}, key)
        if not reply.get("access_token"):
            raise AnalyticsError("گوگل توکن نداد. کمی بعد دوباره امتحان کنید.")
        _token.update({"for": key["id"] + key["email"], "until": now + int(reply.get("expires_in") or 3000), "value": reply["access_token"]})
        return _token["value"]


def _send(url: str, body: bytes | None, headers: dict, key: dict) -> dict:
    request = urllib.request.Request(url, body, {"Accept": "application/json", "User-Agent": "seo-workspace", **headers})
    try:
        with oauth.OPENER.open(request, timeout=60) as response:  # ریدایرکت دنبال نمی‌شود
            return json.loads(response.read(LIMIT))
    except urllib.error.HTTPError as exc:
        with exc:
            raise AnalyticsError(_problem(exc.code, exc.read(50_000), key)) from None
    except (OSError, ValueError):
        raise AnalyticsError("ارتباط با گوگل برقرار نشد. چند دقیقه بعد دوباره امتحان کنید.") from None


def _api(name: str, path: str, body: dict | None = None, key: dict | None = None) -> dict:
    key = key or _load()
    if not key:
        raise AnalyticsError("Google Analytics هنوز وصل نیست. مدیر آن را در «اتصال‌ها» وصل می‌کند.")
    return _send(f"{GOOGLE[name]}/{path}", None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {_access(key)}"}, key)


def _problem(status_code: int, raw: bytes, key: dict) -> str:
    try:
        data = json.loads(raw)
        error = data.get("error")
        message = str(error.get("message") or "") if isinstance(error, dict) else str(data.get("error_description") or error or "")
        text = json.dumps(data).lower()
    except (ValueError, AttributeError):
        message = text = ""
    if "invalid_grant" in text:
        if "account not found" in text or "invalid email" in text:
            return "گوگل این سرویس‌اکانت را پیدا نکرد؛ شاید حذف شده است. کلید تازه بسازید."
        return "گوگل این کلید را نپذیرفت؛ شاید حذف یا غیرفعال شده است. در Google Cloud کلید تازه بسازید."
    if "service_disabled" in text or "has not been used in project" in text or "accessnotconfigured" in text:
        name = "Google Analytics Admin API" if "analyticsadmin" in text else "Google Analytics Data API"
        return f"«{name}» در پروژهٔ {key['project'] or 'Google Cloud'} روشن نیست. در Google Cloud، بخش \u2066APIs & Services > Library\u2069، آن را Enable کنید و چند دقیقه بعد دوباره امتحان کنید."
    if status_code == 403:
        return f"این Property با سرویس‌اکانت به اشتراک گذاشته نشده است. در GA4، بخش \u2066Admin > Property access management\u2069، ایمیل {key['email']} را با نقش Viewer اضافه کنید."
    if status_code == 429 or "resource_exhausted" in text:
        return "سقف درخواست Google Analytics برای این Property پر شده است. یک ساعت دیگر دوباره امتحان کنید."
    if status_code == 401:
        return "گوگل دسترسی این کلید را رد کرد. کلید تازه بسازید و دوباره وصل کنید."
    if status_code >= 500:
        return "Google Analytics الان جواب نمی‌دهد. چند دقیقه بعد دوباره امتحان کنید."
    return f"Google Analytics درخواست را نپذیرفت ({status_code}): {message[:300]}"


# ---------- Propertyها ----------

def _properties(key: dict | None = None) -> list[dict]:
    out, page = [], ""
    for _ in range(10):
        reply = _api("admin", f"accountSummaries?pageSize=200{'&pageToken=' + quote(page, safe='') if page else ''}", key=key)
        for account in reply.get("accountSummaries", []):
            out += [{"id": p["property"].split("/")[-1], "name": p.get("displayName", ""), "account": account.get("displayName", "")} for p in account.get("propertySummaries", []) if p.get("property")]
        page = reply.get("nextPageToken", "")
        if not page:
            break
    return out


def properties() -> list[dict]:
    return _properties()


def check(property_id) -> str:
    text = str(property_id or "").strip().removeprefix("properties/")
    if not re.fullmatch(r"\d{4,15}", text):
        raise AnalyticsError("شناسهٔ Property فقط عدد است؛ مثلاً 123456789. شناسهٔ G-… مربوط به تگ است، نه Property.")
    return text


def sites(property_id: str) -> list[str]:
    """دامنهٔ جریان‌های وب همین Property؛ برای دیدن اینکه اشتباهی Property سایت دیگری انتخاب نشده باشد."""
    reply = _api("admin", f"properties/{check(property_id)}/dataStreams?pageSize=50")
    hosts = [urlsplit((s.get("webStreamData") or {}).get("defaultUri") or "").hostname for s in reply.get("dataStreams", [])]
    return sorted({h.lower().removeprefix("www.") for h in hosts if h})


# ---------- گزارش ----------

def exactly(field: str, value: str) -> dict:
    return {"filter": {"fieldName": field, "stringFilter": {"matchType": "EXACT", "value": value}}}


def among(field: str, values: list[str]) -> dict:
    return {"filter": {"fieldName": field, "inListFilter": {"values": values, "caseSensitive": True}}}


def ask(dimensions: list[str], metrics: list[str], span: list[str], where: list[dict] = (), limit: int = ROWS, order: str = "") -> dict:
    """یک گزارش برای reports."""
    body = {"dimensions": [{"name": d} for d in dimensions], "metrics": [{"name": m} for m in metrics], "dateRanges": [{"startDate": span[0], "endDate": span[1]}], "limit": str(limit)}
    if where:
        body["dimensionFilter"] = where[0] if len(where) == 1 else {"andGroup": {"expressions": list(where)}}
    if order:
        body["orderBys"] = [{"metric": {"metricName": order}, "desc": True}]
    return body


# گوگل بعضی سنجه‌های خرید را کنار بعضی بُعدها نمی‌پذیرد؛ هم‌معنای هر کدام
TWINS = {"ecommercePurchases": "transactions", "purchaseRevenue": "totalRevenue"}


def reports(property_id: str, asked: dict[str, dict]) -> dict[str, dict]:
    """چند گزارش با هم. اگر گوگل ترکیب سنجه و بُعد را نپذیرفت، یک بار با سنجهٔ هم‌معنا می‌پرسد."""
    try:
        return _reports(property_id, asked)
    except AnalyticsError as exc:
        if "compatible" not in str(exc).lower():
            raise
    text = json.dumps(asked)
    for name, twin in TWINS.items():
        text = text.replace(f'"{name}"', f'"{twin}"')
    found, back = _reports(property_id, json.loads(text)), {twin: name for name, twin in TWINS.items()}
    return {name: {**table, "rows": [{back.get(k, k): v for k, v in r.items()} for r in table["rows"]]} for name, table in found.items()}


def _reports(property_id: str, asked: dict[str, dict]) -> dict[str, dict]:
    """هر درخواست گوگل حداکثر پنج گزارش می‌پذیرد."""
    out, names = {}, list(asked)
    for at in range(0, len(names), 5):
        group = names[at:at + 5]
        reply = _api("data", f"properties/{check(property_id)}:batchRunReports", {"requests": [asked[n] for n in group]})
        found = reply.get("reports", [])
        if len(found) != len(group):
            raise AnalyticsError("پاسخ Google Analytics کامل نبود و ذخیره نشد. دوباره امتحان کنید.")
        out.update({name: _table(report) for name, report in zip(group, found)})
    return out


def _table(report: dict) -> dict:
    dims, metrics = ([h["name"] for h in report.get(kind, [])] for kind in ("dimensionHeaders", "metricHeaders"))
    rows = [{**{d: v.get("value", "") for d, v in zip(dims, r.get("dimensionValues", []))}, **{m: _number(v.get("value")) for m, v in zip(metrics, r.get("metricValues", []))}} for r in report.get("rows", [])]
    meta = report.get("metadata") or {}
    return {"rows": rows, "count": int(report.get("rowCount") or 0), "currency": meta.get("currencyCode", ""), "zone": meta.get("timeZone", ""),
            "hidden": bool(meta.get("subjectToThresholding")), "other": bool(meta.get("dataLossFromOtherRow")), "sampled": bool(meta.get("samplingMetadatas"))}


def _number(value) -> float:
    try:
        number = float(value or 0)
    except ValueError:
        return 0
    return int(number) if number == int(number) else round(number, 2)


# ---------- فایل CSV گزارش Landing page ----------

# نام ستون‌ها به زبان رابط GA4 بستگی دارد؛ بخشی از نام کافی است
COLUMNS = {
    "page": ("landing page", "zielseite", "landingpage", "صفحهٔ فرود", "صفحه فرود", "صفحهٔ ورودی", "page path", "seitenpfad", "صفحه"),
    "sessions": ("sessions", "sitzungen", "جلسه", "جلسات", "نشست"),
    "leads": ("key events", "conversions", "schlüsselereignisse", "wichtige ereignisse", "رویدادهای کلیدی", "رویداد کلیدی", "لید"),
    "orders": ("ecommerce purchases", "purchases", "transactions", "e-commerce-käufe", "käufe", "خرید", "سفارش"),
    "revenue": ("purchase revenue", "total revenue", "gesamtumsatz", "umsatz", "einnahmen", "درآمد", "فروش"),
}


def _amount(text: str) -> float:
    """1,234.5 یا 1.234,5 یا رقم فارسی."""
    text = str(text).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬٫", "01234567890123456789,."))
    text = re.sub(r"[^\d.,-]", "", text)
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", text) or re.fullmatch(r"-?\d+,\d{1,2}", text):
        text = text.replace(".", "").replace(",", ".")
    return _number(re.sub(r",", "", text) or 0)


def read_csv(text: str) -> dict:
    """گزارش «Landing page» با هر زبان؛ خط‌های # و بخش‌های دیگر فایل کنار می‌روند. تاریخ اگر داخل فایل باشد خوانده می‌شود."""
    text = text.lstrip("\ufeff")
    days = re.findall(r"^#[^\n]*?:\s*(20\d{2})-?(\d{2})-?(\d{2})\s*$", text, re.M)
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    head, columns, mark = -1, {}, ","
    for at, line in enumerate(lines[:60]):
        mark = max(",;\t", key=line.count)
        names = [c.strip().lower() for c in next(csv.reader([line], delimiter=mark), [])]
        found = {}
        for key, words in COLUMNS.items():
            spot = next((i for word in words for i, name in enumerate(names) if name.startswith(word) and i not in found.values()), None)
            if spot is not None:
                found[key] = spot
        if "page" in found and "sessions" in found:
            head, columns = at, found
            break
    if head < 0:
        raise AnalyticsError("ستون‌های «Landing page» و «Sessions» در این فایل پیدا نشد. در GA4 گزارش \u2066Engagement > Landing page\u2069 را باز و از \u2066Share this report > Download file > CSV\u2069 بگیرید.")
    if not columns.keys() & {"leads", "orders", "revenue"}:
        raise AnalyticsError("این فایل ستون Key events یا Total revenue ندارد، پس فروش و لید از آن معلوم نمی‌شود.")
    rows = []
    for cells in csv.reader(io.StringIO("\n".join(lines[head + 1:])), delimiter=mark):
        if len(cells) <= max(columns.values()):
            continue
        page = cells[columns["page"]].strip()
        if not page or not (page.startswith(("/", "http")) or page == "(not set)"):  # ردیف جمع یا جدول بعدی همان فایل
            if rows and page:
                break
            continue
        rows.append({"page": page, **{k: _amount(cells[i]) for k, i in columns.items() if k != "page"}})
    if not rows:
        raise AnalyticsError("در این فایل هیچ صفحه‌ای پیدا نشد.")
    return {"rows": rows[:ROWS], "columns": sorted(columns), "span": ["-".join(d) for d in days[:2]] if len(days) >= 2 else []}


def path_key(text: str) -> str:
    """یک شکل برای مسیر صفحه در GA4 و سرچ کنسول: بدون دامنه، پارامتر و / پایانی؛ حروف فارسی باز می‌شوند."""
    path = urlsplit(text).path if text.startswith("http") else text.split("#")[0].split("?")[0]
    return unquote(path, errors="replace").rstrip("/").lower() or "/"
