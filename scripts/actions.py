"""فهرست اقدام‌ها: همهٔ داده‌های پروژه در یک فهرست اولویت‌دار، هر صفحه یک ردیف. بعد از «انجام شد»، اثر آن سنجیده می‌شود.

برآورد کلیک فقط برای مرتب کردن کارهاست، نه وعده. سنجش اثر هم‌زمانی را نشان می‌دهد، نه علت قطعی را.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import date, datetime, timedelta, timezone

import clusters
import fetch
import keywords as kw
import mcp_client
import normalize as nz
import review
import workspace as ws

STATUSES = {"todo": "باز", "doing": "در حال انجام", "done": "انجام شد", "dismissed": "کنار گذاشته"}
OWN_CTR_IMPRESSIONS = 500
MIN_LOST_CLICKS = 5
MIN_GAIN = 2
MAX_OPEN = 60
BEFORE, MIN_AFTER, MAX_AFTER = 28, 14, 56
KINDS = {"technical": "فنی", "recover": "برگرداندن افت", "title": "Title و Meta", "strengthen": "نزدیک نتیجه", "cannibal": "هم‌خوری", "content": "محتوای صفحه", "create": "صفحهٔ جدید"}
_lock = threading.RLock()


def _path(slug: str):
    return ws.project_dir(slug) / "actions.json"


def load(slug: str) -> dict:
    path = _path(slug)
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def _save(slug: str, data: dict) -> None:
    ws.write_text(_path(slug), json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _key(url: str) -> str:
    return hashlib.sha256(review._same(kw.canonical(url)).encode()).hexdigest()[:12]


# ---------- ساخت فهرست از داده ----------

def _ctr_at(rows: list[dict], brands: list[str]):
    """CTR هر جایگاه از دادهٔ غیربرند خود سایت؛ اگر کم بود، منحنی تقریبی."""
    total: dict[int, list] = {}
    for r in rows:
        if r["position"] and not any(b in nz.query_key(r["query"]) for b in brands):
            spot = total.setdefault(round(r["position"]), [0, 0])
            spot[0] += r["clicks"]
            spot[1] += r["impressions"]
    return lambda pos: total[pos][0] / total[pos][1] if total.get(pos, [0, 0])[1] >= OWN_CTR_IMPRESSIONS else nz.CURVE[pos] / 100


def suggest(slug: str, dashboard: dict | None = None) -> list[dict]:
    """همهٔ دلیل‌های هر صفحه کنار هم؛ مشکل فنی اول، بعد بیشترین کلیک در دسترس."""
    data = dashboard or nz.build_dashboard(slug)
    project = data["project"]
    brands = [nz.query_key(b) for b in project["brand_terms"] if b]
    expected = _ctr_at(data["query_page"], brands)
    branded = lambda q: any(b in nz.query_key(q) for b in brands)
    pages: dict[str, dict] = {}

    def add(url, kind, why, gain=0, query=""):
        url = kw.canonical(url)
        item = pages.setdefault(_key(url), {"id": _key(url), "url": url, "label": nz.display_url(url), "reasons": [], "_gains": {}, "_lost": 0})
        if gain and query:
            key = nz.query_key(query)
            item["_gains"][key] = max(item["_gains"].get(key, 0), gain)
        elif gain:
            item["_lost"] += gain
        item["reasons"].append({"kind": kind, "why": why, "query": query, "gain": gain})

    for r in data["pages"]["losers"]:
        if -r["clicks_delta"] >= MIN_LOST_CLICKS and (r["clicks_pct"] or 0) <= -review.CLICK_CHANGE:
            add(r["url"], "recover", f"{r['clicks_prev']} به {r['clicks_cur']} کلیک؛ {r['hint']}", -r["clicks_delta"])
    for r in data["striking"]:
        if branded(r["query"]):
            continue
        goal = 5 if r["position"] > 10 else 3
        gain = round(r["impressions"] * expected(goal) - r["clicks"])
        if gain >= MIN_GAIN:
            add(r["page"], "strengthen", f"جایگاه {r['position']} با {r['impressions']} نمایش", gain, r["query"])
    for r in data["low_ctr"]:
        gain = round(r["impressions"] * (r["site_median_ctr_at_position"] - r["ctr"]) / 100)
        if gain >= MIN_GAIN and not branded(r["query"]):
            add(r["page"], "title", f"CTR {r['ctr']}٪ در جایگاه {r['position']}؛ میانهٔ سایت {r['site_median_ctr_at_position']}٪", gain, r["query"])
    for r in data["zero_click"]:
        if r["position"] and r["position"] <= 10:
            gain = round(r["impressions"] * expected(max(1, round(r["position"]))))
            if gain >= MIN_GAIN:
                add(r["page"], "title", f"{r['impressions']} نمایش در جایگاه {r['position']} بدون کلیک", gain)
    for c in data["cannibalization"]:
        if c["strength"] != "ضعیف" and not branded(c["query"]):
            other = c["pages"][1]
            add(c["pages"][0]["page"], "cannibal", f"{nz.short_page(other['page'], project['site_url'])} هم {other['share']}٪ نمایش را دارد", 0, c["query"])
    for page in review.load(slug)["pages"]:
        report = review.report(page, data, project["brand_terms"])
        if page["url"].endswith(review.UNDER):
            continue
        if report:
            for f in report["findings"]:
                if f["level"] == "bad" and not f["title"].startswith("افت کلیک") and "عبارت،" not in f["title"]:
                    add(page["url"], "technical", f["title"])
        for f in (review.content_view(page, report) or {"findings": []})["findings"]:
            if f["level"] in ("bad", "warn"):
                add(page["url"], "technical" if f["level"] == "bad" else "content", f["title"])
    for c in kw.build(project, kw.load(slug))["clusters"]:
        if c["work_type"] == "جدید" and c["status"] == clusters.STATUSES[1]:
            url = c["target_url"] if c["target_url"].startswith("http") else f"https://{kw._domain(project)}{c['target_url']}"
            add(url, "create", f"{c['section']} برای «{c['primary']}»" + (f"؛ حجم ماهانه {c['volume']}" if c["volume"] else ""), round((c["volume"] or 0) * expected(5)), c["primary"])

    out = []
    for item in pages.values():
        # افت صفحه و فرصت عبارت‌هایش هم‌پوشانی دارند؛ جمع نمی‌شوند
        item["gain"] = max(item.pop("_lost"), sum(item.pop("_gains").values()))
        kinds = {r["kind"] for r in item["reasons"]}
        item["kinds"] = [k for k in KINDS if k in kinds]
        item["reasons"].sort(key=lambda r: (list(KINDS).index(r["kind"]), -r["gain"]))
        item["query"] = next((r["query"] for r in sorted(item["reasons"], key=lambda r: -r["gain"]) if r["query"]), "")
        if item["gain"] or kinds & {"technical", "cannibal"}:
            out.append(item)
    return sorted(out, key=lambda i: ("technical" not in i["kinds"], -i["gain"], i["url"]))


# ---------- وضعیت و سنجش اثر ----------

def _end(today: date | None = None) -> date:
    return (today or date.today()) - timedelta(days=fetch.GSC_LAG_DAYS)


def change(slug: str, given: dict) -> dict:
    """وضعیت، یادداشت و تاریخ انجام. دلیل‌های همان لحظه نگه داشته می‌شوند تا بعد معلوم باشد چرا انجام شده."""
    project = ws.load_project(slug)
    url = review.resolve(project, [], str(given.get("url") or "")).split("#")[0]
    if url.endswith(review.UNDER):
        raise ws.WorkspaceError("برای هر صفحه یک اقدام جدا ثبت کنید.")
    status, today = str(given.get("status") or "todo"), date.today()
    if status not in STATUSES:
        raise ws.WorkspaceError("این وضعیت شناخته نشد.")
    try:
        done = date.fromisoformat(str(given["done_at"])) if given.get("done_at") else today
    except ValueError:
        raise ws.WorkspaceError("تاریخ انجام معتبر نیست.") from None
    if done > today or (today - done).days > review.GSC_HISTORY - BEFORE:
        raise ws.WorkspaceError("تاریخ انجام باید بین ۱۵ ماه پیش و امروز باشد.")
    with _lock:
        now = next((i for i in suggest(slug) if i["id"] == _key(url)), None)
        data = load(slug)
        item = data.setdefault(_key(url), {"url": url, "note": "", "reasons": [], "gain": 0})
        if now and status != "done" or not item["reasons"] and now:
            item.update(reasons=now["reasons"][:12], gain=now["gain"], query=now["query"], kinds=now["kinds"])
        item.update(status=status, changed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        if "note" in given:
            item["note"] = str(given["note"] or "").strip()[:1000]
        if status == "done":
            if item.get("done_at") != done.isoformat():
                item.pop("impact", None)
            item["done_at"] = done.isoformat()
        else:
            item.pop("done_at", None)
            item.pop("impact", None)
        if status == "todo" and not item["note"]:
            del data[_key(url)]
        _save(slug, data)
        return {"ok": True}


def _daily(project: dict, first: date, last: date, page: str = "") -> list[dict]:
    args = {"site_url": project["site_url"], "dimensions": ["date"], "sort_by": "date", "start_date": first.isoformat(), "end_date": last.isoformat(), "top_n": 200}
    if page:
        args["page_regex"] = review.pattern(page)
    if project["country"]:
        args["country"] = project["country"]
    reply = mcp_client.call("gsc_query", args)
    if reply.get("site_url") != project["site_url"]:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    return [{"date": r["date"], "clicks": int(r["clicks"]), "impressions": int(r["impressions"]), "position": float(r["position"] or 0)} for r in reply.get("top_rows", [])]


def window(done: str, today: date | None = None) -> dict | None:
    """۲۸ روز پیش از انجام، و هفته‌های کامل بعد از آن (دست‌کم دو، حداکثر هشت)."""
    day = date.fromisoformat(done)
    days = min((_end(today) - day).days // 7 * 7, MAX_AFTER)
    if days < MIN_AFTER:
        return None
    return {"before": [(day - timedelta(days=BEFORE)).isoformat(), (day - timedelta(days=1)).isoformat()],
            "after": [(day + timedelta(days=1)).isoformat(), (day + timedelta(days=days)).isoformat()], "days": days}


def measure(slug: str, only: str = "", today: date | None = None) -> dict:
    """اثر اقدام‌های انجام‌شده: میانگین کلیک روزانهٔ صفحه، پیش و پس، در برابر کل سایت."""
    project, measured, errors = ws.load_project(slug), 0, []
    if project.get("sample") or not project["gsc"]:
        raise ws.WorkspaceError("این پروژه به سرچ کنسول وصل نیست.")
    site: dict[tuple, list] = {}
    for key, item in load(slug).items():
        span = window(item["done_at"], today) if item["status"] == "done" else None
        if not span or (only and key != only) or (item.get("impact") or {}).get("days") == span["days"]:
            continue
        first, last = date.fromisoformat(span["before"][0]), date.fromisoformat(span["after"][1])
        try:
            rows = _daily(project, first, last, item["url"])
            whole = site.get((first, last)) or site.setdefault((first, last), _daily(project, first, last))
        except ws.WorkspaceError as exc:
            errors.append(str(exc))
            continue
        impact = {**span, "page": {k: review._total(rows, span[k]) for k in ("before", "after")}, "site": {k: review._total(whole, span[k]) for k in ("before", "after")}}
        with _lock:
            data = load(slug)
            if key in data and data[key].get("done_at") == item["done_at"]:
                data[key]["impact"] = impact
                _save(slug, data)
                measured += 1
    return {"measured": measured, "errors": errors}


def verdict(impact: dict) -> dict:
    """تغییر روزانهٔ صفحه منهای تغییر کل سایت؛ با دادهٔ کم نتیجه‌گیری نمی‌شود."""
    per_day = lambda who, span: impact[who][span]["clicks"] / (BEFORE if span == "before" else impact["days"])
    page, site = nz.pct_change(per_day("page", "after"), per_day("page", "before")), nz.pct_change(per_day("site", "after"), per_day("site", "before"))
    few = max(impact["page"]["before"]["clicks"], impact["page"]["after"]["clicks"] * BEFORE / impact["days"]) < review.FEW_CLICKS
    gap = None if page is None else page - (site or 0)
    level, text = ("info", "برای نتیجه‌گیری کلیک کافی نیست") if few else ("good", "از صفر کلیک گرفته است") if gap is None else ("good", "بهتر از کل سایت") if gap >= review.CLICK_CHANGE else ("bad", "بدتر از کل سایت") if gap <= -review.CLICK_CHANGE else ("info", "تفاوت معناداری با کل سایت ندارد")
    return {"level": level, "text": text, "page_pct": page, "site_pct": site, "days": impact["days"], "span": [impact["before"][0], impact["after"][1]],
            "clicks": [round(per_day("page", "before") * 7, 1), round(per_day("page", "after") * 7, 1)], "position": [impact["page"]["before"]["position"], impact["page"]["after"]["position"]]}


def view(slug: str, price=None) -> dict:
    """price ارزش پولی هر کار را از فروش و لید اضافه می‌کند؛ آن‌وقت کار پول‌ساز جلوتر می‌آید."""
    data, dashboard = load(slug), nz.build_dashboard(slug)
    offers = suggest(slug, dashboard)
    money = price(offers) if price else None
    if money:
        offers.sort(key=lambda i: ("technical" not in i["kinds"], -i["money"], -i["gain"], i["url"]))
    found = {i["id"]: i for i in offers}
    rows = []
    for key, item in found.items():
        saved = data.get(key)
        if not saved or saved["status"] in ("todo", "doing"):
            rows.append({**item, "status": saved["status"] if saved else "todo", "note": saved["note"] if saved else ""})
    doing = [r for r in rows if r["status"] == "doing"]
    # کاری که شروع شده، حتی اگر با دادهٔ تازه دیگر پیشنهاد نشود، گم نمی‌شود
    doing += [_saved(k, i) for k, i in data.items() if i["status"] == "doing" and k not in found]
    todo = [r for r in rows if r["status"] == "todo"]
    done = sorted((_saved(k, i) for k, i in data.items() if i["status"] == "done"), key=lambda i: i["done_at"], reverse=True)
    return {"todo": todo[:MAX_OPEN], "more": max(0, len(todo) - MAX_OPEN), "doing": doing, "done": done, "dismissed": [_saved(k, i) for k, i in data.items() if i["status"] == "dismissed"],
            "money": money, "kinds": KINDS, "view": dashboard["view"], "empty": dashboard["empty"], "reviewed": [p["url"] for p in review.load(slug)["pages"]]}


def _saved(key: str, item: dict) -> dict:
    out = {"id": key, "kinds": [], "query": "", **{k: v for k, v in item.items() if k != "impact"}, "label": nz.display_url(item["url"])}
    if item["status"] == "done":
        out["result"] = verdict(item["impact"]) if item.get("impact") else None
        out["ready_on"] = (date.fromisoformat(item["done_at"]) + timedelta(days=MIN_AFTER + fetch.GSC_LAG_DAYS)).isoformat()
    return out
