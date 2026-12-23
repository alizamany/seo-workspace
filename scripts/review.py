"""بررسی تک‌تک صفحه‌های مشکل‌دار: روند، عبارت‌ها و وضعیت ایندکس. همهٔ حساب‌ها اینجاست، نه در مدل زبانی."""
from __future__ import annotations

import csv
import io
import json
import re
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

import answers
import fetch
import keywords as kw
import mcp_client
import normalize as nz
import onpage
import workspace as ws

WINDOW = 28              # روز؛ چهار هفتهٔ کامل
TREND_DAYS = 196         # ۲۸ هفته، برای دیدن حدود شش ماه
GSC_HISTORY = 480
MAX_PAGES = 50
CLICK_CHANGE = 10        # درصد؛ کمتر از این نوسان عادی حساب می‌شود
FEW_CLICKS = 30
MAX_ROWS = 1500          # عبارت برای هر صفحه؛ بیشترین کلیک و نمایش
UNDER = "/*"             # آدرسی که با این تمام شود یعنی خود آدرس و همهٔ زیرصفحه‌هایش
BASELINES = {"previous": "۲۸ روز قبل از آن", "start": "پیش از شروع کار سئو", "year": "همین روزها در سال قبل"}
HIDDEN = "عبارت‌هایی که گوگل نشان نمی‌دهد"
DEVICES = {"MOBILE": "موبایل", "DESKTOP": "دسکتاپ", "TABLET": "تبلت"}
BUCKETS = [("۱ تا ۳", 0, 3.5), ("۴ تا ۱۰", 3.5, 10.5), ("۱۱ تا ۲۰", 10.5, 20.5), ("پایین‌تر از ۲۰", 20.5, 1000)]
# همان تشخیص به زبان ساده
MEANING = {
    "افت جایگاه": "صفحه در نتیجه‌های گوگل پایین‌تر رفته است؛ کمتر به چشم می‌آید و کمتر کلیک می‌گیرد.",
    "کاهش نمایش بدون افت جایگاه": "جایگاه بدتر نشده ولی صفحه کمتر دیده می‌شود؛ یا مردم کمتر جست‌وجو می‌کنند یا صفحه برای بعضی عبارت‌ها دیگر نشان داده نمی‌شود.",
    "افت CTR بدون افت جایگاه": "صفحه به همان اندازه دیده می‌شود ولی کمتر روی آن کلیک می‌کنند؛ معمولاً عنوان یا ظاهر نتیجه‌های گوگل عوض شده است.",
    "ترکیبی یا جزئی": "یک علت روشن دیده نمی‌شود؛ چند تغییر کوچک کنار هم کلیک را کم کرده‌اند.",
}
ADVICE = {
    "افت جایگاه": "صفحهٔ خودتان را با سه نتیجهٔ اول برای عبارت‌های رو به افت مقایسه کنید: نیت، پوشش موضوع، تازگی و لینک داخلی.",
    "کاهش نمایش بدون افت جایگاه": "روند تقاضا و فصل را بررسی کنید؛ اگر عبارت‌هایی کامل حذف شده‌اند، بخش مربوط در صفحه هست یا نه.",
    "افت CTR بدون افت جایگاه": "Title و Meta را با نتیجه‌های فعلی گوگل مقایسه کنید و ببینید پاسخ هوش مصنوعی یا تبلیغ بالای نتیجه‌ها آمده یا نه.",
    "ترکیبی یا جزئی": "عبارت‌های رو به افت را یکی‌یکی ببینید؛ علت واحدی دیده نمی‌شود.",
}
_lock = threading.RLock()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "review.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {"pages": []}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "review.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _same(url: str) -> str:
    parts = urlsplit(url)
    return (parts.netloc.removeprefix("www.") + parts.path.rstrip("/") + (f"?{parts.query}" if parts.query else "")).lower()


def resolve(project: dict, known: list[str], text: str) -> str:
    """آدرس کامل صفحه؛ اگر همان صفحه را از سرچ کنسول می‌شناسیم، دقیقاً شکل همان (با www یا / پایانی)."""
    text = text.strip().strip("`<>\"'")
    if text.endswith("*"):
        return resolve(project, known, text.rstrip("*")).split("?")[0].rstrip("/") + UNDER
    if text.startswith("/"):
        site = project["site_url"]
        text = (f"https://{site[10:]}" if site.startswith("sc-domain:") else site.rstrip("/")) + text
    elif not re.match(r"https?://", text):
        text = f"https://{text}"
    url = kw.canonical(text)
    if re.search(r"\s", url) or not kw._own_url(project, url):
        raise ws.WorkspaceError(f"این آدرس از سایت همین پروژه نیست: {text[:100]}")
    return next((k for k in known if _same(k) == _same(url)), url)


def pattern(url: str) -> str:
    """فیلتر سرچ کنسول: فقط همین آدرس، یا آدرس و زیرصفحه‌ها. /blog شامل /blogger نمی‌شود."""
    if url.endswith(UNDER):
        return f"^{fetch.re2_escape(url[:-len(UNDER)])}([/?#].*)?$"
    return f"^{fetch.re2_escape(url)}(#.*)?$"


def covers(scope: str, url: str) -> bool:
    """آیا این صفحه داخل محدودهٔ انتخاب‌شده است؟ www و / پایانی فرقی نمی‌کنند."""
    page = _same(kw.canonical(url))
    if not scope.endswith(UNDER):
        return page == _same(kw.canonical(scope))
    base = _same(kw.canonical(scope[:-len(UNDER)]))
    return page == base or page.startswith((base + "/", base + "?"))


def _known(slug: str) -> list[str]:
    store = kw.load(slug)
    urls = {p["page"] for k in store["keywords"].values() for p in k.get("pages", [])}
    urls |= {r["page"] for s in ws.list_snapshots(slug) if s["meta"]["kind"] == "pages" for r in s["data"].get("top_rows", [])}
    return sorted(kw.canonical(u) for u in urls) + store["pages"]


def add(slug: str, text: str) -> dict:
    """هر سطر: آدرس، و در صورت نیاز | شرح مشکل."""
    project, known, skipped = ws.load_project(slug), _known(slug), []
    with _lock:
        data = load(slug)
        before = len(data["pages"])
        for line in filter(None, (raw.strip() for raw in text.splitlines())):
            address, _, note = line.partition("|")
            try:
                url = resolve(project, known, address)
            except ws.WorkspaceError:
                skipped.append(line[:120])
                continue
            page = next((p for p in data["pages"] if p["url"] == url), None)
            if page is None:
                if len(data["pages"]) >= MAX_PAGES:
                    skipped.append(line[:120])
                    continue
                page = {"url": url, "note": ""}
                data["pages"].append(page)
            page["note"] = note.strip()[:300] or page["note"]
        _save(slug, data)
        return {"added": len(data["pages"]) - before, "skipped": skipped}


def remove(slug: str, url: str) -> dict:
    with _lock:
        data = load(slug)
        data["pages"] = [p for p in data["pages"] if p["url"] != url]
        _save(slug, data)
        return {"ok": True}


# ---------- واکشی ----------

def spans(project: dict, baseline: str, today: date | None = None) -> dict:
    if baseline not in BASELINES:
        raise ws.WorkspaceError("نوع مقایسه شناخته نشد.")
    end = (today or date.today()) - timedelta(days=fetch.GSC_LAG_DAYS)
    start = end - timedelta(days=WINDOW - 1)
    if baseline == "start":
        if not project["work_started"]:
            raise ws.WorkspaceError("تاریخ شروع کار سئو ثبت نشده است. آن را در «زمینه و قوانین»، بخش تنظیمات، بنویسید.")
        prev_end = date.fromisoformat(project["work_started"]) - timedelta(days=1)
        if prev_end >= start:
            raise ws.WorkspaceError("از شروع کار هنوز ۲۸ روز نگذشته است؛ مقایسه با ۲۸ روز قبل را انتخاب کنید.")
    else:
        prev_end = end - timedelta(days=364 if baseline == "year" else WINDOW)
    prev_start = prev_end - timedelta(days=WINDOW - 1)
    if (end - prev_start).days > GSC_HISTORY:
        raise ws.WorkspaceError("سرچ کنسول فقط ۱۶ ماه اخیر را دارد؛ مقایسهٔ دیگری انتخاب کنید.")
    first = min(prev_start, end - timedelta(days=TREND_DAYS - 1))
    return {"current": [start.isoformat(), end.isoformat()], "previous": [prev_start.isoformat(), prev_end.isoformat()], "trend": [first.isoformat(), end.isoformat()]}


def _merged(data: dict, dimension: str) -> dict:
    """همهٔ ردیف‌های مقایسه از CSV کامل؛ اگر نیامد، فهرست‌های کوتاه خود پاسخ."""
    complete = True
    try:
        raw = list(csv.DictReader(io.StringIO(mcp_client.download(data["csv"], kw.MAX_DOWNLOAD).decode("utf-8-sig"))))
        rows = [_row(r, dimension) for r in raw]
    except (ws.WorkspaceError, KeyError, ValueError):
        complete = False
        rows = [_row(r, dimension) for name in ("losers", "winners", "lost", "new") for r in data.get(name, [])]
    rows = list({r[dimension]: r for r in rows}.values())
    rows.sort(key=lambda r: (-(r["clicks_prev"] + r["clicks_cur"]), -(r["impr_prev"] + r["impr_cur"])))
    return {"rows": rows[:MAX_ROWS], "count": len(rows), "complete": complete}


def _row(r: dict, dimension: str) -> dict:
    out = {dimension: r[dimension], "status": r["status"]}
    for key in ("clicks_prev", "clicks_cur", "impr_prev", "impr_cur"):
        out[key] = int(float(r[key] or 0))
    out["clicks_delta"] = out["clicks_cur"] - out["clicks_prev"]
    for key in ("pos_prev", "pos_cur"):
        out[key] = float(r[key]) if r.get(key) else None
    return out


def fetch_page(slug: str, url: str, baseline: str = "previous") -> dict:
    project = ws.load_project(slug)
    if project.get("sample") or not project["gsc"]:
        raise ws.WorkspaceError("این پروژه به سرچ کنسول وصل نیست.")
    if url not in [p["url"] for p in load(slug)["pages"]]:
        raise ws.WorkspaceError("این صفحه در فهرست بررسی نیست.")
    span = spans(project, baseline)
    base = {"site_url": project["site_url"], "page_regex": pattern(url)}
    if project["country"]:
        base["country"] = project["country"]
    daily = mcp_client.call("gsc_query", {**base, "dimensions": ["date"], "sort_by": "date", "start_date": span["trend"][0], "end_date": span["trend"][1], "top_n": 200})
    rows, partial = kw._all_rows(daily, lambda r: {"date": r["date"], "clicks": int(float(r["clicks"])), "impressions": int(float(r["impressions"])), "position": float(r["position"] or 0)})
    if partial:
        # ردیف‌های ناقص، دورهٔ اخیر را صفر نشان می‌دهد
        raise ws.WorkspaceError("روند روزانه کامل گرفته نشد؛ دوباره امتحان کنید یا مقایسه با ۲۸ روز قبل را انتخاب کنید.")
    under = url.endswith(UNDER)
    dates = {f"{name}_{edge}": span[name][k] for name in ("current", "previous") for k, edge in enumerate(("start", "end"))}
    replies = [daily]

    def compared(dimension):
        replies.append(mcp_client.call("gsc_compare_periods", {**base, **dates, "dimension": dimension, "min_impressions": 0, "top_n": 200}))
        return _merged(replies[-1], dimension)

    def by_device(name):
        replies.append(mcp_client.call("gsc_query", {**base, "dimensions": ["device"], "start_date": span[name][0], "end_date": span[name][1]}))
        return {r["device"]: {k: r.get(k) for k in ("clicks", "impressions", "position")} for r in replies[-1].get("top_rows", [])}
    words, inside = compared("query"), compared("page") if under else None
    devices = {name: by_device(name) for name in ("current", "previous")}
    if {r.get("site_url") for r in replies} != {project["site_url"]}:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    try:
        index = {} if under else mcp_client.call("gsc_inspect_url", {"site_url": project["site_url"], "url": url})
    except mcp_client.McpError as exc:
        index = {"error": str(exc)}
    record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "baseline": baseline, "span": span, "daily": rows,
              "words": words, "inside": inside, "devices": devices, "index": index}
    with _lock:
        data = load(slug)
        for page in data["pages"]:
            if page["url"] == url:
                page["data"] = record
        _save(slug, data)
    return {"ok": True}


def read_content(slug: str, url: str, text: str = "") -> dict:
    """محتوای خود صفحه: از آدرس زنده، یا از کدی که کاربر چسبانده است."""
    project = ws.load_project(slug)
    if url.endswith(UNDER):
        raise ws.WorkspaceError("محتوا فقط برای یک آدرس خوانده می‌شود، نه برای زیرصفحه‌ها.")
    if url not in [p["url"] for p in load(slug)["pages"]]:
        raise ws.WorkspaceError("این صفحه در فهرست بررسی نیست.")
    if project.get("sample") and not text:
        raise ws.WorkspaceError("پروژهٔ نمونه سایت واقعی ندارد؛ کد یک صفحه را بچسبانید.")
    content = onpage.from_text(url, text) if text else onpage.read(project, url)
    with _lock:
        data = load(slug)
        for page in data["pages"]:
            if page["url"] == url:
                page["content"] = content
        _save(slug, data)
    return {"ok": True}


def content_view(page: dict, full: dict | None) -> dict | None:
    content = page.get("content")
    if not content:
        return None
    rows = full["groups"]["all"] + full["groups"]["lost"] if full else []
    return {**{k: content[k] for k in ("at", "source", "title", "meta", "words", "links", "schema", "images", "no_alt")}, "heads": content["heads"],
            "findings": onpage.check(content, page["url"], rows), "coverage": onpage.coverage(content, rows)}


# ---------- تحلیل عددی ----------

def _total(rows: list[dict], span: list[str]) -> dict:
    used = [r for r in rows if span[0] <= r["date"] <= span[1]]
    clicks, impressions = sum(r["clicks"] for r in used), sum(r["impressions"] for r in used)
    return {"clicks": clicks, "impressions": impressions, "ctr": nz.ctr(clicks, impressions),
            "position": round(sum((r["position"] or 0) * r["impressions"] for r in used) / impressions, 1) if impressions else None}


def _weeks(rows: list[dict], span: list[str]) -> list[dict]:
    end, by_day, out = date.fromisoformat(span[1]), {r["date"]: r for r in rows}, []
    start = date.fromisoformat(span[0])
    while end - timedelta(days=6) >= start:
        days = [(end - timedelta(days=i)).isoformat() for i in range(7)]
        week = _total([by_day[d] for d in days if d in by_day], [days[-1], days[0]])
        out.append({"date": days[-1], **week})
        end -= timedelta(days=7)
    return out[::-1]


def _words(data: dict) -> tuple[list[dict], bool]:
    """ردیف‌های مقایسه و اینکه بررسی با همین نسخهٔ ابزار گرفته شده است یا نه."""
    if "words" in data:
        return data["words"]["rows"], True
    rows = {r["query"]: r for name in ("losers", "winners", "lost", "new") for r in data["queries"].get(name, [])}
    return list(rows.values()), False


def groups(rows: list[dict]) -> dict:
    """همان تب‌هایی که کاربر می‌بیند؛ بستهٔ زمینه هم از همین‌ها ساخته می‌شود."""
    by_views = lambda r: -r["impr_cur"]
    return {"all": sorted((r for r in rows if r["impr_cur"]), key=lambda r: (-r["clicks_cur"], -r["impr_cur"])),
            "losers": sorted((r for r in rows if r["clicks_delta"] < 0), key=lambda r: (r["clicks_delta"], -r["impr_prev"])),
            "winners": sorted((r for r in rows if r["clicks_delta"] > 0), key=lambda r: (-r["clicks_delta"], -r["impr_cur"])),
            "lost": sorted((r for r in rows if r["status"] == "lost"), key=lambda r: (-r["clicks_prev"], -r["impr_prev"])),
            "new": sorted((r for r in rows if r["status"] == "new"), key=lambda r: (-r["clicks_cur"], -r["impr_cur"])),
            "near": sorted((r for r in rows if r["pos_cur"] and 4 < r["pos_cur"] <= 20 and r["impr_cur"] >= 20), key=by_views)}


def _sum(rows: list[dict]) -> dict:
    return {k: sum(r[k] for r in rows) for k in ("clicks_prev", "clicks_cur", "impr_prev", "impr_cur")}


def causes(rows: list[dict], delta: int) -> list[dict]:
    """تغییر کلیک به تفکیک علت محتمل هر عبارت. جمع ردیف‌ها دقیقاً تغییر کلیک صفحه است."""
    out = []
    down = [r for r in rows if r["clicks_delta"] < 0]
    for hint in {r["hint"]: 0 for r in down}:
        mine = sorted((r for r in down if r["hint"] == hint), key=lambda r: r["clicks_delta"])
        out.append({"title": hint, "count": len(mine), "delta": sum(r["clicks_delta"] for r in mine), "examples": [r["label"] for r in mine[:3]]})
    out.sort(key=lambda c: c["delta"])
    up = sorted((r for r in rows if r["clicks_delta"] > 0), key=lambda r: -r["clicks_delta"])
    if up:
        out.append({"title": "عبارت‌های رو به رشد", "count": len(up), "delta": sum(r["clicks_delta"] for r in up), "examples": [r["label"] for r in up[:3]]})
    hidden = delta - sum(c["delta"] for c in out)
    if hidden:
        out.append({"title": HIDDEN, "count": None, "delta": hidden, "examples": []})
    return out


def _splits(rows: list[dict], data: dict, brands: list[str]) -> dict:
    keys = [nz.query_key(b) for b in brands if b]
    branded = [any(k in nz.query_key(r["label"]) for k in keys) for r in rows]
    inside = lambda pos, low, high: pos is not None and low <= pos < high
    devices, old = (data.get("devices") or {}).get("current", {}), (data.get("devices") or {}).get("previous", {})
    return {
        "brand": [{"title": title, **_sum([r for r, b in zip(rows, branded) if b == flag])} for title, flag in (("با نام برند", True), ("بدون نام برند", False))] if keys else [],
        "devices": [{"title": DEVICES.get(d, d), "clicks_prev": old.get(d, {}).get("clicks", 0), "clicks_cur": devices.get(d, {}).get("clicks", 0),
                     "impr_prev": old.get(d, {}).get("impressions", 0), "impr_cur": devices.get(d, {}).get("impressions", 0)} for d in DEVICES if d in devices or d in old],
        "positions": [{"title": title, "count_prev": sum(inside(r["pos_prev"], low, high) for r in rows), "count_cur": sum(inside(r["pos_cur"], low, high) for r in rows),
                       "clicks_cur": sum(r["clicks_cur"] for r in rows if inside(r["pos_cur"], low, high))} for title, low, high in BUCKETS]}


def report(page: dict, dashboard: dict, brands: list[str] = ()) -> dict | None:
    data = page.get("data")
    if not data:
        return None
    span, index, under = data["span"], data["index"], page["url"].endswith(UNDER)
    cur, prev = _total(data["daily"], span["current"]), _total(data["daily"], span["previous"])
    raw, fresh = _words(data)
    rows = [nz.compare_row(r, "query") for r in raw]
    group = groups(rows)
    findings: list[dict] = []

    def found(level, title, evidence, action="", meaning="", tab=""):
        findings.append({"level": level, "title": title, "evidence": evidence, "action": action, "meaning": meaning, "tab": tab})
    if index.get("error"):
        found("info", "وضعیت ایندکس خوانده نشد", index["error"])
    elif not under:
        if index.get("verdict") != "PASS":
            found("bad", "گوگل این صفحه را ایندکس‌شده نمی‌داند", f"{index.get('coverage_state')}؛ robots: {index.get('robots_txt_state')}؛ ایندکس: {index.get('indexing_state')}؛ دریافت صفحه: {index.get('page_fetch_state')}",
                  "پیش از هر کار محتوایی همین را حل کنید: noindex، robots.txt، کد پاسخ و لینک داخلی.", "این صفحه احتمالاً در نتیجه‌های گوگل نمی‌آید، پس بهبود متن فعلاً اثری ندارد.")
        if index.get("canonical_mismatch"):
            found("bad", "گوگل صفحهٔ دیگری را اصلی می‌داند", f"انتخاب گوگل: {nz.display_url(index.get('google_canonical') or '-')}", "تگ canonical، تکرار محتوا و لینک‌های داخلی را بررسی کنید.", "گوگل به‌جای این صفحه، صفحهٔ دیگری از سایت را نشان می‌دهد.")
        crawled = (index.get("last_crawl_time") or "")[:10]
        if crawled and (date.fromisoformat(span["current"][1]) - date.fromisoformat(crawled)).days > 60:
            found("warn", "گوگل مدت زیادی به صفحه سر نزده", f"آخرین خزش: {crawled}", "از صفحه‌های قوی‌تر به آن لینک بدهید و lastmod نقشهٔ سایت را بررسی کنید.", "تغییرهای تازهٔ صفحه شاید هنوز به گوگل نرسیده باشد.")
    change, delta = nz.pct_change(cur["clicks"], prev["clicks"]), cur["clicks"] - prev["clicks"]
    numbers = f"کلیک {prev['clicks']} به {cur['clicks']}، نمایش {prev['impressions']} به {cur['impressions']}، جایگاه {prev['position'] or '-'} به {cur['position'] or '-'}، CTR {prev['ctr']}٪ به {cur['ctr']}٪"
    few = prev["clicks"] < FEW_CLICKS and cur["clicks"] < FEW_CLICKS
    if not cur["impressions"] and not prev["impressions"]:
        found("bad", "در هیچ‌کدام از دو دوره نمایش ندارد", "سرچ کنسول برای این آدرس داده‌ای نداد", "آدرس دقیق، ریدایرکت و ایندکس را بررسی کنید.")
    elif delta < 0 and (change or 0) <= -CLICK_CHANGE:
        kind = nz.diagnose({"status": "lost" if not cur["impressions"] else "changed", "pos_cur": cur["position"], "pos_prev": prev["position"],
                            "impr_pct": nz.pct_change(cur["impressions"], prev["impressions"]), "ctr_cur": cur["ctr"], "ctr_prev": prev["ctr"]})
        found("info" if few else "bad", f"افت کلیک {abs(change)}٪: {kind}", numbers + ("؛ حجم داده کم است و شاید نوسان باشد" if few else ""), ADVICE.get(kind, "وضعیت ایندکس و پاسخ صفحه را بررسی کنید."), MEANING.get(kind, ""), "losers")
        worst = group["losers"][:4]
        if worst:
            share = round(sum(r["clicks_delta"] for r in worst) / delta * 100)
            found("info" if few else "bad", f"{len(worst)} عبارت، {share}٪ از افت کلیک", "، ".join(f"{r['label']} ({r['clicks_prev']} به {r['clicks_cur']})" for r in worst) if share <= 100 else "، ".join(r["label"] for r in worst),
                  "اول همین‌ها را بررسی کنید؛ سرنخ هرکدام در فهرست هست.", "بیشترین کلیک از دست رفته مربوط به این عبارت‌هاست.", "losers")
    elif delta > 0 and (change is None or change >= CLICK_CHANGE):
        found("good", "رشد کلیک" + (f" {change}٪" if change is not None else ""), numbers)
    else:
        found("info", "کلیک تقریباً ثابت است", numbers, meaning="در این دو دوره تغییر معناداری در ورودی این صفحه دیده نمی‌شود.")
    site = _site(dashboard, span)
    if site and change is not None and not (under and _same(page["url"][:-len(UNDER)]).count("/") == 0):
        gap, evidence = change - site["pct"], f"تغییر کلیک این صفحه {change}٪، کل سایت {site['pct']}٪"
        if change <= -CLICK_CHANGE and gap <= -CLICK_CHANGE:
            found("warn", "افت این صفحه شدیدتر از کل سایت است", evidence, "دنبال تغییری بگردید که فقط به این صفحه خورده است: محتوا، لینک داخلی، رقیب تازه.", "بخشی از علت باید در خود همین صفحه یا عبارت‌هایش باشد.")
        elif change <= -CLICK_CHANGE and site["pct"] <= -CLICK_CHANGE:
            found("info", "کل سایت هم افت کرده است", evidence, "پیش از تغییر صفحه، فصل، تقاضا، مشکل فنی کل سایت و به‌روزرسانی گوگل را بررسی کنید.", "علت احتمالاً فقط در این صفحه نیست.")
    if cur["impressions"] >= 100 and not cur["clicks"]:
        found("warn", "نمایش دارد ولی کلیک نه", f"{cur['impressions']} نمایش در جایگاه {cur['position']}", "نیت عبارت‌ها با نوع صفحه می‌خواند؟ اگر بله، Title و Meta را اصلاح کنید.", "مردم صفحه را در گوگل می‌بینند ولی واردش نمی‌شوند.")
    gone = [r for r in group["lost"] if r["clicks_prev"] and r["impr_prev"] >= 5]
    if gone:
        found("warn", f"{len(gone)} عبارت کلیک‌دار کامل حذف شده", "، ".join(r["label"] for r in gone[:5]), "بررسی کنید بخش مربوط از صفحه حذف شده یا صفحهٔ دیگری جایش آمده است.", "این عبارت‌ها قبلاً بازدید می‌آوردند و حالا صفحه برایشان دیده نمی‌شود.", "lost")
    near = group["near"]
    if near:
        found("good", f"{len(near)} عبارت در جایگاه ۴ تا ۲۰", "، ".join(f"{r['label']} ({r['pos_cur']})" for r in near[:5]), "این‌ها با تقویت همین صفحه زودتر از صفحهٔ تازه نتیجه می‌دهند.", "گوگل صفحه را برای این عبارت‌ها مرتبط می‌داند و تا بالای صفحهٔ اول فاصلهٔ کمی مانده است.", "near")
    rivals = [] if under else [c for c in dashboard["cannibalization"] if any(_same(p["page"]) == _same(page["url"]) and p["share"] >= nz.CANNIBAL_MIN_SHARE for p in c["pages"])]
    if rivals:
        found("warn", f"هم‌خوری احتمالی در {len(rivals)} عبارت", "، ".join(c["query"] for c in rivals[:5]), "ببینید کدام صفحهٔ دیگر سایت برای همین عبارت‌ها دیده می‌شود.", "شاید دو صفحهٔ سایت خودتان برای یک عبارت با هم رقابت کنند.", "rivals")
    order = {"bad": 0, "warn": 1, "info": 2, "good": 3}
    inside = data.get("inside") or {}
    pages = [nz.compare_row(r, "page") for r in inside.get("rows", []) if "clicks_prev" in r]
    return {"at": data["at"], "baseline": data["baseline"], "span": span, "current": cur, "previous": prev, "weeks": _weeks(data["daily"], span["trend"]), "fresh": fresh,
            "count": data["words"]["count"] if fresh else len(rows), "complete": fresh and data["words"]["complete"], "groups": group, "causes": causes(rows, delta), "splits": _splits(rows, data, brands),
            "pages": groups(pages) if pages else None, "pages_count": inside.get("count", 0), "site": site,
            "rivals": [_rival(c, page["url"]) for c in rivals],
            "findings": sorted(findings, key=lambda f: order[f["level"]]), "index": {k: index.get(k) for k in ("verdict", "coverage_state", "last_crawl_time", "google_canonical", "inspection_link", "error")}}


def _rival(case: dict, url: str) -> dict:
    slim = lambda p: {"url": p["page"], "label": nz.display_url(p["page"]), "share": p["share"], "position": p["position"], "clicks": p["clicks"]}
    mine = next(p for p in case["pages"] if _same(p["page"]) == _same(url))
    return {"query": case["query"], "strength": case["strength"], "impressions": case["impressions"], "mine": slim(mine), "other": slim(next(p for p in case["pages"] if p is not mine)), "others": len(case["pages"]) - 1}


def _site(dashboard: dict, span: dict) -> dict | None:
    """تغییر کلیک کل سایت، فقط وقتی دقیقاً همین دو بازه در داده‌های پروژه هست."""
    view, totals = dashboard["view"], dashboard["totals"]
    if not totals or "compare_page" not in dashboard["sources"] or [view["current"], view["previous"]] != [span["current"], span["previous"]]:
        return None
    pct = nz.pct_change(totals["current"]["clicks"], totals["previous"]["clicks"])
    return None if pct is None else {"pct": pct, "current": totals["current"]["clicks"], "previous": totals["previous"]["clicks"]}


def detail(slug: str, url: str) -> dict:
    """گزارش کامل یک صفحه با همهٔ عبارت‌ها."""
    page = next((p for p in load(slug)["pages"] if p["url"] == url), None)
    if not page:
        raise ws.WorkspaceError("این صفحه در فهرست بررسی نیست.")
    full = report(page, nz.build_dashboard(slug), ws.load_project(slug)["brand_terms"])
    return {"report": full, "content": content_view(page, full)}


def _light(full: dict | None) -> dict | None:
    # عبارت‌ها با detail جدا گرفته می‌شوند تا فهرست صفحه‌ها سنگین نشود
    return full and {k: v for k, v in full.items() if k not in ("groups", "pages", "rivals", "causes", "splits")}


def view(slug: str) -> dict:
    project, data, dashboard = ws.load_project(slug), load(slug), nz.build_dashboard(slug)
    mine = {_same(p["url"]) for p in data["pages"]}
    losing = [{"url": kw.canonical(r["url"]), "label": r["label"], "delta": r["clicks_delta"]} for r in dashboard["pages"]["losers"] if _same(r["url"]) not in mine]
    reports = {p["url"]: report(p, dashboard, project["brand_terms"]) for p in data["pages"]}
    kept = {_same(a["subject"]) for a in answers.load(slug) if a["playbook"] == "page-review"}
    return {"pages": [{"url": p["url"], "answered": _same(p["url"]) in kept, "label": nz.display_url(p["url"].removesuffix("*")), "under": p["url"].endswith(UNDER), "note": p["note"], "report": _light(reports[p["url"]]), "content": content_view(p, reports[p["url"]])} for p in data["pages"]],
            "losing": losing[:8], "baselines": {k: v for k, v in BASELINES.items() if k != "start" or project["work_started"]}, "work_started": project["work_started"]}
