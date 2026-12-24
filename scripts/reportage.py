"""رپورتاژ: صفحهٔ هدف از دادهٔ خود سایت، رسانه از تریبون و سئو سیگنال.

این بخش فقط جست‌وجو می‌کند. ساخت کمپین و سفارش در تریبون عمداً در فهرست ابزارهای مجاز نیست.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
from datetime import date, datetime, timedelta, timezone

import answers
import clusters
import keywords as kw
import mcp_client
import normalize as nz
import review
import tracker
import workspace as ws

MAX_ITEMS = 100
MAX_MEDIA = 20
SEARCH_ROWS = 40
SIGNAL_DAYS = 30          # هر پیشنهاد سئو سیگنال از سقف روزانه کم می‌کند
MATCH_IN_TRIBOON = 8      # رسانهٔ هم‌موضوع که قیمت و شرایطش در تریبون هم خوانده می‌شود
MAX_KEYWORDS = 4
SHARED_HOSTS = ("google.com", "blogspot.com", "medium.com", "wordpress.com", "github.io")
FILTERS = {"min_index_rate": "حداقل ایندکس", "min_organic_traffic": "حداقل ترافیک", "category": "موضوع رسانه", "max_price": "حداکثر قیمت"}
NUMBERS = ("price", "traffic", "index_rate", "healthy_rate", "spam", "authority", "max_word", "max_image", "follow", "nofollow", "hours")
HEADERS = {"host": ("domain", "دامنه", "url", "آدرس"), "name": ("website", "رسانه", "media"), "plan_id": ("plan_id",), "plan": ("plan", "plan_title", "پلن"),
           "price": ("price", "قیمت"), "traffic": ("organic_traffic", "ترافیک"), "index_rate": ("index_rate", "ایندکس"), "max_word": ("max_word", "سقف کلمه"),
           "follow": ("max_follow_link", "max_follow_back_link", "لینک فالو"), "reason": ("reason", "دلیل")}
_lock = threading.RLock()


def load(slug: str) -> dict:
    path = ws.project_dir(slug) / "reportage.json"
    return {"items": [], "signal": {}, **(json.loads(path.read_text("utf-8")) if path.exists() else {})}


def _save(slug: str, data: dict) -> None:
    ws.write_text(ws.project_dir(slug) / "reportage.json", json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def item(slug: str, item_id: str) -> dict:
    found = next((i for i in load(slug)["items"] if i["id"] == item_id), None)
    if not found:
        raise ws.WorkspaceError("این رپورتاژ پیدا نشد.")
    return found


def _change(slug: str, item_id: str, work) -> dict:
    with _lock:
        data = load(slug)
        for entry in data["items"]:
            if entry["id"] == item_id:
                work(entry)
                _save(slug, data)
                return {"ok": True}
    raise ws.WorkspaceError("این رپورتاژ پیدا نشد.")


# ---------- صفحهٔ هدف ----------

def targets(slug: str) -> list[dict]:
    """صفحه‌هایی که به نتیجه نزدیک‌اند؛ بدون سرچ کنسول، خوشه‌های کیورد مپ."""
    project, dashboard = ws.load_project(slug), nz.build_dashboard(slug)
    brands = [nz.query_key(b) for b in project["brand_terms"]]
    pages: dict[str, list] = {}
    for r in dashboard["striking"]:
        if not any(b and b in nz.query_key(r["query"]) for b in brands):
            pages.setdefault(kw.canonical(r["page"]), []).append(r)
    out = []
    for url, rows in pages.items():
        rows.sort(key=lambda r: -r["impressions"])
        out.append({"url": url, "label": nz.display_url(url), "keyword": rows[0]["query"], "position": rows[0]["position"], "impressions": sum(r["impressions"] for r in rows),
                    "volume": None, "related": [r["query"] for r in rows[1:6]]})
    out.sort(key=lambda t: -t["impressions"])
    if not out:
        store = kw.load(slug)
        out = [{"url": c["target_url"], "label": nz.display_url(c["target_url"]), "keyword": c["primary"], "position": None, "impressions": None, "volume": c["volume"],
                "related": [k["keyword"] for k in c["keywords"][1:6]]} for c in kw.build(project, store)["clusters"] if c["bucket"] != "brand" and c["target_url"] and not c["skip"]]
    return out[:12]


def create(slug: str, url: str, keyword: str, related: list | None = None) -> dict:
    keyword = kw.tidy(keyword)
    if not keyword:
        raise ws.WorkspaceError("عبارت اصلی رپورتاژ را بنویسید.")
    project = ws.load_project(slug)
    address = review.resolve(project, review._known(slug), url.rstrip("* "))
    known = next((t for t in targets(slug) if t["url"] == address), None)
    related = [kw.tidy(k) for k in (related or (known or {}).get("related") or []) if kw.tidy(k)][:5]
    with _lock:
        data = load(slug)
        if len(data["items"]) >= MAX_ITEMS:
            raise ws.WorkspaceError(f"سقف رپورتاژهای هر پروژه {MAX_ITEMS} مورد است.")
        entry = {"id": secrets.token_hex(5), "url": address, "keyword": keyword, "related": related, "budget": None, "media": [],
                 "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        data["items"].insert(0, entry)
        _save(slug, data)
    return {"id": entry["id"]}


def remove(slug: str, item_id: str) -> dict:
    with _lock:
        data = load(slug)
        data["items"] = [i for i in data["items"] if i["id"] != item_id]
        _save(slug, data)
    return {"ok": True}


def set_budget(slug: str, item_id: str, value) -> dict:
    return _change(slug, item_id, lambda i: i.update(budget=_number(value)))


# ---------- رسانه ----------

def _number(value) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    text = str(value or "").translate(nz.CHARS).replace("٫", ".")
    digits = re.sub(r"[^\d.,٬ ]", "", text).strip(" .,٬")
    unit = 1_000_000 if "میلیون" in text else 1000 if "هزار" in text else 1
    if re.fullmatch(r"\d+(\.\d+)?" if unit > 1 else r"\d+\.\d{1,2}", digits):
        return round(float(digits) * unit)
    return kw._int(digits)


def medium(raw: dict) -> dict | None:
    """شکل یکسان یک رسانه، از هر منبعی که آمده باشد."""
    host = tracker.host(raw.get("host"))
    if not re.fullmatch(r"[\w-]+(\.[\w-]+)+", host):
        return None
    text = lambda key, size: re.sub(r"\s+", " ", str(raw.get(key) or "")).strip()[:size]
    ranks = [{"keyword": kw.tidy(r.get("keyword")), "rank": _number(r.get("rank")), "url": str(r.get("url") or "")[:500]} for r in raw.get("ranks") or [] if isinstance(r, dict)][:5]
    out = {"host": host, "name": text("name", 80) or host, "plan_id": _number(raw.get("plan_id")), "plan": text("plan", 120), "reason": text("reason", 400), "categories": [str(c)[:40] for c in raw.get("categories") or []][:4],
           "sources": sorted({s for s in raw.get("sources") or [] if s in ("triboon", "seosignal", "import")}), "ranks": ranks, **{k: _number(raw.get(k)) for k in NUMBERS}}
    out["price"] = out["price"] or None
    out["flags"] = _flags(out)
    return out


def _flags(m: dict) -> list[str]:
    flags = []
    if m["host"].endswith(SHARED_HOSTS):
        flags.append("آمار مال دامنهٔ میزبان است، نه خود رسانه")
    if m["traffic"] is not None and m["traffic"] < 100:
        flags.append("ترافیک گوگل تقریباً صفر")
    if m["index_rate"] is not None and m["index_rate"] < 60:
        flags.append(f"فقط {m['index_rate']}٪ انتشارهای اخیرش ایندکس شده")
    if m["healthy_rate"] is not None and m["healthy_rate"] < 60:
        flags.append(f"فقط {m['healthy_rate']}٪ لینک‌های اخیرش سالم مانده")
    if m["spam"] is not None and m["spam"] >= 10:
        flags.append(f"Spam Score {m['spam']}")
    if any(re.search(r"/(product|shop|cart)", r["url"]) for r in m["ranks"]):
        flags.append("شاید فروشگاه رقیب باشد")
    return flags


def _from_triboon(plan: dict) -> dict | None:
    return medium({"host": plan.get("url"), "name": plan.get("website"), "plan_id": plan.get("plan_id"), "plan": plan.get("plan_title"), "price": plan.get("discounted_price") or plan.get("price"),
                   "traffic": plan.get("organic_traffic"), "index_rate": plan.get("index_rate"), "healthy_rate": plan.get("healthy_rate"), "spam": plan.get("spam_score"), "authority": plan.get("domain_authority"),
                   "max_word": plan.get("max_word"), "max_image": plan.get("max_image"), "follow": plan.get("max_follow_back_link"), "nofollow": plan.get("max_no_follow_back_link"), "hours": plan.get("publish_hours"),
                   "categories": plan.get("categories"), "sources": ["triboon"]})


def _plans(args: dict) -> dict:
    return mcp_client.call("search_plans", args, "triboon")


def _order(m: dict):
    return (-sum(r.get("exact", False) for r in m["ranks"]), -len(m["ranks"]), len(m["flags"]), -(m["traffic"] or 0))


def search(slug: str, item_id: str, wanted: dict) -> dict:
    """جست‌وجوی تریبون. نتیجهٔ خالی، می‌گوید برداشتن کدام فیلتر به نتیجه می‌رسد."""
    entry = item(slug, item_id)
    args = {k: _number(wanted.get(k)) for k in ("max_price", "min_organic_traffic", "min_index_rate") if _number(wanted.get(k))}
    if _number(wanted.get("category")):
        args["category_ids"] = [_number(wanted["category"])]
    if str(wanted.get("text") or "").strip():
        args["query"] = str(wanted["text"]).strip()[:100]
    reply = _plans({**args, "sort": "traffic", "limit": SEARCH_ROWS})
    rows = _merge([_from_triboon(p) for p in reply.get("plans", [])])
    known = {m["host"]: m for m in _saved_topical(slug, entry)}
    rows = _merge([*rows, *(known[r["host"]] for r in rows if r["host"] in known)])
    loosen = []
    if not rows:
        for key, title in FILTERS.items():
            name = "category_ids" if key == "category" else key
            if name in args:
                count = _plans({**{k: v for k, v in args.items() if k != name}, "limit": 1}).get("total_matches", 0)
                if count:
                    loosen.append({"key": key, "title": title, "count": count})
    return {"rows": sorted(rows, key=_order), "total": reply.get("total_matches", len(rows)), "loosen": loosen}


def _merge(rows: list) -> list[dict]:
    """ردیف‌های یک دامنه از چند منبع یکی می‌شود؛ قیمت و شرایط تریبون مقدم است و ارزان‌ترین پلن می‌ماند."""
    out: dict[str, dict] = {}
    for new in filter(None, rows):
        old = out.get(new["host"])
        if not old:
            out[new["host"]] = new
            continue
        first, second = (new, old) if "triboon" in new["sources"] and ("triboon" not in old["sources"] or (new["price"] or 1e12) < (old["price"] or 1e12)) else (old, new)
        merged = {k: v if v not in (None, "", []) else second[k] for k, v in first.items()}
        merged["sources"] = sorted({*first["sources"], *second["sources"]})
        merged["flags"] = _flags(merged)
        out[new["host"]] = merged
    return list(out.values())


def _words(entry: dict) -> list[str]:
    return list(dict.fromkeys([entry["keyword"], *entry["related"]]))[:MAX_KEYWORDS]


def _signal_key(entry: dict) -> str:
    return " | ".join(sorted(nz.query_key(w) for w in _words(entry)))


def _saved_topical(slug: str, entry: dict) -> list[dict]:
    return (load(slug)["signal"].get(_signal_key(entry)) or {}).get("rows", [])


def topical(slug: str, item_id: str, force: bool = False) -> dict:
    """رسانه‌هایی که همین حالا برای موضوع رپورتاژ در گوگل دیده می‌شوند، همراه با قیمت تریبون."""
    entry = item(slug, item_id)
    key, words = _signal_key(entry), _words(entry)
    saved = load(slug)["signal"].get(key)
    if force or not saved or datetime.now(timezone.utc) - datetime.fromisoformat(saved["at"]) > timedelta(days=SIGNAL_DAYS):
        reply = mcp_client.call("reportage_suggest", {"keywords": words}, "seosignal")
        if not reply.get("ok", True) or not isinstance(reply.get("data"), list):
            raise ws.WorkspaceError("سئو سیگنال داده‌ای برنگرداند.")
        # «خرید» و «قیمت» نشانهٔ هم‌موضوع بودن نیست؛ هستهٔ عبارت مقایسه می‌شود
        sets, rows, hidden = [set(clusters.analyse(w)["core"]) or set(clusters.tokenize(w)) for w in words], [], 0
        for r in reply["data"]:
            # گاهی عبارت نامربوط هم برمی‌گردد؛ فقط عبارتی می‌ماند که با موضوع واژهٔ مشترک دارد
            ranks = []
            for rank in r.get("ranks") or []:
                mine = set(clusters.tokenize(rank.get("keyword") or ""))
                if any(mine & s for s in sets):
                    path = str(rank.get("url") or "")
                    ranks.append({**rank, "url": path if path.startswith("http") else f"https://{r.get('domain')}{path}", "exact": any(s <= mine for s in sets)})
            ranks.sort(key=lambda x: (not x["exact"], x.get("rank") or 999))
            row = medium({"host": r.get("domain"), "price": r.get("price"), "ranks": ranks, "sources": ["seosignal"]}) if ranks else None
            if not row:
                hidden += 1
                continue
            for kept, original in zip(row["ranks"], ranks):
                kept["exact"] = original["exact"]
            rows.append(row)
        saved = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows, "hidden": hidden, "words": words,
                 "remaining": ((reply.get("meta") or {}).get("daily") or {}).get("remaining")}
        with _lock:
            data = load(slug)
            data["signal"][key] = saved
            _save(slug, data)
    rows = sorted(saved["rows"], key=_order)
    if mcp_client.configured("triboon"):
        for row in rows[:MATCH_IN_TRIBOON]:
            plans = [_from_triboon(p) for p in _plans({"query": row["host"], "limit": 5}).get("plans", [])]
            rows += [p for p in plans if p and p["host"] == row["host"]]
        rows = sorted(_merge(rows), key=_order)
    return {"rows": rows, "hidden": saved["hidden"], "words": saved["words"], "remaining": saved["remaining"], "at": saved["at"]}


def choose(slug: str, item_id: str, raw: dict) -> dict:
    row = medium(raw if isinstance(raw, dict) else {})
    if not row:
        raise ws.WorkspaceError("دامنهٔ رسانه درست نیست.")
    return _add(slug, item_id, [row])


def _add(slug: str, item_id: str, rows: list[dict]) -> dict:
    def work(entry):
        have = {m["host"]: m for m in entry["media"]}
        for row in rows:
            have[row["host"]] = {**row, "published": have.get(row["host"], {}).get("published", "")}
        if len(have) > MAX_MEDIA:
            raise ws.WorkspaceError(f"برای هر رپورتاژ حداکثر {MAX_MEDIA} رسانه انتخاب کنید.")
        entry["media"] = list(have.values())
    return {**_change(slug, item_id, work), "added": len(rows)}


def drop(slug: str, item_id: str, host: str) -> dict:
    return _change(slug, item_id, lambda i: i.update(media=[m for m in i["media"] if m["host"] != host]))


def publish(slug: str, item_id: str, host: str, url: str) -> dict:
    url = url.strip()
    if url and (not re.fullmatch(r"https?://\S+", url) or tracker.host(url) != host):
        raise ws.WorkspaceError("آدرس متن منتشرشده باید از همین رسانه باشد.")

    def work(entry):
        for m in entry["media"]:
            if m["host"] == host:
                m["published"], m["published_at"] = url[:1000], date.today().isoformat() if url else ""
    return _change(slug, item_id, work)


def import_media(slug: str, item_id: str, text: str) -> dict:
    """جدولی که Claude با کانکتور تریبون ساخته، یا خود پاسخ JSON تریبون."""
    rows, start = [], text.find("{")
    if '"plans"' in text and start >= 0:
        try:
            rows = [_from_triboon(p) for p in json.JSONDecoder().raw_decode(text[start:])[0].get("plans", [])]
        except (ValueError, AttributeError):
            raise ws.WorkspaceError("پاسخ JSON کامل نیست؛ کل آن را بچسبانید.") from None
    columns: dict[str, int] = {}
    for line in [] if rows else text.splitlines():
        if "|" not in line:
            columns = {}
            continue
        cells = [c.strip("*` ") for c in kw._cells(line, "|")]
        names = [c.lower() for c in cells]
        found = {field: names.index(n) for field, aliases in HEADERS.items() for n in aliases if n in names}
        if "host" in found:
            columns = found
        elif columns and not re.fullmatch(r"[\s|:-]+", line):
            row = {f: cells[i] for f, i in columns.items() if i < len(cells)}
            link = re.search(r"\]\((\S+?)\)", row.get("host", ""))
            rows.append(medium({**row, "host": link[1] if link else row.get("host"), "sources": ["import"]}))
    rows = _merge(rows)
    if not rows:
        raise ws.WorkspaceError("جدولی با ستون domain پیدا نشد. کل جواب Claude را بچسبانید.")
    return _add(slug, item_id, rows)


# ---------- نما ----------

def subject(entry: dict, host: str = "") -> str:
    return " | ".join(filter(None, [entry["url"], entry["keyword"], host]))


def view(slug: str) -> dict:
    kept: dict[str, set] = {}
    for a in answers.load(slug):
        kept.setdefault(a["playbook"], set()).add(a["subject"])
    items = []
    for entry in load(slug)["items"]:
        media = [{**m, "written": subject(entry, m["host"]) in kept.get("reportage-article", ())} for m in entry["media"]]
        briefed, live = subject(entry) in kept.get("reportage-brief", ()), sum(bool(m["published"]) for m in media)
        state = "رسانه انتخاب نشده" if not media else f"{live} از {len(media)} منتشر شده" if live else "بریف آماده" if briefed else "بریف ندارد"
        items.append({**entry, "label": nz.display_url(entry["url"]), "subject": subject(entry), "media": media, "briefed": briefed, "state": state, "total": sum(m["price"] or 0 for m in media),
                      "unpriced": sum(m["price"] is None for m in media)})
    return {"items": items, "targets": targets(slug)}


def categories() -> list[dict]:
    reply = mcp_client.call("list_taxonomy", {"kind": "website_categories"}, "triboon")
    return [{"id": c["id"], "title": c["title"]} for c in reply.get("items", []) if c.get("title")]
