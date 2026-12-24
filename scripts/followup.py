"""پیگیری بعد از انتشار: هر صفحهٔ منتشرشده تا رسیدن به نتیجه زیر نظر می‌ماند.

ایندکس، نمایش و جایگاه از سرچ کنسول می‌آید و سلامت صفحه از یک بازدید بیرونی. همه‌چیز فقط خواندن است: نه در سایت و نه در
سرچ کنسول چیزی عوض نمی‌شود، و سهمیهٔ سئو سیگنال مصرف نمی‌شود. قاعده‌های «کار بعدی» در nextstep.py است.
"""
from __future__ import annotations

import html
import json
import re
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urljoin, urlsplit

import actions
import clusters
import content
import fetch
import keywords as kw
import mcp_client
import nextstep
import normalize as nz
import onpage
import review
import rollout
import structure
import wordpress as wp
import workspace as ws

MAX_PAGES = 200
PER_CALL, REGEX = 20, 3500   # صفحه و نویسه در هر پرس‌وجو؛ سقف سرچ کنسول برای regex ۴۰۹۶ نویسه است
WINDOW, BEFORE = 28, 28      # روز: دورهٔ عددها، و پیش از انتشار برای صفحه‌ای که به‌روز شده
HISTORY = 196
PER_RUN = 20                 # بررسی ایندکس در هر دور خودکار؛ سقف گوگل روزی ۲۰۰۰ است
BLOCK_DAYS = 30              # سایتی که راه نداده، تا این مدت خودکار باز نمی‌شود
KEEP_QUERIES, MISSING, MISSING_MIN = 60, 8, 5
RUNGS = ("منتشر شد", "ایندکس شد", "در گوگل دیده شد", "صفحهٔ اول", "سه نتیجهٔ اول")
INDEX = {"indexed": "ایندکس شده", "unknown": "گوگل از آن خبر ندارد", "discovered": "شناخته شده ولی خوانده نشده", "crawled": "خوانده شده ولی ایندکس نشده", "other": "نامشخص",
         **{k: v[0] for k, v in nextstep.FAULTS.items()}}
# متن انگلیسی سرچ کنسول؛ ترتیب مهم است
COVERAGE = (("indexed", r"^(submitted and )?indexed"), ("unknown", r"unknown to google"), ("discovered", r"^discovered"), ("crawled", r"^crawled"), ("noindex", r"noindex"),
            ("robots", r"robots\.txt"), ("soft404", r"soft 404"), ("missing", r"not found|404"), ("server", r"server error|5xx"), ("canonical", r"^alternate"),
            ("duplicate", r"^duplicate"), ("denied", r"unauthorized|forbidden|40[13]|other 4xx"), ("redirect", r"redirect"))
SKIP = re.compile(r"[#?]|/page/\d+/?$|/(product-)?tag/|/author/|/feed/?$|/(cart|checkout|my-account|wp-)", re.I)
SOURCES = {"tool": "از همین ابزار منتشر شد", "hand": "خودتان اضافه کردید", "new": "تازه در سرچ کنسول دیده شد", "site": "در سایت پیدا شد"}
_lock = threading.RLock()
_maps: dict[str, tuple[date, set | None]] = {}


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "followup.json"
    return {"pages": {}, "dropped": [], "blocked": "", "run_at": "", **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "followup.json", json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _day(text: str) -> date | None:
    return date.fromisoformat(text[:10]) if text else None


def _today(project: dict) -> date:
    """پروژهٔ نمونه در تاریخ دادهٔ خودش می‌ماند تا عددهایش کهنه نشود."""
    if project.get("sample"):
        ends = [s["data"]["range"][1] for s in ws.list_snapshots(project["slug"]) if isinstance(s["data"].get("range"), list)]
        if ends:
            return date.fromisoformat(max(ends)) + timedelta(days=fetch.GSC_LAG_DAYS)
    return date.today()


# ---------- صفحه‌های زیر نظر ----------

# about: تاریخ دقیق است یا حدس. "" دقیق، seen از اولین نمایش، old قدیمی‌تر از داده، unknown فقط روز افزودن
def _published(item: dict) -> dict | None:
    """تاریخ و آدرس صفحه‌ای که متنش از ابزار منتشر شده؛ پیش‌نویس و زمان‌بندی آینده حساب نیست."""
    site = item.get("site") or {}
    later = site.get("status") == "future" and (site.get("date") or "9999")[:10] <= date.today().isoformat()
    if not (later or site.get("status") == "publish") or not str(site.get("url")).startswith("http"):
        return None
    return {"url": kw.canonical(site["url"]), "since": (site["date"] if later else site.get("first") or site["at"])[:10], "version": (site["date"] if later else site["at"])[:10], "edit": site.get("edit", "")}


def tracked(slug: str, data: dict | None = None) -> dict[str, dict]:
    """هر چه از ابزار منتشر شده، به‌علاوهٔ صفحه‌هایی که کاربر اضافه کرده. کلید همان کلید «اقدام‌ها» است."""
    data, out = data or load(slug), {}
    project = ws.load_project(slug)
    found = {c["id"]: c for c in kw.build(project, kw.load(slug))["clusters"]}
    homes = {actions._key(urljoin(kw.home_url(project), c["target_url"])): c for c in reversed(found.values()) if c["target_url"]}
    for key, saved in data["pages"].items():
        if saved["from"] != "tool":
            out[key] = {**saved, "version": saved["since"], "edit": ""}
    for cid, item in content.load(slug).items():
        live = _published(item)
        key = live and actions._key(live["url"])
        if not key or key in data["dropped"]:
            continue
        saved = data["pages"].get(key) or {}
        out[key] = {**saved, **live, "from": "tool", "cluster": cid, "about": ""}
        if saved.get("set"):  # کاربر تاریخ را درست کرده است
            out[key].update(since=saved["since"], version=max(saved["since"], live["version"]))
    for key, record in out.items():
        cluster = found.get(record.get("cluster") or "") or homes.get(key)
        record["map"] = cluster and {k: cluster[k] for k in ("id", "name", "primary", "volume", "section")} | {"keys": [k["key"] for k in cluster["keywords"]]}
        record["primary"] = record.get("keyword") or (cluster["primary"] if cluster else "")
    return dict(sorted(out.items(), key=lambda t: t[1]["since"] or "9999", reverse=True)[:MAX_PAGES])


def _lines(text: str, since: str) -> list[dict]:
    """هر سطر: آدرس، و در صورت نیاز | عبارت اصلی."""
    out = []
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        address, _, word = line.partition("|")
        out.append({"url": address.strip(), "keyword": word.strip(), "since": since})
    return out


def _date(project: dict, text) -> str:
    try:
        day = date.fromisoformat(str(text or "")[:10])
    except ValueError:
        raise ws.WorkspaceError("تاریخ انتشار معتبر نیست.") from None
    if not timedelta(0) <= _today(project) - day <= timedelta(days=review.GSC_HISTORY):
        raise ws.WorkspaceError("تاریخ انتشار باید بین ۱۶ ماه پیش و امروز باشد.")
    return day.isoformat()


def add(slug: str, given: dict) -> dict:
    """افزودن دستی یا از پیشنهادها. بدون تاریخ، روز انتشار از اولین نمایش در گوگل حدس زده می‌شود."""
    project, known, added, skipped = ws.load_project(slug), review._known(slug), [], []
    items = given.get("items") if isinstance(given.get("items"), list) else _lines(str(given.get("text") or ""), str(given.get("since") or ""))
    source = given.get("from") if given.get("from") in SOURCES else "hand"
    with _lock:
        data = load(slug)
        have = set(tracked(slug, {**data, "dropped": []}))
        for item in items[:MAX_PAGES]:
            try:
                url = review.resolve(project, known, str(item.get("url") or ""))
                if url.endswith(review.UNDER):
                    raise ws.WorkspaceError("آدرس یک صفحه لازم است.")
                since = _date(project, item["since"]) if item.get("since") else ""
            except ws.WorkspaceError as exc:
                address = str(item.get("url") or "")[:100]
                skipped.append(str(exc) if address and address in str(exc) else f"{address}: {exc}")
                continue
            key = actions._key(url)
            data["dropped"] = [k for k in data["dropped"] if k != key]
            if key in have:
                continue
            if len(have) >= MAX_PAGES:
                skipped.append(f"سقف {MAX_PAGES} صفحه پر شده است.")
                break
            data["pages"][key] = {"url": url, "since": since, "about": "" if since else "unknown", "from": source, "keyword": str(item.get("keyword") or "").strip()[:120], "added": _today(project).isoformat()}
            have.add(key)
            added.append(key)
        _save(slug, data)
    return {"added": added, "skipped": skipped}


def track(slug: str, url: str, cid: str) -> None:
    """صفحه‌ای که کاربر گفته منتشر شده ولی متنش در ابزار نیست."""
    if url.startswith("http"):
        add(slug, {"items": [{"url": url, "since": date.today().isoformat()}]})
        with _lock:
            data = load(slug)
            record = data["pages"].get(actions._key(url))
            if record:
                record["cluster"] = cid
                _save(slug, data)


def resume(slug: str, url: str) -> None:
    """صفحه‌ای که دوباره منتشر می‌شود، اگر قبلاً از پیگیری برداشته شده بود برمی‌گردد."""
    with _lock:
        data, key = load(slug), actions._key(url)
        if key in data["dropped"]:
            data["dropped"].remove(key)
            _save(slug, data)


def remove(slug: str, key: str) -> dict:
    with _lock:
        data = load(slug)
        if key not in tracked(slug, data):
            raise ws.WorkspaceError("این صفحه دیگر در پیگیری نیست.")
        data["pages"].pop(key, None)
        data["dropped"] = [*data["dropped"], key][-500:]
        _save(slug, data)
    return {"ok": True}


def change(slug: str, key: str, given: dict) -> dict:
    """تاریخ انتشار، عبارت اصلی، یا اینکه کاربر در سرچ کنسول درخواست ایندکس داده است."""
    project = ws.load_project(slug)
    with _lock:
        data = load(slug)
        page = tracked(slug, data).get(key)
        if not page:
            raise ws.WorkspaceError("این صفحه دیگر در پیگیری نیست.")
        record = data["pages"].setdefault(key, {"url": page["url"], "since": page["since"], "from": page["from"]})
        if "since" in given:
            record.update(since=_date(project, given["since"]), about="", set=True)
        if "keyword" in given:
            record["keyword"] = str(given["keyword"] or "").strip()[:120]
        if "asked" in given:
            record["asked"] = _today(project).isoformat() if given["asked"] else ""
        _save(slug, data)
    return {"ok": True}


# ---------- پیشنهاد صفحه‌های تازه ----------

def suggestions(slug: str, pages: dict, data: dict) -> list[dict]:
    """صفحه‌هایی که در دورهٔ اخیر برای اولین بار در گوگل دیده شده‌اند، و صفحه‌هایی که «بررسی سایت» آماده دیده است."""
    out, closed = {}, set(pages) | set(data["dropped"])
    for row in nz.build_dashboard(slug)["pages"]["new"]:
        key = actions._key(row["url"])
        if key not in closed and not SKIP.search(row["url"]) and urlsplit(row["url"]).path.strip("/"):
            out.setdefault(key, {"url": kw.canonical(row["url"]), "label": row["label"], "from": "new", "impressions": row["impr_cur"], "since": ""})
    for seen in rollout.load(slug)["checks"].values():
        if seen["state"] == "ok" and "هنوز متن ندارد" not in seen["notes"] and structure.path_key(seen["url"]) != "/":
            key = actions._key(seen["url"])
            if key not in closed:
                out.setdefault(key, {"url": kw.canonical(seen["url"]), "label": nz.display_url(seen["url"]), "from": "site", "impressions": 0, "since": ""})
    return sorted(out.values(), key=lambda r: -r["impressions"])[:12]


def recent(slug: str) -> dict:
    """تازه‌ترین نوشته‌ها، برگه‌ها و محصول‌های وردپرس با تاریخ دقیق انتشار. فقط خوانده می‌شود."""
    client, shop, closed, out = wp.client(slug), (wp.info(slug) or {}).get("shop"), set(tracked(slug)), []
    for kind in ("post", "page", *(("product",) if shop else ())):
        for row in client.call("GET", wp.PATHS[kind], per_page=20, orderby="date", order="desc", status="publish", _fields="link,date,title"):
            if actions._key(row["link"]) not in closed and urlsplit(row["link"]).path.strip("/"):
                out.append({"url": kw.canonical(row["link"]), "label": nz.display_url(row["link"]), "name": html.unescape(re.sub(r"<[^>]+>", "", row["title"]["rendered"])).strip(), "since": row["date"][:10], "from": "site", "impressions": 0})
    first = (date.today() - timedelta(days=review.GSC_HISTORY)).isoformat()
    return {"items": sorted((r for r in out if r["since"] >= first), key=lambda r: r["since"], reverse=True)[:30]}


# ---------- خواندن از سرچ کنسول ----------

def _address(url: str) -> str:
    parts = urlsplit(url)
    return fetch.re2_escape(parts.netloc.removeprefix("www.") + parts.path.rstrip("/")) + "/?" + (fetch.re2_escape(f"?{parts.query}") if parts.query else "")


def _loose(word: str) -> str:
    """همان عبارت با هر املای «ی» و «ک» و با یا بدون نیم‌فاصله."""
    out = []
    for char in re.sub(r"[\s\u200c]+", " ", word.strip()):
        out.append("[یيى]" if char in "یيى" else "[کك]" if char in "کك" else "[ \u200c]*" if char == " " else fetch.re2_escape(char))
    return "".join(out)


def _ask(project: dict, dimensions: list[str], first: date, last: date, **more) -> list[dict]:
    args = {"site_url": project["site_url"], "dimensions": dimensions, "start_date": first.isoformat(), "end_date": last.isoformat(), "sort_by": "impressions", "top_n": 200, **more}
    if project["country"]:
        args["country"] = project["country"]
    reply = mcp_client.call("gsc_query", args)
    if reply.get("site_url") != project["site_url"]:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    rows, partial = kw._all_rows(reply, dict)
    if partial:  # ردیف ناقص، صفحه‌ای را که دیده می‌شود بی‌نمایش نشان می‌دهد
        raise ws.WorkspaceError("عددهای صفحه‌ها کامل گرفته نشد؛ چند دقیقهٔ دیگر دوباره امتحان کنید.")
    return [{**{d: r[d] for d in dimensions}, "clicks": int(float(r["clicks"])), "impressions": int(float(r["impressions"])), "position": round(float(r["position"] or 0), 1)} for r in rows]


def _fold(rows: list[dict], by: str) -> dict[str, dict]:
    """ردیف‌های یک صفحه با www، / پایانی یا # یکی می‌شوند. نمایش لینک‌های # همان نمایش صفحه است و جمع نمی‌شود."""
    out: dict[str, dict] = {}
    for r in rows:
        slot = out.setdefault(actions._key(r["page"]), {}).setdefault(r[by], [0, 0, 0.0])
        slot[0] += r["clicks"]
        if r["impressions"] > slot[1]:
            slot[1:] = r["impressions"], r["position"]
    return out


def _rival(rows: list[dict], key: str, primary: str) -> dict | None:
    """صفحهٔ دیگری از همین سایت که برای عبارت اصلی نمایش می‌گیرد."""
    word, found = nz.query_key(primary), {}
    for r in rows:
        page = nz.listing(r["page"])
        if nz.query_key(r["query"]) == word and actions._key(page) != key:
            old = found.setdefault(actions._key(page), {"url": kw.canonical(page), "impressions": 0, "position": 0})
            if r["impressions"] > old["impressions"]:
                old.update(impressions=r["impressions"], position=r["position"])
    best = max(found.values(), key=lambda r: r["impressions"], default=None)
    return best if best and best["impressions"] >= nextstep.FEW else None


def _batches(pages: dict[str, dict]) -> list[dict[str, dict]]:
    out, size = [{}], 0
    for key, page in pages.items():
        long = max(len(_address(page["url"])), len(_loose(page["primary"]))) + 1
        if out[-1] and (len(out[-1]) >= PER_CALL or size + long > REGEX):
            out.append({})
            size = 0
        out[-1][key] = page
        size += long
    return [b for b in out if b]


def _connected(slug: str) -> dict:
    project = ws.load_project(slug)
    if project.get("sample"):
        raise ws.WorkspaceError("پروژهٔ نمونه دادهٔ ساختگی دارد و به سرچ کنسول وصل نمی‌شود.")
    return project


def numbers(slug: str, only: list | None = None, today: date | None = None) -> dict:
    """نمایش، کلیک، جایگاه و عبارت‌های همهٔ صفحه‌ها؛ برای هر ۲۰ صفحه سه پرس‌وجو."""
    project = _connected(slug)
    if not project["gsc"]:
        return {"read": 0}
    today = today or date.today()
    last, wanted = today - timedelta(days=fetch.GSC_LAG_DAYS), {k: p for k, p in tracked(slug).items() if not only or k in only}
    for batch in _batches(wanted):
        dates = [_day(p["since"]) for p in batch.values()]
        first = max(last - timedelta(days=HISTORY - 1), min(d - timedelta(days=BEFORE) if d else date.min for d in dates))
        pages = f"(?i)^https?://(www\\.)?({'|'.join(_address(p['url']) for p in batch.values())})(#.*)?$"
        days = _fold(_ask(project, ["page", "date"], min(first, last), last, page_regex=pages, sort_by="date"), "date")
        start = last - timedelta(days=WINDOW - 1)
        words = _fold(_ask(project, ["page", "query"], start, last, page_regex=pages), "query")
        named = sorted({_loose(p["primary"]) for p in batch.values() if p["primary"]})
        others = _ask(project, ["query", "page"], start, last, query_regex=f"(?i)^({'|'.join(named)})$") if named else []
        with _lock:
            data = load(slug)
            now = tracked(slug, data)
            for key, page in batch.items():
                if key not in now:
                    continue  # در همین فاصله از پیگیری برداشته شده است
                record = data["pages"].setdefault(key, {"url": page["url"], "since": page["since"], "from": page["from"]})
                seen = sorted([d, *v] for d, v in days.get(key, {}).items() if v[1] or v[0])
                top = sorted(([q, *v] for q, v in words.get(key, {}).items()), key=lambda r: (-r[2], -r[1]))[:KEEP_QUERIES]
                record["perf"] = {"at": _now(), "span": [first.isoformat(), last.isoformat()], "days": seen, "queries": top, "word": nz.query_key(page["primary"]), "rival": _rival(others, key, page["primary"]) if page["primary"] else None}
                if not record["since"]:  # حدس همین‌جا ثبت می‌شود، چون بازهٔ داده هر روز جابه‌جا می‌شود
                    old = seen and (_day(seen[0][0]) - first).days < 7  # همان اول بازه هم دیده می‌شد، پس قدیمی‌تر است
                    record.update(since=seen[0][0] if seen else record.get("added") or today.isoformat(), about="old" if old else "seen" if seen else "unknown")
            _save(slug, data)
    return {"read": len(wanted)}


def _index(project: dict, url: str) -> dict:
    reply = mcp_client.call("gsc_inspect_url", {"site_url": project["site_url"], "url": url})
    said = str(reply.get("coverage_state") or "")
    state = next((name for name, test in COVERAGE if re.search(test, said, re.I)), "other")
    if state != "indexed" and reply.get("verdict") == "PASS":
        state = "indexed"
    chosen = str(reply.get("google_canonical") or "")
    return {"at": _now(), "state": state, "coverage": said, "crawled": str(reply.get("last_crawl_time") or ""), "canonical": chosen if chosen and actions._key(chosen) != actions._key(url) else "", "link": str(reply.get("inspection_link") or "")}


# ---------- دیدن صفحه از بیرون ----------

def _look(project: dict, url: str, robots: str) -> dict:
    """صفحه مثل یک بازدیدکننده باز می‌شود؛ fault مشکلی است که جلوی ایندکس را می‌گیرد."""
    seen, key = rollout._open(project, url), actions._key(url)
    if seen["state"] == "error" and not seen["code"]:
        seen = rollout._open(project, url)  # قطعی لحظه‌ای مشکل صفحه نیست
    out = {"at": _now(), "state": seen["state"], "code": seen["code"], "fault": "", "to": "", "title": seen.get("title", "")}
    if seen["state"] in ("missing", "error"):
        return {**out, "fault": "missing" if seen["state"] == "missing" else "server" if seen["code"] else "unreachable"}
    if seen["state"] == "ok":
        canonical = seen["canonical"]
        tests = (("redirect", actions._key(seen["final"]) != key), ("noindex", "noindex" in seen["robots"]), ("robots", not rollout._allowed(robots, seen["final"])),
                 ("canonical", canonical and actions._key(canonical) != key), ("thin", seen["words"] < rollout.THIN))
        out["fault"] = next((name for name, bad in tests if bad), "")
        out["to"] = {"redirect": seen["final"], "canonical": canonical}.get(out["fault"], "")
    return out


def _site_map(project: dict) -> set | None:
    """آدرس‌های نقشهٔ سایت، روزی یک بار. نقشهٔ ناقص یا بازنشده یعنی «نمی‌دانیم»."""
    slug, today = project["slug"], date.today()
    if _maps.get(slug, (None,))[0] != today:
        try:
            urls, failed = kw.sitemap_urls(project)
            found = {structure.path_key(u) for u in urls} if urls and not failed else None
        except (ws.WorkspaceError, OSError, EOFError, ValueError):
            found = None
        _maps[slug] = (today, found)
    return _maps[slug][1]


def inspect(slug: str, keys: list, auto: bool = False) -> dict:
    """وضعیت ایندکس و سلامت چند صفحه. اگر سایت راه ندهد، بقیهٔ صفحه‌ها باز نمی‌شوند ولی ایندکسشان بررسی می‌شود."""
    project, pages, errors, done = _connected(slug), tracked(slug), [], 0
    blocked = _day(load(slug)["blocked"])
    closed = bool(auto and blocked and (date.today() - blocked).days < BLOCK_DAYS)
    robots = None
    for key in [str(k) for k in keys if str(k) in pages][:PER_RUN]:
        url, found, live, index = pages[key]["url"], None, None, None
        if not closed:
            robots = rollout._robots(project) if robots is None else robots
            live = _look(project, url, robots)
            closed = live["state"] == "blocked"
        if project["gsc"]:
            try:
                index = _index(project, url)
            except ws.WorkspaceError as exc:
                errors.append(str(exc))
        if index and index["state"] in ("unknown", "discovered") and not closed:
            found = _site_map(project)
        with _lock:
            data = load(slug)
            if key not in tracked(slug, data):
                continue
            record = data["pages"].setdefault(key, {"url": url, "since": pages[key]["since"], "from": pages[key]["from"]})
            if live and live["state"] != "blocked":
                record["live"] = live
            if live:
                data["blocked"] = date.today().isoformat() if closed else ""
            if index:
                record["index"] = {**index, "listed": None if found is None else structure.path_key(url) in found}
                if index["state"] == "indexed" and not record.get("indexed_on"):
                    record["indexed_on"] = date.today().isoformat()
            elif project["gsc"]:
                record["index"] = {**(record.get("index") or {}), "error": errors[-1]}
            _save(slug, data)
        done += 1
        if auto and len(errors) >= 3:
            break  # سرچ کنسول جواب نمی‌دهد؛ بقیه می‌ماند برای دور بعد
    return {"checked": done, "errors": list(dict.fromkeys(errors)), "blocked": closed}


def _waits(f: dict) -> int:
    """چند روز بعد از بررسی قبلی، صفحه دوباره بررسی شود."""
    if (f["live"] or {}).get("fault"):
        return 1
    if not f["gsc"]:
        return 7
    if f["index"] is None or not f["index"].get("state") or f["index"].get("error"):
        return 0
    if f["indexed"]:
        return 3 if f["updated"] and not f["index"]["fresh"] and (f["today"] - f["version"]).days <= WINDOW else 28
    return 2 if f["age"] <= 28 else 7 if f["age"] <= nextstep.DECIDE else 30


def _seen_at(f: dict) -> date | None:
    return _day(((f["index"] if f["gsc"] else f["live"]) or {}).get("at") or "")


def _due(f: dict) -> bool:
    """نوبت بررسی ایندکس و سلامت این صفحه رسیده است؟"""
    at = _seen_at(f)
    return at is None or (f["today"] - at).days >= _waits(f)


def refresh(slug: str) -> dict:
    """دور خودکار روزانه: عدد همهٔ صفحه‌ها، و ایندکس صفحه‌هایی که نوبتشان رسیده است."""
    if not tracked(slug):
        return {"errors": []}
    errors = []
    try:
        numbers(slug)
    except ws.WorkspaceError as exc:
        errors.append(f"پیگیری صفحه‌ها: {exc}")
    due = sorted((_seen_at(f) or date.min, key) for key, f in _all_facts(slug).items() if _due(f))
    errors += [f"پیگیری صفحه‌ها: {e}" for e in inspect(slug, [key for _, key in due], auto=True)["errors"][:1]]
    with _lock:
        data = load(slug)
        data["run_at"] = _now()
        _save(slug, data)
    return {"errors": errors}


# ---------- وضعیت هر صفحه ----------

def _rows(perf: dict) -> list[dict]:
    return [{"date": d, "clicks": c, "impressions": i, "position": p} for d, c, i, p in perf["days"]]


def _groups(perf: dict) -> dict[str, dict]:
    """املاهای مختلف یک عبارت با هم."""
    out: dict[str, dict] = {}
    for text, clicks, views, place in perf["queries"]:
        g = out.setdefault(nz.query_key(text), {"keyword": text, "clicks": 0, "impressions": 0, "_sum": 0.0})
        g["clicks"] += clicks
        g["impressions"] += views
        g["_sum"] += place * views
    for g in out.values():
        g["position"] = round(g.pop("_sum") / g["impressions"], 1) if g["impressions"] else 0
        g["ctr"] = nz.ctr(g["clicks"], g["impressions"])
    return out


def _main(page: dict, brands: list[str]) -> dict | None:
    """عبارتی که جایگاه صفحه با آن سنجیده می‌شود: عبارت اصلی، بعد عبارت‌های همان خوشه، بعد پرنمایش‌ترین عبارت."""
    groups, primary = _groups(page["perf"]), nz.query_key(page["primary"])
    if page.get("map"):
        best = max((groups[k] for k in page["map"]["keys"] if k in groups), key=lambda g: g["impressions"], default=None)
    else:
        best = None
    mine = groups.get(primary) if primary else None
    if mine and mine["impressions"] >= (0.2 * best["impressions"] if best else 0):
        return {**mine, "keyword": page["primary"], "kind": "primary"}
    if best:
        return {**best, "kind": "cluster"}
    top = max((g for k, g in groups.items() if not any(b in k for b in brands)), key=lambda g: g["impressions"], default=None)
    return top and {**top, "kind": "off" if primary else "top"}


def _text(item: dict | None, seen: dict | None) -> dict | None:
    """واژه‌های متن صفحه: متن همین ابزار، وگرنه محتوایی که در «بررسی صفحه‌ها» خوانده شده است."""
    if item and item.get("body"):
        heads = [{"level": 1, "text": item["h1"]}, *({"level": 2, "text": h} for h in re.findall(r"^#{2,4}\s*(.+)$", item["body"], re.M))]
        return {"title": item["title"], "heads": heads, "body": " ".join(set(clusters.tokenize(f"{item['title']} {item['h1']} {item.get('excerpt', '')} {item['body']}")))}
    return (seen or {}).get("content")


def _facts(project: dict, key: str, page: dict, acts: dict, today: date, text: dict | None = None) -> dict:
    """همهٔ چیزی که nextstep برای تصمیم لازم دارد. هیچ شبکه‌ای صدا زده نمی‌شود."""
    brands = [nz.query_key(b) for b in project["brand_terms"] if b]
    since = _day(page["since"]) or _day(page.get("added", "")) or today
    version = max(since, _day(page["version"]) or since)
    perf, index, live, act = page.get("perf"), page.get("index"), page.get("live"), acts.get(key) or {}
    rows = _rows(perf) if perf else []
    within = lambda a, b: review._total(rows, [a.isoformat(), b.isoformat()])
    seen = [r["date"] for r in rows if r["impressions"] and r["date"] >= since.isoformat()]
    existed = bool(rows) and within(since - timedelta(days=BEFORE), since - timedelta(days=4))["impressions"] >= nextstep.FEW
    main = numbers_ = trend = None
    if perf:
        end = _day(perf["span"][1])
        numbers_ = within(max(end - timedelta(days=WINDOW - 1), since), end)
        main = _main(page, brands)
        if (end - since).days >= 2 * WINDOW:
            trend = {"now": numbers_["clicks"], "before": within(end - timedelta(days=2 * WINDOW - 1), end - timedelta(days=WINDOW))["clicks"]}
    said = (index or {}).get("state", "")
    # نمایش در گوگل یعنی ایندکس است، مگر بررسی تازه‌تری خلافش را بگوید
    indexed = said == "indexed" or bool(seen) and not (said and _day(index["at"]) > _day(seen[-1]) + timedelta(days=7))
    known = None if not indexed else since if existed else min(filter(None, [_day(page.get("indexed_on") or ""), _day(seen[0]) if seen else None]), default=None)
    acted = max(((d, n) for d, n in ((_day(act.get("done_at") or ""), act.get("note", "")) if act.get("status") == "done" else (None, ""), (version, "نسخهٔ تازهٔ متن منتشر شد")) if d and d > since), default=None)
    asked, place = _day(page.get("asked") or ""), main["position"] if main and main["kind"] != "off" else None
    missing = _missing(perf, text, brands) if perf and text else []
    return {"gsc": project["gsc"], "site": project["site_url"], "today": today, "since": since, "version": version, "age": max(0, (today - since).days), "updated": existed or version > since, "existed": existed,
            "index": {**index, "fresh": index.get("crawled", "")[:10] >= version.isoformat()} if index else None, "live": live, "indexed": indexed, "indexed_on": known, "indexed_age": (today - known).days if known else None, "first_seen": seen[0] if seen else "",
            "undated": page.get("about") == "unknown" and not seen, "asked_age": (today - asked).days if asked else None, "acted": {"date": acted[0].isoformat(), "age": (today - acted[0]).days, "note": acted[1]} if acted else None,
            "numbers": numbers_, "trend": trend, "main": main, "position": place, "primary": page["primary"], "volume": (page.get("map") or {}).get("volume"),
            "effect": actions.verdict(act["impact"])["level"] if existed and act.get("impact") else "", "rival": perf["rival"] if perf and perf.get("word") == nz.query_key(page["primary"]) else None,
            "words": missing, "missing": len(missing), "in_map": (index or {}).get("listed")}


def _missing(perf: dict, text: dict, brands: list[str]) -> list[str]:
    """عبارت‌هایی که گوگل صفحه را برایشان نشان می‌دهد ولی واژه‌هایشان در متن نیست."""
    found = [g["keyword"] for k, g in _groups(perf).items() if g["impressions"] >= MISSING_MIN and not any(b in k for b in brands) and not onpage._where(g["keyword"], text)["body"]]
    return found[:MISSING]


def _all_facts(slug: str, pages: dict | None = None, deep: bool = False) -> dict[str, dict]:
    project = ws.load_project(slug)
    today, acts, pages = _today(project), actions.load(slug), tracked(slug) if pages is None else pages
    texts = content.load(slug) if deep else {}
    read = {actions._key(p["url"]): p for p in review.load(slug)["pages"] if not p["url"].endswith(review.UNDER)} if deep else {}
    return {k: _facts(project, k, p, acts, today, _text(texts.get(p.get("cluster") or ""), read.get(k)) if deep else None) for k, p in pages.items()}


def _closed(f: dict) -> bool:
    """آدرسی که در سایت باز نمی‌شود، هنوز منتشرشده حساب نیست."""
    return (f["live"] or {}).get("fault") == "missing"


def _title(text: str, project: dict) -> str:
    """Title بدون نام سایت: «کرم ضد آب | فروشگاه نمونه» می‌شود «کرم ضد آب»."""
    own = {nz.query_key(b) for b in (*project["brand_terms"], project["name"]) if b}
    return next((p.strip() for p in re.split(r"\s+[|–—-]\s+", text) if p.strip() and nz.query_key(p) not in own), "")


def _rung(f: dict) -> int:
    if f["position"] is not None and f["numbers"]["impressions"] >= nextstep.FEW and f["position"] <= nextstep.FIRST:
        return 4 if f["position"] <= nextstep.TOP else 3
    return 2 if f["first_seen"] else 1 if f["indexed"] else 0


def _card(project: dict, key: str, page: dict, f: dict, texts: dict) -> dict:
    index, live, cid = f["index"] or {}, f["live"] or {}, page.get("cluster") or (page.get("map") or {}).get("id", "")
    link = index.get("link") or (f"https://search.google.com/search-console/inspect?resource_id={quote(project['site_url'], safe='')}&id={quote(page['url'], safe='')}" if project["gsc"] else "")
    label = nz.short_page(page["url"], project["site_url"])
    return {"key": key, "url": page["url"], "label": label, "name": (page.get("map") or {}).get("name") or ("" if live.get("fault") == "redirect" else _title(live.get("title", ""), project)) or ("صفحهٔ اصلی" if label == "/" else label.strip("/").split("/")[-1].replace("-", " ")), "from": page["from"],
            "since": f["since"].isoformat(), "about": page.get("about") or "", "age": f["age"], "there": not _closed(f), "rung": _rung(f), "step": nextstep.decide(f), "main": f["main"], "primary": page["primary"], "position": f["position"], "numbers": f["numbers"],
            "cluster": cid, "text": bool((texts.get(cid) or {}).get("body")), "edit": page["edit"], "gsc_link": link, "asked": page.get("asked") or "", "due": _due(f), "checked_at": max(index.get("at", ""), live.get("at", ""), (page.get("perf") or {}).get("at", ""))}


ORDER = {level: i for i, level in enumerate(nextstep.LEVELS)}


def view(slug: str) -> dict:
    project, data = ws.load_project(slug), load(slug)
    pages, texts = tracked(slug, data), content.load(slug)
    rows = [_card(project, k, pages[k], f, texts) for k, f in _all_facts(slug, pages, deep=True).items()]
    rows.sort(key=lambda r: (ORDER[r["step"]["level"]], r["step"]["until"] or "9999", -(r["numbers"] or {}).get("impressions", 0), r["since"]))
    return {"rows": rows, "rungs": RUNGS, "counts": {level: sum(r["step"]["level"] == level for r in rows) for level in nextstep.LEVELS}, "suggest": suggestions(slug, pages, data), "gsc": project["gsc"], "sample": bool(project.get("sample")),
            "auto": bool(project["auto_fetch"]), "today": _today(project).isoformat(), "blocked": data["blocked"], "ip": wp._own_ip() if data["blocked"] else "", "wordpress": bool(wp.info(slug)), "run_at": data["run_at"]}


def detail(slug: str, key: str) -> dict:
    project, page = ws.load_project(slug), tracked(slug).get(key)
    if not page:
        raise ws.WorkspaceError("این صفحه دیگر در پیگیری نیست.")
    f, texts = _all_facts(slug, {key: page}, deep=True)[key], content.load(slug)
    card, act, perf = _card(project, key, page, f, texts), actions.load(slug).get(key) or {}, page.get("perf")
    seen = next((p for p in review.load(slug)["pages"] if actions._key(p["url"]) == key and not p["url"].endswith(review.UNDER)), None)
    text, words = _text(texts.get(card["cluster"]), seen), []
    if perf:
        words = [{**g, "here": bool(text) and onpage._where(g["keyword"], text)["body"], "main": nz.query_key(g["keyword"]) == nz.query_key((f["main"] or {}).get("keyword", ""))} for g in _groups(perf).values()]
        words.sort(key=lambda g: (-g["impressions"], -g["clicks"]))
    first = f["since"] - timedelta(days=BEFORE) if f["existed"] else f["since"]
    start = f["since"].isoformat()
    # عضو سوم: کاری که روی صفحه انجام شده و در نمودار هم نشان داده می‌شود
    log = [(start, "به‌روزرسانی صفحه" if f["existed"] else {"": "انتشار", "seen": "انتشار (تاریخ تقریبی)", "old": "پیش از این روز هم در گوگل دیده می‌شد", "unknown": "از این روز زیر نظر است"}[card["about"]], f["existed"]), (card["asked"], "درخواست ایندکس دادید", False), (f["version"].isoformat() if f["version"] > f["since"] else "", "نسخهٔ تازهٔ متن منتشر شد", True),
           (act["done_at"] if act.get("status") == "done" and act["done_at"] > start else "", act.get("note") or "کاری ثبت شد", True)]
    if not f["existed"]:
        log += [(f["indexed_on"].isoformat() if f["indexed_on"] else "", "در گوگل ایندکس شده بود" if f["indexed_on"] and f["indexed_on"].isoformat() != f["first_seen"] else "", False), (f["first_seen"], "اولین نمایش در گوگل", False)]
    index = f["index"] or {}
    return {**card, "rungs": RUNGS, "weeks": review._weeks(_rows(perf), [max(first.isoformat(), perf["span"][0]), perf["span"][1]]) if perf else [], "existed": f["existed"], "words": words, "has_text": bool(text), "missing": f["words"],
            "index": {**{k: index.get(k, "") for k in ("at", "coverage", "crawled", "canonical", "error", "state")}, "title": INDEX.get(index.get("state", ""), ""), "listed": index.get("listed")}, "live": f["live"], "log": [{"date": d, "text": t, "work": w} for d, t, w in sorted(log) if d and t],
            "effect": actions.verdict(act["impact"]) if f["existed"] and act.get("impact") else None, "wish": nextstep.wish(card["step"]["code"], f, f["words"]), "source": SOURCES[page["from"]], "sample": bool(project.get("sample")), "gsc": project["gsc"]}


# ---------- خلاصه برای بخش‌های دیگر ----------

def unfinished(slug: str) -> list[dict]:
    """صفحه‌هایی که هنوز به سه نتیجهٔ اول نرسیده‌اند؛ «لینک داخلی» این‌ها را اول می‌آورد. تا مشکل فنی هست، لینک دادن فایده ندارد."""
    pages, broken = tracked(slug), set(nextstep.FAULTS) - set(nextstep.BY_TEXT)
    return [pages[k] for k, f in _all_facts(slug, pages).items() if _rung(f) < 4 and nextstep.decide(f)["code"] not in broken]


def summary(slug: str) -> dict:
    steps = [nextstep.decide(f) for f in _all_facts(slug).values()]
    count = {level: sum(s["level"] == level for s in steps) for level in nextstep.LEVELS}
    act = count["bad"] + count["todo"]
    return {"pages": len(steps), "act": act, **count, "text": f"{len(steps)} صفحه زیر نظر" + (f"، {act} نیاز به کار" if act else "") if steps else "هنوز صفحه‌ای زیر نظر نیست"}


def alerts(slug: str) -> list[dict]:
    bad = [nextstep.decide(f)["code"] for f in _all_facts(slug).values()]
    late, broken = bad.count("late"), sum(code in nextstep.FAULTS for code in bad)
    return [{"level": "bad", "text": text} for n, text in ((late, f"{late} صفحهٔ تازه بعد از دو هفته هنوز ایندکس نشده است"), (broken, f"{broken} صفحهٔ منتشرشده مشکل فنی یا ایندکس دارد")) if n]


def plain(text: str) -> str:
    """متن کار بعدی بدون علامت‌هایی که فقط برای داشبورد است."""
    return re.sub(r"\{(\d{4}-\d\d-\d\d)\}", r"\1", text).replace("\u2066", "").replace("\u2069", "")


def brief(slug: str, limit: int = 15) -> list[dict]:
    """برای مدل: صفحه‌هایی که کار لازم دارند، مهم‌ترین اول."""
    rows = [r for r in view(slug)["rows"] if r["step"]["level"] in ("bad", "todo")][:limit]
    return [{"page": r["name"], "url": r["url"], "published": {"unknown": "", "old": f"before {r['since']}"}.get(r["about"], r["since"]), "keyword": r["primary"], "position": r["position"], "state": RUNGS[r["rung"]] if r["there"] else "در سایت باز نشد", "next": r["step"]["title"], "why": plain(r["step"]["why"])} for r in rows]
