"""بررسی تک‌تک صفحه‌های مشکل‌دار: روند، عبارت‌ها و وضعیت ایندکس. همهٔ حساب‌ها اینجاست، نه در مدل زبانی."""
from __future__ import annotations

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
import workspace as ws

WINDOW = 28              # روز؛ چهار هفتهٔ کامل
TREND_DAYS = 196         # ۲۸ هفته، برای دیدن حدود شش ماه
GSC_HISTORY = 480
MAX_PAGES = 50
CLICK_CHANGE = 10        # درصد؛ کمتر از این نوسان عادی حساب می‌شود
FEW_CLICKS = 30
TOP_ROWS = 100
UNDER = "/*"             # آدرسی که با این تمام شود یعنی خود آدرس و همهٔ زیرصفحه‌هایش
BASELINES = {"previous": "۲۸ روز قبل از آن", "start": "پیش از شروع کار سئو", "year": "همین روزها در سال قبل"}
# همان تشخیص به زبان ساده
MEANING = {
    "افت جایگاه": "صفحه در نتیجه‌های گوگل پایین‌تر رفته است؛ کمتر به چشم می‌آید و کمتر کلیک می‌گیرد.",
    "کاهش نمایش با جایگاه ثابت": "رتبه سر جایش است ولی کمتر دیده می‌شود؛ یا مردم کمتر جست‌وجو می‌کنند یا صفحه برای بعضی عبارت‌ها دیگر نشان داده نمی‌شود.",
    "افت CTR با جایگاه ثابت": "صفحه به همان اندازه دیده می‌شود ولی کمتر روی آن کلیک می‌کنند؛ معمولاً عنوان یا ظاهر نتیجه‌های گوگل عوض شده است.",
    "ترکیبی یا جزئی": "یک علت روشن دیده نمی‌شود؛ چند تغییر کوچک کنار هم کلیک را کم کرده‌اند.",
}
ADVICE = {
    "افت جایگاه": "صفحهٔ خودتان را با سه نتیجهٔ اول برای عبارت‌های رو به افت مقایسه کنید: نیت، پوشش موضوع، تازگی و لینک داخلی.",
    "کاهش نمایش با جایگاه ثابت": "روند تقاضا و فصل را بررسی کنید؛ اگر عبارت‌هایی کامل حذف شده‌اند، بخش مربوط در صفحه هست یا نه.",
    "افت CTR با جایگاه ثابت": "Title و Meta را با نتیجه‌های فعلی گوگل مقایسه کنید و ببینید پاسخ هوش مصنوعی یا تبلیغ بالای نتیجه‌ها آمده یا نه.",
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
    compare = mcp_client.call("gsc_compare_periods", {**base, "dimension": "query", "min_impressions": 5, "top_n": 100, "current_start": span["current"][0], "current_end": span["current"][1],
                                                      "previous_start": span["previous"][0], "previous_end": span["previous"][1]})
    def entries(dimension):
        data = mcp_client.call("gsc_query", {**base, "dimensions": [dimension], "start_date": span["current"][0], "end_date": span["current"][1], "top_n": TOP_ROWS})
        if data.get("site_url") != project["site_url"]:
            raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
        return {"count": data.get("row_count", 0), "rows": [{k: r.get(k) for k in (dimension, "clicks", "impressions", "ctr", "position")} for r in data.get("top_rows", [])]}
    under = url.endswith(UNDER)
    top, inside = entries("query"), entries("page") if under else None
    if {daily.get("site_url"), compare.get("site_url")} != {project["site_url"]}:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    try:
        index = {} if under else mcp_client.call("gsc_inspect_url", {"site_url": project["site_url"], "url": url})
    except mcp_client.McpError as exc:
        index = {"error": str(exc)}
    record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "baseline": baseline, "span": span, "daily": rows,
              "top": top, "inside": inside, "queries": {k: compare.get(k, []) for k in ("losers", "winners", "lost", "new")}, "index": index}
    with _lock:
        data = load(slug)
        for page in data["pages"]:
            if page["url"] == url:
                page["data"] = record
        _save(slug, data)
    return {"ok": True}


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


def report(page: dict, cases: list[dict]) -> dict | None:
    data = page.get("data")
    if not data:
        return None
    span, index, under = data["span"], data["index"], page["url"].endswith(UNDER)
    cur, prev = _total(data["daily"], span["current"]), _total(data["daily"], span["previous"])
    rows = {k: [nz.compare_row(r, "query") for r in data["queries"][k]] for k in data["queries"]}
    findings: list[dict] = []

    def found(level, title, evidence, action="", meaning=""):
        findings.append({"level": level, "title": title, "evidence": evidence, "action": action, "meaning": meaning})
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
        found("info" if few else "bad", f"افت کلیک {abs(change)}٪: {kind}", numbers + ("؛ حجم داده کم است و شاید نوسان باشد" if few else ""), ADVICE.get(kind, "وضعیت ایندکس و پاسخ صفحه را بررسی کنید."), MEANING.get(kind, ""))
    elif delta > 0 and (change is None or change >= CLICK_CHANGE):
        found("good", "رشد کلیک" + (f" {change}٪" if change is not None else ""), numbers)
    else:
        found("info", "کلیک تقریباً ثابت است", numbers, meaning="در این دو دوره تغییر معناداری در ورودی این صفحه دیده نمی‌شود.")
    if cur["impressions"] >= 100 and not cur["clicks"]:
        found("warn", "نمایش دارد ولی کلیک نه", f"{cur['impressions']} نمایش در جایگاه {cur['position']}", "نیت عبارت‌ها با نوع صفحه می‌خواند؟ اگر بله، Title و Meta را اصلاح کنید.", "مردم صفحه را در گوگل می‌بینند ولی واردش نمی‌شوند.")
    gone = [r for r in rows["lost"] if r["clicks_prev"]]
    if gone:
        found("warn", f"{len(gone)} عبارت کلیک‌دار کامل حذف شده", "، ".join(r["label"] for r in gone[:5]), "بررسی کنید بخش مربوط از صفحه حذف شده یا صفحهٔ دیگری جایش آمده است.", "این عبارت‌ها قبلاً بازدید می‌آوردند و حالا صفحه برایشان دیده نمی‌شود.")
    near = sorted((r for k in ("losers", "winners", "new") for r in rows[k] if r["pos_cur"] and 4 < r["pos_cur"] <= 20 and r["impr_cur"] >= 20), key=lambda r: -r["impr_cur"])
    if near:
        found("good", f"{len(near)} عبارت در جایگاه ۴ تا ۲۰", "، ".join(f"{r['label']} ({r['pos_cur']})" for r in near[:5]), "این‌ها با تقویت همین صفحه زودتر از صفحهٔ تازه نتیجه می‌دهند.", "گوگل صفحه را برای این عبارت‌ها مرتبط می‌داند و تا بالای صفحهٔ اول فاصلهٔ کمی مانده است.")
    rivals = [] if under else [c for c in cases if any(_same(p["page"]) == _same(page["url"]) and p["share"] >= nz.CANNIBAL_MIN_SHARE for p in c["pages"])]
    if rivals:
        found("warn", f"هم‌خوری احتمالی در {len(rivals)} عبارت", "، ".join(c["query"] for c in rivals[:5]), "ببینید کدام صفحهٔ دیگر سایت برای همین عبارت‌ها دیده می‌شود.", "شاید دو صفحهٔ سایت خودتان برای یک عبارت با هم رقابت کنند.")
    order = {"bad": 0, "warn": 1, "info": 2, "good": 3}
    return {"at": data["at"], "baseline": data["baseline"], "span": span, "current": cur, "previous": prev, "weeks": _weeks(data["daily"], span["trend"]),
            "findings": sorted(findings, key=lambda f: order[f["level"]]), "losers": sorted(rows["losers"] + gone, key=lambda r: r["clicks_delta"]),
            "winners": rows["winners"], "near": near, "top": data.get("top"), "inside": data.get("inside"), "index": {k: index.get(k) for k in ("verdict", "coverage_state", "last_crawl_time", "google_canonical", "inspection_link", "error")}}


def view(slug: str) -> dict:
    project, data, dashboard = ws.load_project(slug), load(slug), nz.build_dashboard(slug)
    mine = {_same(p["url"]) for p in data["pages"]}
    losing = [{"url": kw.canonical(r["url"]), "label": r["label"], "delta": r["clicks_delta"]} for r in dashboard["pages"]["losers"] if _same(r["url"]) not in mine]
    kept = {_same(a["subject"]) for a in answers.load(slug) if a["playbook"] == "page-review"}
    return {"pages": [{"url": p["url"], "answered": _same(p["url"]) in kept, "label": nz.display_url(p["url"].removesuffix("*")), "under": p["url"].endswith(UNDER), "note": p["note"], "report": report(p, dashboard["cannibalization"])} for p in data["pages"]],
            "losing": losing[:8], "baselines": {k: v for k, v in BASELINES.items() if k != "start" or project["work_started"]}, "work_started": project["work_started"]}
