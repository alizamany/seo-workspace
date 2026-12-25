"""بانک کلمات هر پروژه: تحقیق در سئو سیگنال، کوئری‌های سرچ کنسول، ورود دستی، و فهرست صفحه‌های سایت."""
from __future__ import annotations

import csv
import gzip
import hashlib
import html
import io
import ipaddress
import json
import pickle
import re
import socket
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, unquote, urljoin, urlsplit

import clusters
import fetch
import mcp_client
import normalize as nz
import workspace as ws
from robots import Robots

RESEARCH = {"similar": "عبارت‌های مشابه", "topical": "هم‌موضوع و مرتبط", "questions": "پرسش‌ها", "starting_with": "شروع با عبارت",
            "ending_with": "پایان با عبارت", "competitor": "کلمات یک رقیب (دامنه)"}
# در نتیجه‌ها زیاد دیده می‌شوند ولی رقیب کسب‌وکار نیستند
GENERAL_SITES = ("wikipedia.org", "aparat.com", "youtube.com", "instagram.com", "facebook.com", "linkedin.com", "pinterest.com", "twitter.com", "x.com", "t.me", "reddit.com", "quora.com", "medium.com",
                 "virgool.io", "google.com", "khabaronline.ir", "isna.ir", "irna.ir", "mehrnews.com", "farsnews.ir", "tasnimnews.com", "tabnak.ir", "yjc.ir", "hamshahrionline.ir")
CACHE_DAYS = 30          # نتیجهٔ تحقیق سهمیه مصرف می‌کند و ماهانه عوض می‌شود
MAX_KEYWORDS = 3000
MAX_GSC = 1500
MAX_PAGES = 5000
MAX_DOWNLOAD = 15 * 1024 * 1024
VOLUME_BATCH = 200
HEADERS = {
    "keyword": ("keyword", "keywords", "query", "top queries", "primary_keyword", "عبارت", "کلمه", "کلمه کلیدی", "suchbegriff", "häufigste suchanfragen"),
    "volume": ("volume", "search volume", "search_volume", "avg. monthly searches", "suchvolumen", "حجم", "حجم جستجو", "حجم جست‌وجو"),
    "cluster": ("cluster", "خوشه"), "section": ("section", "page_type", "نوع صفحه"), "target_url": ("target_url", "صفحه هدف", "صفحهٔ هدف"),
    "topic": ("topic", "category", "دسته", "موضوع"), "intent": ("intent", "search_intent", "نیت"),
}
SKIP_FILES = re.compile(r"\.(jpe?g|png|webp|avif|gif|svg|pdf|mp4|css|js|xsl|xml(\.gz)?)(\?|$)", re.I)
_lock = threading.RLock()


# ---------- ذخیره ----------

def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "keywords.json"
    data = json.loads(path.read_text("utf-8")) if path.exists() else {}
    return {"keywords": {}, "clusters": {}, "pages": [], "gsc_range": None, "quota": None, **data}


def evidence(slug: str) -> dict:
    """شاهد خوشه‌بندی از تحقیق‌های ذخیره‌شده، بدون مصرف سهمیه: صفحهٔ رقبا و تعداد نتیجهٔ مشترک گوگل."""
    rival: dict[str, dict] = {}
    results: dict[str, dict] = {}
    for item in _researched(slug):
        seed = nz.query_key(item["seed"])
        for row in item["rows"]:
            key, page = nz.query_key(row["keyword"]), unquote(urlsplit(str(row.get("page") or "")).path).strip("/").lower()
            if item["kind"] == "competitor" and page and row.get("rank") and row["rank"] <= clusters.RIVAL_RANK and clusters.page_section(f"/{page}/") != "صفحه اصلی":
                found = rival.setdefault(key, {})
                found[item["seed"]] = min(found.get(item["seed"], (99, "")), (row["rank"], f"/{page}/"))
            elif item["kind"] == "topical" and row.get("similarity") and key != seed:
                results.setdefault(key, {})[seed] = results.setdefault(seed, {})[key] = row["similarity"]
    return {"rival": rival, "results": results}


_built: dict[str, bytes] = {}
_built_lock = threading.Lock()


def build(project: dict, store: dict) -> dict:
    """کیورد مپ. یک صفحه چند بار به آن نیاز دارد، پس تا ورودی عوض نشده دوباره حساب نمی‌شود."""
    given = (project, store, evidence(project["slug"]))
    key = hashlib.sha256(pickle.dumps(given)).hexdigest()
    with _built_lock:
        done = _built.get(key)
    if done is None:
        done = pickle.dumps(clusters.build(*given))
        with _built_lock:
            while len(_built) >= 6:
                _built.pop(next(iter(_built)))
            _built[key] = done
    return pickle.loads(done)  # هر بار رونوشت تازه؛ تغییرش روی بقیه اثر ندارد


def _save(slug: str, store: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "keywords.json", json.dumps(store, ensure_ascii=False, indent=1) + "\n")


def tidy(text) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).replace("ي", "ی").replace("ك", "ک")
    return text.strip(" \t\"'،,")[:120]


def _put(store: dict, keyword: str, source: str, volume: int | None = None, competition=None) -> str:
    """افزودن یا ادغام با املاهای دیگر همان عبارت. حجم املاها جمع نمی‌شود، چون ابزارها گاهی خودشان یکی‌شان کرده‌اند."""
    keyword = tidy(keyword)
    key = nz.query_key(keyword)
    if not key:
        return ""
    item = store["keywords"].get(key)
    if item is None:
        if len(store["keywords"]) >= MAX_KEYWORDS:
            raise ws.WorkspaceError(f"سقف بانک کلمات {MAX_KEYWORDS} عبارت است. اول عبارت‌های بی‌ربط را حذف کنید.")
        item = store["keywords"][key] = {"keyword": keyword, "variants": [], "volume": None, "competition": None, "sources": []}
    if keyword not in item["variants"]:
        item["variants"].append(keyword)
    better = (keyword.count("آ"), keyword.count("\u200c")) > (item["keyword"].count("آ"), item["keyword"].count("\u200c"))
    if better:
        item["keyword"] = keyword
    if volume is not None:
        item["volume"] = max(volume, item["volume"] or 0)
    if isinstance(competition, str) and competition:
        item["competition"] = competition
    if source not in item["sources"]:
        item["sources"].append(source)
    return key


def _under(store: dict, key: str, topic) -> None:
    """دسته‌ای که مدل یا کاربر برای عبارت گفته است؛ فقط برای نمای دسته‌ها، نه ساختن خوشه."""
    topic = tidy(str(topic or "").strip(" `*«»"))
    if key and topic:
        store["keywords"][key]["topic"] = topic[:60]


def add(slug: str, items: list, source: str = "seosignal") -> dict:
    with _lock:
        store = load(slug)
        before = len(store["keywords"])
        for item in items:
            if isinstance(item, dict):
                key = _put(store, item.get("keyword"), source, _int(item.get("volume")), item.get("competition"))
                _under(store, key, item.get("topic"))
        _save(slug, store)
        return {"added": len(store["keywords"]) - before, "total": len(store["keywords"])}


def remove(slug: str, keys: list) -> dict:
    with _lock:
        store = load(slug)
        gone = [k for k in keys if store["keywords"].pop(str(k), None)]
        _save(slug, store)
        return {"removed": len(gone)}


def move(slug: str, keys: list, cluster: str) -> dict:
    """بردن عبارت‌ها به یک خوشهٔ دستی؛ نام خالی یعنی برگشت به خوشه‌بندی خودکار."""
    with _lock:
        store = load(slug)
        for key in keys:
            if key in store["keywords"]:
                store["keywords"][key]["cluster"] = tidy(cluster)
        _save(slug, store)
        return {"ok": True}


def canonical(url: str) -> str:
    """یک شکل برای هر آدرس: بدون #، با حروف فارسی encode‌شده، تا صفحهٔ sitemap و سرچ کنسول یکی شمرده شوند."""
    url = quote(nz.strip_fragment(url.strip()), safe="%/:?=&~+!$,;'@()*[]")
    return re.sub(r"%[0-9a-fA-F]{2}", lambda m: m[0].upper(), url)


def _own_url(project: dict, url: str) -> bool:
    parts, base = urlsplit(url), _domain(project)
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and (host == base or host.endswith("." + base))


def _domain(project: dict) -> str:
    site = project["site_url"]
    host = site[10:] if site.startswith("sc-domain:") else urlsplit(site).hostname or ""
    return host.lower().removeprefix("www.")


def _edit(project: dict, record: dict, changes: dict) -> None:
    for name, allowed in (("section", clusters.SECTIONS), ("work_type", clusters.WORK_TYPES), ("status", clusters.STATUSES)):
        if name in changes:
            if changes[name] and changes[name] not in allowed:
                raise ws.WorkspaceError(f"مقدار «{changes[name]}» برای این ستون معتبر نیست.")
            record[name] = changes[name]
    if "priority" in changes:
        record["priority"] = min(max(_int(changes["priority"]) or 2, 1), 3)
    if "target_url" in changes:
        url = str(changes["target_url"] or "").strip()
        if url and not url.startswith("/") and not _own_url(project, url):
            raise ws.WorkspaceError("صفحهٔ هدف باید آدرس کاملی از همین سایت باشد، یا برای صفحهٔ تازه مسیری که با / شروع می‌شود.")
        record["target_url"] = canonical(url) if url.startswith("http") else url
    for name in [n for n, v in record.items() if v in ("", None)]:
        del record[name]


def _hold(item: dict, record: dict) -> None:
    """صفحهٔ موجودِ خوشهٔ تأییدشده همان می‌ماند؛ دادهٔ تازه فقط پیشنهادهای تأییدنشده را عوض می‌کند."""
    if item["url_status"] == "موجود" and not item["under"] and item["bucket"] != "brand" and not record.get("target_url"):
        record.setdefault("held", item["target_url"])


def _record(project: dict, store: dict, cid: str) -> tuple[dict, dict]:
    item = next((c for c in build(project, store)["clusters"] if c["id"] == cid), None)
    if not item:
        raise ws.WorkspaceError("این خوشه دیگر وجود ندارد؛ صفحه را تازه کنید.")
    # ویرایشی که زیر شناسهٔ قبلی مانده به شناسهٔ فعلی منتقل می‌شود
    return item, store["clusters"].setdefault(cid, store["clusters"].pop(item["record"], {}))


def edit_cluster(slug: str, cid: str, changes: dict) -> dict:
    with _lock:
        store, project = load(slug), ws.load_project(slug)
        item, record = _record(project, store, cid)
        _edit(project, record, changes)
        if "target_url" in changes or record.get("status", clusters.STATUSES[0]) == clusters.STATUSES[0]:
            record.pop("held", None)
        elif "status" in changes:
            _hold(item, record)
        _save(slug, store)
        return {"ok": True}


def approve(slug: str, ids: list) -> dict:
    """تأیید یکجای خوشه‌هایی که هنوز پیشنهادی‌اند؛ وضعیت‌های جلوتر عوض نمی‌شوند."""
    with _lock:
        store, wanted, count = load(slug), set(map(str, ids)), 0
        for item in build(ws.load_project(slug), store)["clusters"]:
            if item["id"] in wanted and item["status"] == clusters.STATUSES[0]:
                record = store["clusters"].setdefault(item["id"], store["clusters"].pop(item["record"], {}))
                record["status"] = clusters.STATUSES[1]
                _hold(item, record)
                count += 1
        _save(slug, store)
        return {"approved": count}


def merge(slug: str, ids: list, name: str = "") -> dict:
    """یکی کردن چند خوشه در یک خوشهٔ دستی. وضعیت و صفحهٔ جلوترین خوشه می‌ماند."""
    with _lock:
        store, project, wanted = load(slug), ws.load_project(slug), set(map(str, ids))
        everything = build(project, store)["clusters"]
        picked = [c for c in everything if c["id"] in wanted]
        if len(picked) < 2:
            raise ws.WorkspaceError("دست‌کم دو خوشه را انتخاب کنید.")
        if any(c["bucket"] == "brand" for c in picked):
            raise ws.WorkspaceError("خوشهٔ برند با خوشه‌های دیگر یکی نمی‌شود.")
        name = tidy(name) or max(picked, key=lambda c: (c["volume"] or 0, c["impressions"]))["name"]
        cid = f"m:{name}"
        if name == clusters.JUNK or any(c["id"] == cid and cid not in wanted for c in everything):
            raise ws.WorkspaceError(f"نام «{name}» در این کیورد مپ استفاده شده است؛ نام دیگری بنویسید.")
        head = max(picked, key=lambda c: (clusters.STATUSES.index(c["status"]), bool(c["plan"].get("placed")), c["volume"] or 0, c["impressions"]))
        records = {c["id"]: store["clusters"].pop(c["record"], {}) for c in picked}
        if not all(c["skip"] for c in picked):
            records[head["id"]].pop("skip", None)
        for item in picked:
            for keyword in item["keywords"]:
                store["keywords"][keyword["key"]]["cluster"] = name
        if records[head["id"]]:
            store["clusters"][cid] = records[head["id"]]
        _save(slug, store)
        return {"name": name, "merged": len(picked)}


def categorise(slug: str, ids: list, name: str) -> dict:
    """بردن خوشه‌ها به یک دسته. نام خالی یعنی برگشت به دستهٔ خودکار."""
    with _lock:
        store, project, wanted, name = load(slug), ws.load_project(slug), set(map(str, ids)), tidy(name)[:60]
        done = [c for c in build(project, store)["clusters"] if c["id"] in wanted and c["bucket"] != "brand"]
        for item in done:
            _, record = _record(project, store, item["id"])
            record.pop("group", None)
            if name:
                record["group"] = name
        _save(slug, store)
        return {"moved": len(done)}


def _categories(slug: str, text: str) -> int:
    """جدول «cluster | topic» در جواب بازبینی مدل: دستهٔ هر خوشه."""
    said = {}
    for head, rows in tables(text):
        at = _columns(head)
        if "cluster" in at and "topic" in at and "keyword" not in at:
            for cells in rows:
                if max(at["cluster"], at["topic"]) < len(cells):
                    said[nz.query_key(tidy(cells[at["cluster"]].strip(" `*«»")))] = tidy(cells[at["topic"]].strip(" `*«»"))
    if not said:
        return 0
    with _lock:
        store, project, count = load(slug), ws.load_project(slug), 0
        for item in build(project, store)["clusters"]:
            topic = said.get(nz.query_key(item["name"]))
            if topic and topic != clusters.JUNK and item["bucket"] != "brand":
                store["clusters"].setdefault(item["id"], store["clusters"].pop(item["record"], {}))["group"] = topic[:60]
                count += 1
        _save(slug, store)
        return count


def mark_brief(slug: str, cid: str) -> None:
    with _lock:
        store = load(slug)
        item, record = _record(ws.load_project(slug), store, cid)
        _hold(item, record)
        record["brief_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if record.get("status") != "منتشرشده":
            record["status"] = "بریف آماده"
        _save(slug, store)


def _int(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).translate(nz.CHARS).strip()
    return int(re.sub(r"\D", "", text)) if re.fullmatch(r"\d+|\d{1,3}([.,٬ ]\d{3})+", text) else None


# ---------- سئو سیگنال ----------

def _signal(tool: str, args: dict) -> tuple[dict, dict]:
    reply = mcp_client.call(tool, args, "seosignal")
    if not reply.get("ok", True) or not isinstance(reply.get("data"), dict):
        raise ws.WorkspaceError("سئو سیگنال داده‌ای برنگرداند.")
    meta = reply.get("meta") or {}
    quota = {"daily": (meta.get("daily") or {}).get("remaining"), "plan_limit": meta.get("plan_limit"), "plan_usage": meta.get("plan_usage"), "report": meta.get("report")}
    return reply["data"], quota


def host_of(text) -> str:
    """دامنهٔ خالی: «www.rival.com (11%)» یا آدرس کامل یک صفحه می‌شود rival.com؛ متن بدون دامنه («سایر (12%)») خالی برمی‌گردد."""
    found = re.match(r"\s*(?:https?://)?((?:[\w-]+\.)+(?:xn--[\w-]+|[^\W\d_]{2,}))(?=[/:?#\s(،,]|$)", str(text or "").lower())
    return found[1].removeprefix("www.") if found else ""


def research(slug: str, seed: str, kind: str, force: bool = False) -> dict:
    seed = tidy(seed)
    if not seed:
        raise ws.WorkspaceError("عبارت یا دامنه را بنویسید.")
    if kind not in RESEARCH:
        raise ws.WorkspaceError("نوع تحقیق ناشناخته است.")
    if kind == "competitor":
        seed = host_of(seed)
        if not seed:
            raise ws.WorkspaceError("دامنهٔ رقیب را مثل example.com بنویسید.")
        tool, args = "site_analyzer", {"url": seed, "search_type": "domain", "count": 300}
    else:
        tool, args = "keyword_research", {"keyword": seed, "search_type": kind, "count": 300}
    path = ws.project_dir(slug) / "research" / f"{ws.args_key(tool, args)}.json"
    saved = json.loads(path.read_text("utf-8")) if path.exists() else None
    fresh = saved and datetime.fromisoformat(saved["at"]) > datetime.now(timezone.utc) - timedelta(days=CACHE_DAYS)
    quota = None
    if force or not fresh:
        data, quota = _signal(tool, args)
        rows: dict[str, dict] = {}
        for name in ("keyword_list", "intent_keywords", "related_keywords", "keywords", "top_keywords"):
            for r in data.get(name) or []:
                word = tidy(r.get("word"))
                if word:
                    level = r.get("competition") if isinstance(r.get("competition"), str) else None
                    rows.setdefault(word, {"keyword": word, "volume": _int(r.get("search_volume")), "competition": level, "rank": r.get("rank"), "page": r.get("page"), "similarity": r.get("similarity")})
        chart = data.get("chart") or {}
        saved = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": seed, "kind": kind,
                 "rows": sorted(rows.values(), key=lambda r: -(r["volume"] or 0)),
                 "trend": [list(p) for p in zip(chart.get("labels") or [], chart.get("data") or [])],
                 "rivals": (data.get("domain_ctr") or {}).get("domain") or []}
        ws.write_text(path, json.dumps(saved, ensure_ascii=False))
        with _lock:
            store = load(slug)
            store["quota"] = quota
            _save(slug, store)
    project, have = ws.load_project(slug), load(slug)["keywords"]
    brands = [nz.query_key(b) for b in project["brand_terms"]]
    bank = frozenset().union(*(clusters.analyse(k["keyword"], brands)["core"] for k in have.values()))
    rows = []
    for r in saved["rows"]:
        found = clusters.analyse(r["keyword"], brands)
        rows.append({**r, "intent": found["intent"], "added": nz.query_key(r["keyword"]) in have, "related": bool(found["core"] & bank)})
    return {**saved, "rows": rows, "from_cache": not (force or not fresh), "quota": quota or load(slug)["quota"]}


def _researched(slug: str) -> list[dict]:
    found = [json.loads(p.read_text("utf-8")) for p in (ws.project_dir(slug) / "research").glob("*.json")]
    return sorted(found, key=lambda r: r["at"], reverse=True)


def history(slug: str, found: list[dict] | None = None) -> list[dict]:
    return [{"seed": r["seed"], "kind": r["kind"], "at": r["at"], "count": len(r["rows"])} for r in (_researched(slug) if found is None else found)]


def rivals(project: dict, found: list[dict]) -> list[dict]:
    """رقبایی که کاربر نوشته و سایت‌هایی که در جست‌وجوهای همین پروژه کلیک می‌گیرند؛ از کش، بدون مصرف سهمیه."""
    own = _domain(project)
    out = {host: {} for host in map(host_of, project["competitors"]) if host and host != own}
    written, looked = set(out), {host_of(r["seed"]) for r in found if r["kind"] == "competitor"}
    for item in found:
        for text in item["rivals"] if item["kind"] != "competitor" else ():
            host, share = host_of(text), re.search(r"\((\d+)%\)", str(text))
            if host and host != own:
                seeds = out.setdefault(host, {})
                seeds[item["seed"]] = max(seeds.get(item["seed"], 0), int(share[1]) if share else 0)
    rows = [{"host": host, "written": host in written, "looked": host in looked, "general": host not in written and any(host == g or host.endswith("." + g) for g in GENERAL_SITES),
             "searches": [{"seed": k, "share": v} for k, v in sorted(seeds.items(), key=lambda t: -t[1])]} for host, seeds in out.items()]
    return sorted(rows, key=lambda r: (not r["written"], -sum(x["share"] for x in r["searches"]), r["host"]))


def _needs_volume(store: dict) -> list[str]:
    pending = [k for k, v in store["keywords"].items() if v["volume"] is None and not v.get("volume_checked") and v.get("cluster") != clusters.JUNK]
    return sorted(pending, key=lambda k: -(store["keywords"][k].get("impressions") or 0))


def fill_volumes(slug: str) -> dict:
    """حجم پرنمایش‌ترین عبارت‌های بدون حجم. هر عبارت یک واحد از سهمیهٔ پلن کم می‌کند."""
    store = load(slug)
    keys = _needs_volume(store)[:VOLUME_BATCH]
    if not keys:
        return {"filled": 0, "asked": 0, "left": 0}
    data, quota = _signal("keyword_research_bulk", {"keywords": [store["keywords"][k]["keyword"] for k in keys]})
    found = {nz.query_key(r["word"]): r for r in data.get("keyword_list") or [] if r.get("word")}
    with _lock:
        store = load(slug)
        filled = 0
        for key in keys:
            item, row = store["keywords"].get(key), found.get(key)
            if item is None:
                continue
            item["volume_checked"] = True
            if row and _int(row.get("search_volume")) is not None:
                _put(store, item["keyword"], "seosignal", _int(row["search_volume"]), row.get("competition"))
                filled += 1
        store["quota"] = quota
        _save(slug, store)
        return {"filled": filled, "asked": len(keys), "left": len(_needs_volume(store))}


# ---------- سرچ کنسول ----------

def _all_rows(data: dict, parse) -> tuple[list[dict], str]:
    rows = data.get("top_rows", [])
    if data.get("csv") and data.get("row_count", 0) > len(rows):
        try:
            text = mcp_client.download(data["csv"], MAX_DOWNLOAD).decode("utf-8-sig")
            return [parse(r) for r in csv.DictReader(io.StringIO(text))], ""
        except (ws.WorkspaceError, KeyError, ValueError):
            return rows, f"فایل کامل گرفته نشد و فقط {len(rows)} ردیف پرنمایش وارد شد."
    return rows, ""


def from_gsc(slug: str, days: int = 90) -> dict:
    """همهٔ جفت‌های عبارت+صفحه از CSV کامل MarketMetrik؛ اگر CSV نیامد، ۲۰۰ ردیف اول."""
    project = ws.load_project(slug)
    if project.get("sample") or not project["gsc"]:
        raise ws.WorkspaceError("این پروژه به سرچ کنسول وصل نیست.")
    tool, args = fetch.build_job(project, "query_page", fetch.periods(days))
    data = mcp_client.call(tool, args)
    if data.get("site_url") != project["site_url"]:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    rows, warning = _all_rows(data, lambda r: {"query": r["query"], "page": r["page"], "clicks": int(float(r["clicks"])),
                                               "impressions": int(float(r["impressions"])), "position": float(r["position"])})
    return {**load_gsc(slug, rows, data["range"]), "warning": warning}


def load_gsc(slug: str, rows: list[dict], span: list) -> dict:
    project = ws.load_project(slug)
    grouped: dict[str, dict] = {}
    for row in rows:
        item = grouped.setdefault(nz.query_key(row["query"]), {"names": {}, "pages": {}})
        item["names"][row["query"]] = item["names"].get(row["query"], 0) + row["impressions"]
        page = item["pages"].setdefault(canonical(row["page"]), {"clicks": 0, "impressions": 0, "_pos": 0.0})
        page["clicks"] += row["clicks"]
        page["impressions"] += row["impressions"]
        page["_pos"] += (row["position"] or 0) * row["impressions"]
    ranked = sorted(((sum(i["names"].values()), k, i) for k, i in grouped.items() if k), key=lambda t: (-t[0], t[1]))
    with _lock:
        store = load(slug)
        before = len(store["keywords"])
        for item in store["keywords"].values():
            for name in ("clicks", "impressions", "position", "pages"):
                item.pop(name, None)
        used = 0
        for total, key, item in ranked:
            # عبارت‌هایی که از قبل در بانک هستند با هر تعداد نمایش به‌روز می‌شوند
            if key not in store["keywords"] and (total < project["min_impressions"] or used >= MAX_GSC or len(store["keywords"]) >= MAX_KEYWORDS):
                continue
            for name in sorted(item["names"], key=lambda n: -item["names"][n])[:6]:
                _put(store, name, "gsc")
            used += 1
            pages = [{"page": u, "clicks": p["clicks"], "impressions": p["impressions"], "position": round(p["_pos"] / p["impressions"], 1) if p["impressions"] else None}
                     for u, p in item["pages"].items()]
            pages.sort(key=lambda p: -p["impressions"])
            store["keywords"][key].update(clicks=sum(p["clicks"] for p in pages), impressions=total, pages=pages[:5],
                                          position=round(sum((p["position"] or 0) * p["impressions"] for p in pages) / total, 1) if total else None)
        store["gsc_range"] = span
        _save(slug, store)
        return {"used": used, "added": len(store["keywords"]) - before, "rows": len(rows)}


# ---------- ورود دستی ----------

def _cells(line: str, delimiter: str) -> list[str]:
    if delimiter == "|":
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
    return [c.strip() for c in next(csv.reader([line], delimiter=delimiter), [])]


def tables(text: str) -> list[tuple[list[str], list[list[str]]]]:
    """جدول‌های جواب مدل: Markdown، یا جدولی که از خود صفحه کپی شده و ستون‌هایش با Tab جدا شده‌اند."""
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip()]
    separator = re.compile(r"[\s|:-]*-[\s|:-]*")
    found: list[tuple[list[str], list[list[str]]]] = []
    current = None
    for index, line in enumerate(lines):
        delimiter = "|" if "|" in line else "\t" if "\t" in line else ""
        if not delimiter:
            current = None
            continue
        if delimiter == "|" and separator.fullmatch(line):
            continue
        cells = _cells(line, delimiter)
        head = [c.strip("\"*` ").lower() for c in cells]
        if current is None or "keyword" in head or (delimiter == "|" and index + 1 < len(lines) and "|" in lines[index + 1] and separator.fullmatch(lines[index + 1])):
            current = []
            found.append((head, current))
        else:
            current.append(cells)
    return found


def _columns(names: list[str]) -> dict[str, int]:
    return {field: names.index(n) for field, aliases in HEADERS.items() for n in aliases if n in names}


def _entries(text: str, lines: list[str]) -> list[dict] | None:
    """ردیف‌های جدول کلمات. جواب مدل شاید چند جدول داشته باشد؛ آخرین جدول کلمات و هم‌ستون‌هایش خوانده می‌شود."""
    if any("|" in line or "\t" in line for line in lines):
        grids = [(head, rows) for head, rows in tables(text) if "keyword" in _columns(head)]
        grids = [g for g in grids if "keyword" in g[0]] or grids
        if grids:
            last = grids[-1][0]
            return [{f: cells[i] for f, i in _columns(last).items() if i < len(cells)} for head, rows in grids if head == last for cells in rows]
    for index, line in enumerate(lines[:60]):
        for delimiter in ("\t", ";", ","):
            columns = _columns([c.strip("\"* ").lower() for c in _cells(line, delimiter)])
            if "keyword" in columns:
                return [{f: cells[i] for f, i in columns.items() if i < len(cells)} for cells in (_cells(row, delimiter) for row in lines[index + 1:])]
    return None


def import_text(slug: str, text: str) -> dict:
    """فهرست ساده، CSV یا TSV ابزارها، جدول Markdown مدل زبانی، یا فهرست URLهای سایت."""
    project = ws.load_project(slug)
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line.strip() and not line.strip().startswith("```")]
    if not lines:
        raise ws.WorkspaceError("متنی برای وارد کردن نیست.")
    if all(re.match(r"\s*https?://\S+\s*$", line) for line in lines):
        return {"pages": add_pages(slug, [line.strip() for line in lines]), "added": 0, "clustered": 0}
    entries = _entries(text, lines)
    if entries is None and (sorted_ := _categories(slug, text)):
        return {"added": 0, "clustered": 0, "pages": 0, "sorted": sorted_}
    if entries is None:
        entries = [{"keyword": re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", line)} for line in lines]
        if any(len(e["keyword"].split()) > 12 for e in entries):
            raise ws.WorkspaceError("متن شبیه فهرست عبارت نیست. در هر سطر یک عبارت بنویسید یا جدولی با ستون keyword بگذارید.")
    with _lock:
        store = load(slug)
        before, moved = len(store["keywords"]), 0
        for entry in entries:
            name, changes = tidy((entry.get("cluster") or "").strip(" `*«»")), {}
            key = _put(store, entry.get("keyword"), "import", _int(entry.get("volume")))
            _under(store, key, entry.get("topic"))
            if not key or not name:
                continue
            if entry.get("section") in clusters.SECTIONS:
                changes["section"] = entry["section"]
            url = entry.get("target_url", "").strip("`<> ")
            if url.startswith("/") or (url and _own_url(project, url)):
                changes["target_url"] = url
            store["keywords"][key]["cluster"] = name
            moved += 1
            _edit(project, store["clusters"].setdefault(f"m:{name}", {}), changes)
        _save(slug, store)
        # دسته‌ها بعد از جابه‌جایی عبارت‌ها، چون نام خوشه‌ها همین حالا عوض شده است
        return {"added": len(store["keywords"]) - before, "clustered": moved, "pages": 0, "sorted": _categories(slug, text)}


# ---------- صفحه‌های سایت ----------

def add_pages(slug: str, urls: list[str]) -> int:
    project = ws.load_project(slug)
    with _lock:
        store = load(slug)
        merged = list(dict.fromkeys(store["pages"] + [canonical(u) for u in urls if _own_url(project, u)]))[:MAX_PAGES]
        added = len(merged) - len(store["pages"])
        store["pages"] = merged
        _save(slug, store)
        return added


def pages_from_gsc(slug: str) -> dict:
    """همهٔ صفحه‌هایی که در ۱۶ ماه اخیر دست‌کم یک بار در گوگل دیده شده‌اند."""
    project = ws.load_project(slug)
    if project.get("sample") or not project["gsc"]:
        raise ws.WorkspaceError("این پروژه به سرچ کنسول وصل نیست.")
    end = date.today() - timedelta(days=fetch.GSC_LAG_DAYS)
    span = [(end - timedelta(days=480)).isoformat(), end.isoformat()]
    tool, args = fetch.build_job({**project, "country": ""}, "pages", {"current": span, "previous": span})
    data = mcp_client.call(tool, args)
    if data.get("site_url") != project["site_url"]:
        raise ws.WorkspaceError("پاسخ MCP متعلق به این Property نبود و ذخیره نشد.")
    rows, warning = _all_rows(data, lambda r: {"page": r["page"]})
    return {"found": len(rows), "added": add_pages(slug, [r["page"] for r in rows]), "failed": 0, "warning": warning}


def pages_from_text(slug: str, text: str) -> dict:
    """sitemap چسبانده‌شده به هر شکل: کد XML، متن صفحهٔ sitemap در مرورگر، یا فهرست URL."""
    project = ws.load_project(slug)
    urls = [html.unescape(u).split("]]>")[0].rstrip(".,،;)") for u in re.findall(r"https?://[^\s<>\"']+", text)]
    own = [u for u in dict.fromkeys(urls) if _own_url(project, u)]
    pages = [u for u in own if not SKIP_FILES.search(u)]
    if not pages and any(".xml" in u for u in own):
        raise ws.WorkspaceError("این فهرستِ نقشه‌هاست، نه صفحه‌ها. هر نقشه (مثل category-sitemap.xml) را باز کنید و محتوای همان را بچسبانید.")
    if not pages:
        raise ws.WorkspaceError("آدرسی از دامنهٔ همین پروژه در متن پیدا نشد.")
    return {"found": len(pages), "added": add_pages(slug, pages), "failed": 0}


def _check_public(project: dict, url: str) -> None:
    """فقط دامنهٔ خود پروژه و فقط آدرس عمومی؛ تا سرور به شبکهٔ داخلی VPS درخواست نزند."""
    ws.need_domain(project)
    if not _own_url(project, url):
        raise ws.WorkspaceError("آدرس باید روی دامنهٔ همین پروژه باشد.")
    try:
        found = {info[4][0] for info in socket.getaddrinfo(urlsplit(url).hostname, 443)}
    except OSError:
        raise ws.WorkspaceError("دامنهٔ سایت پیدا نشد.") from None
    if not all(ipaddress.ip_address(ip).is_global for ip in found):
        raise ws.WorkspaceError("این دامنه به شبکهٔ داخلی اشاره می‌کند و خوانده نشد.")


def download(project: dict, url: str, limit: int = MAX_DOWNLOAD) -> tuple[bytes, object, str]:
    """بدنه، هدرها و آدرس نهایی پس از ریدایرکت؛ هر قدم از نو بررسی می‌شود."""
    class Guard(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            _check_public(project, newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    _check_public(project, url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; seo-workspace/2.0)"})
    with urllib.request.build_opener(Guard).open(request, timeout=20) as response:
        body, headers, final = response.read(limit), response.headers, response.geturl()
    if body[:2] == b"\x1f\x8b":
        body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(limit)
    return body, headers, final


def home_url(project: dict) -> str:
    return f"https://{_domain(project)}/" if project["site_url"].startswith("sc-domain:") else project["site_url"]


def _said_maps(project: dict) -> list[str]:
    """نقشه‌هایی که خود سایت در robots.txt اعلام کرده است."""
    try:
        body = download(project, urljoin(home_url(project), "/robots.txt"), 500_000)[0].decode("utf-8", "replace")
    except (ws.WorkspaceError, OSError, EOFError, ValueError):
        return []
    return [u for u in dict.fromkeys(Robots(body).sitemaps) if _own_url(project, u)][:20]


def sitemap_urls(project: dict, url: str = "") -> tuple[list[str], int]:
    """(آدرس صفحه‌ها، تعداد نقشه‌هایی که باز نشد)؛ چیزی ذخیره نمی‌کند."""
    names = [] if url.strip() else [urljoin(home_url(project), n) for n in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    queue = [url.strip()] if url.strip() else _said_maps(project)
    guessing, seen, pages, failed, last, blocked = False, set(), [], 0, "", False
    while (queue or names and not pages) and len(seen) < 40 and len(pages) < MAX_PAGES:
        if not queue:  # robots.txt نقشه‌ای نداشت یا هیچ‌کدام باز نشد؛ نام‌های معمول
            queue, names, guessing, failed = names, [], True, 0
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        try:
            body = download(project, current)[0].decode("utf-8", "replace")
        except (urllib.error.URLError, OSError, EOFError) as exc:
            last = f"کد {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
            blocked = blocked or getattr(exc, "code", 0) in (401, 403, 406, 418, 429, 503)
            failed += 1
            continue
        found = [re.sub(r"<!\[CDATA\[|\]\]>", "", u).replace("&amp;", "&").strip() for u in re.findall(r"<loc>(.*?)</loc>", body, re.S)]
        if found and guessing:
            queue, guessing = [], False
        if "<sitemapindex" in body:
            queue += found
        else:
            pages += [u for u in found if not SKIP_FILES.search(u)]
    if not pages and blocked:
        raise ws.WorkspaceError("فایروال سایت درخواست این سرور را رد کرد. «گرفتن از سرچ کنسول» را بزنید، یا sitemap را در مرورگر خودتان باز کنید و محتوایش را پایین همین بخش بچسبانید.")
    if not pages:
        raise ws.WorkspaceError(f"در نقشهٔ سایت صفحه‌ای پیدا نشد{f' ({last})' if last else ''}. آدرس دقیق را بنویسید یا محتوای sitemap را پایین همین بخش بچسبانید.")
    return pages, 0 if guessing else failed


def read_sitemap(slug: str, url: str = "") -> dict:
    pages, failed = sitemap_urls(ws.load_project(slug), url)
    return {"found": len(pages), "added": add_pages(slug, pages), "failed": failed}


# ---------- نما ----------

def view(slug: str) -> dict:
    project, store, found = ws.load_project(slug), load(slug), _researched(slug)
    return {**build(project, store), "count": len(store["keywords"]), "needs_volume": len(_needs_volume(store)), "volume_batch": VOLUME_BATCH,
            "pages_known": len(store["pages"]), "gsc_range": store["gsc_range"], "quota": store["quota"], "history": history(slug, found), "rivals": rivals(project, found), "kinds": RESEARCH,
            "options": {"section": clusters.SECTIONS, "work_type": clusters.WORK_TYPES, "status": clusters.STATUSES}}

